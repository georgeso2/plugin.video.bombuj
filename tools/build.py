"""Build the installable add-on and its small ResolveURL dependency repository."""
from pathlib import Path
import ast
import hashlib
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ID = 'repository.bombuj.dependencies'
REPOSITORY_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<addon id="repository.bombuj.dependencies" name="Bombuj – závislosti (ResolveURL)" version="1.0.0" provider-name="jiri.jachim">
  <extension point="xbmc.addon.repository" name="ResolveURL dependency repository">
    <dir>
      <info compressed="false">https://raw.githubusercontent.com/Gujal00/smrzips/master/addons.xml</info>
      <checksum>https://raw.githubusercontent.com/Gujal00/smrzips/master/addons.xml.md5</checksum>
      <datadir zip="true">https://raw.githubusercontent.com/Gujal00/smrzips/master/zips/</datadir>
    </dir>
  </extension>
  <extension point="xbmc.addon.metadata">
    <summary lang="cs_CZ">Závislosti doplňku Bombuj z oficiální distribuce ResolveURL</summary>
    <description lang="cs_CZ">Repozitář pro instalaci a aktualizaci modulu ResolveURL a jeho závislostí. Distribuční server spravuje projekt Gujal00/ResolveURL.</description>
    <platform>all</platform>
    <license>MIT</license>
  </extension>
</addon>
'''


def make_icon():
    """Simple original play/film icon, generated without external image packages."""
    size = 256
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            colour = (25, 28, 34, 255)
            if 20 <= x < 236 and 20 <= y < 236:
                colour = (226, 103, 26, 255)
            if 40 <= x < 216 and 52 <= y < 204:
                colour = (25, 28, 34, 255)
            if (40 <= x < 216 and (32 <= y < 44 or 212 <= y < 224)) and (x - 40) % 30 < 17:
                colour = (255, 246, 235, 255)
            if 100 <= x <= 166 and abs(y - 128) <= (166 - x) * 0.68:
                colour = (255, 246, 235, 255)
            row.extend(colour)
        rows.append(b'\0' + row)

    def chunk(kind, content):
        return struct.pack('>I', len(content)) + kind + content + struct.pack('>I', zlib.crc32(kind + content) & 0xffffffff)

    content = b'\x89PNG\r\n\x1a\n'
    content += chunk(b'IHDR', struct.pack('>2I5B', size, size, 8, 6, 0, 0, 0))
    content += chunk(b'IDAT', zlib.compress(b''.join(rows), 9)) + chunk(b'IEND', b'')
    (ROOT / 'icon.png').write_bytes(content)


def build():
    manifest = ET.parse(ROOT / 'addon.xml').getroot()
    addon_id, version = manifest.get('id'), manifest.get('version')
    assert addon_id == ROOT.name == 'plugin.video.bombuj'
    ET.parse(ROOT / 'resources/settings.xml')
    for path in [ROOT / 'main.py', *ROOT.glob('resources/**/*.py')]:
        ast.parse(path.read_text(encoding='utf-8'), filename=str(path), feature_version=(3, 8))
    make_icon()
    dist = ROOT / 'dist'
    dist.mkdir(exist_ok=True)
    paths = [ROOT / name for name in ('addon.xml', 'main.py', 'icon.png', 'README.md', 'LICENSE.txt', 'changelog.txt')]
    paths.extend(path for path in (ROOT / 'resources').rglob('*') if path.is_file() and '__pycache__' not in path.parts)
    temporary = dist / '{}-{}.zip.tmp'.format(addon_id, version)
    with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(paths):
            archive.write(path, addon_id + '/' + path.relative_to(ROOT).as_posix())
    # Kodi 21 can reuse a cached ZIP by filename when installing without a
    # repository hash. Tie the filename to its bytes even if version is fixed.
    digest = hashlib.sha256(temporary.read_bytes()).hexdigest()[:12]
    package = dist / '{}-{}-{}.zip'.format(addon_id, version, digest)
    with zipfile.ZipFile(temporary) as archive:
        assert archive.testzip() is None
    temporary.replace(package)
    legacy = dist / '{}-{}.zip'.format(addon_id, version)
    if legacy.exists():
        legacy.unlink()
    for previous in dist.glob('{}-{}-*.zip'.format(addon_id, version)):
        suffix = previous.stem[len('{}-{}-'.format(addon_id, version)):]
        if previous != package and len(suffix) == 12 and all(char in '0123456789abcdef' for char in suffix):
            previous.unlink()
    repository = dist / (REPOSITORY_ID + '-1.0.0.zip')
    ET.fromstring(REPOSITORY_XML)
    with zipfile.ZipFile(repository, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(REPOSITORY_ID + '/addon.xml', REPOSITORY_XML.encode('utf-8'))
    for path in (package, repository):
        with zipfile.ZipFile(path) as archive:
            assert archive.testzip() is None
        print(path)


if __name__ == '__main__':
    build()
