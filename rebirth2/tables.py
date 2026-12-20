#!/usr/bin/env python3
"""The game tables of Saint Seiya Rebirth 2: Lua files inside `luascript/luascript_bundle.assetbundle`.

The bundle holds every Lua script of the game as a TextAsset (4,000+, plain text). The tables are
the ones under `luaconfig/`: `return _G.ConstClass("RoleConfig", {format={...}, [id]={...}})`, rows
stored positionally. `format` names the columns: {column: {v_i = position, v_t = type, s_t = sub
format}} with v_t 1 integer, 2 boolean, 3 string, 4 free value, 5 array (s_t = [element format]),
6 record (s_t = {field: format}). A column with v_k = true (no v_i) is the row's own [key]: game data
2026121701 (2026-12-17) moved `id` there, so the rows no longer carry it. Text columns hold keys (`LC_ROLE_role_name_short_1001`) of
`luaconfig/language/languagepackage_cn.lua`.

usage: tables.py scripts BUNDLE LUA_DIR     every script of the bundle -> LUA_DIR/<path>.lua (needs UnityPy)
       tables.py convert LUA_DIR OUT_DIR    every table of LUA_DIR/luaconfig -> OUT_DIR/<Name>.json
             (list of records with named columns), OUT_DIR/_language_cn.json ({key: Chinese text})
             and OUT_DIR/_columns.json ({table: [column names in order]})
"""
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bundle  # noqa: E402
import luatable  # noqa: E402

SCRIPT_ROOT = 'luascriptwithoutcodecomments/'
LANGUAGE_TABLE = 'LanguagePackage_CN'
LANGUAGE_FILE = '_language_cn.json'
ARRAY, RECORD = 5, 6


def positional(value: Any) -> dict[int, Any]:
    """A Lua sequence as {1-based index: item}, whether the parser made a list or a dict of it."""
    if isinstance(value, list):
        return {i: v for i, v in enumerate(value, 1)}
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if isinstance(k, int)}
    return {}


def decode_value(value: Any, spec: dict) -> Any:
    """One cell by its format entry; anything that does not fit the format is kept as it is."""
    kind = spec.get('v_t')
    sub = spec.get('s_t')
    if value is None or sub is None or kind not in (ARRAY, RECORD):
        return value
    if kind == RECORD and isinstance(sub, dict):
        return decode_record(value, sub)
    element = positional(sub).get(1)
    if kind == ARRAY and isinstance(element, dict) and isinstance(value, (list, dict)):
        items = positional(value)
        return [decode_value(items.get(i), element) for i in range(1, max(items, default=0) + 1)]
    return value


def decode_record(value: Any, fields: dict[str, dict], key: Any = None) -> Any:
    """A positional record -> {field: value} (fields left nil are dropped); key columns (v_k) get the row's key."""
    if not isinstance(value, (list, dict)):
        return value
    cells = positional(value)
    out = {name: key for name, spec in fields.items() if spec.get('v_k') and key is not None}
    for name, spec in sorted(fields.items(), key=lambda kv: kv[1].get('v_i', 0)):
        if spec.get('v_k'):
            continue
        cell = decode_value(cells.get(spec.get('v_i')), spec)
        if cell is not None:
            out[name] = cell
    return out


def decode_table(table: dict) -> tuple[list[str], list[dict]]:
    """A parsed ConstClass table -> (column names in order, records). Rows keep the file's order.

    Example: decode_table({'format': {'id': {'v_i': 1, 'v_t': 1}}, 7: [7]}) == (['id'], [{'id': 7}])
    Example: decode_table({'format': {'id': {'v_k': True, 'v_t': 1}}, 7: []}) == (['id'], [{'id': 7}])
    """
    fmt = table.get('format')
    if not isinstance(fmt, dict):
        return [], []
    columns = [name for name, _ in sorted(fmt.items(), key=lambda kv: kv[1].get('v_i', 0))]
    records = [decode_record(row, fmt, key) for key, row in table.items() if key != 'format']
    return columns, [r for r in records if isinstance(r, dict)]


def lua_files(lua_dir: str) -> list[str]:
    found = []
    for root, _dirs, files in os.walk(os.path.join(lua_dir, 'luaconfig')):
        found += [os.path.join(root, f) for f in files if f.endswith('.lua')]
    return sorted(found)


def write_json(path: str, value: Any) -> None:
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=0)


def convert_file(path: str, out_dir: str) -> tuple[str, list[str]] | None:
    """One Lua table file -> its JSON. Returns (table name, columns), or None when it is not a table."""
    with open(path, encoding='utf-8', errors='replace') as f:
        text = f.read()
    try:
        parsed = luatable.parse_lua_table_file(text)
    except luatable.LuaTableError:
        return None  # configlist.lua and the like: code, not data
    if parsed.name == LANGUAGE_TABLE:
        write_json(os.path.join(out_dir, LANGUAGE_FILE), parsed.value)
        return None
    columns, records = decode_table(parsed.value) if isinstance(parsed.value, dict) else ([], [])
    if not parsed.name or not columns:
        return None
    write_json(os.path.join(out_dir, parsed.name + '.json'), records)
    return parsed.name, columns


def convert_dir(lua_dir: str, out_dir: str) -> int:
    os.makedirs(out_dir, exist_ok=True)
    all_columns = {}
    for path in lua_files(lua_dir):
        converted = convert_file(path, out_dir)
        if converted:
            all_columns[converted[0]] = converted[1]
    write_json(os.path.join(out_dir, '_columns.json'), all_columns)
    return len(all_columns)


def extract_scripts(bundle_path: str, lua_dir: str) -> int:
    """Writes every Lua TextAsset of the script bundle under LUA_DIR, by its original path."""
    import UnityPy
    with open(bundle_path, 'rb') as f:
        env = UnityPy.load(bundle.strip_decoy(f.read()))
    count = 0
    for container, obj in env.container.items():
        if obj.type.name != 'TextAsset':
            continue
        script = obj.read().m_Script
        raw = script.encode('utf-8', 'surrogateescape') if isinstance(script, str) else bytes(script)
        dest = os.path.join(lua_dir, container.split(SCRIPT_ROOT, 1)[-1])
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, 'wb') as f:
            f.write(raw)
        count += 1
    return count


def load_table(tables_dir: str, name: str) -> list[dict]:
    with open(os.path.join(tables_dir, name + '.json'), encoding='utf-8') as f:
        return json.load(f)


def load_language(tables_dir: str) -> dict[str, str]:
    with open(os.path.join(tables_dir, LANGUAGE_FILE), encoding='utf-8') as f:
        return json.load(f)


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == 'scripts':
        print(f'{extract_scripts(argv[1], argv[2])} scripts written to {argv[2]}')
        return 0
    if len(argv) == 3 and argv[0] == 'convert':
        print(f'{convert_dir(argv[1], argv[2])} tables written to {argv[2]}')
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
