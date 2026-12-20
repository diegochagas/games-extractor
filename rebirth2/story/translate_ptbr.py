#!/usr/bin/env python3
"""zh -> pt-BR translation of the Rebirth 2 story dump with the AI server's LLM, cached per string.

usage: translate_ptbr.py run DUMP [--batch N] [--limit N]    translate what is not cached yet
       translate_ptbr.py check DUMP                           exit 1 while strings are missing
       translate_ptbr.py status DUMP                          how many strings are done

Same cache and AI server plumbing as the first game (`unity/story/translate.py`, imported from there):
DUMP/text/translation/pt-BR.json = {hash of the Chinese text: pt-BR}, so a game update only costs
the new lines. What differs is the naming rule: here characters and techniques keep their original
Japanese names (`glossary.json`), not the Brazilian dub's. A string that is exactly a glossary
name is not sent to the model at all.
Environment: AI_SERVER_URL (required, no default: base URL of the AI server's OpenAI-compatible API,
e.g. http://HOST:PORT), LLM_MODEL (default muse-glimmer-1.5-30b-low).
"""
import importlib.util
import json
import os
import sys
import time
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import story_dump  # noqa: E402

FIRST_GAME_TRANSLATOR = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'unity', 'story', 'translate.py')
RETRY_WAIT_SECONDS = 30

RULES = (
    'Você é tradutor profissional de Saint Seiya. Traduza cada fala ou texto do chinês para o português do '
    'Brasil: diálogo natural e falado, fiel ao original, sem resumir, sem acrescentar nada, mantendo o tom de '
    'cada personagem. Use SEMPRE os nomes ORIGINAIS japoneses indicados no glossário (Seiya, Shiryu, Hyoga, '
    'Shun, Ikki, Saori, Athena, Mu, Aldebaran, Saga, Deathmask, Aiolia, Shaka, Dohko, Milo, Aiolos, Shura, '
    'Camus, Aphrodite, Kanon, Rhadamanthys, Minos, Aiacos, Pandora, Hades, Hypnos, Thanatos, Poseidon, '
    'Sorrento, Hilda, Siegfried, Alberich, Fenrir, Hagen, Thor, Syd, Bud, Mime, Orphée...) e NUNCA os nomes da '
    'dublagem brasileira (nada de "Atena", "Máscara da Morte", "Afrodite", "Cavaleiro", "Armadura"). '
    '圣斗士 é "Saint", 圣衣 é "Cloth", 小宇宙 é "Cosmo", 冥斗士 é "Specter", 海斗士 é "Marina", 神斗士 é '
    '"God Warrior", 圣域 é "Santuário". Golpes ficam com o nome original do glossário, sem traduzir. '
    'Mantenha "……" e a pontuação do original; mantenha códigos como <color=#d45d56>, </color>, <link=40>, '
    '{0} e \\n exatamente onde estão. '
    'Responda SOMENTE com JSON: uma lista de objetos {"i": número, "pt": "tradução"}, um por item, na mesma ordem.'
)


def load_first_game_translator():
    """unity/story/translate.py as a module (cache files, AI server call, answer parsing, glossary helpers)."""
    spec = importlib.util.spec_from_file_location('first_game_translate', FIRST_GAME_TRANSLATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shared = load_first_game_translator()


def load_glossary() -> tuple[dict[str, str], dict[str, str]]:
    """(terms given to the model, whole-string names answered without the model)."""
    with open(os.path.join(HERE, 'glossary.json'), encoding='utf-8') as f:
        glossary = json.load(f)
    terms = {**glossary['names'], **glossary['techniques']}
    return terms, {**terms, **glossary['speakers']}


def speakers_by_key(story: dict) -> dict[str, str]:
    return {line['key']: line['speaker'] for scene in story_dump.all_scenes(story) for line in scene['lines']}


def pending(story: dict, cache: dict[str, str]) -> list[tuple[str, str, str]]:
    """[(hash, speaker, Chinese text)] of the strings with Chinese in them that the cache lacks."""
    speakers = speakers_by_key(story)
    todo, seen = [], set()
    for key, zh in story_dump.strings(story).items():
        digest = shared.key_of(zh)
        if digest in cache or digest in seen or not shared.CJK.search(zh):
            continue
        seen.add(digest)
        todo.append((digest, speakers.get(key, ''), zh))
    return todo


def answer_exact_names(todo: list[tuple[str, str, str]], exact: dict[str, str], cache: dict[str, str]) -> list[tuple[str, str, str]]:
    """Fills the cache for strings that are exactly a glossary name; returns the rest."""
    rest = []
    for digest, speaker, zh in todo:
        if zh in exact:
            cache[digest] = exact[zh]
        else:
            rest.append((digest, speaker, zh))
    return rest


def translate_batch(items: list[tuple[str, str, str]], terms: dict[str, str]) -> dict[str, str]:
    """{hash: pt} for the items the model answered without leaving Chinese in."""
    used = shared.glossary_for([zh for _, _, zh in items], terms)
    payload = [{'i': i, 'falante': terms.get(sp, sp), 'zh': zh} for i, (_, sp, zh) in enumerate(items)]
    prompt = (f'{RULES}\n\nGlossário (chinês: nome a usar): {json.dumps(used, ensure_ascii=False)}'
              f'\n\nItens:\n{json.dumps(payload, ensure_ascii=False)}')
    answers = shared.parse_answer(shared.ask_model(prompt), len(items))
    out = {}
    for i, pt in answers.items():
        pt = shared.apply_glossary(pt, terms)
        if shared.CJK.search(pt) and len(items) > 1:
            continue  # left Chinese in: retried alone by the caller
        out[items[i][0]] = pt
    return out


def translate_chunk(chunk: list[tuple[str, str, str]], terms: dict[str, str]) -> dict[str, str]:
    """One batch, then one more try alone for every item the batch did not answer."""
    got = translate_batch(chunk, terms)
    for item in [it for it in chunk if it[0] not in got]:
        got.update(translate_batch([item], terms))
    return got


def load_story(dump: str) -> dict:
    with open(os.path.join(dump, 'text', 'story.json'), encoding='utf-8') as f:
        return json.load(f)


def run(dump: str, batch: int = 30, limit: int | None = None) -> int:
    terms, exact = load_glossary()
    cache = shared.load_cache(dump)
    todo = answer_exact_names(pending(load_story(dump), cache), exact, cache)[:limit]
    shared.save_cache(dump, cache)
    print(f'{len(todo)} strings to translate with {shared.MODEL} (batches of {batch})', flush=True)
    start, done, i = time.time(), 0, 0
    while i < len(todo):
        try:
            got = translate_chunk(todo[i:i + batch], terms)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            # AI server restarting or swapping/loading the model: wait and repeat the same batch
            print(f'!! AI server: {e}; waiting {RETRY_WAIT_SECONDS} s', flush=True)
            time.sleep(RETRY_WAIT_SECONDS)
            continue
        cache.update(got)
        shared.save_cache(dump, cache)
        done += len(got)
        i += batch
        print(f'[{min(i, len(todo))}/{len(todo)}] cached {len(cache)} '
              f'({done / max(1.0, time.time() - start) * 60:.0f}/min)', flush=True)
    return done


def check(dump: str) -> int:
    cache = shared.load_cache(dump)
    todo = pending(load_story(dump), cache)
    leftovers = [(h, pt) for h, pt in cache.items() if shared.CJK.search(pt)]
    print(f'{len(cache)} cached, {len(todo)} missing, {len(leftovers)} with Chinese left')
    for digest, pt in leftovers[:20]:
        print('  ', digest, pt[:80])
    return 0 if not todo else 1


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ('run', 'check', 'status'):
        print(__doc__)
        return 2
    cmd, dump = argv[0], argv[1]
    if cmd == 'run':
        shared.server_url()  # fail before any work when AI_SERVER_URL is missing
        batch = int(argv[argv.index('--batch') + 1]) if '--batch' in argv else 30
        limit = int(argv[argv.index('--limit') + 1]) if '--limit' in argv else None
        run(dump, batch, limit)
        return 0
    if cmd == 'check':
        return check(dump)
    cache = shared.load_cache(dump)
    print(f'{len(cache)} cached, {len(pending(load_story(dump), cache))} to go')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
