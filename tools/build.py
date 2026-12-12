"""Build Bombuj and a complete Kodi repository with its Python dependencies."""
from pathlib import Path
import argparse
import ast
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_repository import DEFAULT_URL, build_repository, load_dependencies, normalize_url, write_member
from tools.build_offline import build_offline_directory
from tools.fetch_dependencies import fetch
from tools.fetch_history import PLUGIN, check_published, fetch_history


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


def build(repository_url=DEFAULT_URL, verify_published=False):
    # Reuse verified files, downloading missing or corrupted modules before packaging.
    fetch(ROOT / 'dist')
    dependencies = load_dependencies(ROOT / 'dist')
    manifest = ET.parse(ROOT / 'addon.xml').getroot()
    addon_id, version = manifest.get('id'), manifest.get('version')
    if addon_id != PLUGIN or ROOT.name != PLUGIN:
        raise ValueError('Unexpected plugin ID')
    ET.parse(ROOT / 'resources/settings.xml')
    for path in [ROOT / 'main.py', ROOT / 'service.py', *ROOT.glob('resources/**/*.py')]:
        ast.parse(path.read_text(encoding='utf-8'), filename=str(path), feature_version=(3, 8))
    make_icon()
    dist = ROOT / 'dist'
    dist.mkdir(exist_ok=True)
    paths = [ROOT / name for name in ('addon.xml', 'main.py', 'service.py', 'icon.png', 'README.md', 'LICENSE.txt', 'changelog.txt')]
    paths.extend([ROOT / 'resources/settings.xml', ROOT / 'resources/__init__.py'])
    paths.extend((ROOT / 'resources/lib').glob('*.py'))
    if any(path.is_symlink() or ROOT.resolve() not in path.resolve().parents for path in paths):
        raise ValueError('Unexpected package path')
    temporary = dist / '{}-{}.zip.tmp'.format(addon_id, version)
    with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(paths):
            data = path.read_bytes() if path.suffix == '.png' else path.read_text(encoding='utf-8').encode('utf-8')
            write_member(archive, addon_id + '/' + path.relative_to(ROOT).as_posix(), data)
    package = dist / '{}-{}.zip'.format(addon_id, version)
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError('Corrupt plugin ZIP')
    temporary.replace(package)
    for previous in dist.glob('{}-{}-*.zip'.format(addon_id, version)):
        suffix = previous.stem[len('{}-{}-'.format(addon_id, version)):]
        if previous != package and len(suffix) == 12 and all(char in '0123456789abcdef' for char in suffix):
            previous.unlink()
    with tempfile.TemporaryDirectory(prefix='.bombuj-history-', dir=str(dist)) as temporary:
        history = fetch_history(Path(temporary), version)
        if verify_published:
            check_published(normalize_url(repository_url), version, history)
        repository = build_repository(ROOT, dist, package, dependencies, repository_url, history)
    offline = build_offline_directory(dist, package, dependencies)
    print(package)
    print(repository)
    print('Offline installation folder:', offline)
    print('Verified repository (not published):', dist / 'repository')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository-url', default=DEFAULT_URL,
                        help='Public HTTPS directory serving the generated repository')
    parser.add_argument('--check-published', action='store_true',
                        help='Require all older Bombuj versions already listed on Pages')
    args = parser.parse_args()
    build(args.repository_url, args.check_published)
