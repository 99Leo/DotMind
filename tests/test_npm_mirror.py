"""Verify npm rewrites locked npmjs tarballs to the selected registry."""

import base64
import hashlib
import http.server
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import threading
import unittest


ROOT = Path(__file__).resolve().parents[1]
NODE = ROOT / 'tools-local/node-v22.22.3/node.exe'
if not NODE.is_file():
    NODE = ROOT / 'tools-local/nvm-1.2.2/v22.22.3/node.exe'
NPM = NODE.parent / 'node_modules/npm/bin/npm-cli.js'


@unittest.skipUnless(NODE.is_file() and NPM.is_file(), 'Project-local Windows npm is not installed')
class NpmMirrorTests(unittest.TestCase):
    def test_lockfile_tarball_is_fetched_from_selected_mirror(self):
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode='w:gz') as tar:
            contents = b'{"name":"spark-fixture","version":"1.0.0"}'
            entry = tarfile.TarInfo('package/package.json')
            entry.size = len(contents)
            tar.addfile(entry, io.BytesIO(contents))
        payload = archive.getvalue()
        integrity = 'sha512-' + base64.b64encode(hashlib.sha512(payload).digest()).decode('ascii')
        requested = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                requested.append(self.path)
                if self.path != '/spark-fixture/-/spark-fixture-1.0.0.tgz':
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                package = {'name': 'mirror-check', 'version': '1.0.0', 'dependencies': {'spark-fixture': '1.0.0'}}
                lock = {'name': 'mirror-check', 'version': '1.0.0', 'lockfileVersion': 3,
                        'packages': {'': package, 'node_modules/spark-fixture': {
                            'version': '1.0.0', 'resolved': 'https://registry.npmjs.org/spark-fixture/-/spark-fixture-1.0.0.tgz',
                            'integrity': integrity}}}
                (directory / 'package.json').write_text(json.dumps(package), encoding='utf-8')
                (directory / 'package-lock.json').write_text(json.dumps(lock), encoding='utf-8')
                env = dict(os.environ)
                for key in list(env):
                    if key.lower().endswith('_proxy'):
                        env.pop(key)
                env['npm_config_cache'] = str(directory / 'cache')
                registry = f'http://127.0.0.1:{server.server_port}/'
                result = subprocess.run([str(NODE), str(NPM), 'ci', '--no-audit', '--no-fund', '--ignore-scripts',
                                         '--registry=' + registry, '--replace-registry-host=npmjs',
                                         '--fetch-retries=0', '--fetch-timeout=5000'],
                                        cwd=directory, env=env, capture_output=True, text=True, timeout=20)
                if result.returncode and not requested and 'connect EACCES 127.0.0.1' in result.stderr:
                    self.skipTest('Local network access is restricted in this environment')
                self.assertEqual(result.returncode, 0, f'{result.stderr}\nLocal requests: {requested}')
                self.assertIn('/spark-fixture/-/spark-fixture-1.0.0.tgz', requested)
                self.assertTrue((directory / 'node_modules/spark-fixture/package.json').is_file())
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
