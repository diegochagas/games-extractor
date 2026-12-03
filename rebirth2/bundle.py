#!/usr/bin/env python3
"""Saint Seiya Rebirth 2 (圣斗士星矢：重生2, DeNA China / Wapu, Unity 2022.3 IL2CPP + xLua) asset bundles.

Every `*.assetbundle` starts with a decoy: `FF FF xx xx`, a fake `UnityFS` header and a few filler
bytes; the real `UnityFS` stream starts at the second `UnityFS` (offset 39 to 47). Nothing else is
hidden: after that offset it is a normal bundle.

The APK ships about a quarter of the bundles under `assets/StreamingResources/`; the whole set is
listed in `list.settings` (one `MD5|path|size` line per bundle, in `assets/GameRes/` of the APK and
on the CDN, see `cdn.py`).

usage: bundle.py list APK                    every bundle of the APK with its size
       bundle.py extract APK OUTDIR          the APK bundles as they are, same relative paths
       bundle.py strip FILE.assetbundle OUT  one bundle without the decoy (opens in any Unity tool)
       bundle.py settings LIST_SETTINGS      count and size per top folder of a list.settings
"""
import os
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass

SIGNATURE = b'UnityFS'
DECOY_SEARCH = 256
APK_PREFIX = 'assets/StreamingResources/'
APK_LIST = 'assets/GameRes/list.settings'
SUFFIX = '.assetbundle'


class BundleFormatError(ValueError):
    """The bytes are not a Rebirth 2 bundle."""


@dataclass(frozen=True)
class ListedBundle:
    md5: str    # upper-case hex, also the file name on the CDN
    path: str   # "textures/hero/heroshowcard/heroshowcard_10010.assetbundle"
    size: int


def real_offset(head: bytes) -> int:
    """Where the real UnityFS stream starts: 0 for a plain bundle, the second signature behind a decoy."""
    if head.startswith(SIGNATURE):
        return 0
    first = head.find(SIGNATURE)
    second = head.find(SIGNATURE, first + 1) if first >= 0 else -1
    if second < 0:
        raise BundleFormatError(f'no UnityFS stream in the first {len(head)} bytes (starts with {head[:8].hex()})')
    return second


def strip_decoy(data: bytes) -> bytes:
    """The plain UnityFS bytes. Example: strip_decoy(b'\\xff\\xff\\0\\0UnityFS..UnityFS\\0real') == b'UnityFS\\0real'"""
    return data[real_offset(data[:DECOY_SEARCH]):]


def parse_list_settings(text: str) -> list[ListedBundle]:
    """`MD5|path|size` lines -> ListedBundle (blank lines skipped, a malformed line is an error)."""
    bundles = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        parts = line.split('|')
        if len(parts) != 3 or len(parts[0]) != 32 or not parts[2].isdigit():
            raise BundleFormatError(f'list.settings line {number}: expected MD5|path|size, found {line[:80]!r}')
        bundles.append(ListedBundle(parts[0].upper(), parts[1], int(parts[2])))
    return bundles


def apk_bundle_infos(apk: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    return [i for i in apk.infolist() if i.filename.startswith(APK_PREFIX) and i.filename.endswith(SUFFIX)]


def apk_list_settings(apk: zipfile.ZipFile) -> list[ListedBundle]:
    return parse_list_settings(apk.read(APK_LIST).decode('utf-8'))


def extract_apk(apk_path: str, outdir: str) -> int:
    """Writes every bundle of the APK under OUTDIR (decoy kept, so the MD5 still matches list.settings)."""
    count = 0
    with zipfile.ZipFile(apk_path) as apk:
        for info in apk_bundle_infos(apk):
            dest = os.path.join(outdir, info.filename[len(APK_PREFIX):])
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, 'wb') as f:
                f.write(apk.read(info))
            count += 1
    return count


def folder_summary(bundles: list[ListedBundle]) -> list[tuple[str, int, int]]:
    """[(top folder, bundle count, bytes)] largest first."""
    counts: Counter[str] = Counter()
    sizes: Counter[str] = Counter()
    for b in bundles:
        top = b.path.split('/', 1)[0]
        counts[top] += 1
        sizes[top] += b.size
    return [(top, counts[top], size) for top, size in sizes.most_common()]


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == 'list':
        with zipfile.ZipFile(argv[1]) as apk:
            for info in apk_bundle_infos(apk):
                print(f'{info.file_size:12d}  {info.filename[len(APK_PREFIX):]}')
    elif cmd == 'extract' and len(argv) == 3:
        print(f'{extract_apk(argv[1], argv[2])} bundles written to {argv[2]}')
    elif cmd == 'strip' and len(argv) == 3:
        with open(argv[1], 'rb') as f:
            data = strip_decoy(f.read())
        with open(argv[2], 'wb') as f:
            f.write(data)
    elif cmd == 'settings':
        with open(argv[1], encoding='utf-8') as f:
            for top, count, size in folder_summary(parse_list_settings(f.read())):
                print(f'{count:7d} {size / 1e6:9.1f} MB  {top}')
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
