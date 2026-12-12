"""Regression checks for the Kodi 21 ZIP dependency installation failure."""
import hashlib
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import build_repository as repository
from tools import build_offline, fetch_dependencies as fetcher
from tools.fetch_history import PLUGIN, REQUIRED, version_key

spec = importlib.util.spec_from_file_location('fetch_dependencies', ROOT / 'tools/fetch_dependencies.py')
dependencies = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dependencies)


def manifest(path):
    with zipfile.ZipFile(path) as package:
        name = next(name for name in package.namelist() if name.count('/') == 1 and name.endswith('/addon.xml'))
        return ET.fromstring(package.read(name))


class InstallationTests(unittest.TestCase):
    def test_complete_distribution_matches_release_history_and_offline_kit(self):
        dist = ROOT / 'dist'
        site = dist / 'repository'
        if not site.exists():
            self.skipTest('Complete distribution check runs after tools/build.py')
        current = ET.parse(ROOT / 'addon.xml').getroot().get('version')
        index = ET.parse(site / 'addons.xml').getroot()
        versions = [a.get('version') for a in index if a.get('id') == PLUGIN]
        self.assertEqual(versions, sorted(set(versions), key=version_key, reverse=True))
        self.assertEqual(versions[0], current)
        self.assertTrue(REQUIRED.keys() <= set(versions))
        packages = []
        for addon in index:
            addon_id, version = addon.get('id'), addon.get('version')
            name = '{}-{}.zip'.format(addon_id, version)
            path = site / 'zips' / addon_id / name
            if addon_id == PLUGIN and version in REQUIRED:
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), REQUIRED[version])
            if addon_id != PLUGIN or version == current:
                self.assertEqual(path.read_bytes(), (dist / name).read_bytes())
            packages.append((path, addon))
        repository.verify_repository(site, packages)
        offline = dist / 'offline'
        records = json.loads((offline / 'INSTALLATION.json').read_bytes())
        self.assertEqual([r['id'] for r in records], [d[0] for d in dependencies.DEPENDENCIES] + [PLUGIN])
        self.assertEqual(records[-1]['version'], current)
        self.assertEqual({p.name for p in offline.glob('*.zip')}, {r['file'] for r in records})
        for record in records:
            data = (offline / record['file']).read_bytes()
            self.assertEqual(data, (dist / record['original_file']).read_bytes())
            self.assertEqual(hashlib.sha256(data).hexdigest(), record['sha256'])
        for line in (offline / 'SHA256SUMS.txt').read_text(encoding='ascii').splitlines():
            digest, name = line.split('  ', 1)
            self.assertEqual(hashlib.sha256((offline / name).read_bytes()).hexdigest(), digest)

    def test_standalone_plugin_requires_resolver_to_be_installed_first(self):
        plugin = ET.parse(ROOT / 'addon.xml').getroot()
        required = {item.get('addon') for item in plugin.findall('./requires/import') if item.get('optional') != 'true'}
        self.assertIn('script.module.resolveurl', required)
        installed_from_user_log = {'xbmc.python', 'script.module.six', 'script.module.pyqrcode'}
        self.assertEqual(required - installed_from_user_log, {'script.module.resolveurl'})

    def test_documented_zip_order_satisfies_all_required_dependencies(self):
        # A clean Kodi installation must not already contain six or pyQRcode.
        installed = {'xbmc.python'}
        version = ET.parse(ROOT / 'addon.xml').getroot().get('version')
        package = ROOT / 'dist' / ('plugin.video.bombuj-' + version + '.zip')
        if not package.exists():
            self.skipTest('No plugin ZIP present; source-only checkout does not require a build')
        filenames = ['script.module.six-1.16.0+matrix.1.zip', 'script.module.kodi-six-0.1.3.1.zip',
                     'script.module.pyqrcode-1.2.1+matrix.4.zip', 'script.module.resolveurl-5.1.213.zip', package.name]
        for filename in filenames:
            path = ROOT / 'dist' / filename
            if not path.exists():
                self.skipTest('Build the ZIPs and run tools/fetch_dependencies.py first')
            addon = manifest(path)
            required = {item.get('addon') for item in addon.findall('./requires/import') if item.get('optional') != 'true'}
            self.assertEqual(required - installed, set(), 'Unresolved dependencies in ' + filename)
            installed.add(addon.get('id'))
        self.assertIn('plugin.video.bombuj', installed)

    def test_plugin_zip_uses_version_only_and_matches_addon_manifest(self):
        addon = ET.parse(ROOT / 'addon.xml').getroot()
        prefix = addon.get('id') + '-' + addon.get('version')
        package = ROOT / 'dist' / (prefix + '.zip')
        if not package.exists():
            self.skipTest('No plugin ZIP present; source-only checkout does not require a build')
        self.assertEqual(package.name, prefix + '.zip')
        self.assertEqual(manifest(package).get('version'), addon.get('version'))
        self.assertEqual(list((ROOT / 'dist').glob(prefix + '-*.zip')), [])

    def test_downloaded_archives_match_recorded_sources_and_hashes(self):
        record_path = ROOT / 'dist/DEPENDENCIES.json'
        if not record_path.exists():
            self.skipTest('Run tools/fetch_dependencies.py first')
        records = json.loads(record_path.read_text(encoding='utf-8'))
        self.assertEqual({record['id'] for record in records},
                         {'script.module.six', 'script.module.kodi-six', 'script.module.pyqrcode', 'script.module.resolveurl'})
        for record in records:
            data = (ROOT / 'dist' / record['file']).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), record['sha256'])
            self.assertTrue(record['url'].startswith(('https://mirrors.kodi.tv/', 'https://raw.githubusercontent.com/Gujal00/smrzips/')))
            self.assertEqual(manifest(ROOT / 'dist' / record['file']).get('version'), record['version'])

    def test_dependency_with_wrong_identity_is_rejected(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as package:
            package.writestr('script.module.kodi-six/addon.xml', '<addon id="another.addon" version="0.1.3.1"/>')
        with self.assertRaisesRegex(ValueError, 'identity'):
            dependencies.validate_package(stream.getvalue(), 'script.module.kodi-six', '0.1.3.1')

    def test_unverified_resolver_bytes_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'GitHub blob'):
            dependencies.validate_package(b'not the expected archive', 'script.module.resolveurl', '5.1.213', 'wrong-hash')


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dist = self.root / 'dist'
        self.dist.mkdir()
        (self.root / 'repository').mkdir()
        (self.root / 'repository/index.html').write_bytes((ROOT / 'repository/index.html').read_bytes())
        (self.root / 'repository/README.md').write_bytes((ROOT / 'repository/README.md').read_bytes())
        (self.root / 'icon.png').write_bytes(b'original icon')
        (self.root / 'LICENSE.txt').write_text('Original license', encoding='utf-8')
        (self.dist / 'DEPENDENCIES.json').write_text('[]', encoding='utf-8')

    def package(self, addon_id, version, required=(), optional=()):
        addon = ET.Element('addon', id=addon_id, version=version)
        requires = ET.SubElement(addon, 'requires')
        for dependency in required:
            ET.SubElement(requires, 'import', addon=dependency, version='0.0.0')
        for dependency in optional:
            ET.SubElement(requires, 'import', addon=dependency, version='19.0.0', optional='true')
        metadata = ET.SubElement(addon, 'extension', point='xbmc.addon.metadata')
        ET.SubElement(ET.SubElement(metadata, 'assets'), 'icon').text = 'icon.png'
        path = self.dist / (addon_id + '-' + version + '.zip')
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr(addon_id + '/addon.xml', ET.tostring(addon))
            archive.writestr(addon_id + '/icon.png', b'unchanged upstream icon')
            archive.writestr(addon_id + '/LICENSE.txt', b'unchanged upstream license')
        return path, addon

    def build(self):
        modules = [item[0] for item in dependencies.DEPENDENCIES]
        packages = [self.package(addon_id, version, modules[:3] if addon_id == 'script.module.resolveurl'
                                 else ('xbmc.python',))
                    for addon_id, version, _, _ in dependencies.DEPENDENCIES]
        plugin, _ = self.package('plugin.video.bombuj', '1.1.0',
                                 ('xbmc.python', 'script.module.resolveurl'), ('inputstream.adaptive',))
        # Unrelated files in dist must never become part of the hosted repository.
        (self.dist / 'private-company-ca.pem').write_text('private local configuration')
        (self.dist / 'inputstream.adaptive-windows.zip').write_bytes(b'platform-specific')
        installer = repository.build_repository(self.root, self.dist, plugin, packages,
                                                'https://example.org/kodi/')
        return installer, packages

    def test_installer_and_index_resolve_entire_dependency_tree_without_inputstream(self):
        installer, _ = self.build()
        site = self.dist / 'repository'
        index = ET.parse(site / 'addons.xml').getroot()
        expected = {'plugin.video.bombuj', 'repository.bombuj',
                    *(item[0] for item in dependencies.DEPENDENCIES)}
        self.assertEqual({addon.get('id') for addon in index}, expected)
        # Simulate installing from a clean Kodi, following dependencies recursively.
        available = {addon.get('id'): addon for addon in index}
        installed = {'xbmc.python'}

        def install(addon_id):
            if addon_id in installed:
                return
            for item in available[addon_id].findall('./requires/import'):
                if item.get('optional') != 'true':
                    install(item.get('addon'))
            installed.add(addon_id)

        install('plugin.video.bombuj')
        self.assertEqual(installed, expected - {'repository.bombuj'} | {'xbmc.python'})
        directory = manifest(installer).find('./extension[@point="xbmc.addon.repository"]/dir')
        self.assertEqual(directory.findtext('info'), 'https://example.org/kodi/addons.xml')
        self.assertEqual(directory.findtext('datadir'), 'https://example.org/kodi/zips/')
        self.assertEqual(directory.findtext('hashes'), 'sha256')
        with zipfile.ZipFile(installer) as archive:
            instructions = archive.read('repository.bombuj/README.md').decode('utf-8')
        self.assertIn('https://example.org/kodi/', instructions)
        self.assertNotIn('@REPOSITORY_URL@', instructions)
        self.assertEqual((site / installer.name).read_bytes(), installer.read_bytes())
        self.assertFalse(any('private-company' in str(path) or 'inputstream' in path.name
                             for path in site.rglob('*')))

    def test_index_archive_hashes_and_original_dependency_bytes_match(self):
        _, packages = self.build()
        site = self.dist / 'repository'
        content = (site / 'addons.xml').read_bytes()
        self.assertEqual((site / 'addons.xml.md5').read_bytes(),
                         hashlib.md5(content).hexdigest().encode('ascii') + b'\n')
        for addon in ET.fromstring(content):
            name = '{}-{}.zip'.format(addon.get('id'), addon.get('version'))
            archive_path = site / 'zips' / addon.get('id') / name
            digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
            checksum = archive_path.with_name(name + '.sha256').read_bytes()
            # Mirror Kodi's parser: it splits on LF/space and does not strip CR.
            self.assertEqual(checksum.split(b'\n', 1)[0].split(b' ', 1)[0], digest.encode('ascii'))
            self.assertEqual(ET.tostring(manifest(archive_path)), ET.tostring(addon))
        for original, addon in packages:
            directory = site / 'zips' / addon.get('id')
            self.assertEqual((directory / original.name).read_bytes(), original.read_bytes())
            self.assertEqual((directory / 'icon.png').read_bytes(), b'unchanged upstream icon')

    def test_tv_source_page_offers_only_the_repository_zip(self):
        installer, _ = self.build()
        page = (self.dist / 'repository/index.html').read_text(encoding='utf-8')
        self.assertEqual(page.count('href="' + installer.name + '"'), 1)
        self.assertIn('https://example.org/kodi/', page)
        self.assertNotIn('@REPOSITORY_', page)
        self.assertNotIn('href="zips/', page)
        # Kodi HTTPDirectory requires href first and a displayed filename matching
        # the link. A normal button label would leave the TV file picker empty.
        links = re.findall(r'<a href="([^"]*)"[^>]*>\s*(.*?)\s*</a>(.+?)(?=<a|</tr|$)',
                           page, re.IGNORECASE | re.DOTALL)
        self.assertEqual([(url, label.strip()) for url, label, _ in links],
                         [(installer.name, installer.name)])

    def test_missing_mandatory_module_fails_but_optional_inputstream_is_allowed(self):
        _, addon = self.package('plugin.video.bombuj', '1.1.0',
                                 ('script.module.resolveurl',), ('inputstream.adaptive',))
        with self.assertRaisesRegex(ValueError, 'script.module.resolveurl'):
            repository.validate_closure([addon])
        _, resolver = self.package('script.module.resolveurl', '5.1.213', ('xbmc.python',))
        repository.validate_closure([addon, resolver])

    def test_untrusted_repository_urls_are_rejected(self):
        for url in ('http://example.org/', 'https://user:password@example.org/',
                    'https://example.org/?token=secret', 'https://example.org/#fragment',
                    'https://example.org/|verifypeer=false'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                repository.normalize_url(url)

    def test_missing_or_tampered_dependencies_fail_before_packaging(self):
        (self.dist / 'DEPENDENCIES.json').unlink()
        with self.assertRaisesRegex(ValueError, 'fetch_dependencies'):
            repository.load_dependencies(self.dist)
        records = []
        for addon_id, version, source, _ in dependencies.DEPENDENCIES:
            path, _ = self.package(addon_id, version)
            records.append({'id': addon_id, 'version': version, 'file': path.name,
                            'url': source, 'sha256': 'incorrect'})
        (self.dist / 'DEPENDENCIES.json').write_text(json.dumps(records), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            repository.load_dependencies(self.dist)

    def test_offline_kit_contains_every_required_package_in_installable_order(self):
        _, packages = self.build()
        plugin = self.dist / 'plugin.video.bombuj-1.1.0.zip'
        folder = build_offline.build_offline_directory(self.dist, plugin, packages)
        self.assertEqual(folder, (self.dist / 'offline').resolve())
        # Rebuilding must not leave obsolete packages mixed with the current set.
        (folder / '01-obsolete.zip').write_bytes(b'obsolete')
        build_offline.build_offline_directory(self.dist, plugin, packages)
        records = json.loads((folder / 'INSTALLATION.json').read_text(encoding='utf-8'))
        installed = {'xbmc.python'}
        originals = {source.name: source.read_bytes() for source, _ in packages}
        originals[plugin.name] = plugin.read_bytes()
        self.assertEqual(len(records), 5)
        for index, record in enumerate(records, 1):
            self.assertEqual(record['order'], index)
            self.assertTrue(record['file'].startswith('{:02d}-'.format(index)))
            data = (folder / record['file']).read_bytes()
            self.assertEqual(data, originals[record['original_file']])
            self.assertEqual(hashlib.sha256(data).hexdigest(), record['sha256'])
            self.assertFalse(set(record['requires']) - installed)
            installed.add(record['id'])
        expected = {record['file'] for record in records} | {
            '00-INSTALACE.txt', 'INSTALLATION.json', 'DEPENDENCIES.json', 'SHA256SUMS.txt'}
        self.assertEqual({path.name for path in folder.iterdir()}, expected)
        self.assertEqual((self.dist / 'INSTALACE.txt').read_bytes(), (folder / '00-INSTALACE.txt').read_bytes())
        self.assertTrue((self.dist / 'private-company-ca.pem').exists())
        self.assertFalse((self.dist / 'bombuj-offline-1.1.0.zip').exists())
        for line in (folder / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
            digest, filename = line.split('  ', 1)
            self.assertEqual(digest, hashlib.sha256((folder / filename).read_bytes()).hexdigest())

    def test_incomplete_offline_kit_is_rejected(self):
        plugin, _ = self.package('plugin.video.bombuj', '1.1.0', ('script.module.resolveurl',))
        with self.assertRaisesRegex(ValueError, 'missing dependencies'):
            build_offline.build_offline_directory(self.dist, plugin, [])
        self.assertFalse((self.dist / 'offline').exists())


class DependencyCacheTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.dist = Path(self.temporary.name)
        self.addons = (('script.module.first', '1.0.0', 'https://example.org/first.zip', None),
                       ('script.module.second', '1.0.0', 'https://example.org/second.zip', None))
        self.data = {}
        for addon_id, version, url, _ in self.addons:
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, 'w') as archive:
                archive.writestr(addon_id + '/addon.xml',
                                 '<addon id="{}" version="{}"><requires><import addon="xbmc.python" '
                                 'version="3.0.0"/></requires></addon>'.format(addon_id, version))
            self.data[url] = stream.getvalue()
        self.patch_dependencies = patch.object(fetcher, 'DEPENDENCIES', self.addons)
        self.patch_dependencies.start()
        self.addCleanup(self.patch_dependencies.stop)
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()
        self.addCleanup(self.quiet.__exit__, None, None, None)

    def fetch(self):
        with patch.object(fetcher, 'urlopen', side_effect=lambda request, **_: io.BytesIO(self.data[request.full_url])) as network:
            records = fetcher.fetch(self.dist)
        return records, network

    def test_clean_build_downloads_every_module_then_reuses_verified_cache_without_network(self):
        records, network = self.fetch()
        self.assertEqual(network.call_count, 2)
        self.assertEqual(len(records), 2)
        with patch.object(fetcher, 'urlopen', side_effect=AssertionError('Unexpected network request')):
            self.assertEqual(fetcher.fetch(self.dist), records)

    def test_missing_and_corrupted_modules_are_downloaded_without_refetching_valid_modules(self):
        records, _ = self.fetch()
        for operation in ('missing', 'corrupted'):
            with self.subTest(operation=operation):
                path = self.dist / records[0]['file']
                if operation == 'missing':
                    path.unlink()
                else:
                    path.write_bytes(b'corrupted ZIP')
                current, network = self.fetch()
                network.assert_called_once()
                self.assertEqual(network.call_args.args[0].full_url, self.addons[0][2])
                self.assertEqual(current, records)
                self.assertEqual(path.read_bytes(), self.data[self.addons[0][2]])

    def test_failed_download_does_not_replace_valid_packages_or_record_a_complete_set(self):
        records, _ = self.fetch()
        metadata = (self.dist / 'DEPENDENCIES.json').read_bytes()
        valid = self.dist / records[0]['file']
        original = valid.read_bytes()
        missing = self.dist / records[1]['file']
        missing.unlink()
        with patch.object(fetcher, 'urlopen', side_effect=OSError('network unavailable')):
            with self.assertRaises(OSError):
                fetcher.fetch(self.dist)
        self.assertEqual(valid.read_bytes(), original)
        self.assertEqual((self.dist / 'DEPENDENCIES.json').read_bytes(), metadata)
        self.assertFalse(missing.exists())


if __name__ == '__main__':
    unittest.main()
