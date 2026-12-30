import pathlib
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
import download_sources as sources


class DownloadSourceTests(unittest.TestCase):
    def test_connectivity_source_matrix(self):
        self.assertEqual(sources.source_for_connectivity(True, True), 'official')
        self.assertEqual(sources.source_for_connectivity(True, False), 'official')
        self.assertEqual(sources.source_for_connectivity(False, True), 'mirror')
        self.assertEqual(sources.source_for_connectivity(False, False), 'offline')

    def test_probe_uses_both_sites_and_passes_proxy_to_isolated_process(self):
        env = {'HTTPS_PROXY': 'http://127.0.0.1:7890', 'NO_PROXY': ''}
        response = SimpleNamespace(stdout='{"google": false, "baidu": true}')
        with patch.object(sources.subprocess, 'run', return_value=response) as child:
            result = sources.detect_download_source(env)
        self.assertEqual(result['mode'], 'mirror')
        self.assertEqual(child.call_args.kwargs['env'], env)
        self.assertIn('--probe', child.call_args.args[0])
        with patch.object(sources, '_probe', side_effect=lambda url, google=False: google) as probe:
            result = sources._check_connectivity()
        self.assertEqual(result, {'google': True, 'baidu': False})
        self.assertEqual(probe.call_count, 2)

    def test_failed_probe_stops_downloads(self):
        with patch.object(sources.subprocess, 'run', side_effect=subprocess.TimeoutExpired('probe', 15)):
            self.assertEqual(sources.detect_download_source({})['mode'], 'offline')
        with patch.object(sources.subprocess, 'run', return_value=SimpleNamespace(stdout='invalid')):
            self.assertEqual(sources.detect_download_source({})['mode'], 'offline')

    def test_pip_source_does_not_mutate_original_environment(self):
        env = {'PIP_INDEX_URL': 'https://example.invalid/simple', 'PIP_EXTRA_INDEX_URL': 'https://extra.invalid'}
        official = sources.apply_pip_source(env, 'official')
        mirror = sources.apply_pip_source(env, 'mirror')
        self.assertEqual(official, env)
        self.assertEqual(mirror['PIP_INDEX_URL'], sources.TUNA_PYPI)
        self.assertNotIn('PIP_EXTRA_INDEX_URL', mirror)
        self.assertIn('PIP_EXTRA_INDEX_URL', env)


if __name__ == '__main__':
    unittest.main()
