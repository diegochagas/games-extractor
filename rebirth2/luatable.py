#!/usr/bin/env python3
"""Reader for the data-only Lua files of Saint Seiya Rebirth 2 (the game tables in `luaconfig/`).

A table file is plain Lua with no logic:

    local S={a=1000,b="LC_ROLE_role_name_1001"}          shared scalars
    local T={t_1={{0,S.a}},t_2={S.b}}                     shared sub-tables
    return _G.ConstClass("RoleConfig", {format={...}, [1001]={1001,S.b,nil,T.t_1}})

`parse_lua_table_file(text)` returns `LuaTableFile(name, value)` where value is the returned table:
a table with only positional items becomes a list (holes kept as None), any other table a dict
(positional items get their Lua index 1, 2, 3...). `S.x` / `T.x` references are resolved.

usage: luatable.py FILE.lua        prints the table as JSON
"""
import json
import re
import sys
from dataclasses import dataclass
from typing import Any

TOKEN = re.compile(r'''
    (?P<space>\s+|--\[\[.*?\]\]|--[^\n]*)
  | (?P<number>-?(?:0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?))
  | (?P<string>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<punct>[{}\[\]=,;.()])
''', re.S | re.X)

ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', '\\': '\\', '"': '"', "'": "'", 'a': '\a', 'b': '\b', '0': '\0'}
ESCAPE = re.compile(r'\\(\d{1,3}|.)', re.S)
KEYWORDS = {'nil': None, 'true': True, 'false': False}


class LuaTableError(ValueError):
    """The text is not one of the game's data-only Lua files."""


@dataclass
class LuaTableFile:
    name: str   # the ConstClass name ("RoleConfig"); '' when the file returns a bare table
    value: Any  # the returned table


def tokenize(text: str) -> list[tuple[str, str]]:
    """[(kind, text)] without spaces and comments; kind is number, string, name or punct."""
    tokens = []
    pos = 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise LuaTableError(f'unexpected character {text[pos]!r} at offset {pos}: {text[pos:pos + 40]!r}')
        if m.lastgroup != 'space':
            tokens.append((m.lastgroup, m.group()))
        pos = m.end()
    return tokens


def unquote(literal: str) -> str:
    """'"a\\nb"' -> 'a<newline>b' (decimal escapes are bytes of the UTF-8 text)."""
    body = literal[1:-1]
    if '\\' not in body:
        return body

    def replace(m: re.Match) -> str:
        code = m.group(1)
        if code.isdigit():
            return chr(int(code))
        return ESCAPES.get(code, code)

    text = ESCAPE.sub(replace, body)
    if any(127 < ord(c) < 256 for c in text) and all(ord(c) < 256 for c in text):
        return text.encode('latin-1').decode('utf-8', 'replace')
    return text


def to_number(literal: str) -> int | float:
    if literal.lower().startswith(('0x', '-0x')):
        return int(literal, 16)
    if re.fullmatch(r'-?\d+', literal):
        return int(literal)
    return float(literal)


class Parser:
    """Recursive descent over the token list; `locals` holds the `local NAME = ...` tables."""

    def __init__(self, tokens: list[tuple[str, str]]):
        self.tokens = tokens
        self.pos = 0
        self.locals: dict[str, Any] = {}

    def peek(self) -> tuple[str, str]:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else ('end', '')

    def take(self, expected: str | None = None) -> tuple[str, str]:
        token = self.peek()
        if expected is not None and token[1] != expected:
            raise LuaTableError(f'expected {expected!r}, found {token[1]!r} at token {self.pos}')
        self.pos += 1
        return token

    def value(self) -> Any:
        kind, text = self.take()
        if kind == 'number':
            return to_number(text)
        if kind == 'string':
            return unquote(text)
        if text == '{':
            return self.table()
        if kind == 'name':
            return self.name_value(text)
        raise LuaTableError(f'unexpected {text!r} at token {self.pos - 1}')

    def name_value(self, name: str) -> Any:
        if name in KEYWORDS:
            return KEYWORDS[name]
        if name not in self.locals:
            raise LuaTableError(f'unknown name {name!r} at token {self.pos - 1} (known locals: {sorted(self.locals)})')
        target = self.locals[name]
        while self.peek()[1] == '.':
            self.take()
            field = self.take()[1]
            if not isinstance(target, dict) or field not in target:
                raise LuaTableError(f'{name}.{field} is not defined (token {self.pos - 1})')
            target = target[field]
        return target

    def table(self) -> list | dict:
        """After the opening brace. Positional-only -> list, otherwise dict."""
        items: list[Any] = []
        keyed: dict[Any, Any] = {}
        while self.peek()[1] != '}':
            self.table_entry(items, keyed)
            if self.peek()[1] in (',', ';'):
                self.take()
        self.take('}')
        if not keyed:
            return items
        for index, item in enumerate(items, 1):
            if item is not None:
                keyed.setdefault(index, item)
        return keyed

    def table_entry(self, items: list[Any], keyed: dict[Any, Any]) -> None:
        kind, text = self.peek()
        if text == '[':
            self.take()
            key = self.value()
            self.take(']')
            self.take('=')
            keyed[key] = self.value()
        elif kind == 'name' and self.tokens[self.pos + 1][1] == '=':
            self.take()
            self.take('=')
            keyed[text] = self.value()
        else:
            items.append(self.value())

    def file(self) -> LuaTableFile:
        while self.peek()[1] == 'local':
            self.take()
            name = self.take()[1]
            self.take('=')
            self.locals[name] = self.value()
        self.take('return')
        return self.returned()

    def returned(self) -> LuaTableFile:
        if self.peek()[1] == '{':
            return LuaTableFile('', self.value())
        while self.peek()[1] != '(':   # _G.ConstClass
            self.take()
        self.take('(')
        name = unquote(self.take()[1])
        self.take(',')
        value = self.value()
        self.take(')')
        return LuaTableFile(name, value)


def parse_lua_table_file(text: str) -> LuaTableFile:
    """Example: parse_lua_table_file('return _G.ConstClass("A", {[1]={1,"x"}})').value == {1: [1, 'x']}"""
    return Parser(tokenize(text)).file()


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    with open(argv[0], encoding='utf-8', errors='replace') as f:
        parsed = parse_lua_table_file(f.read())
    json.dump({'name': parsed.name, 'value': parsed.value}, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
