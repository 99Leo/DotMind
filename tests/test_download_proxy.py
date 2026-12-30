import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
from download_proxy import normalize_proxy_address, validate_download_proxy
from local_models import LocalModelManager


class DownloadProxyTests(unittest.TestCase):
    def test_normalizes_addresses_and_rejects_credentials_or_unsupported_protocols(self):
        self.assertEqual(normalize_proxy_address('7890'), 'http://127.0.0.1:7890')
        self.assertEqual(normalize_proxy_address(' [::1]:80 '), 'http://[::1]:80')
        self.assertEqual(normalize_proxy_address('https://proxy.example:443/'), 'https://proxy.example:443')
        for address in ('127.0.0.1:0', 'localhost', 'localhost:65536', 'socks5://localhost:7890',
                        'http://user:secret@localhost:7890', 'http://@localhost:7890', 'http://user%40localhost:7890', 'http://%65xample.com:7890',
                        'http://localhost:7890/path', 'http://localhost:7890?token=secret', '127.0.0.1:7890\\foo'):
            with self.subTest(address=address), self.assertRaises(ValueError):
                normalize_proxy_address(address)
        with self.assertRaises(ValueError):
            validate_download_proxy({'enabled': True, 'httpProxy': '', 'httpsProxy': ''})

    def test_download_child_receives_proxy_without_changing_global_or_inference_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = LocalModelManager(directory)
            manager._download_proxy = validate_download_proxy({'enabled': True, 'httpProxy': '7890', 'httpsProxy': 'localhost:7891'})
            ambient = {'HTTP_PROXY': 'http://inherited:1', 'HTTPS_PROXY': 'http://inherited:2',
                       'NO_PROXY': '*', 'PIP_PROXY': 'http://inherited:3'}
            with patch.dict(os.environ, ambient, clear=True):
                download_env = manager._environment(for_download=True)
                self.assertEqual(download_env['HTTP_PROXY'], 'http://127.0.0.1:7890')
                self.assertEqual(download_env['HTTPS_PROXY'], 'http://localhost:7891')
                self.assertEqual(download_env['NO_PROXY'], '')
                self.assertNotIn('PIP_PROXY', download_env)
                self.assertEqual(manager._environment()['HTTPS_PROXY'], 'http://inherited:2')
                self.assertEqual(os.environ['NO_PROXY'], '*')
                with patch.dict(os.environ, download_env, clear=True):
                    session = requests.Session()
                    for scheme, expected in [('http', 'http://127.0.0.1:7890'), ('https', 'http://localhost:7891')]:
                        target = f'{scheme}://download.example.invalid/model'
                        settings = session.merge_environment_settings(target, {}, None, None, None)
                        self.assertEqual(requests.utils.select_proxy(target, settings['proxies']), expected)
                process = SimpleNamespace(stdout=io.StringIO(''), wait=lambda **kwargs: 0)
                with patch('local_models.subprocess.Popen', return_value=process) as popen:
                    manager._run_pip([sys.executable, '-m', 'pip', 'install', 'fixture'], 10)
                self.assertEqual(popen.call_args.kwargs['env']['HTTPS_PROXY'], 'http://localhost:7891')
            manager._download_proxy = validate_download_proxy({'enabled': True, 'httpProxy': '', 'httpsProxy': '7892'})
            self.assertEqual(manager._environment(for_download=True)['HTTP_PROXY'], 'http://127.0.0.1:7892')
            manager._download_proxy = validate_download_proxy({'enabled': False, 'httpProxy': '7890', 'httpsProxy': ''})
            with patch.dict(os.environ, {'HTTPS_PROXY': 'http://system:8080'}, clear=True):
                self.assertEqual(manager._environment(for_download=True)['HTTPS_PROXY'], 'http://system:8080')

    def test_child_http_and_https_requests_route_to_correct_proxy(self):
        # Exercise the real urllib proxy and CONNECT logic with sockets replaced by in-memory responses.
        with tempfile.TemporaryDirectory() as directory:
            manager = LocalModelManager(directory)
            manager._download_proxy = validate_download_proxy({'enabled': True, 'httpProxy': '7890', 'httpsProxy': '7891'})
            code = """
import io, socket, ssl, urllib.request
from unittest.mock import patch
connections, requests = [], []
class FakeSocket:
    def setsockopt(self, *args): pass
    def sendall(self, data): requests.append(data.decode('latin-1'))
    def makefile(self, *args, **kwargs):
        return io.BytesIO(b'HTTP/1.1 200 OK\\r\\nContent-Length: 2\\r\\n\\r\\nok')
    def close(self): pass
def connect(address, *args, **kwargs):
    connections.append(address)
    return FakeSocket()
with patch('socket.create_connection', connect), patch.object(ssl.SSLContext, 'wrap_socket', lambda self, sock, **kwargs: sock):
    assert urllib.request.urlopen('http://127.0.0.1:9/test', timeout=3).read() == b'ok'
    assert urllib.request.urlopen('https://127.0.0.1:9/test', timeout=3).read() == b'ok'
assert connections == [('127.0.0.1', 7890), ('127.0.0.1', 7891)], connections
assert any('GET http://127.0.0.1:9/test' in request for request in requests), requests
assert any('CONNECT 127.0.0.1:9' in request for request in requests), requests
"""
            result = subprocess.run([sys.executable, '-c', code], env=manager._environment(for_download=True),
                                    capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
