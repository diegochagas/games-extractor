import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import bundle  # noqa: E402
import cdn  # noqa: E402
import dump  # noqa: E402

REAL = b'UnityFS\0\0\0\0\x085.x.x\0' + b'2022.3.62f3\0payload'
DECOY = b'\xff\xff\x02\x02UnityFS\0\0\0\0\x085.x.x\0' + b'2022.3.62f3\0\0\x03\x00\x01\x02\x03'
EXTRA = {'status': 1, 'msg': 'OK', 'data': {
    'GameResUrl': 'https://a.example.test/bg/android/1.3.0/2026012801/GameRes/',
    'GameResUrl_2022': 'https://a.example.test/bg/android/1.3.0/2026120301/GameRes/',
    'cdn1': 'https://a.example.test/old/StreamingResources/',
    'cdn1_2022': 'https://a.example.test/bg/android/1.3.0/StreamingResources/',
    'cdn2_2022': 'https://b.example.test/bg/android/1.3.0/StreamingResources/'}}


def md5(data):
    return hashlib.md5(data).hexdigest().upper()


def listing(files):
    return ''.join(f'{md5(data)}|{path}|{len(data)}\n' for path, data in files.items())


class FakeCdn:
    """Stands in for cdn.http_get: serves a list.settings and bundles by MD5; `dead` hosts raise."""

    def __init__(self, files, dead=()):
        self.files = files
        self.by_md5 = {md5(data): data for data in files.values()}
        self.dead = dead
        self.requests = []

    def __call__(self, url):
        self.requests.append(url)
        if any(host in url for host in self.dead):
            raise cdn.CdnError(f'{url}: timed out')
        if url.endswith('/channel_extra/o_system/android?f_c_version=3.0.2'):
            return json.dumps(EXTRA).encode()
        if url.endswith('/GameRes/list.settings'):
            return listing(self.files).encode()
        name = url.rsplit('/', 1)[-1].replace('.assetbundle', '')
        if name not in self.by_md5:
            raise cdn.CdnError(f'{url}: HTTP 404')
        return self.by_md5[name]


class BundleTest(unittest.TestCase):
    def test_decoy_header_is_skipped(self):
        self.assertEqual(bundle.strip_decoy(DECOY + REAL), REAL)
        self.assertEqual(bundle.strip_decoy(REAL), REAL)
        with self.assertRaises(bundle.BundleFormatError) as caught:
            bundle.strip_decoy(b'\x89PNG\r\n\x1a\n' + b'\0' * 40)
        self.assertIn('89504e47', str(caught.exception))

    def test_list_settings(self):
        text = 'aa' * 16 + '|textures/hero/a.assetbundle|12\n\n' + 'BB' * 16 + '|luascript/luascript_bundle.assetbundle|7\n'
        listed = bundle.parse_list_settings(text)
        self.assertEqual(listed[0], bundle.ListedBundle('AA' * 16, 'textures/hero/a.assetbundle', 12))
        self.assertEqual(bundle.folder_summary(listed), [('textures', 1, 12), ('luascript', 1, 7)])
        with self.assertRaises(bundle.BundleFormatError) as caught:
            bundle.parse_list_settings('not a line\n')
        self.assertIn('line 1', str(caught.exception))

    def test_apk_extract_keeps_the_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = os.path.join(tmp, 'game.apk')
            with zipfile.ZipFile(apk, 'w') as z:
                z.writestr('assets/StreamingResources/ui/a.assetbundle', DECOY + REAL)
                z.writestr('assets/GameRes/list.settings', listing({'ui/a.assetbundle': DECOY + REAL}))
                z.writestr('lib/arm64-v8a/libil2cpp.so', b'x')
            self.assertEqual(bundle.extract_apk(apk, os.path.join(tmp, 'out')), 1)
            with open(os.path.join(tmp, 'out', 'ui', 'a.assetbundle'), 'rb') as f:
                self.assertEqual(f.read(), DECOY + REAL)


class CdnTest(unittest.TestCase):
    def setUp(self):
        self.real_http_get = cdn.http_get
        self.files = {'luascript/luascript_bundle.assetbundle': DECOY + REAL, 'textures/hero/a.assetbundle': b'A' * 9,
                      'effect/fx.assetbundle': b'F' * 5}

    def tearDown(self):
        cdn.http_get = self.real_http_get

    def test_channel_extra_prefers_the_2022_keys(self):
        info = cdn.parse_channel_extra(json.dumps(EXTRA).encode())
        self.assertEqual(info.tag, '2026120301')
        self.assertEqual(info.stores[0], 'https://a.example.test/bg/android/1.3.0/StreamingResources/')
        self.assertEqual(len(info.stores), 3)
        self.assertEqual(cdn.bundle_url(info.stores[1], 'AB12'), 'https://b.example.test/bg/android/1.3.0/StreamingResources/AB12.assetbundle')
        self.assertEqual(cdn.version_folders(info)[1], 'https://b.example.test/bg/android/1.3.0/2026120301/GameRes/')
        with self.assertRaises(cdn.CdnError) as caught:
            cdn.parse_channel_extra(b'{"status":401,"msg":"Login signature error","data":{}}')
        self.assertIn('Login signature error', str(caught.exception))

    def test_sync_is_incremental_and_status_follows(self):
        cdn.http_get = FakeCdn(self.files)
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(cdn.cmd_status([out, '--skip', 'effect/']), 0)       # something to fetch
            self.assertEqual(cdn.cmd_sync([out, '--skip', 'effect/', '--workers', '2']), 0)
            self.assertFalse(os.path.exists(os.path.join(out, 'effect', 'fx.assetbundle')))
            with open(os.path.join(out, 'textures', 'hero', 'a.assetbundle'), 'rb') as f:
                self.assertEqual(f.read(), b'A' * 9)
            self.assertEqual(cdn.cmd_status([out, '--skip', 'effect/']), 1)       # up to date
            self.files['textures/hero/a.assetbundle'] = b'B' * 9                   # a game update
            self.files['textures/hero/new.assetbundle'] = b'N'
            cdn.http_get = FakeCdn(self.files)
            self.assertEqual(cdn.cmd_status([out, '--skip', 'effect/']), 0)
            todo = cdn.selection([out, '--only', 'textures/'], cdn.cdn_info(), out, keep_list=False)
            self.assertEqual(sorted(b.path for b in todo), ['textures/hero/a.assetbundle', 'textures/hero/new.assetbundle'])

    def test_dead_store_falls_back_and_is_demoted(self):
        fake = FakeCdn(self.files, dead=('a.example.test/bg/android/1.3.0/StreamingResources', 'a.example.test/old'))
        cdn.http_get = fake
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(cdn.cmd_sync([out, '--workers', '1']), 0)
            self.assertEqual(len(cdn.load_state(out)), 3)
        dead_hits = [u for u in fake.requests if 'a.example.test/bg/android/1.3.0/StreamingResources' in u]
        self.assertEqual(len(dead_hits), 1)   # asked once, then the working store goes first

    def test_wrong_bytes_are_refused(self):
        fake = FakeCdn(self.files)
        fake.by_md5[md5(b'A' * 9)] = b'corrupt'
        cdn.http_get = fake
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(cdn.cmd_sync([out, '--only', 'textures/', '--workers', '1']), 1)
            self.assertEqual(cdn.load_state(out), {})

    def test_apk_seed_saves_the_download(self):
        fake = FakeCdn(self.files)
        cdn.http_get = fake
        with tempfile.TemporaryDirectory() as tmp:
            apk = os.path.join(tmp, 'game.apk')
            with zipfile.ZipFile(apk, 'w') as z:
                z.writestr('assets/StreamingResources/textures/hero/a.assetbundle', b'A' * 9)
                z.writestr('assets/StreamingResources/effect/fx.assetbundle', b'old version')
                z.writestr('assets/GameRes/list.settings', listing({'textures/hero/a.assetbundle': b'A' * 9, 'effect/fx.assetbundle': b'old version'}))
            out = os.path.join(tmp, 'cdn')
            buffer, real_stdout = io.StringIO(), sys.stdout
            sys.stdout = buffer
            try:
                cdn.cmd_sync([out, '--seed', apk, '--workers', '1'])
            finally:
                sys.stdout = real_stdout
            self.assertIn("{'apk': 1, 'cdn': 2, 'failed': 0}", buffer.getvalue())
            self.assertFalse(any(md5(b'A' * 9) in u for u in fake.requests))


class DumpPlanTest(unittest.TestCase):
    def test_only_changed_bundles_of_the_selection_are_pending(self):
        synced = {'textures/a.assetbundle': 'M1', 'textures/b.assetbundle': 'M2', 'effect/c.assetbundle': 'M3'}
        dumped = {'textures/a.assetbundle': 'M1', 'textures/b.assetbundle': 'OLD'}
        self.assertEqual(dump.pending_bundles(synced, dumped, ['textures/'], []), ['textures/b.assetbundle'])
        self.assertEqual(dump.pending_bundles(synced, dumped, [], ['textures/']), ['effect/c.assetbundle'])

    def test_sprite_bundle_finds_its_atlas_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            sprites = os.path.join(tmp, 'ui', 'sprites', 'languageres', 'main', 'main_bundle.assetbundle')
            atlas = os.path.join(tmp, 'ui', 'atlas', 'languageres', 'main', 'main_bundle.assetbundle')
            self.assertIsNone(dump.atlas_partner(sprites))  # no atlas bundle on disk
            os.makedirs(os.path.dirname(atlas))
            open(atlas, 'wb').close()
            self.assertEqual(dump.atlas_partner(sprites), atlas)
            self.assertIsNone(dump.atlas_partner(atlas))  # only sprite bundles have a partner

    def test_file_names(self):
        self.assertEqual(dump.safe_name('a/b\\c\nd', 'x'), 'abcd')
        self.assertEqual(dump.safe_name('', 'Texture2D_7'), 'Texture2D_7')
        used = set()
        self.assertEqual([dump.unique_path('o/A.png', used), dump.unique_path('o/a.png', used)], ['o/A.png', 'o/a_1.png'])
        self.assertEqual(dump.text_bytes('olá'), ('olá'.encode(), '.txt'))
        self.assertEqual(dump.text_bytes(b'\xff\xfe')[1], '.bytes')


if __name__ == '__main__':
    unittest.main()
