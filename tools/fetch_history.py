"""Read published Bombuj packages from GitHub Releases, never from arbitrary dist files."""
import hashlib
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
import zipfile

from .fetch_dependencies import validate_package


PLUGIN = 'plugin.video.bombuj'
API = 'https://api.github.com/repos/georgeso2/plugin.video.bombuj/releases'
LIMIT = 16 * 1024 * 1024
# These releases must be present even if GitHub returns an empty or partial list.
REQUIRED = {
    '1.1.0': '0cdd3eda1239c74f505d6d0df4a96d63418bf866c49bded2d7c7739a89347eb2',
    '1.2.0': '320ca0e46569042325751c934a6a02eb0b1c7e217ee26285ee573946f58b5033',
}


def version_key(version):
    if not re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}', version):
        raise ValueError('Unsupported Bombuj release version: ' + version)
    return tuple(map(int, version.split('.')))


def _read(endpoint, binary=False):
    request = Request(API + endpoint, headers={
        'User-Agent': 'Bombuj-repository-builder',
        'Accept': 'application/octet-stream' if binary else 'application/vnd.github+json',
    })
    token = os.environ.get('GITHUB_TOKEN')
    if token:
        # GitHub may redirect the download to a signed asset URL on another host.
        request.add_unredirected_header('Authorization', 'Bearer ' + token)
    try:
        with urlopen(request, timeout=45) as response:
            data = response.read(LIMIT + 1)
    except HTTPError as exc:
        raise ValueError('GitHub Releases {}: HTTP {}'.format(endpoint, exc.code)) from None
    except OSError:
        raise ValueError('GitHub Releases unavailable: ' + endpoint) from None
    if len(data) > LIMIT:
        raise ValueError('GitHub Releases response too large: ' + endpoint)
    return data


def releases():
    page = 1
    while True:
        batch = json.loads(_read('?per_page=100&page={}'.format(page)))
        if not isinstance(batch, list):
            raise ValueError('Invalid GitHub Releases response')
        yield from batch
        if len(batch) < 100:
            break
        page += 1


def check_published(base_url, current, history):
    """Protect future releases even if an entire release disappears from the API."""
    # Never send the GitHub token to Pages.
    with urlopen(base_url + 'addons.xml', timeout=45) as response:
        content = response.read(LIMIT + 1)
    if len(content) > LIMIT:
        raise ValueError('Published repository index too large')
    index = ET.fromstring(content)
    previous = {a.get('version') for a in index.findall('addon') if a.get('id') == PLUGIN}
    if index.tag != 'addons' or not previous or None in previous:
        raise ValueError('Invalid published Bombuj index')
    older = {v for v in previous if version_key(v) < version_key(current)}
    missing = older - {a.get('version') for _, a in history}
    if missing:
        raise ValueError('Would remove published versions: ' + ', '.join(sorted(missing)))


def historical_assets(current):
    current_key = version_key(current)
    assets = {}
    seen = set()
    for release in releases():
        if release['draft'] or release['prerelease']:
            continue
        tag = release['tag_name']
        version = tag[1:] if tag.startswith('v') else tag
        if version_key(version) > current_key:
            raise ValueError('Published version newer than this build: ' + tag)
        if version in seen:
            raise ValueError('Duplicate Bombuj release: ' + version)
        seen.add(version)
        if version == current:
            continue  # The current package is built from this checkout.
        name = '{}-{}.zip'.format(PLUGIN, version)
        matches = [a for a in release['assets'] if a['name'] == name]
        if len(matches) != 1 or matches[0]['state'] != 'uploaded':
            raise ValueError('Expected exactly one uploaded release asset: ' + name)
        asset = matches[0]
        digest = asset.get('digest') or ''
        if not re.fullmatch('sha256:[0-9a-f]{64}', digest) or (
                version in REQUIRED and digest[7:] != REQUIRED[version]):
            raise ValueError('Missing or unexpected GitHub SHA-256: ' + name)
        if type(asset['id']) is not int or not 0 < asset['size'] <= LIMIT:
            raise ValueError('Invalid release asset metadata: ' + name)
        assets[version] = asset
    missing = REQUIRED.keys() - assets.keys()
    if missing:
        raise ValueError('Missing required releases: ' + ', '.join(sorted(missing)))
    return assets


def fetch_history(directory, current):
    """Download only to a private build directory. Never execute release code."""
    assets = historical_assets(current)
    packages = []
    for version in sorted(assets, key=version_key, reverse=True):
        asset = assets[version]
        name = asset['name']
        data = _read('/assets/{}'.format(asset['id']), binary=True)
        if (len(data) != asset['size'] or
                'sha256:' + hashlib.sha256(data).hexdigest() != asset['digest']):
            raise ValueError('Release size or SHA-256 mismatch: ' + name)
        try:
            manifest = validate_package(data, PLUGIN, version)
            extension = manifest.find('./extension[@point="xbmc.python.pluginsource"]')
            if extension is None or not extension.get('library'):
                raise ValueError('Missing plugin entry point')
            path = directory / name
            path.write_bytes(data)
            with zipfile.ZipFile(path) as archive:
                archive.getinfo(PLUGIN + '/' + extension.get('library'))
        except (KeyError, ValueError, zipfile.BadZipFile, ET.ParseError) as exc:
            raise ValueError('Invalid historical package {}: {}'.format(name, exc)) from exc
        print(name, asset['digest'], 'verified GitHub release')
        packages.append((path, manifest))
    return packages
