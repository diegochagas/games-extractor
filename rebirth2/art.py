#!/usr/bin/env python3
"""Files the 2D art of a Rebirth 2 dump (dump.py output) into a picture library with Portuguese folders.

usage: art.py DUMP OUT_DIR

Copies every PNG under DUMP/assets/textures/ into OUT_DIR/<category>/<game folder>/, the category
chosen by the game folder (longest matching prefix in CATEGORIES; anything else goes to "Interface
e eventos"). Existing files are kept, so the run is incremental and only new pictures are copied.
Left out on purpose: `ui/` (interface atlases cut into thousands of buttons and frames), `actor/`
(model textures and Spine atlas pages) and `effect/` (particle sheets) - they stay in DUMP/assets.
"""
import os
import shutil
import sys

SOURCE = os.path.join('assets', 'textures')
FALLBACK = 'Interface e eventos'
# category -> game folders under textures/ (lower case, "/" separated; a longer prefix wins)
CATEGORIES = {
    'Artes dos personagens': ['hero', 'heroview', 'heroskin', 'heroreborn', 'figure/role', 'figure/cn', 'loading/role',
                              'role', 'scenerole', 'legendgallery', 'commonhero', 'relations', 'formation'],
    'Vestimentas': ['clothicon', 'figure/cloth', 'clothview', 'clothingnameplate', 'clothtrial'],
    'Golpes': ['hero/skillicon', 'combineskill', 'primaryspirit', 'artifact/artifactskill'],
    'Cenários': ['gallery/scene', 'loading/scene', 'worldmap', 'radarmap', 'minimap', 'main', 'loginview',
                 'duplicate', 'trial', 'observatory', 'femalecelestialisland', 'deathisland'],
    'Capítulos e história': ['gallery/story', 'loading/story', 'storyline', 'chapter', 'manual', 'publicity', 'task'],
    'Itens': ['itemicon', 'artifact', 'artifactgem', 'cosmo', 'dynamis', 'collection', 'statuepray', 'starsoul',
              'badge', 'astrolabe', 'soulview', 'universeforce', 'forcescroll', 'bag', 'compose'],
    'Invocação': ['wish', 'wishlimit', 'wishprivilege', 'wishdynamis', 'wishbox', 'wishoptional', 'upgradewish'],
}


def prefix_table() -> list[tuple[str, str]]:
    """[(game folder prefix, category)] longest prefix first."""
    pairs = [(prefix, category) for category, prefixes in CATEGORIES.items() for prefix in prefixes]
    return sorted(pairs, key=lambda pair: -len(pair[0]))


def category_of(folder: str, table: list[tuple[str, str]]) -> str:
    """'hero/skillicon/skillbanner' -> 'Golpes'; a folder no prefix covers -> the fallback category."""
    folder = folder.lower().replace(os.sep, '/')
    for prefix, category in table:
        if folder == prefix or folder.startswith(prefix + '/'):
            return category
    return FALLBACK


def file_art(dump: str, out_dir: str) -> dict[str, int]:
    """Copies the new pictures. Returns {category: how many were copied now}."""
    root = os.path.join(dump, SOURCE)
    table = prefix_table()
    copied: dict[str, int] = {}
    for folder, _dirs, files in os.walk(root):
        rel = os.path.relpath(folder, root)
        category = category_of('' if rel == '.' else rel, table)
        for name in sorted(f for f in files if f.lower().endswith('.png')):
            dest = os.path.join(out_dir, category, '' if rel == '.' else rel, name)
            if os.path.exists(dest):
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(os.path.join(folder, name), dest)
            copied[category] = copied.get(category, 0) + 1
    return copied


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    copied = file_art(argv[0], argv[1])
    for category in sorted(copied):
        print(f'{copied[category]:6d}  {category}')
    print(f'{sum(copied.values())} new pictures -> {argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
