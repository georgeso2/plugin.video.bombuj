"""Ensure unchanged upstream dependency ZIPs are available for Kodi installation."""
import hashlib
import io
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from urllib.request import Request, urlopen
import zipfile


ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = (
    ('script.module.six', '1.16.0+matrix.1',
     'https://mirrors.kodi.tv/addons/omega/script.module.six/script.module.six-1.16.0+matrix.1.zip', None),
    ('script.module.kodi-six', '0.1.3.1',
     'https://mirrors.kodi.tv/addons/omega/script.module.kodi-six/script.module.kodi-six-0.1.3.1.zip', None),
    ('script.module.pyqrcode', '1.2.1+matrix.4',
     'https://mirrors.kodi.tv/addons/omega/script.module.pyqrcode/script.module.pyqrcode-1.2.1+matrix.4.zip', None),
    ('script.module.resolveurl', '5.1.213',
     'https://raw.githubusercontent.com/Gujal00/smrzips/master/zips/script.module.resolveurl/script.module.resolveurl-5.1.213.zip',
     '5243fce30a4e1ea49dcc74c83aef2f0ce9810e45'),
)


def validate_package(data, addon_id, version, git_sha=None):
    if git_sha:
        digest = hashlib.sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()
        if digest != git_sha:
            raise ValueError('Upstream package differs from the verified GitHub blob: ' + addon_id)
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        names = package.namelist()
        if len(set(names)) != len(names) or sum(i.file_size for i in package.infolist()) > 128 * 1024 * 1024:
            raise ValueError('Duplicate ZIP entry or oversized package: ' + addon_id)
        if package.testzip() is not None:
            raise ValueError('Corrupted dependency ZIP: ' + addon_id)
        for info in package.infolist():
            name = info.filename
            if (not name.startswith(addon_id + '/') or '..' in name.split('/') or '\\' in name
                    or ':' in name or (info.external_attr >> 16) & 0o170000 == 0o120000):
                raise ValueError('Unexpected path in dependency ZIP: ' + name)
        manifest = ET.fromstring(package.read(addon_id + '/addon.xml'))
        if manifest.tag != 'addon' or manifest.get('id') != addon_id or manifest.get('version') != version:
            raise ValueError('Wrong dependency identity or version')
    return manifest


def _cached_package(path, record, addon_id, version, url, git_sha):
    if not isinstance(record, dict) or any(record.get(key) != value for key, value in (
            ('id', addon_id), ('version', version), ('file', path.name), ('url', url))):
        return None
    try:
        if path.stat().st_size > 10 * 1024 * 1024:
            return None
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != record.get('sha256'):
            return None
        return data, validate_package(data, addon_id, version, git_sha)
    except (FileNotFoundError, ValueError, zipfile.BadZipFile, ET.ParseError, KeyError):
        return None


def fetch(dist=None):
    dist = Path(dist) if dist is not None else ROOT / 'dist'
    dist.mkdir(parents=True, exist_ok=True)
    record_path = dist / 'DEPENDENCIES.json'
    try:
        previous = json.loads(record_path.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        previous = []
    cached = {record['id']: record for record in previous
              if isinstance(record, dict) and 'id' in record} if isinstance(previous, list) else {}
    records = []
    for addon_id, version, url, git_sha in DEPENDENCIES:
        filename = addon_id + '-' + version + '.zip'
        path = dist / filename
        package = _cached_package(path, cached.get(addon_id), addon_id, version, url, git_sha)
        if package is None:
            request = Request(url, headers={'User-Agent': 'Bombuj-add-on-packaging/1.0.1'})
            with urlopen(request, timeout=45) as response:
                data = response.read(10 * 1024 * 1024 + 1)
            if len(data) > 10 * 1024 * 1024:
                raise ValueError('Dependency archive exceeds expected size')
            manifest = validate_package(data, addon_id, version, git_sha)
            temporary = path.with_suffix('.zip.tmp')
            temporary.write_bytes(data)
            temporary.replace(path)
            status = 'downloaded'
        else:
            data, manifest = package
            status = 'cached'
        requires = [item.get('addon') for item in manifest.findall('./requires/import') if item.get('optional') != 'true']
        records.append({'id': addon_id, 'version': version, 'file': filename, 'url': url,
                        'sha256': hashlib.sha256(data).hexdigest(), 'requires': requires})
        print(filename, len(data), 'bytes;', status + '; verified manifest and ZIP integrity')
    temporary = record_path.with_suffix('.json.tmp')
    temporary.write_bytes((json.dumps(records, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    temporary.replace(record_path)
    return records


if __name__ == '__main__':
    fetch()
