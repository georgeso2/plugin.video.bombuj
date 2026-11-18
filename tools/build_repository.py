"""Assemble a self-contained static Kodi repository from verified ZIPs only."""
import copy
import hashlib
import html
import json
from pathlib import Path
import shutil
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
import zipfile

from .fetch_dependencies import DEPENDENCIES, validate_package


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


def validate_closure(manifests):
    available = {addon.get('id') for addon in manifests}
    for addon in manifests:
        for required in addon.findall('./requires/import'):
            dependency = required.get('addon')
            if (required.get('optional') != 'true' and dependency != 'xbmc.python'
                    and dependency not in available):
                raise ValueError('Repository missing dependency {} for {}'.format(dependency, addon.get('id')))


def build_repository(root, dist, plugin_path, dependencies, base_url=DEFAULT_URL):
    base_url = normalize_url(base_url)
    output = dist / 'repository'
    output.mkdir(parents=True, exist_ok=True)
    addon = repository_manifest(base_url)
    filename = '{}-{}.zip'.format(REPOSITORY_ID, REPOSITORY_VERSION)
    repository_path = dist / filename
    with zipfile.ZipFile(repository_path, 'w', compression=zipfile.ZIP_DEFLATED) as package:
        package.writestr(REPOSITORY_ID + '/addon.xml', xml_bytes(addon))
        package.write(root / 'icon.png', REPOSITORY_ID + '/icon.png')
        package.write(root / 'LICENSE.txt', REPOSITORY_ID + '/LICENSE.txt')
        instructions = (root / 'repository/README.md').read_text(encoding='utf-8')
        package.writestr(REPOSITORY_ID + '/README.md',
                         instructions.replace('@REPOSITORY_URL@', base_url).encode('utf-8'))
    with zipfile.ZipFile(plugin_path) as package:
        plugin = ET.fromstring(package.read('plugin.video.bombuj/addon.xml'))
    packages = [(plugin_path, plugin), *dependencies, (repository_path, addon)]
    validate_closure([manifest for _, manifest in packages])
    index = ET.Element('addons')
    for source, manifest in packages:
        directory = output / 'zips' / manifest.get('id')
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / source.name
        shutil.copyfile(str(source), str(destination))
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        # Kodi splits at LF or space, but does not trim CR from Windows CRLF.
        destination.with_name(destination.name + '.sha256').write_bytes((digest + '\n').encode('ascii'))
        # Preserve upstream manifests, licenses and contents inside each ZIP.
        # Also publish metadata assets beside the ZIP for Kodi's catalogue.
        with zipfile.ZipFile(source) as archive:
            for asset in manifest.findall('./extension[@point="xbmc.addon.metadata"]/assets/*'):
                name = asset.text or ''
                if not name or urlsplit(name).scheme:
                    continue
                relative = Path(name)
                if relative.is_absolute() or '..' in relative.parts or '\\' in name:
                    raise ValueError('Unsafe metadata asset: ' + name)
                member = manifest.get('id') + '/' + name
                if member in archive.namelist():
                    target = directory / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(member))
        index.append(copy.deepcopy(manifest))
    content = xml_bytes(index)
    (output / 'addons.xml').write_bytes(content)
    # Kodi's index change marker uses the conventional MD5 file; archives use SHA-256.
    (output / 'addons.xml.md5').write_bytes((hashlib.md5(content).hexdigest() + '\n').encode('ascii'))
    shutil.copyfile(str(repository_path), str(output / filename))
    (output / (filename + '.sha256')).write_bytes(
        (hashlib.sha256(repository_path.read_bytes()).hexdigest() + '\n').encode('ascii'))
    shutil.copyfile(str(dist / 'DEPENDENCIES.json'), str(output / 'DEPENDENCIES.json'))
    (output / '.nojekyll').write_text('', encoding='ascii')
    page = (root / 'repository/index.html').read_text(encoding='utf-8')
    page = page.replace('@REPOSITORY_ZIP@', html.escape(filename, quote=True))
    page = page.replace('@REPOSITORY_URL@', html.escape(base_url, quote=True))
    (output / 'index.html').write_text(page, encoding='utf-8')
    return repository_path
