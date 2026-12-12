"""Assemble a self-contained static Kodi repository from verified ZIPs only."""
import copy
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
import tempfile
import time
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
import zipfile

from .fetch_dependencies import DEPENDENCIES, validate_package
from .fetch_history import PLUGIN, version_key


DEFAULT_URL = 'https://georgeso2.github.io/plugin.video.bombuj/'
REPOSITORY_ID = 'repository.bombuj'
REPOSITORY_VERSION = '1.0.0'


def normalize_url(url):
    parts = urlsplit(url)
    if (parts.scheme != 'https' or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment or '|' in url):
        raise ValueError('Repository URL must be a public HTTPS directory without credentials or query')
    return url.rstrip('/') + '/'


def load_dependencies(dist):
    """Require the four verified upstream packages; never collect arbitrary dist files."""
    record_path = dist / 'DEPENDENCIES.json'
    if not record_path.is_file():
        raise ValueError('Missing dependencies: run tools/fetch_dependencies.py before tools/build.py')
    records = json.loads(record_path.read_text(encoding='utf-8'))
    by_id = {record['id']: record for record in records}
    if len(by_id) != len(records) or set(by_id) != {item[0] for item in DEPENDENCIES}:
        raise ValueError('Dependency records do not match the expected Python modules')
    packages = []
    for addon_id, version, source, git_sha in DEPENDENCIES:
        record = by_id[addon_id]
        filename = addon_id + '-' + version + '.zip'
        if (record['file'], record['version'], record['url']) != (filename, version, source):
            raise ValueError('Unexpected dependency source or filename: ' + addon_id)
        path = dist / filename
        if not path.is_file():
            raise ValueError('Missing ' + filename + ': run tools/fetch_dependencies.py')
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != record['sha256']:
            raise ValueError('Dependency SHA-256 mismatch: ' + addon_id)
        manifest = validate_package(data, addon_id, version, git_sha)
        packages.append((path, manifest))
    return packages


def repository_manifest(base_url):
    addon = ET.Element('addon', id=REPOSITORY_ID, name='Bombuj repozitář',
                       version=REPOSITORY_VERSION, **{'provider-name': 'jiri.jachim'})
    extension = ET.SubElement(addon, 'extension', point='xbmc.addon.repository', name='Bombuj')
    directory = ET.SubElement(extension, 'dir')
    ET.SubElement(directory, 'info', compressed='false').text = base_url + 'addons.xml'
    ET.SubElement(directory, 'checksum').text = base_url + 'addons.xml.md5'
    ET.SubElement(directory, 'datadir', zip='true').text = base_url + 'zips/'
    ET.SubElement(directory, 'hashes').text = 'sha256'
    metadata = ET.SubElement(addon, 'extension', point='xbmc.addon.metadata')
    ET.SubElement(metadata, 'summary', lang='cs_CZ').text = 'Bombuj a potřebné Python moduly'
    ET.SubElement(metadata, 'description', lang='cs_CZ').text = (
        'Instalace a aktualizace Bombuj včetně ResolveURL a jeho závislostí. '
        'InputStream Adaptive je volitelný a není součástí tohoto repozitáře.')
    ET.SubElement(metadata, 'platform').text = 'all'
    ET.SubElement(metadata, 'license').text = 'MIT'
    ET.SubElement(ET.SubElement(metadata, 'assets'), 'icon').text = 'icon.png'
    return addon


def xml_bytes(element):
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(element, encoding='utf-8') + b'\n'


def write_member(archive, name, data):
    # ZipInfo's fixed 1980 timestamp prevents checkout times leaking into ZIPs.
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)


def module_version(value):
    # Only the numeric versions and +matrix.N suffixes used by this repository.
    match = re.fullmatch(r'([0-9]+(?:\.[0-9]+){0,3})(?:\+matrix\.([0-9]+))?', value)
    if not match:
        raise ValueError('Unsupported dependency version: ' + value)
    numbers = tuple(map(int, match[1].split('.')))
    return numbers + (0,) * (4 - len(numbers)) + (int(match[2] or 0),)


def validate_closure(manifests):
    available = {'xbmc.python': module_version('3.0.0')}
    seen = set()
    for addon in manifests:
        key = addon.get('id'), addon.get('version')
        if key in seen:
            raise ValueError('Duplicate add-on ID/version: ' + str(key))
        seen.add(key)
        version = module_version(key[1])
        available[key[0]] = max(available.get(key[0], ()), version)
    for addon in manifests:
        for required in addon.findall('./requires/import'):
            if required.get('optional') == 'true':
                continue
            dependency = required.get('addon')
            if dependency not in available:
                raise ValueError('Repository missing dependency {} for {}'.format(dependency, addon.get('id')))
            minimum = max(module_version(required.get(attr, '0')) for attr in ('version', 'minversion'))
            if available[dependency] < minimum:
                raise ValueError('Dependency {} too old for {} {}'.format(
                    dependency, addon.get('id'), addon.get('version')))


def checksum(data):
    return (hashlib.sha256(data).hexdigest() + '\n').encode('ascii')


def verify_repository(output, packages):
    """Re-open the staged Kodi index and all referenced archives before promotion."""
    content = (output / 'addons.xml').read_bytes()
    if (output / 'addons.xml.md5').read_bytes() != (hashlib.md5(content).hexdigest() + '\n').encode('ascii'):
        raise ValueError('Invalid index checksum')
    index = ET.fromstring(content)
    if index.tag != 'addons' or len(index) != len(packages):
        raise ValueError('Incomplete repository index')
    validate_closure(index)
    expected = set()
    for entry, (source, manifest) in zip(index, packages):
        addon_id, version = entry.get('id'), entry.get('version')
        name = '{}-{}.zip'.format(addon_id, version)
        if source.name != name or ET.tostring(entry) != ET.tostring(manifest):
            raise ValueError('Index/source mismatch: ' + source.name)
        path = output / 'zips' / addon_id / name
        expected.add(path)
        data = path.read_bytes()
        if source.read_bytes() != data or path.with_suffix('.zip.sha256').read_bytes() != checksum(data):
            raise ValueError('Repository ZIP or SHA-256 mismatch: ' + name)
        actual = validate_package(data, addon_id, version)
        if ET.tostring(entry) != ET.tostring(actual):
            raise ValueError('Index/manifest mismatch: ' + name)
        if addon_id == REPOSITORY_ID:
            installer = output / name
            expected.add(installer)
            if installer.read_bytes() != data or installer.with_suffix('.zip.sha256').read_bytes() != checksum(data):
                raise ValueError('Repository installer mismatch')
    if set(output.rglob('*.zip')) != expected:
        raise ValueError('Unexpected ZIP in repository')


def rename_directory(source, destination):
    # Windows file scanners can briefly hold handles on newly verified ZIPs.
    for delay in (0.05, 0.1, 0.2):
        try:
            return source.rename(destination)
        except PermissionError:
            time.sleep(delay)
    return source.rename(destination)


def build_repository(root, dist, plugin_path, dependencies, base_url=DEFAULT_URL, history=()):
    base_url = normalize_url(base_url)
    output = dist / 'repository'
    if output.is_symlink() or output.resolve().parent != dist.resolve():
        raise ValueError('Repository output must stay inside dist')
    with tempfile.TemporaryDirectory(prefix='.bombuj-site-', dir=str(dist)) as temporary:
        stage = Path(temporary) / 'site'
        stage.mkdir()
        packages = assemble(root, dist, stage, plugin_path, dependencies, base_url, history)
        verify_repository(stage, packages)
        installer = packages[-1][0]
        previous = Path(temporary) / 'previous'
        if output.exists():
            rename_directory(output, previous)
        try:
            rename_directory(stage, output)
        except OSError:
            if previous.exists():
                rename_directory(previous, output)
            raise
        return installer.replace(dist / installer.name)


def assemble(root, dist, output, plugin_path, dependencies, base_url, history):
    addon = repository_manifest(base_url)
    filename = '{}-{}.zip'.format(REPOSITORY_ID, REPOSITORY_VERSION)
    repository_path = output.parent / filename
    with zipfile.ZipFile(repository_path, 'w', compression=zipfile.ZIP_DEFLATED) as package:
        write_member(package, REPOSITORY_ID + '/addon.xml', xml_bytes(addon))
        write_member(package, REPOSITORY_ID + '/icon.png', (root / 'icon.png').read_bytes())
        write_member(package, REPOSITORY_ID + '/LICENSE.txt', (root / 'LICENSE.txt').read_text(encoding='utf-8').encode())
        instructions = (root / 'repository/README.md').read_text(encoding='utf-8')
        write_member(package, REPOSITORY_ID + '/README.md',
                     instructions.replace('@REPOSITORY_URL@', base_url).encode('utf-8'))
    with zipfile.ZipFile(plugin_path) as package:
        plugin = ET.fromstring(package.read(PLUGIN + '/addon.xml'))
    if plugin.get('id') != PLUGIN:
        raise ValueError('Wrong plugin ID')
    current = version_key(plugin.get('version'))
    history = sorted(history, key=lambda pair: version_key(pair[1].get('version')), reverse=True)
    for _, old in history:
        if old.get('id') != PLUGIN or version_key(old.get('version')) > current:
            raise ValueError('Unexpected historical add-on or newer version')
    packages = [(plugin_path, plugin), *history, *dependencies, (repository_path, addon)]
    validate_closure([manifest for _, manifest in packages])
    index = ET.Element('addons')
    for source, manifest in packages:
        if not re.fullmatch(r'[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*', manifest.get('id')):
            raise ValueError('Invalid package ID')
        directory = output / 'zips' / manifest.get('id')
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / source.name
        shutil.copyfile(str(source), str(destination))
        # Kodi splits at LF or space, but does not trim CR from Windows CRLF.
        destination.with_name(destination.name + '.sha256').write_bytes(checksum(destination.read_bytes()))
        # Preserve upstream manifests, licenses and contents inside each ZIP.
        # Also publish metadata assets beside the ZIP for Kodi's catalogue.
        with zipfile.ZipFile(source) as archive:
            for asset in manifest.findall('./extension[@point="xbmc.addon.metadata"]/assets/*'):
                name = asset.text or ''
                if not name or urlsplit(name).scheme:
                    continue
                relative = Path(name)
                if relative.anchor or '..' in relative.parts or '\\' in name or ':' in name:
                    raise ValueError('Unsafe metadata asset: ' + name)
                member = manifest.get('id') + '/' + name
                target = directory / relative
                # All versions share this directory. The newest artwork takes precedence.
                if member in archive.namelist() and not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(member))
        index.append(copy.deepcopy(manifest))
    content = xml_bytes(index)
    (output / 'addons.xml').write_bytes(content)
    # Kodi's index change marker uses the conventional MD5 file; archives use SHA-256.
    (output / 'addons.xml.md5').write_bytes((hashlib.md5(content).hexdigest() + '\n').encode('ascii'))
    shutil.copyfile(str(repository_path), str(output / filename))
    (output / (filename + '.sha256')).write_bytes(checksum(repository_path.read_bytes()))
    shutil.copyfile(str(dist / 'DEPENDENCIES.json'), str(output / 'DEPENDENCIES.json'))
    (output / '.nojekyll').write_text('', encoding='ascii')
    page = (root / 'repository/index.html').read_text(encoding='utf-8')
    page = page.replace('@REPOSITORY_ZIP@', html.escape(filename, quote=True))
    page = page.replace('@REPOSITORY_URL@', html.escape(base_url, quote=True))
    (output / 'index.html').write_bytes(page.encode('utf-8'))
    return packages
