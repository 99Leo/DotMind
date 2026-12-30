import json
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
import setup as backend_setup


class BackendSetupTests(unittest.TestCase):
    def test_setup_creates_local_venv_and_installs_with_saved_proxy(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            backend = root / 'backend'
            backend.mkdir()
            venv = backend / '.venv'
            python = venv / ('Scripts/python.exe' if backend_setup.os.name == 'nt' else 'bin/python')
            workspace = root / 'draft' / '.workspace.json'
            workspace.parent.mkdir()
            workspace.write_text(json.dumps({'downloadProxy': {'enabled': True, 'httpProxy': '7890', 'httpsProxy': ''}}), encoding='utf-8')
            def command(args, **kwargs):
                if args[1:3] == ['-m', 'venv']:
                    python.parent.mkdir(parents=True)
                    python.touch()
                return SimpleNamespace(returncode=0)
            with patch.object(backend_setup, 'BACKEND', backend), patch.object(backend_setup, 'VENV', venv), \
                 patch.object(backend_setup, 'PYTHON', python), \
                 patch.object(backend_setup, 'detect_download_source', return_value={'mode': 'mirror'}) as detector, \
                 patch.object(backend_setup.subprocess, 'run', side_effect=command) as runner:
                backend_setup.setup()
            self.assertEqual(runner.call_count, 2)
            self.assertEqual(runner.call_args.args[0][0], str(python))
            self.assertIn(str(backend / 'requirements.txt'), runner.call_args.args[0])
            self.assertEqual(runner.call_args.kwargs['env']['HTTPS_PROXY'], 'http://127.0.0.1:7890')
            self.assertEqual(detector.call_args.args[0]['HTTPS_PROXY'], 'http://127.0.0.1:7890')
            self.assertEqual(runner.call_args.kwargs['env']['PIP_INDEX_URL'], backend_setup.apply_pip_source({}, 'mirror')['PIP_INDEX_URL'])
            self.assertNotIn('PYTHONPATH', runner.call_args.kwargs['env'])

    def test_proxy_uses_only_draft_settings(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(backend_setup.os.environ, {}, clear=True):
            root = pathlib.Path(temporary)
            legacy = root / 'data' / 'workspace.json'
            current = root / 'draft' / '.workspace.json'
            self.assertNotIn('HTTPS_PROXY', backend_setup.install_environment(root))
            legacy.parent.mkdir()
            legacy.write_text(json.dumps({'downloadProxy': {'enabled': True, 'httpProxy': '8888', 'httpsProxy': ''}}), encoding='utf-8')
            self.assertNotIn('HTTPS_PROXY', backend_setup.install_environment(root))
            current.parent.mkdir()
            current.write_text('{}', encoding='utf-8')
            self.assertNotIn('HTTPS_PROXY', backend_setup.install_environment(root))
            current.write_text('{broken', encoding='utf-8')
            with patch('builtins.print') as warning:
                self.assertNotIn('HTTPS_PROXY', backend_setup.install_environment(root))
            self.assertIn(str(current), warning.call_args.args[0])
            current.write_text('{"downloadProxy":{}}', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, r'\.workspace\.json'):
                backend_setup.install_environment(root)

    def test_setup_preserves_an_incomplete_existing_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            venv = pathlib.Path(temporary) / '.venv'
            venv.mkdir()
            protected = venv / 'do-not-delete'
            protected.write_text('test', encoding='utf-8')
            with patch.object(backend_setup, 'VENV', venv), patch.object(backend_setup, 'PYTHON', venv / 'missing-python'), \
                 patch.object(backend_setup.subprocess, 'run') as runner, self.assertRaises(RuntimeError):
                backend_setup.setup()
            self.assertEqual(protected.read_text(encoding='utf-8'), 'test')
            runner.assert_not_called()


if __name__ == '__main__':
    unittest.main()
