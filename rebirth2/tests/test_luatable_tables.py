import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import luatable  # noqa: E402
import tables  # noqa: E402

ROLE_LUA = '''---@class RoleConfig
local S={a=1000,b="LC_ROLE_name_1001",_do="LC_ROLE_name_1002"}
local T={
t_1={{0,S.a}},
t_2={10010,10011},
}
return _G.ConstClass("RoleConfig", {
    format={id={v_i=1,v_t=1},name={v_i=2,v_t=3},skins={s_t={{v_i=1,v_t=1}},v_i=3,v_t=5},rare={v_i=4,v_t=2},
            unlock={s_t={{s_t={desc={v_i=1,v_t=3},value={v_i=2,v_t=1}},v_i=1,v_t=6}},v_i=5,v_t=5},
            skip={s_t={type={v_i=1,v_t=1},value={v_i=2,v_t=1}},v_i=6,v_t=6}},

    [1001]={1001,S.b,T.t_2,true,{{"need",3},{nil,5}},{2,nil}},
    [1002]={1002,S._do,nil,nil,nil,nil},
})
'''
LANGUAGE_LUA = '''return _G.ConstClass("LanguagePackage_CN",{
    ["LC_ROLE_name_1001"]= "星矢",
    ["LC_ROLE_name_1002"]= "紫龙\\n第二行 \\"引号\\"",
})'''


class LuaTableTest(unittest.TestCase):
    def test_values_references_and_shapes(self):
        parsed = luatable.parse_lua_table_file(ROLE_LUA)
        self.assertEqual(parsed.name, 'RoleConfig')
        row = parsed.value[1001]
        self.assertEqual(row[:4], [1001, 'LC_ROLE_name_1001', [10010, 10011], True])
        self.assertEqual(row[4], [['need', 3], [None, 5]])      # holes are kept
        self.assertEqual(parsed.value[1002], [1002, 'LC_ROLE_name_1002', None, None, None, None])
        self.assertEqual(parsed.value['format']['skins'], {'s_t': [{'v_i': 1, 'v_t': 1}], 'v_i': 3, 'v_t': 5})

    def test_numbers_strings_and_mixed_tables(self):
        value = luatable.parse_lua_table_file('return {-1.5, 0x10, 1e3, "a\\tb", \'q\', [7]="x", k=false; 3}').value
        self.assertEqual(value, {7: 'x', 'k': False, 1: -1.5, 2: 16, 3: 1000.0, 4: 'a\tb', 5: 'q', 6: 3})
        self.assertEqual(luatable.parse_lua_table_file('return {} -- end').value, [])

    def test_code_files_are_rejected_with_the_offending_text(self):
        with self.assertRaises(luatable.LuaTableError) as caught:
            luatable.parse_lua_table_file('_G.ConfigList = {"A"}')
        self.assertIn("'_G'", str(caught.exception))
        with self.assertRaises(luatable.LuaTableError):
            luatable.parse_lua_table_file('return {S.missing}')


class TablesTest(unittest.TestCase):
    def test_decode_named_columns_arrays_and_records(self):
        columns, records = tables.decode_table(luatable.parse_lua_table_file(ROLE_LUA).value)
        self.assertEqual(columns, ['id', 'name', 'skins', 'rare', 'unlock', 'skip'])
        self.assertEqual(records[0], {'id': 1001, 'name': 'LC_ROLE_name_1001', 'skins': [10010, 10011], 'rare': True,
                                      'unlock': [{'desc': 'need', 'value': 3}, {'value': 5}], 'skip': {'type': 2}})
        self.assertEqual(records[1], {'id': 1002, 'name': 'LC_ROLE_name_1002'})   # nil cells dropped

    def test_key_columns_take_the_row_key(self):
        # game data 2026121701: `id` and `clothid` are v_k columns, held only by the row's [key]
        lua = '''return _G.ConstClass("HeroConfig", {
    format={clothid={v_k=true,v_t=1},hero_star={s_t={{v_i=1,v_t=1}},v_i=1,v_t=5},id={v_k=true,v_t=1},stage={v_i=2,v_t=1}},
    [1131]={{11310,11311},2},
    [1132]={{11320},nil},
})'''
        columns, records = tables.decode_table(luatable.parse_lua_table_file(lua).value)
        self.assertEqual(set(columns), {'clothid', 'hero_star', 'id', 'stage'})
        self.assertEqual(records, [{'clothid': 1131, 'id': 1131, 'hero_star': [11310, 11311], 'stage': 2},
                                   {'clothid': 1132, 'id': 1132, 'hero_star': [11320]}])

    def test_convert_dir_writes_tables_language_and_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = os.path.join(tmp, 'lua', 'luaconfig', 'game', 'role')
            os.makedirs(config)
            os.makedirs(os.path.join(tmp, 'lua', 'luaconfig', 'language'))
            with open(os.path.join(config, 'roleconfig.lua'), 'w', encoding='utf-8') as f:
                f.write(ROLE_LUA)
            with open(os.path.join(tmp, 'lua', 'luaconfig', 'language', 'languagepackage_cn.lua'), 'w', encoding='utf-8') as f:
                f.write(LANGUAGE_LUA)
            with open(os.path.join(tmp, 'lua', 'luaconfig', 'configlist.lua'), 'w', encoding='utf-8') as f:
                f.write('_G.ConfigList = {"RoleConfig"}')
            out = os.path.join(tmp, 'tables')
            self.assertEqual(tables.convert_dir(os.path.join(tmp, 'lua'), out), 1)
            self.assertEqual(tables.load_table(out, 'RoleConfig')[0]['skins'], [10010, 10011])
            self.assertEqual(tables.load_language(out), {'LC_ROLE_name_1001': '星矢', 'LC_ROLE_name_1002': '紫龙\n第二行 "引号"'})
            with open(os.path.join(out, '_columns.json'), encoding='utf-8') as f:
                self.assertEqual(list(json.load(f)), ['RoleConfig'])


if __name__ == '__main__':
    unittest.main()
