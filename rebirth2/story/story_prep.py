#!/usr/bin/env python3
"""Collects the Rebirth 2 story book data for build.js: translated text plus the scene pictures.

usage: story_prep.py DUMP WORK_DIR      -> WORK_DIR/story_book.json

DUMP holds text/story.json (story_dump.py), text/translation/pt-BR.json (translate_ptbr.py) and
assets/ (dump.py: the `Textures/Gallery/Story/NNN` pictures of the named scenes). A string without
translation is shown in Chinese with the glossary names applied, so the book can be built while
the translation is still running. One volume per part of the campaign (the
parts with only a few lines share one), plus one for the extras.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import story_dump  # noqa: E402
import translate_ptbr  # noqa: E402

BOOK_TITLE = 'Saint Seiya Rebirth 2'
BOOK_TITLE_ZH = '圣斗士星矢：重生2'
NARRATOR = '—'
SMALL_PART_LINES = 50   # a part with fewer lines than this shares one volume with the other small ones


class BookTexts:
    """pt-BR for a Chinese string from the cache; counts the strings that are still missing."""

    def __init__(self, dump: str):
        self.cache = translate_ptbr.shared.load_cache(dump)
        self.terms, self.exact = translate_ptbr.load_glossary()
        self.missing = 0

    def pt(self, zh: str) -> str:
        if not zh:
            return ''
        if zh in self.exact:
            return self.exact[zh]
        hit = self.cache.get(translate_ptbr.shared.key_of(zh))
        if hit is not None:
            return hit
        self.missing += bool(translate_ptbr.shared.CJK.search(zh))
        return translate_ptbr.shared.apply_glossary(zh, self.terms)


def scene_picture(assets: str, ref: str) -> str | None:
    """'Textures/Gallery/Story/001' -> the dumped PNG, or None when it is not in the dump."""
    if not ref:
        return None
    folder, name = os.path.split(ref.lower())
    path = os.path.join(assets, folder, name + '.png')
    return path if os.path.exists(path) else None


def book_scene(scene: dict, texts: BookTexts, assets: str) -> dict:
    return {
        'id': scene['id'], 'title': texts.pt(scene['title']), 'title_zh': scene['title'],
        'picture': scene_picture(assets, scene['picture']),
        'lines': [{'speaker': texts.pt(line['speaker']) or NARRATOR, 'pt': texts.pt(line['text']), 'zh': line['text']}
                  for line in scene['lines']],
    }


def book_chapter(section: dict, texts: BookTexts, assets: str) -> dict:
    name = texts.pt(section['name'])
    return {'name': f"{section['id']} - {name}" if name else f"Seção {section['id']}", 'name_zh': section['name'],
            'scenes': [book_scene(s, texts, assets) for s in section['scenes']]}


def volume_title(part: dict, texts: BookTexts) -> str:
    named = [texts.pt(s['name']) for s in part['sections'] if s['name']]
    if not named:
        return f"Parte {part['id']}"
    return f"Parte {part['id']}: {named[0]}" if len(named) == 1 else f"Parte {part['id']}: de {named[0]} a {named[-1]}"


def part_lines(part: dict) -> int:
    return sum(len(scene['lines']) for section in part['sections'] for scene in section['scenes'])


def build_book(dump: str) -> dict:
    with open(os.path.join(dump, 'text', 'story.json'), encoding='utf-8') as f:
        story = json.load(f)
    texts = BookTexts(dump)
    assets = os.path.join(dump, 'assets')
    volumes, small = [], []
    for part in story['parts']:
        chapters = [book_chapter(s, texts, assets) for s in part['sections']]
        if part_lines(part) < SMALL_PART_LINES:
            small.append((part['id'], chapters))
        else:
            volumes.append({'title': volume_title(part, texts), 'chapters': chapters})
    if small:
        volumes.append({'title': 'Partes ' + ', '.join(str(i) for i, _ in small),
                        'chapters': [c for _, chapters in small for c in chapters]})
    extras = [book_scene(s, texts, assets) for s in story['extras']]
    volumes.append({'title': 'Tutoriais e conversas avulsas', 'chapters': [{'name': 'Extras', 'name_zh': '', 'scenes': extras}]})
    for number, volume in enumerate(volumes, 1):
        volume['num'] = f'{number:02d}'
    lines = sum(len(s['lines']) for s in story_dump.all_scenes(story))
    return {'title': BOOK_TITLE, 'title_zh': BOOK_TITLE_ZH, 'volumes': volumes,
            'stats': {'lines': lines, 'untranslated': texts.missing, 'cached': len(texts.cache)}}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    book = build_book(argv[0])
    os.makedirs(argv[1], exist_ok=True)
    with open(os.path.join(argv[1], 'story_book.json'), 'w', encoding='utf-8') as f:
        json.dump(book, f, ensure_ascii=False, indent=1)
    print('STATS', book['stats'])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
