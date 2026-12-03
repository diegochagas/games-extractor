#!/usr/bin/env python3
"""Character index and gallery of Saint Seiya Rebirth 2.

usage: roles.py DUMP GALLERY_DIR

DUMP holds `tables/` (tables.py) and `assets/` (dump.py). The playable characters are the rows of
HeroConfig; RoleConfig gives each one its name, constellation, faction (`camp`) and texts, and
RoleResourcesConfig its looks (one row per skin: `actorname_en`, card paths). The characters are 3D
models in the game, so the gallery is made of their 2D art, per skin:
  card.png (HeroShowCard), half.png (HeroHalfCard), bar.png (HeroBarCard),
  head.png (SquareHeroHead), round.png (CircleHeroHead), strip.png (BarHeroHead)
in GALLERY_DIR/<faction>/<id name - Chinese name>/, plus GALLERY_DIR/index.json (every character
with ids, names, faction, texts and files) and GALLERY_DIR/index.html (a grid by faction).
Names come from `story/glossary.json` (original Japanese names), else from `actorname_en`.
"""
import html
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tables  # noqa: E402

# RoleConfig.camp, as the game's own filter names them (LC_HERO_camp_N)
CAMPS = {1: 'Santuário', 2: 'Reino dos Mares', 3: 'Asgard', 4: 'Meikai', 5: 'Outros'}
# file name in the gallery -> texture folder and name prefix under assets/textures/hero/
PICTURES = {
    'card': ('heroshowcard', 'HeroShowCard_'), 'half': ('herohalfcard', 'HeroHalfCard_'),
    'bar': ('herobarcard', 'HeroBarCard_'), 'head': ('squareherohead', 'SquareHeroHead_'),
    'round': ('circleherohead', 'CircleHeroHead_'), 'strip': ('barherohead', 'BarHeroHead_'),
}
CJK = re.compile(r'[一-鿿]')
UNSAFE = re.compile(r'[\x00-\x1f/\\:*?"<>|]')


def load_names() -> dict[str, str]:
    with open(os.path.join(HERE, 'story', 'glossary.json'), encoding='utf-8') as f:
        glossary = json.load(f)
    return {**glossary['names'], **glossary['speakers']}


def display_name(chinese: str, actor: str, names: dict[str, str], actor_is_shared: bool = False) -> str:
    """'星矢' -> 'Seiya', '德尔鲁（LoA）' -> 'Thor (LoA)' (glossary words replaced inside the name); a name
    the glossary cannot spell falls back to the model name ('seiyaGodCloth' -> 'Seiya God Cloth'), unless
    several characters share that model (placeholders of units not released yet)."""
    if chinese in names:
        return names[chinese]
    spelled = chinese.replace('（', ' (').replace('）', ')').replace('·', ' ')
    for zh in sorted(names, key=len, reverse=True):
        spelled = spelled.replace(zh, names[zh] + ' ')
    spelled = re.sub(r'\s+', ' ', spelled).replace(' )', ')').strip()
    words = re.sub(r'([a-z])([A-Z])', r'\1 \2', actor.replace('_', ' ')).split()
    if CJK.search(spelled) and words and not actor_is_shared:
        return ' '.join(w.capitalize() for w in words)
    return spelled or chinese


def safe_folder(name: str) -> str:
    return UNSAFE.sub(' ', name).strip() or 'sem nome'


def find_picture(assets: str, folder: str, stem: str) -> str | None:
    """The dumped PNG named STEM (any letter case) in assets/textures/hero/FOLDER."""
    root = os.path.join(assets, 'textures', 'hero', folder)
    if not os.path.isdir(root):
        return None
    wanted = stem.lower() + '.png'
    return next((os.path.join(root, f) for f in os.listdir(root) if f.lower() == wanted), None)


def skin_files(assets: str, skin_id: int) -> dict[str, str]:
    found = {}
    for label, (folder, prefix) in PICTURES.items():
        path = find_picture(assets, folder, f'{prefix}{skin_id}')
        if path:
            found[label] = path
    return found


def build_character(hero_id: int, role: dict, skins: list[dict], texts: dict[str, str], names: dict[str, str],
                    shared_actors: set[str]) -> dict:
    def text(key: str | None) -> str:
        return texts.get(key or '', '')

    chinese = text(role.get('rolename_short'))
    actor = skins[0].get('actorname_en', '') if skins else ''
    return {
        'id': hero_id, 'name_zh': chinese, 'name': display_name(chinese, actor, names, actor in shared_actors), 'actor': actor,
        'constellation_zh': text(role.get('role_constellation_name')),
        'camp': role.get('camp'), 'faction': CAMPS.get(role.get('camp'), CAMPS[5]),
        'cloth_type': role.get('clothetype'), 'quality': role.get('quality'),
        'introduction_zh': text(role.get('gallery_role_introduction') or role.get('role_introduction')),
        'features_zh': text(role.get('role_features')),
        'voice_jp': text(role.get('cvname')), 'voice_cn': text(role.get('cvname_cn')),
        'skins': [{'id': s['id'], 'actor': s.get('actorname_en', ''), 'name_zh': text(s.get('role_name'))} for s in skins],
    }


def collect(tables_dir: str) -> list[dict]:
    """Every HeroConfig character, in id order."""
    texts = tables.load_language(tables_dir)
    names = load_names()
    roles = {r['id']: r for r in tables.load_table(tables_dir, 'RoleConfig')}
    skins: dict[int, list[dict]] = {}
    for row in tables.load_table(tables_dir, 'RoleResourcesConfig'):
        skins.setdefault(row.get('role_id'), []).append(row)
    heroes = sorted(h['id'] for h in tables.load_table(tables_dir, 'HeroConfig'))
    first_actors = [skins[h][0].get('actorname_en', '') for h in heroes if skins.get(h)]
    shared = {a for a in first_actors if first_actors.count(a) > 1}
    return [build_character(h, roles[h], skins.get(h, []), texts, names, shared) for h in heroes if h in roles]


def unique_labels(characters: list[dict]) -> list[str]:
    """Display names made unique: versions of one character after the first get their model name,
    e.g. ['Seiya', 'Seiya (seiyaGodCloth)']."""
    seen: set[str] = set()
    labels = []
    for character in characters:
        label = character['name']
        if label in seen and character['actor']:
            label = f"{label} ({character['actor']})"
        seen.add(character['name'])
        labels.append(label)
    return labels


def copy_character(character: dict, assets: str, gallery: str) -> None:
    """Copies the art of every skin and records the relative paths in character['files']."""
    folder = os.path.join(character['faction'], safe_folder(f"{character['id']} {character['label']} - {character['name_zh']}"))
    os.makedirs(os.path.join(gallery, folder), exist_ok=True)
    character['folder'] = folder
    character['files'] = []
    for index, skin in enumerate(character['skins']):
        suffix = '' if index == 0 else f"_{skin['actor'] or skin['id']}"
        for label, source in skin_files(assets, skin['id']).items():
            rel = os.path.join(folder, safe_folder(f'{label}{suffix}.png'))
            shutil.copyfile(source, os.path.join(gallery, rel))
            character['files'].append(rel)


def character_card(character: dict) -> str:
    picture = next((f for f in character['files'] if os.path.basename(f).startswith(('card', 'half', 'head'))), '')
    image = f'<img src="{html.escape(picture)}" loading="lazy">' if picture else ''
    return (f'<a class="c" href="{html.escape(character["folder"])}/">{image}'
            f'<b>{html.escape(character["label"])}</b><span>{html.escape(character["name_zh"])} '
            f'{html.escape(character["constellation_zh"])}</span></a>')


def index_html(characters: list[dict]) -> str:
    sections = []
    for faction in CAMPS.values():
        members = [c for c in characters if c['faction'] == faction]
        if members:
            sections.append(f'<h2>{html.escape(faction)} ({len(members)})</h2><div class="g">'
                            + ''.join(character_card(c) for c in members) + '</div>')
    style = ('body{font-family:sans-serif;background:#14161c;color:#eee;margin:24px}'
             '.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px}'
             '.c{display:block;background:#1f232d;border-radius:8px;padding:8px;color:#eee;text-decoration:none}'
             '.c img{width:100%;height:260px;object-fit:contain}.c b,.c span{display:block}.c span{color:#9aa;font-size:12px}')
    return (f'<!doctype html><meta charset="utf-8"><title>Saint Seiya Rebirth 2 - personagens</title>'
            f'<style>{style}</style><h1>Saint Seiya Rebirth 2 ({len(characters)} personagens)</h1>' + ''.join(sections))


def build_gallery(dump: str, gallery: str) -> list[dict]:
    characters = collect(os.path.join(dump, 'tables'))
    for character, label in zip(characters, unique_labels(characters)):
        character['label'] = label
    for character in characters:
        copy_character(character, os.path.join(dump, 'assets'), gallery)
    with open(os.path.join(gallery, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(characters, f, ensure_ascii=False, indent=1)
    with open(os.path.join(gallery, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(index_html(characters))
    return characters


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    characters = build_gallery(argv[0], argv[1])
    with_art = sum(1 for c in characters if c['files'])
    print(f'{len(characters)} characters ({with_art} with art) -> {argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
