"""Offline tests for release discovery, repository retention and profile continuity."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import xml.etree.ElementTree as ET
import zipfile

from resources.lib import auth, bombuj, database
from tools import build_repository as repo, fetch_history as history


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = history.PLUGIN


def fixture(version, addon_id=PLUGIN, dependency=''):
    addon = ET.Element('addon', id=addon_id, version=version)
    if dependency:
        ET.SubElement(ET.SubElement(addon, 'requires'), 'import',
                      addon='script.module.resolveurl', version=dependency)
    ET.SubElement(addon, 'extension', point='xbmc.python.pluginsource', library='main.py')
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        repo.write_member(archive, addon_id + '/addon.xml', ET.tostring(addon))
        repo.write_member(archive, addon_id + '/main.py', b'# test fixture')
    return stream.getvalue(), addon


def release(version, data, asset_id=42):
    return {'tag_name': 'v' + version, 'draft': False, 'prerelease': False, 'assets': [
        {'name': PLUGIN + '-' + version + '.zip', 'state': 'uploaded', 'id': asset_id,
         'size': len(data), 'digest': 'sha256:' + hashlib.sha256(data).hexdigest()}]}


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        # Keep simulated release names out of the publication log.
        output = patch('builtins.print')
        output.start()
        self.addCleanup(output.stop)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.data = fixture('3.2.0')[0]
        self.record = release('3.2.0', self.data)
        pins = patch.object(history, 'REQUIRED', {'3.2.0': hashlib.sha256(self.data).hexdigest()})
        pins.start()
        self.addCleanup(pins.stop)

    def test_api_download_verified_bytes_and_token_not_forwarded(self):
        with patch.dict(os.environ, GITHUB_TOKEN='test-only'), patch.object(
                history, 'urlopen', side_effect=[io.BytesIO(json.dumps([self.record]).encode()),
                                                 io.BytesIO(self.data)]) as network:
            packages = history.fetch_history(self.folder, '3.3.0')
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0][0].read_bytes(), self.data)
        listing, download = [call.args[0] for call in network.call_args_list]
        self.assertEqual(listing.full_url, history.API + '?per_page=100&page=1')
        self.assertEqual(download.full_url, history.API + '/assets/42')
        self.assertEqual(download.get_header('Accept'), 'application/octet-stream')
        for request in (listing, download):
            self.assertEqual(request.get_header('Authorization'), 'Bearer test-only')
            self.assertNotIn('Authorization', request.headers)

    def test_pagination_numeric_order_future_retention_and_current_version(self):
        newer = fixture('3.10.0')[0]
        first = [dict(self.record, draft=True)] * 98 + [dict(self.record, prerelease=True), self.record]
        second = [release('3.10.0', newer, 43), release('3.11.0', b'')]
        with patch.object(history, '_read', side_effect=[
                json.dumps(first), json.dumps(second), newer, self.data]) as read:
            packages = history.fetch_history(self.folder, '3.11.0')
        self.assertEqual([a.get('version') for _, a in packages], ['3.10.0', '3.2.0'])
        self.assertEqual(read.call_args_list[1].args[0], '?per_page=100&page=2')
        self.assertEqual(read.call_count, 4)

    def test_missing_duplicate_unpublished_and_changed_assets(self):
        asset = self.record['assets'][0]
        for assets in ([], [asset, asset], [dict(asset, state='new')], [dict(asset, digest=None)],
                       [dict(asset, digest='sha256:' + '0' * 64)], [dict(asset, name='source.zip')]):
            with self.subTest(assets=assets), patch.object(history, 'releases', return_value=[
                    dict(self.record, assets=assets)]), self.assertRaises(ValueError):
                history.historical_assets('3.3.0')

    def test_missing_release_duplicate_tag_and_stale_checkout(self):
        for records in ([], [self.record, dict(self.record, tag_name='3.2.0')],
                        [self.record, release('3.4.0', b'')]):
            with patch.object(history, 'releases', return_value=records), self.assertRaises(ValueError):
                history.historical_assets('3.3.0')

    def test_failed_download_or_mismatched_sha_aborts(self):
        error = HTTPError('https://example.invalid/', 403, 'denied', {}, None)
        for result in (error, OSError(), io.BytesIO(b'x' * len(self.data))):
            with patch.object(history, 'releases', return_value=[self.record]), patch.object(
                    history, 'urlopen', side_effect=[result]), self.assertRaises(ValueError):
                history.fetch_history(self.folder, '3.3.0')
        self.assertFalse(list(self.folder.iterdir()))

    def test_corrupt_zip_wrong_id_or_version_and_missing_entry_point(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            archive.writestr(PLUGIN + '/addon.xml', ET.tostring(fixture('3.2.0')[1]))
        for data in (b'bad', self.data[:-25], fixture('3.2.0', 'wrong.id')[0],
                     fixture('3.1.0')[0], stream.getvalue()):
            asset = release('3.2.0', data)['assets'][0]
            with patch.object(history, 'historical_assets', return_value={'3.2.0': asset}), patch.object(
                    history, '_read', return_value=data), self.assertRaisesRegex(ValueError, 'Invalid historical'):
                history.fetch_history(self.folder, '3.3.0')

    def test_prevent_loss_of_previously_published_release(self):
        template = '<addons><addon id="plugin.video.bombuj" version="{}"/></addons>'
        previous = template.format('1.4.0').encode()
        with patch.object(history, 'urlopen', return_value=io.BytesIO(previous)):
            history.check_published(repo.DEFAULT_URL, '1.5.0', [(None, ET.Element('addon', version='1.4.0'))])
        for data in (template.format('1.4.0').encode(), b'<addons/>'):
            with patch.object(history, 'urlopen', return_value=io.BytesIO(data)), self.assertRaises(ValueError):
                history.check_published(repo.DEFAULT_URL, '1.5.0', [])


class IndexTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dist = Path(temporary.name)
        (self.dist / 'DEPENDENCIES.json').write_bytes(b'[]')
        self.site = self.dist / 'repository'
        self.current = self.package('3.11.0')[0]
        self.old = [self.package('3.2.0'), self.package('3.10.0')]

    def package(self, version, dependency=''):
        data, addon = fixture(version, dependency=dependency)
        path = self.dist / (PLUGIN + '-' + version + '.zip')
        path.write_bytes(data)
        return path, addon

    def build(self, old):
        return repo.build_repository(ROOT, self.dist, self.current, [], history=old)

    def snapshot(self):
        return {p.relative_to(self.site): p.read_bytes() for p in self.site.rglob('*') if p.is_file()}

    def test_deterministic_index_per_version_and_stale_file_removal(self):
        self.build(self.old)
        snapshot = self.snapshot()
        (self.site / 'obsolete.zip').write_bytes(b'stale')
        os.utime(self.current, (999999999, 999999999))
        self.build(reversed(self.old))
        self.assertEqual(self.snapshot(), snapshot)
        index = ET.parse(self.site / 'addons.xml').getroot()
        self.assertEqual([a.get('version') for a in index if a.get('id') == PLUGIN],
                         ['3.11.0', '3.10.0', '3.2.0'])
        for path, _ in self.old:
            published = self.site / 'zips' / PLUGIN / path.name
            self.assertEqual(published.read_bytes(), path.read_bytes())
            self.assertEqual(published.with_suffix('.zip.sha256').read_bytes(), repo.checksum(path.read_bytes()))

    def test_failed_build_preserves_last_good_site(self):
        self.build(self.old)
        before = self.snapshot()
        for invalid in (self.old * 2, [self.package('3.12.0')],
                        [self.package('3.4.0', '5.1.213')]):
            with self.assertRaises(ValueError):
                self.build(invalid)
            self.assertEqual(self.snapshot(), before)

    def test_index_must_match_archive(self):
        self.old[0][1].set('name', 'altered')
        with self.assertRaisesRegex(ValueError, 'manifest mismatch'):
            self.build(self.old)
        self.assertFalse(self.site.exists())

    def test_minimum_dependency_version_for_historical_manifest(self):
        old = fixture('3.2.0', dependency='5.1.213')[1]
        resolver = ET.Element('addon', id='script.module.resolveurl', version='5.1.99')
        with self.assertRaisesRegex(ValueError, 'too old'):
            repo.validate_closure([old, resolver])
        resolver.set('version', '5.1.213')
        repo.validate_closure([old, resolver])


class ProfileTests(unittest.TestCase):
    def test_reopen_schema_one_after_legacy_favourites_change(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            legacy = profile / 'favourites.json'
            legacy.write_text(json.dumps([{'url': bombuj.FILMS + '/online-film-test-2026'}]))
            first = database.Store(folder)
            self.assertEqual(len(first.all()), 1)
            first.put('progress', 'sample', {'position': 42})
            (profile / 'settings.xml').write_bytes(b'<settings/>')
            (profile / 'account.json').write_bytes(b'{"username":"fixture"}')
            client = bombuj.Client(folder)
            client.bind('fixture')
            client.save_cookies()
            legacy.write_bytes(b'[]')
            files = {f: f.read_bytes() for f in profile.iterdir() if f.name != 'library.sqlite'}
            reopened = database.Store(folder)
            self.assertTrue(reopened.ready)
            self.assertEqual(len(reopened.all()), 1)
            self.assertEqual(reopened.get('progress', 'sample'), {'position': 42})
            with reopened.transaction(False) as con:
                self.assertEqual(con.execute('PRAGMA user_version').fetchone()[0], 1)
            loaded = bombuj.Client(folder)
            self.assertEqual(loaded.owner, client.owner)
            self.assertTrue(auth.Session(loaded, folder).has_identity)
            for f, data in files.items():
                self.assertEqual(f.read_bytes(), data)
