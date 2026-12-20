"""psp/transcribe.py against a fake AI server: the request it sends and the JSON rows it writes.
No Whisper model runs; ffmpeg makes a second of silence as the input."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import transcribe

REPLY = {'language': 'pt', 'duration': 1.0, 'segments': [
    {'start': 0.123, 'end': 0.987, 'text': ' Adeus, Shiryu! ', 'no_speech_prob': 0.01234,
     'words': [{'start': 0.123, 'end': 0.456, 'word': ' Adeus,'}]}]}


class FakeServer:
    """llama-swap stand-in: records each POST and answers REPLY."""

    def __init__(self):
        self.requests = []
        seen = self.requests

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                seen.append((self.path, self.rfile.read(int(self.headers['Content-Length']))))
                body = json.dumps(REPLY).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.httpd.server_port}'


@unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg')
class TranscribeTest(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        self.addCleanup(self.server.httpd.shutdown)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.clip = os.path.join(self.tmp, 'voz.ogg')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=22050:cl=mono', '-t', '1',
                        self.clip], check=True)

    def run_tool(self, *extra):
        with mock.patch.dict(os.environ, {'AI_SERVER_URL': self.server.url}), mock.patch('sys.stdout'):
            return transcribe.main(['transcribe.py', os.path.join(self.tmp, 'out'), self.clip, *extra])

    def test_writes_rows_with_words(self):
        self.assertEqual(self.run_tool('--language', 'pt'), 0)
        with open(os.path.join(self.tmp, 'out', 'voz.pt.json')) as f:
            rows = json.load(f)
        self.assertEqual(rows, [{'start': 0.12, 'end': 0.99, 'text': 'Adeus, Shiryu!', 'no_speech': 0.012,
                                 'words': [{'start': 0.12, 'end': 0.46, 'word': ' Adeus,'}]}])

    def test_request_carries_the_recogniser_settings_and_16k_audio(self):
        self.run_tool('--language', 'pt', '--prompt', 'Seiya, Shiryu', '--suffix', 'pass2')
        path, body = self.server.requests[0]
        self.assertEqual(path, '/v1/audio/transcriptions')
        for field in (b'name="language"\r\n\r\npt', b'name="vad_min_silence_ms"\r\n\r\n400',
                      b'name="prompt"\r\n\r\nSeiya, Shiryu', b'name="timestamp_granularities[]"\r\n\r\nword'):
            self.assertIn(field, body)
        self.assertIn(b'filename="voz.ogg.wav"', body)
        self.assertIn(b'RIFF', body)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'out', 'voz.pass2.json')))

    def test_missing_server_address_exits_with_the_variable_name(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(SystemExit) as err:
            transcribe.server_url()
        self.assertIn('AI_SERVER_URL', str(err.exception))


if __name__ == '__main__':
    unittest.main()
