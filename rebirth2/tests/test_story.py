import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'story'))

import story_dump  # noqa: E402
import story_prep  # noqa: E402
import translate_ptbr  # noqa: E402

LANGUAGE = {
    'n1': '星矢', 'n2': '希露达', 'd1': '奥丁啊……', 'd2': '怎么会……', 'd3': '欢迎来到圣域！',
    'fx': 'Effect/FX_C_Ui/Nanbudaluxi_effect/Prefab', 'place': '银河竞技场', 'g1': '奥丁斗衣', 'card': '第一话:天马座圣衣的归属',
}
TABLES = {
    'Actor_LineConfig': [
        {'id': 1421011002, 'title': 'n2', 'des': 'd2'},
        {'id': 1421011001, 'title': 'n1', 'des': 'd1'},
        {'id': 1102001001, 'title': 'card', 'des': 'd3'},
        {'id': 1102001002, 'des': 'fx'},                   # an effect path, not a line
        {'id': 9000001, 'title': 'n1', 'des': 'd3'},       # tutorial talk
    ],
    'GalleryStoryInfoConfig': [{'id': 1, 'story_id': 1421011, 'name': 'g1', 'figure_picture': 'Textures/Gallery/Story/061', 'type': 4}],
    'StrongHoldConfig': [{'id': 102, 'name': 'place'}],
    '_language_cn': LANGUAGE,
}


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)


def make_dump(tmp):
    for name, rows in TABLES.items():
        write_json(os.path.join(tmp, 'tables', name + '.json'), rows)
    story = story_dump.build_story(os.path.join(tmp, 'tables'))
    write_json(os.path.join(tmp, 'text', 'story.json'), story)
    return story


class FakeModel:
    """Stands in for the model: answers every item with 'PT<i>', leaving Chinese in the items listed in `lazy`."""

    def __init__(self, lazy=()):
        self.lazy = lazy
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        items = json.loads(prompt.split('Itens:\n', 1)[1])
        return json.dumps([{'i': it['i'], 'pt': it['zh'] if it['zh'] in self.lazy and len(items) > 1 else f"PT {it['i']}"}
                           for it in items])


class StoryDumpTest(unittest.TestCase):
    def test_parts_sections_scenes_and_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            story = make_dump(tmp)
        self.assertEqual([p['id'] for p in story['parts']], [1, 4])
        galaxy, asgard = story['parts'][0]['sections'][0], story['parts'][1]['sections'][0]
        self.assertEqual((galaxy['id'], galaxy['name']), (102, '银河竞技场'))        # the location's name
        self.assertEqual((asgard['id'], asgard['name']), (421, '奥丁斗衣'))          # no location: first named scene
        scene = asgard['scenes'][0]
        self.assertEqual((scene['id'], scene['title'], scene['picture']), (1421011, '奥丁斗衣', 'Textures/Gallery/Story/061'))
        self.assertEqual([(l['speaker'], l['text']) for l in scene['lines']], [('星矢', '奥丁啊……'), ('希露达', '怎么会……')])
        self.assertEqual(len(galaxy['scenes'][0]['lines']), 1)                      # the effect path is dropped
        self.assertEqual([s['id'] for s in story['extras']], [9000001])
        keys = story_dump.strings(story)
        self.assertEqual(keys['line:1421011001'], '奥丁啊……')
        self.assertEqual(keys['section:421:name'], '奥丁斗衣')
        self.assertEqual(keys['speaker:星矢'], '星矢')
        self.assertNotIn('scene:9000001:title', keys)


class TranslateTest(unittest.TestCase):
    def setUp(self):
        self.real_ask_model = translate_ptbr.shared.ask_model

    def tearDown(self):
        translate_ptbr.shared.ask_model = self.real_ask_model

    def test_run_caches_by_text_and_skips_the_model_for_names(self):
        fake = FakeModel(lazy=('怎么会……',))
        translate_ptbr.shared.ask_model = fake
        with tempfile.TemporaryDirectory() as tmp:
            make_dump(tmp)
            translate_ptbr.run(tmp, batch=10)
            cache = translate_ptbr.shared.load_cache(tmp)
            key = translate_ptbr.shared.key_of
            self.assertEqual(cache[key('星矢')], 'Seiya')            # glossary name, no model
            self.assertEqual(cache[key('希露达')], 'Hilda')
            self.assertTrue(cache[key('怎么会……')].startswith('PT'))   # retried alone after the lazy batch answer
            self.assertEqual(translate_ptbr.check(tmp), 0)
            calls = len(fake.prompts)
            translate_ptbr.run(tmp, batch=10)                        # nothing new: no model call
            self.assertEqual(len(fake.prompts), calls)
        self.assertIn('NUNCA os nomes da dublagem', fake.prompts[0])
        self.assertNotIn('"zh": "星矢"', fake.prompts[0])
        self.assertIn('"falante": "Hilda"', ''.join(fake.prompts))

    def test_book_uses_cache_and_counts_what_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_dump(tmp)
            translate_ptbr.shared.save_cache(tmp, {translate_ptbr.shared.key_of('奥丁啊……'): 'Ó Odin……'})
            picture = os.path.join(tmp, 'assets', 'textures', 'gallery', 'story', '061.png')
            os.makedirs(os.path.dirname(picture))
            open(picture, 'wb').close()
            book = story_prep.build_book(tmp)
        self.assertEqual([v['title'] for v in book['volumes']], ['Partes 1, 4', 'Tutoriais e conversas avulsas'])   # small parts share a volume
        self.assertEqual([v['num'] for v in book['volumes']], ['01', '02'])
        scene = book['volumes'][0]['chapters'][1]['scenes'][0]
        self.assertEqual(scene['picture'], picture)
        self.assertEqual(scene['lines'][0], {'speaker': 'Seiya', 'pt': 'Ó Odin……', 'zh': '奥丁啊……'})
        self.assertEqual(scene['lines'][1]['pt'], '怎么会……')         # not translated yet: shown in Chinese
        self.assertGreater(book['stats']['untranslated'], 0)


if __name__ == '__main__':
    unittest.main()
