"""Regression checks for the Kodi 21 ZIP dependency installation failure."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fetch_dependencies', ROOT / 'tools/fetch_dependencies.py')
dependencies = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dependencies)


def manifest(path):
    with zipfile.ZipFile(path) as package:
        name = next(name for name in package.namelist() if name.count('/') == 1 and name.endswith('/addon.xml'))
        return ET.fromstring(package.read(name))


class InstallationTests(unittest.TestCase):
    def test_standalone_plugin_requires_resolver_to_be_installed_first(self):
        plugin = ET.parse(ROOT / 'addon.xml').getroot()
        required = {item.get('addon') for item in plugin.findall('./requires/import') if item.get('optional') != 'true'}
        self.assertIn('script.module.resolveurl', required)
        installed_from_user_log = {'xbmc.python', 'script.module.six', 'script.module.pyqrcode'}
        self.assertEqual(required - installed_from_user_log, {'script.module.resolveurl'})

    def test_documented_zip_order_satisfies_all_required_dependencies(self):
        installed = {'xbmc.python', 'script.module.six', 'script.module.pyqrcode'}
        version = ET.parse(ROOT / 'addon.xml').getroot().get('version')
        packages = list((ROOT / 'dist').glob('plugin.video.bombuj-' + version + '-*.zip'))
        if not packages:
            self.skipTest('No plugin ZIP present; source-only checkout does not require a build')
        self.assertEqual(len(packages), 1, 'Build one current plugin ZIP first')
        filenames = ['script.module.kodi-six-0.1.3.1.zip', 'script.module.resolveurl-5.1.213.zip', packages[0].name]
        for filename in filenames:
            path = ROOT / 'dist' / filename
            if not path.exists():
                self.skipTest('Build the ZIPs and run tools/fetch_dependencies.py first')
            addon = manifest(path)
            required = {item.get('addon') for item in addon.findall('./requires/import') if item.get('optional') != 'true'}
            self.assertEqual(required - installed, set(), 'Unresolved dependencies in ' + filename)
            installed.add(addon.get('id'))
        self.assertIn('plugin.video.bombuj', installed)

    def test_plugin_zip_filename_identifies_its_content_without_changing_addon_version(self):
        addon = ET.parse(ROOT / 'addon.xml').getroot()
        prefix = addon.get('id') + '-' + addon.get('version')
        packages = list((ROOT / 'dist').glob(prefix + '-*.zip'))
        if not packages:
            self.skipTest('No plugin ZIP present; source-only checkout does not require a build')
        self.assertEqual(len(packages), 1)
        package = packages[0]
        fingerprint = hashlib.sha256(package.read_bytes()).hexdigest()[:12]
        self.assertEqual(package.name, prefix + '-' + fingerprint + '.zip')
        self.assertEqual(manifest(package).get('version'), addon.get('version'))
        self.assertFalse((ROOT / 'dist' / (prefix + '.zip')).exists())

    def test_downloaded_archives_match_recorded_sources_and_hashes(self):
        record_path = ROOT / 'dist/DEPENDENCIES.json'
        if not record_path.exists():
            self.skipTest('Run tools/fetch_dependencies.py first')
        records = json.loads(record_path.read_text(encoding='utf-8'))
        self.assertEqual({record['id'] for record in records}, {'script.module.kodi-six', 'script.module.resolveurl'})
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


if __name__ == '__main__':
    unittest.main()
