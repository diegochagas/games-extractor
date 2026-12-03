#!/usr/bin/env python3
"""Story dump of Saint Seiya Rebirth 2 from the game tables (tables.py output).

usage: story_dump.py DUMP      -> DUMP/text/story.json

Every spoken line is a row of Actor_LineConfig: `title` (speaker) and `des` (text) are keys of the
language table, and the id is `<story id><3-digit line number>`. A story id is `1PSSnnn`: P = part
of the campaign (1 Galaxian Wars, 3 Sanctuary, 4 Asgard, 6 Poseidon and Hades...), PSS = section
(for the first parts the id of a StrongHoldConfig location, which gives it a name), nnn = scene.
GalleryStoryInfoConfig names about a hundred of the scenes and gives them a picture
(`Textures/Gallery/Story/NNN`). Lines with shorter ids are tutorials and NPC talk ("extras").

story.json: {"parts": [{"id", "sections": [{"id", "name", "scenes": [{"id", "title", "picture",
"lines": [{"key", "speaker", "text"}]}]}]}], "extras": [scene...]}. Every Chinese string has a
stable key (`section:<id>:name`, `scene:<id>:title`, `line:<id>`) for the translation cache.
"""
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tables  # noqa: E402

CAMPAIGN_ID = re.compile(r'1(\d)(\d\d)(\d{3})')   # part, section inside the part, scene
ASSET_PATH = re.compile(r'^[A-Za-z0-9_]+(/[A-Za-z0-9_]+)+$')
LINES_PER_SCENE = 1000


@dataclass(frozen=True)
class GameTexts:
    language: dict[str, str]

    def text(self, key: str | None) -> str:
        """The Chinese text of a language key; '' for no key, a key without text or an asset path."""
        value = self.language.get(key or '', '')
        return '' if ASSET_PATH.match(value) else value.strip()


def scene_lines(rows: list[dict], texts: GameTexts) -> dict[int, list[dict]]:
    """{scene id: its lines in order} out of Actor_LineConfig."""
    scenes: dict[int, list[dict]] = defaultdict(list)
    for row in sorted(rows, key=lambda r: r['id']):
        text = texts.text(row.get('des'))
        if not text:
            continue
        scenes[row['id'] // LINES_PER_SCENE if row['id'] >= 10 ** 9 else row['id']].append(
            {'key': f"line:{row['id']}", 'speaker': texts.text(row.get('title')), 'text': text})
    return scenes


def gallery_titles(rows: list[dict], texts: GameTexts) -> dict[int, dict]:
    """{scene id: {"title", "picture"}} from GalleryStoryInfoConfig."""
    return {row['story_id']: {'title': texts.text(row.get('name')), 'picture': row.get('figure_picture', '')}
            for row in rows if row.get('story_id')}


def build_scene(scene_id: int, lines: list[dict], gallery: dict[int, dict]) -> dict:
    named = gallery.get(scene_id, {})
    return {'id': scene_id, 'title': named.get('title', ''), 'picture': named.get('picture', ''), 'lines': lines}


def section_name(section_id: int, strongholds: dict[int, dict], scenes: list[dict], texts: GameTexts) -> str:
    """The location's name when the section is one, else the first named scene of it, else ''."""
    place = texts.text(strongholds.get(section_id, {}).get('name'))
    if place:
        return place
    return next((s['title'] for s in scenes if s['title']), '')


def build_story(tables_dir: str) -> dict:
    texts = GameTexts(tables.load_language(tables_dir))
    lines = scene_lines(tables.load_table(tables_dir, 'Actor_LineConfig'), texts)
    gallery = gallery_titles(tables.load_table(tables_dir, 'GalleryStoryInfoConfig'), texts)
    strongholds = {row['id']: row for row in tables.load_table(tables_dir, 'StrongHoldConfig')}
    sections: dict[int, list[dict]] = defaultdict(list)
    extras = []
    for scene_id in sorted(lines):
        scene = build_scene(scene_id, lines[scene_id], gallery)
        m = CAMPAIGN_ID.fullmatch(str(scene_id))
        if m:
            sections[int(m.group(1) + m.group(2))].append(scene)
        else:
            extras.append(scene)
    parts: dict[int, list[dict]] = defaultdict(list)
    for section_id in sorted(sections):
        scenes = sections[section_id]
        parts[section_id // 100].append({'id': section_id, 'scenes': scenes,
                                         'name': section_name(section_id, strongholds, scenes, texts)})
    return {'parts': [{'id': p, 'sections': parts[p]} for p in sorted(parts)], 'extras': extras}


def all_scenes(story: dict) -> list[dict]:
    campaign = [scene for part in story['parts'] for section in part['sections'] for scene in section['scenes']]
    return campaign + story['extras']


def strings(story: dict) -> dict[str, str]:
    """{stable key: Chinese text} of everything a reader sees (section names, scene titles, lines)."""
    out = {}
    for part in story['parts']:
        for section in part['sections']:
            out[f"section:{section['id']}:name"] = section['name']
    for scene in all_scenes(story):
        out[f"scene:{scene['id']}:title"] = scene['title']
        for line in scene['lines']:
            out[line['key']] = line['text']
            out[f"speaker:{line['speaker']}"] = line['speaker']
    return {k: v for k, v in out.items() if v}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    dump = argv[0]
    story = build_story(os.path.join(dump, 'tables'))
    os.makedirs(os.path.join(dump, 'text'), exist_ok=True)
    with open(os.path.join(dump, 'text', 'story.json'), 'w', encoding='utf-8') as f:
        json.dump(story, f, ensure_ascii=False, indent=1)
    scenes = all_scenes(story)
    print(f"{len(story['parts'])} parts, {sum(len(p['sections']) for p in story['parts'])} sections, "
          f"{len(scenes)} scenes, {sum(len(s['lines']) for s in scenes)} lines, {len(strings(story))} strings")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
