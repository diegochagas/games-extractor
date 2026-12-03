#!/usr/bin/env python3
"""Dump the asset bundles of Saint Seiya Rebirth 2 (needs `pip install UnityPy`).

usage: dump.py BUNDLE_DIR OUT_DIR [--only PREFIX]... [--skip PREFIX]... [--types Texture2D,...] [--workers N]

BUNDLE_DIR is the folder `cdn.py sync` fills (bundle paths as in list.settings, plus `.synced.json`
with their MD5). A bundle `textures/hero/heroshowcard/heroshowcard_10010.assetbundle` is written
into OUT_DIR/textures/hero/heroshowcard/:
  Texture2D -> NAME.png      Sprite -> NAME.png (cut out of its atlas, when no texture has that name)
  TextAsset -> NAME.txt / .bytes      AudioClip -> NAME.wav (as decoded by fmod)
OUT_DIR/.dumped.json remembers the MD5 of every bundle already dumped, so a rerun only reads the
bundles a sync changed. The textures are ASTC with alpha: nothing to merge, unlike the first game.
A bundle under `ui/sprites/` may hold only the sprites, with their texture in the bundle of the same
path under `ui/atlas/`: that one is loaded beside it, so the sprites can be cut out.
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bundle  # noqa: E402
import cdn  # noqa: E402

DEFAULT_TYPES = ('Texture2D', 'Sprite', 'TextAsset', 'AudioClip')
STATE_FILE = '.dumped.json'
ERRORS_FILE = 'errors.txt'
SPRITES_DIR, ATLAS_DIR = f'ui{os.sep}sprites{os.sep}', f'ui{os.sep}atlas{os.sep}'


def safe_name(name: str | None, fallback: str) -> str:
    """A file name without path separators or control characters (never empty)."""
    cleaned = ''.join(c for c in (name or '') if c.isprintable() and c not in '/\\').strip()
    return cleaned or fallback


def unique_path(path: str, used: set[str]) -> str:
    base, ext = os.path.splitext(path)
    candidate, k = path, 1
    while candidate.lower() in used:
        candidate = f'{base}_{k}{ext}'
        k += 1
    used.add(candidate.lower())
    return candidate


def text_bytes(script: str | bytes) -> tuple[bytes, str]:
    raw = script.encode('utf-8', 'surrogateescape') if isinstance(script, str) else bytes(script)
    try:
        raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw, '.bytes'
    return raw, '.txt'


def export_object(obj, out: str, used: set[str], texture_names: set[str]) -> int:
    """Writes one object. Returns how many files it made."""
    data = obj.read()
    kind = obj.type.name
    name = safe_name(getattr(data, 'm_Name', None), f'{kind}_{obj.path_id}')
    if kind == 'Texture2D' and data.m_Width and data.m_Height:
        data.image.save(unique_path(os.path.join(out, name + '.png'), used))
        return 1
    if kind == 'Sprite' and name.lower() not in texture_names:
        data.image.save(unique_path(os.path.join(out, name + '.png'), used))
        return 1
    if kind == 'TextAsset':
        raw, ext = text_bytes(data.m_Script)
        with open(unique_path(os.path.join(out, name + ext), used), 'wb') as f:
            f.write(raw)
        return 1
    if kind == 'AudioClip':
        return export_audio(data, out, name, used)
    return 0


def export_audio(clip, out: str, name: str, used: set[str]) -> int:
    count = 0
    for sample_name, sample in clip.samples.items():
        ext = os.path.splitext(sample_name)[1] or '.wav'
        with open(unique_path(os.path.join(out, name + ext), used), 'wb') as f:
            f.write(sample)
        count += 1
    return count


def atlas_partner(path: str) -> str | None:
    """'…/ui/sprites/x/main_bundle.assetbundle' -> '…/ui/atlas/x/main_bundle.assetbundle' when that file exists."""
    head, found, tail = path.rpartition(SPRITES_DIR)
    partner = head + ATLAS_DIR + tail
    return partner if found and os.path.exists(partner) else None


def load_objects(path: str, types: tuple[str, ...]) -> list:
    """The objects of PATH of the wanted types; its atlas partner is loaded too, only to resolve textures."""
    import UnityPy
    with open(path, 'rb') as f:
        env = UnityPy.load(bundle.strip_decoy(f.read()))
    objects = [o for o in env.objects if o.type.name in types]
    partner = atlas_partner(path)
    if partner:
        with open(partner, 'rb') as f:
            env.load_file(bundle.strip_decoy(f.read()), name=os.path.basename(partner) + '.atlas')
    return objects


def dump_bundle(job: tuple[str, str, tuple[str, ...]]) -> tuple[int, str]:
    """(files written, error text) for one bundle; a broken bundle must not stop the run."""
    path, out, types = job
    try:
        objects = load_objects(path, types)
    except Exception as e:  # noqa: BLE001 - UnityPy raises many types on a bad bundle
        return 0, f'load failed: {e}'
    if not objects:
        return 0, ''
    os.makedirs(out, exist_ok=True)
    texture_names = {(o.peek_name() or '').lower() for o in objects if o.type.name == 'Texture2D'}
    used: set[str] = set()
    written, errors = 0, []
    for obj in objects:
        try:
            written += export_object(obj, out, used, texture_names)
        except Exception as e:  # noqa: BLE001 - one bad object must not lose the rest of the bundle
            errors.append(f'{obj.type.name} {obj.path_id}: {e}')
    return written, '; '.join(errors[:3])


def load_state(out_dir: str) -> dict[str, str]:
    path = os.path.join(out_dir, STATE_FILE)
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def save_state(out_dir: str, state: dict[str, str]) -> None:
    tmp = os.path.join(out_dir, STATE_FILE + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=0, sort_keys=True)
    os.replace(tmp, os.path.join(out_dir, STATE_FILE))


def pending_bundles(synced: dict[str, str], dumped: dict[str, str], only: list[str], skip: list[str]) -> list[str]:
    """Bundle paths whose synced MD5 differs from the dumped one, inside the --only / --skip selection."""
    return sorted(p for p, md5 in synced.items() if dumped.get(p) != md5 and cdn.wanted(p, only, skip))


def run(src: str, dest: str, only: list[str], skip: list[str], types: tuple[str, ...], workers: int) -> int:
    synced = cdn.load_state(src)
    os.makedirs(dest, exist_ok=True)
    dumped = load_state(dest)
    todo = pending_bundles(synced, dumped, only, skip)
    jobs = [(os.path.join(src, p), os.path.join(dest, os.path.dirname(p)), types) for p in todo]
    print(f'{len(jobs)} bundles -> {dest} ({workers} workers)', flush=True)
    total, failed = 0, []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, (written, error) in enumerate(pool.map(dump_bundle, jobs, chunksize=8), 1):
            total += written
            dumped[todo[i - 1]] = synced[todo[i - 1]]
            if error:
                failed.append(f'{todo[i - 1]}: {error}')
            if i % 1000 == 0 or i == len(jobs):
                save_state(dest, dumped)
                print(f'[{i}/{len(jobs)}] {total} files', flush=True)
    if failed:
        with open(os.path.join(dest, ERRORS_FILE), 'a', encoding='utf-8') as f:
            f.write('\n'.join(failed) + '\n')
        print(f'{len(failed)} bundles with errors, see {dest}/{ERRORS_FILE}')
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    types = tuple((cdn.option_values(argv, '--types') or [','.join(DEFAULT_TYPES)])[0].split(','))
    workers = int((cdn.option_values(argv, '--workers') or [str(max(1, (os.cpu_count() or 2) // 2))])[0])
    return run(argv[0], argv[1], cdn.option_values(argv, '--only'), cdn.option_values(argv, '--skip'), types, workers)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
