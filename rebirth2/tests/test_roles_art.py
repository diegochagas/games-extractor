import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import art  # noqa: E402
import roles  # noqa: E402

TABLES = {
    'HeroConfig': [{'id': 1064}, {'id': 1132}, {'id': 1133}],
    'RoleConfig': [
        {'id': 1064, 'rolename_short': 'n1064', 'role_constellation_name': 'c1064', 'camp': 3, 'clothetype': 5, 'quality': 4,
         'role_introduction': 'i1064', 'cvname': 'cv'},
        {'id': 1132, 'rolename_short': 'n1132', 'camp': 3, 'quality': 5},
        {'id': 1133, 'rolename_short': 'n1133', 'camp': 3, 'quality': 5},
        {'id': 9064, 'rolename_short': 'n1064', 'camp': 3}],     # an NPC copy: not in HeroConfig
    'RoleResourcesConfig': [
        {'id': 10640, 'role_id': 1064, 'actorname_en': 'meem', 'role_name': 'n1064'},
        {'id': 10641, 'role_id': 1064, 'actorname_en': 'meem_normal', 'role_name': 'n1064'},
        {'id': 11320, 'role_id': 1132, 'actorname_en': 'hildaSaint'},
        {'id': 11330, 'role_id': 1133, 'actorname_en': 'hildaSaint'},     # placeholder model shared by unreleased units
        {'id': 20000, 'actorname_en': 'sanctuaryCaptain'}],       # monsters have no role_id
    '_language_cn': {'n1064': '米伊美', 'c1064': '摇光星', 'i1064': '神斗士', 'cv': '三ツ矢雄二', 'n1132': '传说中的捷克弗里德（LoA）',
                     'n1133': '某某（LoA）'},
}


def make_dump(tmp):
    os.makedirs(os.path.join(tmp, 'tables'))
    for name, rows in TABLES.items():
        with open(os.path.join(tmp, 'tables', name + '.json'), 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False)
    for rel in ('hero/heroshowcard/HeroShowCard_10640.png', 'hero/heroshowcard/HeroShowCard_10641.png',
                'hero/squareherohead/squareherohead_10640.png', 'hero/skillicon/skillbanner/SuperSkill_10640.png',
                'gallery/story/061.png', 'itemicon/ItemIcon_1.png', 'activexmas/banner.png'):
        path = os.path.join(tmp, 'assets', 'textures', rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(rel.encode())


class RolesTest(unittest.TestCase):
    def test_gallery_by_faction_with_skins(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_dump(tmp)
            gallery = os.path.join(tmp, 'Personagens')
            characters = roles.build_gallery(tmp, gallery)
            self.assertEqual([c['id'] for c in characters], [1064, 1132, 1133])
            mime = characters[0]
            self.assertEqual((mime['name'], mime['name_zh'], mime['faction']), ('Mime', '米伊美', 'Asgard'))
            self.assertEqual(mime['folder'], os.path.join('Asgard', '1064 Mime - 米伊美'))
            self.assertEqual(roles.unique_labels([{'name': 'Seiya', 'actor': 'seiya'}, {'name': 'Seiya', 'actor': 'seiyaGodCloth'}, {'name': 'Mu', 'actor': 'mu'}]),
                             ['Seiya', 'Seiya (seiyaGodCloth)', 'Mu'])
            self.assertEqual(sorted(os.path.basename(f) for f in mime['files']), ['card.png', 'card_meem_normal.png', 'head.png'])
            self.assertTrue(os.path.exists(os.path.join(gallery, mime['files'][0])))
            self.assertEqual(characters[1]['name'], 'Lendário Siegfried (LoA)')   # glossary words inside the name
            self.assertEqual(characters[2]['name'], '某某 (LoA)')                  # shared placeholder model: keep the Chinese
            self.assertEqual(characters[1]['files'], [])
            with open(os.path.join(gallery, 'index.html'), encoding='utf-8') as f:
                page = f.read()
            self.assertIn('Asgard (3)', page)
            self.assertIn('card.png', page)

    def test_names_never_break_a_path(self):
        self.assertEqual(roles.safe_folder('a/b\nc:d'), 'a b c d')
        self.assertEqual(roles.display_name('神圣星矢', 'seiyaGodCloth', {}), 'Seiya God Cloth')


class ArtTest(unittest.TestCase):
    def test_categories_and_incremental_copy(self):
        table = art.prefix_table()
        self.assertEqual(art.category_of('hero/skillicon/skillbanner', table), 'Golpes')     # longer prefix wins
        self.assertEqual(art.category_of('hero/heroshowcard', table), 'Artes dos personagens')
        self.assertEqual(art.category_of('heroview', table), 'Artes dos personagens')
        self.assertEqual(art.category_of('herox', table), art.FALLBACK)
        with tempfile.TemporaryDirectory() as tmp:
            make_dump(tmp)
            out = os.path.join(tmp, 'Imagens')
            first = art.file_art(tmp, out)
            self.assertEqual(first, {'Artes dos personagens': 3, 'Golpes': 1, 'Capítulos e história': 1, 'Itens': 1,
                                     art.FALLBACK: 1})
            self.assertTrue(os.path.exists(os.path.join(out, 'Golpes', 'hero', 'skillicon', 'skillbanner', 'SuperSkill_10640.png')))
            self.assertEqual(art.file_art(tmp, out), {})                                 # nothing new the second time


if __name__ == '__main__':
    unittest.main()
