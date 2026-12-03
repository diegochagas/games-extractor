#!/usr/bin/env python3
"""Saint Seiya Rebirth 2 resource CDN. Public: no login, no real-name check.

How the client finds it (FastSDK config in the APK, `assets/fast_developer_config.properties`,
AES-CBC with a key stored in classes2.dex; then the launcher code in libil2cpp):
  GET {center}/api/p{CHANNEL}/channel_extra/o_system/android?f_c_version={SDK}
  -> JSON data: `GameResUrl_2022` (version folder: CDNAssetsConfig.json, list.settings) and
     `cdn1_2022` / `cdn2_2022` (bundle stores; the `_2022` keys are the ones the Unity 2022 client reads)
  list.settings = one `MD5|path|size` line per bundle; a bundle is at {cdn}{MD5}.assetbundle

usage: cdn.py server                          CDN roots, version folder, bundle count
       cdn.py status OUTDIR [--only P] [--skip P]     what `sync` would download; exit 0 when there is
                                                      something new, 1 when OUTDIR is up to date
       cdn.py sync OUTDIR [--only P] [--skip P] [--seed APK] [--workers N]
             every listed bundle that OUTDIR does not hold with the same MD5 -> OUTDIR/<path>;
             --only / --skip take path prefixes and can be repeated; --seed copies a bundle out of
             the APK instead of downloading it when the APK has it with the same MD5
Environment: SSR2_CENTER, SSR2_CHANNEL, SSR2_SDK_VERSION override the center host, channel id and
SDK version sent to it.
"""
import hashlib
import http.client
import json
import os
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bundle  # noqa: E402

CENTER = os.environ.get('SSR2_CENTER', 'https://universe-obt-center.5xgames.cn')
CHANNEL = os.environ.get('SSR2_CHANNEL', '1158')
SDK_VERSION = os.environ.get('SSR2_SDK_VERSION', '3.0.2')
UA = 'UnityPlayer/2022.3.62f3 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)'
TIMEOUT = 45
CONNECT_TIMEOUT = 6
RETRIES = 2
STATE_FILE = '.synced.json'
LIST_FILE = 'list.settings'


class CdnError(RuntimeError):
    """The center or the CDN answered something unexpected."""


@dataclass(frozen=True)
class CdnInfo:
    game_res: str        # version folder, ends with "/GameRes/"
    stores: tuple[str, ...]  # bundle stores, each ends with "/StreamingResources/"

    @property
    def tag(self) -> str:
        """'2026120301' out of '.../1.3.0/2026120301/GameRes/'."""
        return self.game_res.rstrip('/').split('/')[-2]


def channel_extra_url(center: str = CENTER, channel: str = CHANNEL, sdk: str = SDK_VERSION) -> str:
    return f'{center}/api/p{channel}/channel_extra/o_system/android?f_c_version={sdk}'


class QuickConnection(http.client.HTTPSConnection):
    """HTTPS with a short connect timeout: the CDN names resolve to several addresses and some of
    them never answer from outside China, each costing a full read timeout otherwise."""

    def connect(self) -> None:
        read_timeout = self.timeout
        self.timeout = CONNECT_TIMEOUT
        try:
            super().connect()
        finally:
            self.timeout = read_timeout
        self.sock.settimeout(read_timeout)


class QuickHandler(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(QuickConnection, req)


OPENER = urllib.request.build_opener(QuickHandler())


def http_get(url: str) -> bytes:
    """Body of a 200 answer; retried on network errors (the CDN drops connections from abroad)."""
    last: Exception | None = None
    for _ in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with OPENER.open(req, timeout=TIMEOUT) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise CdnError(f'{url}: HTTP {e.code}') from e
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = e
    raise CdnError(f'{url}: {last}')


def parse_channel_extra(raw: bytes) -> CdnInfo:
    """The center's JSON -> CdnInfo. The Unity 2022 keys win over the old ones."""
    answer = json.loads(raw)
    data = answer.get('data') or {}
    game_res = data.get('GameResUrl_2022') or data.get('GameResUrl')
    stores = [data.get(k) for k in ('cdn1_2022', 'cdn2_2022', 'cdn1', 'cdn2')]
    stores = tuple(dict.fromkeys(s for s in stores if s))
    if answer.get('status') != 1 or not game_res or not stores:
        raise CdnError(f'channel_extra: expected status 1 with GameResUrl and cdn1, found {str(answer)[:200]}')
    return CdnInfo(game_res, stores)


def cdn_info() -> CdnInfo:
    return parse_channel_extra(http_get(channel_extra_url()))


def bundle_url(store: str, md5: str) -> str:
    return f'{store}{md5}.assetbundle'


def wanted(path: str, only: list[str], skip: list[str]) -> bool:
    if any(path.startswith(p) for p in skip):
        return False
    return not only or any(path.startswith(p) for p in only)


def load_state(outdir: str) -> dict[str, str]:
    """{bundle path: MD5 of the copy in OUTDIR}."""
    path = os.path.join(outdir, STATE_FILE)
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def save_state(outdir: str, state: dict[str, str]) -> None:
    os.makedirs(outdir, exist_ok=True)
    tmp = os.path.join(outdir, STATE_FILE + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=0, sort_keys=True)
    os.replace(tmp, os.path.join(outdir, STATE_FILE))


def outdated(listed: list[bundle.ListedBundle], state: dict[str, str], outdir: str) -> list[bundle.ListedBundle]:
    """The listed bundles OUTDIR does not hold with the listed MD5."""
    return [b for b in listed
            if state.get(b.path) != b.md5 or not os.path.exists(os.path.join(outdir, b.path))]


class ApkSeed:
    """Bundles of the APK by MD5, so a sync does not download what the client already ships."""

    def __init__(self, apk_path: str):
        self.apk = zipfile.ZipFile(apk_path)
        self.md5_by_path = {b.path: b.md5 for b in bundle.apk_list_settings(self.apk)}
        self.names = set(self.apk.namelist())
        self.lock = threading.Lock()  # ZipFile reads are not thread-safe

    def read(self, listed: bundle.ListedBundle) -> bytes | None:
        name = bundle.APK_PREFIX + listed.path
        if self.md5_by_path.get(listed.path) != listed.md5 or name not in self.names:
            return None
        with self.lock:
            return self.apk.read(name)


class StoreOrder:
    """The bundle stores, best first: a store that fails goes to the back for every worker.

    One of the two hosts often stops answering from outside China for minutes at a time (seen on
    2026-12-03); without this every bundle would first wait for that host's timeout.
    """

    def __init__(self, stores: tuple[str, ...]):
        self.stores = list(stores)
        self.lock = threading.Lock()

    def current(self) -> list[str]:
        with self.lock:
            return list(self.stores)

    def demote(self, store: str) -> None:
        with self.lock:
            if self.stores[0] == store:
                self.stores.append(self.stores.pop(0))


def download(listed: bundle.ListedBundle, order: StoreOrder) -> bytes:
    """The bundle from the first store that serves bytes with the listed MD5."""
    problems = []
    for store in order.current():
        try:
            data = http_get(bundle_url(store, listed.md5))
        except CdnError as e:
            problems.append(str(e))
            order.demote(store)
            continue
        if hashlib.md5(data).hexdigest().upper() == listed.md5:
            return data
        problems.append(f'{store}: MD5 mismatch for {listed.path}')
    raise CdnError('; '.join(problems))


def store_bundle(outdir: str, listed: bundle.ListedBundle, data: bytes) -> None:
    dest = os.path.join(outdir, listed.path)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest + '.part', 'wb') as f:
        f.write(data)
    os.replace(dest + '.part', dest)


def sync(outdir: str, todo: list[bundle.ListedBundle], stores: tuple[str, ...],
         seed: ApkSeed | None = None, workers: int = 8) -> dict[str, int]:
    """Fetches `todo` into OUTDIR and records each MD5. Returns counts: apk, cdn, failed."""
    state = load_state(outdir)
    counts = {'apk': 0, 'cdn': 0, 'failed': 0}
    order = StoreOrder(stores)

    def fetch(listed: bundle.ListedBundle) -> tuple[bundle.ListedBundle, str]:
        data = seed.read(listed) if seed else None
        source = 'apk' if data is not None else 'cdn'
        try:
            store_bundle(outdir, listed, data if data is not None else download(listed, order))
        except CdnError as e:
            print(f'!! {listed.path}: {e}', file=sys.stderr)
            return listed, 'failed'
        return listed, source

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, (listed, source) in enumerate(pool.map(fetch, todo), 1):
            counts[source] += 1
            if source != 'failed':
                state[listed.path] = listed.md5
            if i % 200 == 0 or i == len(todo):
                save_state(outdir, state)
                print(f'[{i}/{len(todo)}] {counts}', flush=True)
    return counts


def version_folders(info: CdnInfo) -> list[str]:
    """The version folder on every CDN host (the center only names it on the first one)."""
    marker = '/StreamingResources/'
    tail = info.game_res.split('/', 3)[3]            # "bg/android/1.3.0/2026120301/GameRes/"
    hosts = [s.split('/', 3)[:3] for s in info.stores if s.endswith(marker)]
    return list(dict.fromkeys([info.game_res] + ['/'.join(h) + '/' + tail for h in hosts]))


def fetch_listing(info: CdnInfo, outdir: str | None = None) -> list[bundle.ListedBundle]:
    """The CDN's list.settings (kept as OUTDIR/list.settings when OUTDIR is given)."""
    problems = []
    for folder in version_folders(info):
        try:
            raw = http_get(folder + LIST_FILE)
            break
        except CdnError as e:
            problems.append(str(e))
    else:
        raise CdnError('; '.join(problems))
    if outdir:
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, LIST_FILE), 'wb') as f:
            f.write(raw)
    return bundle.parse_list_settings(raw.decode('utf-8'))


def option_values(argv: list[str], flag: str) -> list[str]:
    return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag]


def selection(argv: list[str], info: CdnInfo, outdir: str, keep_list: bool) -> list[bundle.ListedBundle]:
    only, skip = option_values(argv, '--only'), option_values(argv, '--skip')
    listed = [b for b in fetch_listing(info, outdir if keep_list else None) if wanted(b.path, only, skip)]
    return outdated(listed, load_state(outdir), outdir)


def cmd_server() -> int:
    info = cdn_info()
    listed = fetch_listing(info)
    print(f'version folder {info.game_res}')
    print(f'tag            {info.tag}')
    for store in info.stores:
        print(f'bundle store   {store}')
    print(f'bundles        {len(listed)} ({sum(b.size for b in listed) / 1e9:.2f} GB)')
    return 0


def cmd_status(argv: list[str]) -> int:
    info = cdn_info()
    todo = selection(argv, info, argv[0], keep_list=False)
    print(f'newest tag  {info.tag}')   # same wording as unity/cdn.py server, which the Homelab Office job parses
    print(f'{len(todo)} bundles to fetch ({sum(b.size for b in todo) / 1e6:.1f} MB)')
    for b in todo[:20]:
        print(f'  {b.path}')
    return 0 if todo else 1


def cmd_sync(argv: list[str]) -> int:
    info = cdn_info()
    outdir = argv[0]
    todo = selection(argv, info, outdir, keep_list=True)
    seeds = option_values(argv, '--seed')
    workers = int((option_values(argv, '--workers') or ['8'])[0])
    print(f'tag {info.tag}: {len(todo)} bundles ({sum(b.size for b in todo) / 1e6:.1f} MB) -> {outdir}', flush=True)
    counts = sync(outdir, todo, info.stores, ApkSeed(seeds[0]) if seeds else None, workers)
    print(counts)
    return 1 if counts['failed'] else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ['server']:
        return cmd_server()
    if argv[:1] == ['status'] and len(argv) >= 2:
        return cmd_status(argv[1:])
    if argv[:1] == ['sync'] and len(argv) >= 2:
        return cmd_sync(argv[1:])
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
