#!/usr/bin/env python3
"""Speech of a video or audio file -> timed segments (JSON), with Whisper large-v3 on the AI server.

usage: transcribe.py OUT_DIR FILE [FILE ...] [--language ja] [--model whisper-large-v3] [--prompt TEXT] [--suffix NAME]

Writes OUT_DIR/<name>.<language>.json: [{"start", "end", "text", "no_speech", "words": [...]}].
The speech runs on the AI server (llama-swap's OpenAI-style /v1/audio/transcriptions at AI_SERVER_URL,
no default); this script is standard library only. Each FILE is cut to 16 kHz mono with ffmpeg first,
so a movie is not uploaded whole.
`--prompt` seeds the recogniser with names and terms it should expect (a sentence in the language of
the speech); `--suffix` names the output files <name>.<suffix>.json instead of <name>.<language>.json.
Songs are not meant to be subtitled: segments are kept as recognised and the choice of what
becomes a subtitle is made when the translation is written.
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid

AI_SERVER_ENV = 'AI_SERVER_URL'
TIMEOUT = 3600  # seconds: a cold start plus a whole movie's audio


def server_url() -> str:
    """Base URL of the AI server from AI_SERVER_URL; exits with a clear message when it is unset.

    No default on purpose: the repo never carries a real host. Example: 'http://HOST:PORT'.
    """
    url = os.environ.get(AI_SERVER_ENV, '').strip().rstrip('/')
    if not url:
        sys.exit(f'{AI_SERVER_ENV} is not set: export the base URL of the AI server (e.g. http://HOST:PORT)')
    return url


def form_fields(opts: dict) -> list[tuple[str, str]]:
    """The same recogniser settings as the old faster-whisper call: beam 5, word timestamps, voice
    filter with 400 ms pauses, no conditioning on previous text."""
    fields = [('model', opts['--model']), ('language', opts['--language']), ('response_format', 'verbose_json'),
              ('beam_size', '5'), ('vad_filter', 'true'), ('vad_min_silence_ms', '400'),
              ('condition_on_previous_text', 'false'),
              ('timestamp_granularities[]', 'word'), ('timestamp_granularities[]', 'segment')]
    if opts['--prompt']:
        fields.append(('prompt', opts['--prompt']))
    return fields


def multipart(fields: list[tuple[str, str]], name: str, audio: bytes) -> tuple[bytes, str]:
    """multipart/form-data body; returns (body, content type)."""
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in fields]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                 'Content-Type: audio/wav\r\n\r\n'.encode())
    parts += [audio, f'\r\n--{boundary}--\r\n'.encode()]
    return b''.join(parts), f'multipart/form-data; boundary={boundary}'


def audio_16k(path: str) -> bytes:
    """The file's sound as 16 kHz mono WAV bytes (ffmpeg)."""
    with tempfile.NamedTemporaryFile(suffix='.wav') as tmp:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', path, '-vn', '-ac', '1', '-ar', '16000', tmp.name],
                       check=True)
        return open(tmp.name, 'rb').read()


def ask_server(path: str, opts: dict) -> dict:
    """verbose_json of the AI server's transcription of `path`."""
    body, kind = multipart(form_fields(opts), os.path.basename(path) + '.wav', audio_16k(path))
    req = urllib.request.Request(f'{server_url()}/v1/audio/transcriptions', data=body,
                                 headers={'Content-Type': kind})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        sys.exit(f'AI server transcription failed ({err.code}) for {path}: {err.read().decode()[:300]}')
    except urllib.error.URLError as err:
        sys.exit(f'AI server not reachable at {server_url()}: {err.reason}')


def rows_of(reply: dict) -> list[dict]:
    """Server segments -> this tool's JSON rows (times to 0.01 s)."""
    return [{'start': round(s['start'], 2), 'end': round(s['end'], 2), 'text': s['text'].strip(),
             'no_speech': round(s.get('no_speech_prob', 0.0), 3),
             'words': [{'start': round(w['start'], 2), 'end': round(w['end'], 2), 'word': w['word']}
                       for w in s.get('words', [])]} for s in reply.get('segments', [])]


def main(argv):
    opts = {'--language': 'ja', '--model': 'whisper-large-v3', '--prompt': '', '--suffix': ''}
    pos = []
    i = 1
    while i < len(argv):
        if argv[i] in opts:
            opts[argv[i]] = argv[i + 1]
            i += 2
        else:
            pos.append(argv[i])
            i += 1
    if len(pos) < 2:
        print(__doc__)
        return 2
    out = pos[0]
    os.makedirs(out, exist_ok=True)
    for path in pos[1:]:
        reply = ask_server(path, opts)
        rows = rows_of(reply)
        name = os.path.splitext(os.path.basename(path))[0]
        dest = os.path.join(out, '{}.{}.json'.format(name, opts['--suffix'] or opts['--language']))
        with open(dest, 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
        print('{}: {:d} segments, {:.0f} s -> {}'.format(name, len(rows), reply.get('duration', 0), dest))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
