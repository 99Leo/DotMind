import json
import io
import os
import pathlib
import shutil
import stat
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
import local_models
import local_model_worker
from download_progress import DownloadProgress, observe_hub_downloads, safe_model_filename
import server
from local_models import detect_hardware as detect_real_hardware


class ImmediateThread:
    def __init__(self, target, args, daemon):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class LocalModelTests(unittest.TestCase):
    def setUp(self):
        self.env_patch = patch.dict(os.environ, {'SPARK_MIND_PROJECT_RUNTIME': '0'})
        self.env_patch.start()
        self.temp = tempfile.TemporaryDirectory()
        self.directory = pathlib.Path(self.temp.name) / 'models'
        self.manager = local_models.LocalModelManager(self.directory)
        self.original_manager = server.app.config['LOCAL_MODEL_MANAGER']
        server.app.config['LOCAL_MODEL_MANAGER'] = self.manager
        server.app.testing = True
        self.client = server.app.test_client()
        self.hardware = {'gpus': [{'name': 'NVIDIA Test GPU', 'vendor': 'NVIDIA', 'memoryMb': 6144, 'driver': '610.60'}],
                         'runtime': 'cu128', 'supportedPython': True, 'pythonVersion': '3.12.7'}
        self.hardware_patch = patch('local_models.detect_hardware', return_value=self.hardware)
        self.hardware_patch.start()
        self.source_patch = patch('local_models.detect_download_source', return_value={'mode': 'official', 'google': True, 'baidu': True})
        self.source_detector = self.source_patch.start()

    def tearDown(self):
        self.hardware_patch.stop()
        self.source_patch.stop()
        server.app.config['LOCAL_MODEL_MANAGER'] = self.original_manager
        self.temp.cleanup()
        self.env_patch.stop()

    def fake_runtime(self, flavor, force=False):
        python = self.manager._python()
        python.parent.mkdir(parents=True, exist_ok=True)
        python.touch()
        marker = {'version': local_models.RUNTIME_VERSION, 'flavor': flavor, 'python': list(sys.version_info[:2])}
        (self.manager.runtime / '.spark-mind-runtime.json').write_text(json.dumps(marker), encoding='utf-8')

    def fake_download(self, command, **kwargs):
        target = pathlib.Path(command[4])
        for name in ('config.json', 'generation_config.json', 'tokenizer_config.json', 'tokenizer.json'):
            (target / name).write_text('{}', encoding='utf-8')
        (target / 'chat_template.jinja').write_text('{{ messages }}', encoding='utf-8')
        weight = 'model.safetensors'
        if target.name.startswith('minicpm5-'):
            weight = 'model-00000-of-00001.safetensors'
            (target / 'model.safetensors.index.json').write_text(json.dumps({'weight_map': {'layer': weight}}))
        (target / weight).write_bytes(b'test weights')
        return SimpleNamespace(returncode=0, stderr='')

    def test_catalog_supports_both_architectures_and_verifies_each_required_file(self):
        expected = {'minicpm5-1b': 'openbmb/MiniCPM5-1B', 'minicpm5-2b': 'openbmb/MiniCPM5-2B',
                    'lfm2.5-350m': 'LiquidAI/LFM2.5-350M', 'lfm2.5-1.2b-instruct': 'LiquidAI/LFM2.5-1.2B-Instruct'}
        catalog = self.client.get('/api/local-models').json['models']
        self.assertEqual({item['id']: item['repo'] for item in catalog}, expected)
        self.assertEqual(catalog[0]['id'], 'minicpm5-1b')
        for model, repo in expected.items():
            with self.subTest(model=model):
                folder = self.manager._weight_path(model)
                folder.mkdir(parents=True)
                self.fake_download(['', '', '', repo, str(folder)])
                (folder / '.spark-mind-model.json').write_text(json.dumps({'modelId': model, 'repo': repo}))
                self.assertTrue(self.manager._model_ready(model))
                for file in list(folder.iterdir()):
                    data = file.read_bytes()
                    file.unlink()
                    self.assertFalse(self.manager._model_ready(model), file.name)
                    file.write_bytes(data)
                self.manager.delete_model(model)
                self.assertFalse(folder.exists())

    def test_index_rejects_missing_or_external_shards(self):
        model = 'minicpm5-1b'
        directory = self.manager._weight_path(model)
        directory.mkdir(parents=True)
        self.fake_download(['', '', '', '', str(directory)])
        marker = {'modelId': model, 'repo': local_models.MODELS[model]['repo']}
        (directory / '.spark-mind-model.json').write_text(json.dumps(marker))
        unrelated = directory.parent / 'model.safetensors'
        unrelated.write_bytes(b'keep')
        index = directory / 'model.safetensors.index.json'
        for mapping in ({}, {'layer': '../model.safetensors'}, {'a': 'model-00000-of-00001.safetensors',
                                                               'b': 'model-00001-of-00002.safetensors'}):
            index.write_text(json.dumps({'weight_map': mapping}))
            self.assertFalse(self.manager._model_ready(model))
        self.manager.delete_model(model)
        self.assertEqual(unrelated.read_bytes(), b'keep')

    def test_sampling_uses_each_family_settings_and_leaves_stop_tokens_to_model(self):
        options = local_model_worker.sampling_options
        self.assertEqual(options('llama', 'minicpm5-1b'), {'temperature': 0.7, 'top_p': 0.95})
        self.assertEqual(options('llama', 'minicpm5-2b'), {'temperature': 1.0, 'top_p': 0.95})
        self.assertEqual(options('lfm2', 'lfm2.5-350m'), {'temperature': 0.1, 'top_k': 50, 'repetition_penalty': 1.05})

    def test_local_list_retries_only_sparse_samples_and_keeps_the_better_result(self):
        full = '1. 确定主题\n2. 邀请成员\n3. 预订场地\n4. 准备书籍'
        sparse = '场地：预订活动室'
        for first, second, expected in [(sparse, full, full), (sparse, '空', sparse), (full, '', full)]:
            generate = Mock(side_effect=[first, second])
            self.assertEqual(local_model_worker.generate_branches(generate, {'temperature': 0.7}), expected)
            self.assertEqual(generate.call_count, 1 if first == full else 2)
            self.assertTrue(generate.call_args_list[0].kwargs['do_sample'])
            if generate.call_count == 2:
                self.assertFalse(generate.call_args.kwargs['do_sample'])

    def test_status_checks_each_model_once_and_requires_runtime_for_inference(self):
        for runtime_ready in (False, True):
            with self.subTest(runtime_ready=runtime_ready), \
                 patch.object(self.manager, '_runtime_ready', return_value=runtime_ready), \
                 patch.object(self.manager, '_model_ready', side_effect=lambda key: key == 'lfm2.5-350m') as check:
                models = self.manager.status()['models']
                self.assertCountEqual([call.args[0] for call in check.call_args_list], local_models.MODELS)
                for model in models:
                    self.assertEqual(model['downloaded'], model['id'] == 'lfm2.5-350m')
                    self.assertEqual(model['ready'], runtime_ready and model['downloaded'])

    def test_catalog_and_one_click_deploy_use_only_curated_project_paths(self):
        initial = self.client.get('/api/local-models')
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json['hardware']['gpus'][0]['memoryMb'], 6144)
        self.assertTrue(any(model['id'] == 'minicpm5-2b' for model in initial.json['models']))
        with patch('local_models.threading.Thread', ImmediateThread), \
             patch.object(self.manager, '_prepare_runtime', side_effect=self.fake_runtime), \
             patch('local_models._command', side_effect=self.fake_download) as command:
            response = self.client.post('/api/local-models/deploy', json={'modelId': 'minicpm5-2b'})
        self.assertEqual(response.status_code, 202)
        status = self.client.get('/api/local-models').json
        self.assertEqual(status['deployment']['status'], 'ready')
        self.assertTrue(next(model for model in status['models'] if model['id'] == 'minicpm5-2b')['ready'])
        self.assertEqual(command.call_args.args[0][3], 'openbmb/MiniCPM5-2B')
        self.assertEqual(pathlib.Path(command.call_args.args[0][4]), self.directory / 'weights' / 'minicpm5-2b')
        self.assertEqual(self.client.post('/api/local-models/deploy', json={'modelId': '../../outside'}).status_code, 400)
        self.assertEqual(self.client.post('/api/local-models/deploy', json={'modelId': 'minicpm5-2b', 'url': 'https://example.com'}).status_code, 400)
        with patch('local_models.threading.Thread', ImmediateThread), \
             patch.object(self.manager, '_prepare_runtime', side_effect=self.fake_runtime) as prepare, \
             patch('local_models._command', side_effect=self.fake_download) as command:
            self.assertEqual(self.client.post('/api/local-models/deploy', json={'modelId': 'minicpm5-2b', 'force': True}).status_code, 202)
            self.assertEqual(prepare.call_args.args, ('cu128', True))
            self.assertEqual(command.call_args.args[0][-1], '--force')

    def test_failed_download_is_not_marked_ready_and_busy_is_reported(self):
        with patch('local_models.threading.Thread', ImmediateThread), \
             patch.object(self.manager, '_prepare_runtime', side_effect=self.fake_runtime), \
             patch('local_models._command', return_value=SimpleNamespace(returncode=1, stderr='provider failure')):
            self.assertEqual(self.client.post('/api/local-models/deploy', json={'modelId': 'lfm2.5-350m'}).status_code, 202)
        status = self.client.get('/api/local-models').json
        self.assertEqual(status['deployment']['status'], 'error')
        self.assertFalse(next(model for model in status['models'] if model['id'] == 'lfm2.5-350m')['ready'])
        self.manager._state['status'] = 'running'
        self.assertEqual(self.client.post('/api/local-models/deploy', json={'modelId': 'lfm2.5-350m'}).status_code, 409)

    def test_pause_and_resume_do_not_wait_for_gpu_detection(self):
        model = 'lfm2.5-350m'
        self.manager._state.update(status='running', modelId=model, startedAt=time.monotonic())
        probing, release, finished = threading.Event(), threading.Event(), threading.Event()

        def probe():
            probing.set()
            release.wait(3)
            finished.set()
            return self.hardware

        with patch('local_models.detect_hardware', side_effect=probe):
            scanner = threading.Thread(target=self.manager.hardware)
            scanner.start()
            try:
                self.assertTrue(probing.wait(2))
                self.manager.pause_deploy(model)
                self.assertEqual(self.manager._state['status'], 'paused')
                self.manager.resume_deploy(model)
                self.assertEqual(self.manager._state['status'], 'running')
                self.assertFalse(finished.is_set())
            finally:
                release.set()
                scanner.join(3)

    def test_pausing_inside_each_read_holds_the_chunk_until_resume(self):
        for installing in (True, False):
            with self.subTest(installing=installing):
                received, held, requested = bytearray(), [], []
                source = iter(b'abc')
                paused = True

                def checkpoint():
                    nonlocal paused
                    if paused:
                        # Observe what the consumer has written before allowing it to resume.
                        held.append(bytes(received))
                        paused = False

                def read_byte():
                    nonlocal paused
                    self.assertFalse(paused)
                    byte = next(source)
                    paused = True  # Control message arrives while the raw read is in flight.
                    return byte

                class Stream:
                    def readinto(self, buffer):
                        buffer[0] = read_byte()
                        return 1

                    def iter_raw(self, chunk_size=None):
                        requested.append(chunk_size)
                        for _ in range(3):
                            yield bytes([read_byte()])

                # Install the worker's hooks on private classes, never on the test runner's sockets.
                module = SimpleNamespace(SocketIO=Stream, Response=Stream)
                with patch.dict(sys.modules, {'socket': module, 'httpx': module}):
                    local_models._guard_download_reads(installing, checkpoint)
                stream = Stream()
                if installing:
                    buffer = bytearray(1)
                    for _ in range(3):
                        count = stream.readinto(buffer)
                        received.extend(buffer[:count])
                else:
                    for block in stream.iter_raw(chunk_size=10 * 1024 * 1024):
                        received.extend(block)
                    self.assertEqual(requested, [64 * 1024])
                self.assertEqual(held, [b'', b'', b'a', b'ab'])
                self.assertEqual(received, b'abc')

    def test_desktop_pause_and_resume_hold_real_installer_and_model_subprocess_reads(self):
        # Use a private pip stand-in and Hub worker. Both read a synthetic stream
        # in a real subprocess without connecting to a host or installing anything.
        fixture = self.directory.parent / "模拟运行目录"
        fixture.mkdir()
        for name in ("local_models.py", "model_catalog.py", "download_sources.py", "download_proxy.py"):
            shutil.copyfile(pathlib.Path(local_models.__file__).with_name(name), fixture / name)
        (fixture / 'httpx.py').write_text("""
import time
class Response:
    def iter_raw(self, chunk_size=None):
        while True:
            time.sleep(0.02)
            yield b'x'
""", encoding='utf-8')
        child = """
import socket, sys, time
from pathlib import Path
class Source:
    def recv_into(self, buffer):
        time.sleep(0.02)
        return 1
    def _decref_socketios(self): pass
pip = sys.argv[1] == 'install'
folder = Path(sys.argv[2 if pip else 3])
data = folder / ('component.whl' if pip else 'model.safetensors')
if pip:
    stream = socket.SocketIO(Source(), 'r')
else:
    import httpx
    chunks = httpx.Response().iter_raw(chunk_size=1)
with data.open('wb', buffering=0) as output:
    while not data.with_suffix('.done').exists():
        if pip:
            stream.readinto(bytearray(1))
        else:
            next(chunks)
        output.write(b'x')
if not pip:
    for file in ('config.json', 'generation_config.json', 'chat_template.jinja', 'tokenizer.json', 'tokenizer_config.json'):
        (folder / file).write_text('{}')
"""
        (fixture / 'pip.py').write_text(child, encoding='utf-8')
        (fixture / 'local_model_worker.py').write_text(child, encoding='utf-8')
        model = 'lfm2.5-350m'
        def prepare(flavor, force):
            self.manager._run_pip([sys.executable, '-m', 'pip', 'install', str(fixture)], 10)
            self.manager.runtime.mkdir(parents=True, exist_ok=True)
            marker = {'version': local_models.RUNTIME_VERSION, 'flavor': flavor, 'python': list(sys.version_info[:2])}
            (self.manager.runtime / '.spark-mind-runtime.json').write_text(json.dumps(marker))
        def wait_growth(path, size):
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                if path.exists() and path.stat().st_size > size:
                    return
                time.sleep(0.02)
            self.fail(str(self.manager._state))
        with patch.object(local_models, "__file__", str(fixture / "local_models.py")), \
             patch.object(self.manager, "_python", return_value=pathlib.Path(sys.executable)), \
             patch.object(self.manager, "_prepare_runtime", side_effect=prepare):
            self.manager.start_deploy(model)
            try:
                for path in (fixture / "component.whl", self.manager._weight_path(model) / "model.safetensors"):
                    wait_growth(path, 1)
                    self.manager.pause_deploy(model)
                    time.sleep(0.15)
                    held = path.stat().st_size
                    self.assertEqual(self.manager.status()["deployment"]["status"], "paused")
                    with self.assertRaises(local_models.LocalModelBusy):
                        self.manager.start_deploy("minicpm5-1b")
                    with self.assertRaises(local_models.LocalModelBusy):
                        self.manager.resume_deploy("minicpm5-1b")
                    time.sleep(0.15)
                    self.assertEqual(path.stat().st_size, held)
                    self.manager.resume_deploy(model)
                    wait_growth(path, held)
                    path.with_suffix('.done').touch()
                self.manager._thread.join(timeout=3)
                self.assertEqual(self.manager._state["status"], "ready", self.manager._state)
            finally:
                if self.manager._thread.is_alive():
                    if self.manager._state["status"] == "running":
                        self.manager.pause_deploy(model)
                    self.manager.delete_model(model)

    def test_paused_deployment_can_be_removed_before_model_download(self):
        checking, finish = threading.Event(), threading.Event()
        def blocked_check(env):
            checking.set()
            finish.wait(3)
            return {"mode": "official"}
        model = 'lfm2.5-350m'
        with patch('local_models.detect_download_source', side_effect=blocked_check), \
             patch.object(self.manager, '_prepare_runtime') as prepare:
            self.manager.start_deploy(model)
            self.assertTrue(checking.wait(3))
            with self.assertRaises(local_models.LocalModelBusy):
                self.manager.delete_model(model)
            self.manager.pause_deploy(model)
            finish.set()
            self.manager.delete_model(model)
            self.assertFalse(self.manager._thread.is_alive())
            self.assertEqual(self.manager._state['status'], 'idle')
            prepare.assert_not_called()

    def test_delete_keeps_other_models_runtime_and_unrelated_files(self):
        self.fake_runtime('cpu')
        model = 'lfm2.5-350m'
        target = self.manager._weight_path(model)
        second = self.manager._weight_path('lfm2.5-1.2b-instruct')
        cache = target / '.cache' / 'huggingface' / 'download'
        cache.mkdir(parents=True)
        second.mkdir()
        (cache / 'model.safetensors.incomplete').write_bytes(b'partial')
        (cache / ('a' * 27 + '=.' + 'b' * 64 + '.incomplete')).write_bytes(b'partial')
        (cache.parent / 'CACHEDIR.TAG').write_bytes(b'# This file is a cache directory tag created by huggingface_hub.')
        (target / 'notes.txt').write_bytes(b'notes')
        (second / 'model.safetensors').write_bytes(b'other')
        def current():
            return next(entry for entry in self.manager.status()['models'] if entry['id'] == model)
        self.assertTrue(current()['hasFiles'])
        self.assertFalse(current()['ready'])
        self.fake_download(['', '', '', '', str(target)])
        (target / '.spark-mind-model.json').write_text(json.dumps({"modelId": model, "repo": local_models.MODELS[model]["repo"]}))
        self.assertTrue(current()['ready'])
        (target / 'model.safetensors').write_bytes(b'')
        self.assertFalse(current()['ready'])
        for invalid in ('..', '../weights', 'lfm2.5-350m/..', '', None, []):
            with self.assertRaises(local_models.LocalModelError):
                self.manager.delete_model(invalid)
        with self.manager._work_lock, self.assertRaises(local_models.LocalModelBusy):
            self.manager.delete_model(model)
        self.manager.delete_model(model)
        self.assertFalse(current()['hasFiles'])
        self.assertEqual(list(target.iterdir()), [target / 'notes.txt'])
        self.assertEqual((second / 'model.safetensors').read_bytes(), b'other')
        self.assertTrue(self.manager._runtime_ready())

    def test_model_delete_rejects_linked_parents_and_files_before_removing_anything(self):
        model = 'lfm2.5-350m'
        folder = self.manager._weight_path(model)
        folder.mkdir(parents=True)
        self.fake_download(['', '', '', '', str(folder)])
        weight = folder / 'model.safetensors'
        lstat = pathlib.Path.lstat
        for target, mode, links, attributes in [
            (self.directory, stat.S_IFLNK, 1, 0),
            (folder.parent, stat.S_IFDIR, 1, stat.FILE_ATTRIBUTE_REPARSE_POINT),
            (folder, stat.S_IFLNK, 1, 0),
            (weight, stat.S_IFREG, 2, 0),
        ]:
            linked = SimpleNamespace(st_mode=mode, st_nlink=links, st_file_attributes=attributes)
            with patch.object(pathlib.Path, 'lstat', lambda path: linked if path == target else lstat(path)):
                with self.assertRaises(local_models.LocalModelError):
                    self.manager.delete_model(model)
            self.assertTrue(weight.is_file())
            self.assertTrue((folder / 'config.json').is_file())

    def test_deployment_uses_submitted_proxy_for_runtime_and_model_download(self):
        runtime_env = {}
        def prepare(flavor, force=False):
            runtime_env.update(self.manager._environment(for_download=True))
            self.fake_runtime(flavor, force)
        payload = {'modelId': 'lfm2.5-350m', 'downloadProxy': {'enabled': True, 'httpProxy': '7890', 'httpsProxy': ''}}
        with patch('local_models.threading.Thread', ImmediateThread), \
             patch.object(self.manager, '_prepare_runtime', side_effect=prepare), \
             patch('local_models._command', side_effect=self.fake_download) as download:
            self.assertEqual(self.client.post('/api/local-models/deploy', json=payload).status_code, 202)
        self.assertEqual(runtime_env['HTTPS_PROXY'], 'http://127.0.0.1:7890')
        self.assertEqual(download.call_args.kwargs['env']['HTTPS_PROXY'], 'http://127.0.0.1:7890')
        self.assertEqual(self.client.get('/api/local-models').json['deployment']['status'], 'ready')
        payload['downloadProxy']['httpProxy'] = 'http://user:secret@localhost:7890'
        with patch('local_models._command') as command:
            response = self.client.post('/api/local-models/deploy', json=payload)
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('secret', response.get_data(as_text=True))
        command.assert_not_called()

    def test_mirror_deployment_uses_tuna_aliyun_and_hf_only_for_downloads(self):
        self.source_detector.return_value = {'mode': 'mirror', 'google': False, 'baidu': True}
        runtime_env = {}
        def prepare(flavor, force=False):
            runtime_env.update(self.manager._environment(for_download=True))
            self.fake_runtime(flavor, force)
        with patch('local_models.threading.Thread', ImmediateThread), \
             patch.object(self.manager, '_prepare_runtime', side_effect=prepare), \
             patch('local_models._command', side_effect=self.fake_download) as download:
            self.client.post('/api/local-models/deploy', json={'modelId': 'lfm2.5-350m'})
        model_env = download.call_args.kwargs['env']
        self.assertEqual(runtime_env['PIP_INDEX_URL'], local_models.apply_pip_source({}, 'mirror')['PIP_INDEX_URL'])
        self.assertEqual(model_env['HF_ENDPOINT'], 'https://hf-mirror.com')
        self.assertEqual(model_env['HF_HUB_DISABLE_XET'], '1')
        self.assertEqual(self.manager._environment().get('HF_ENDPOINT'), os.environ.get('HF_ENDPOINT'))
        self.assertIn('阿里云', self.manager.status()['deployment']['downloadSource'])

    def test_offline_deployment_fails_without_starting_installs(self):
        self.source_detector.return_value = {'mode': 'offline', 'google': False, 'baidu': False}
        with patch('local_models.threading.Thread', ImmediateThread), \
             patch.object(self.manager, '_prepare_runtime') as prepare, \
             patch('local_models._command') as download:
            self.client.post('/api/local-models/deploy', json={'modelId': 'lfm2.5-350m'})
        self.assertIn('谷歌和百度', self.manager.status()['deployment']['error'])
        prepare.assert_not_called()
        download.assert_not_called()

    def test_mirror_download_failure_suggests_checking_proxy(self):
        self.source_detector.return_value = {'mode': 'mirror', 'google': False, 'baidu': True}
        with patch('local_models.threading.Thread', ImmediateThread), \
             patch.object(self.manager, '_prepare_runtime', side_effect=self.fake_runtime), \
             patch('local_models._command', return_value=SimpleNamespace(returncode=1, stderr='provider failure')):
            self.client.post('/api/local-models/deploy', json={'modelId': 'lfm2.5-350m'})
        self.assertIn('代理出口', self.manager.status()['deployment']['error'])

    def test_ready_model_and_runtime_need_no_network(self):
        self.fake_runtime('cu128')
        target = self.manager._weight_path('lfm2.5-350m')
        target.mkdir(parents=True)
        self.fake_download(['', '', '', '', str(target)])
        (target / '.spark-mind-model.json').write_text(json.dumps({'modelId': 'lfm2.5-350m', 'repo': local_models.MODELS['lfm2.5-350m']['repo']}), encoding='utf-8')
        with patch('local_models.threading.Thread', ImmediateThread), patch('local_models._command') as download, \
             patch.object(self.manager, '_runtime_ready', wraps=self.manager._runtime_ready) as runtime_ready, \
             patch.object(self.manager, '_model_ready', wraps=self.manager._model_ready) as model_ready:
            self.client.post('/api/local-models/deploy', json={'modelId': 'lfm2.5-350m'})
            runtime_ready.assert_called_once_with('cu128', for_download=False)
        model_ready.assert_called_once_with('lfm2.5-350m')
        self.source_detector.assert_not_called()
        download.assert_not_called()
        self.assertEqual(self.manager.status()['deployment']['status'], 'ready')

    def test_deploy_switches_runtime_without_downloading_existing_weights(self):
        self.fake_runtime('cpu')
        with patch.object(self.manager, '_model_ready', return_value=True) as model_ready, \
             patch.object(self.manager, '_prepare_runtime', side_effect=self.fake_runtime) as prepare, \
             patch('local_models._command') as download:
            self.manager._deploy('lfm2.5-350m', 'cu128')
        self.source_detector.assert_called_once()
        model_ready.assert_called_once_with('lfm2.5-350m')
        prepare.assert_called_once_with('cu128', False)
        download.assert_not_called()
        self.assertTrue(self.manager._runtime_ready('cu128'))

    def test_missing_weights_are_verified_after_successful_worker_exit(self):
        self.fake_runtime('cu128')
        with patch.object(self.manager, '_prepare_runtime') as prepare, \
             patch('local_models._command', return_value=SimpleNamespace(returncode=0)) as download:
            self.manager._deploy('lfm2.5-350m', 'cu128')
        prepare.assert_not_called()
        download.assert_called_once()
        self.assertEqual(self.manager._state['status'], 'error')
        self.assertIn('模型文件不完整', self.manager._state['error'])

    def test_mirror_torch_keeps_selected_cuda_flavor(self):
        self.manager._download_mode = 'mirror'
        self.manager._python().parent.mkdir(parents=True, exist_ok=True)
        self.manager._python().touch()
        with patch.object(self.manager, '_runtime_python_version', return_value=list(sys.version_info[:2])), \
             patch.object(self.manager, '_install_command') as install:
            self.manager._prepare_runtime('cu128')
        torch = next(call.args[0] for call in install.call_args_list if 'torch==2.7.1+cu128' in call.args[0])
        self.assertIn('--find-links', torch)
        self.assertIn('https://mirrors.aliyun.com/pytorch-wheels/cu128/', torch)

    def test_local_inference_routes_to_isolated_worker_without_http_provider(self):
        self.fake_runtime('cu128')
        directory = self.manager._weight_path('minicpm5-2b')
        directory.mkdir(parents=True)
        self.fake_download(['', '', '', '', str(directory)])
        (directory / '.spark-mind-model.json').write_text(json.dumps({'modelId': 'minicpm5-2b', 'repo': local_models.MODELS['minicpm5-2b']['repo']}), encoding='utf-8')
        result = SimpleNamespace(returncode=0, stdout=json.dumps({'content': '[{"content":"新角度"}]', 'device': 'NVIDIA Test GPU'}), stderr='')
        body = {'config': {'provider': 'local', 'localModel': 'minicpm5-2b'}, 'topic': '产品', 'mode': 'ideas', 'context': '背景', 'instruction': ''}
        with patch('local_models._command', return_value=result) as command, patch('server.requests.post') as remote:
            response = self.client.post('/api/brainstorm', json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['suggestions'][0]['content'], '新角度')
        self.assertEqual(response.json['device'], 'NVIDIA Test GPU')
        remote.assert_not_called()
        args = command.call_args.args[0]
        self.assertEqual(args[2], 'infer')
        self.assertEqual(pathlib.Path(args[3]), directory)
        self.assertIn('产品', command.call_args.kwargs['input'])
        self.assertEqual(command.call_args.kwargs['env']['HF_HOME'], str(self.directory / '.cache'))

    def test_missing_model_and_untrusted_origin_do_not_start_inference(self):
        body = {'config': {'provider': 'local', 'localModel': 'lfm2.5-350m'}, 'topic': '产品', 'mode': 'ideas'}
        with patch('local_models._command') as command:
            self.assertEqual(self.client.post('/api/brainstorm', json=body).status_code, 502)
            self.assertEqual(self.client.post('/api/local-models/deploy', json={'modelId': 'lfm2.5-350m'}, headers={'Origin': 'https://example.com'}).status_code, 403)
            command.assert_not_called()

    def test_gpu_selection_uses_free_memory_and_falls_back_to_cpu(self):
        cuda = SimpleNamespace(is_available=lambda: True, device_count=lambda: 2,
                               mem_get_info=lambda index: ((2 if index == 0 else 5) * 1024 ** 3, 6 * 1024 ** 3))
        fake_torch = SimpleNamespace(cuda=cuda, backends=SimpleNamespace(mps=None))
        self.assertEqual(local_model_worker.select_device(fake_torch, 4096), 'cuda:1')
        self.assertEqual(local_model_worker.select_device(fake_torch, 6144), 'cpu')
        cuda.is_available = lambda: False
        fake_torch.backends.mps = SimpleNamespace(is_available=lambda: True)
        self.assertEqual(local_model_worker.select_device(fake_torch, 2048), 'mps')

    def test_long_local_prompt_keeps_system_instructions_and_latest_idea(self):
        class Tokenizer:
            def apply_chat_template(self, messages, tokenize, add_generation_prompt, enable_thinking):
                text = '<system>' + messages[0]['content'] + '</system>'
                if len(messages) > 1:
                    text += '<user>' + messages[1]['content'] + '</user>'
                return text + ('<assistant>' if add_generation_prompt else '')
            def __call__(self, text, add_special_tokens):
                return {'input_ids': list(map(ord, text))}
        messages = [{'role': 'system', 'content': '遵守规则'}, {'role': 'user', 'content': '背景' * 100 + '当前想法'}]
        tokens = local_model_worker.prompt_token_ids(Tokenizer(), messages, limit=64)
        output = ''.join(map(chr, tokens))
        self.assertEqual(len(tokens), 64)
        self.assertTrue(output.startswith('<system>遵守规则</system><user>'))
        self.assertTrue(output.endswith('当前想法</user><assistant>'))

    def test_hardware_detection_uses_nvidia_driver_and_reports_other_adapters(self):
        nvidia = SimpleNamespace(stdout='NVIDIA Test GPU, 6144, 610.60\n')
        with patch('local_models._command', return_value=nvidia) as command, \
             patch('local_models._windows_adapters', return_value=['NVIDIA Test GPU', 'Intel Graphics']), \
             patch('local_models.sys.platform', 'win32'):
            info = detect_real_hardware()
        command.assert_called_once()
        self.assertEqual(command.call_args.args[0][0], 'nvidia-smi')
        self.assertEqual(info['runtime'], 'cu128')
        self.assertEqual(info['gpus'][0]['memoryMb'], 6144)
        self.assertEqual(info['gpus'][1]['vendor'], 'Intel')

    def test_runtime_setup_uses_fixed_packages_and_reuses_successful_install(self):
        def install(command, timeout):
            if command[1:3] == ['-m', 'venv']:
                self.manager._python().parent.mkdir(parents=True, exist_ok=True)
                self.manager._python().touch()
        with patch.object(self.manager, '_install_command', side_effect=install) as runner, \
             patch('local_models._command', side_effect=self.fake_download) as download, \
             patch.object(self.manager, '_runtime_python_version', return_value=list(sys.version_info[:2])):
            self.manager._deploy('lfm2.5-350m', 'cu128')
            commands = [call.args[0] for call in runner.call_args_list]
            pip_update = next(index for index, command in enumerate(commands) if 'pip>=25.3,<27' in command)
            torch_install = next(index for index, command in enumerate(commands) if any(part.startswith('torch==') for part in command))
            self.assertLess(pip_update, torch_install)
            self.assertTrue(any('https://download.pytorch.org/whl/cu128' in command for command in commands))
            self.assertTrue(any('httpx[socks]' in command for command in commands))
            self.assertTrue(any('import socksio' in command[-1] for command in commands))
            self.assertFalse(any(any(arg.startswith('hf-xet') for arg in command) for command in commands))
            self.assertEqual(download.call_args.kwargs['env']['HF_HUB_DISABLE_XET'], '1')
            self.assertTrue(self.manager._runtime_ready())
            runner.reset_mock()
            self.manager._deploy('lfm2.5-350m', 'cu128')
            runner.assert_not_called()
            download.assert_called_once()
            self.assertEqual(self.manager._state['status'], 'ready')

    def test_socks_upgrade_is_needed_for_new_downloads_but_not_existing_offline_models(self):
        self.fake_runtime('cu128')
        marker = self.manager.runtime / '.spark-mind-runtime.json'
        old = json.loads(marker.read_text(encoding='utf-8'))
        old['version'] = local_models.INFERENCE_VERSION
        marker.write_text(json.dumps(old), encoding='utf-8')
        self.assertTrue(self.manager._runtime_ready())
        self.assertFalse(self.manager._runtime_ready('cu128', for_download=True))
        with patch.object(self.manager, '_model_ready', return_value=True), \
             patch.object(self.manager, '_prepare_runtime') as prepare:
            self.manager._deploy('minicpm5-1b', 'cu128')
            self.source_detector.assert_not_called()
            prepare.assert_not_called()
        with patch.dict(os.environ, {'ALL_PROXY': 'socks5://127.0.0.1:1234'}), \
             patch.object(self.manager, '_prepare_runtime', side_effect=self.fake_runtime) as prepare, \
             patch('local_models._command', side_effect=self.fake_download) as download:
            self.manager._deploy('minicpm5-1b', 'cu128')
            prepare.assert_called_once_with('cu128', False)
            self.assertEqual(download.call_args.kwargs['env']['ALL_PROXY'], os.environ['ALL_PROXY'])
            self.assertTrue(self.manager._runtime_ready('cu128', for_download=True))
            self.assertEqual(self.manager.status()['deployment']['status'], 'ready')

    def test_existing_model_runtime_is_reused_after_backend_python_changes(self):
        python = self.manager._python()
        python.parent.mkdir(parents=True, exist_ok=True)
        python.touch()
        with patch.object(self.manager, '_runtime_python_version', return_value=[3, 10]), \
             patch.object(self.manager, '_install_command') as install:
            self.manager._prepare_runtime('cu128')
        commands = [call.args[0] for call in install.call_args_list]
        self.assertFalse(any(command[1:3] == ['-m', 'venv'] for command in commands))
        torch = next(command for command in commands if any(part.startswith('torch==') for part in command))
        self.assertIn('torch==2.7.1' if sys.platform == 'darwin' else 'torch==2.7.1+cu128', torch)
        self.assertNotIn('--force-reinstall', torch)
        packages = next(command for command in commands if any(part.startswith('transformers==') for part in command))
        self.assertIn('transformers==5.6.2', packages)
        self.assertIn('huggingface_hub==1.12.1', packages)
        marker = json.loads((self.manager.runtime / '.spark-mind-runtime.json').read_text(encoding='utf-8'))
        self.assertEqual(marker['python'], [3, 10])
        self.assertTrue(self.manager._runtime_ready())

    def test_project_runtime_preserves_an_environment_from_an_old_location(self):
        with patch.dict(os.environ, {'SPARK_MIND_PROJECT_RUNTIME': '1'}):
            manager = local_models.LocalModelManager(self.directory)
            manager.runtime.mkdir(parents=True)
            (manager.runtime / 'pyvenv.cfg').write_text('home = Z:/old-location/python\n', encoding='utf-8')
            (manager.runtime / 'preserve.txt').write_text('kept', encoding='utf-8')
            def install(command, timeout):
                if command[1:3] == ['-m', 'venv']:
                    manager._python().parent.mkdir(parents=True, exist_ok=True)
                    manager._python().touch()
                    (manager.runtime / 'pyvenv.cfg').write_text(f'home = {sys.base_prefix}\n', encoding='utf-8')
            with patch.object(manager, '_install_command', side_effect=install), \
                 patch.object(manager, '_runtime_python_version', return_value=list(sys.version_info[:2])):
                manager._prepare_runtime('cu128')
            backups = list(self.directory.glob('.runtime-project-backup-*'))
            self.assertEqual(len(backups), 1)
            self.assertEqual((backups[0] / 'preserve.txt').read_text(encoding='utf-8'), 'kept')
            self.assertTrue(manager._runtime_ready())

    def test_pip_failure_is_explained_without_exposing_credentials(self):
        output = ('WARNING: Retrying after ProxyError: could not connect to proxy\n'
                  'ERROR: No matching distribution found for torch\n')
        process = SimpleNamespace(stdout=io.StringIO(output), wait=lambda **kwargs: 1)
        self.manager._state['stage'] = '正在下载并安装 PyTorch'
        with patch('local_models.subprocess.Popen', return_value=process), self.assertRaises(local_models.LocalModelError) as caught:
            self.manager._run_pip(['python', '-m', 'pip', 'install', 'fixture'], 10)
        self.assertIn('代理', str(caught.exception))
        self.assertIn('PyTorch', str(caught.exception))
        detail = local_models.pip_failure_detail(['ERROR: Failed https://user:secret@example.com/file?token=abc password=hidden'])
        for sensitive in ('secret', 'token=abc', 'password=hidden'):
            self.assertNotIn(sensitive, detail)
        self.assertIn('[地址]', detail)
        self.assertIn('filelock', local_models.pip_failure_detail(['ERROR: No matching distribution found for filelock>=3.0']))
        self.assertIn('版本过旧', local_models.pip_failure_detail(['Discarding package: has inconsistent Name']))

    def test_pip_progress_reports_safe_filename_and_estimated_package_size(self):
        line = 'Downloading https://example.com/private/torch-2.7.1%2Bcpu.whl?token=secret (216.0 MB)'
        event = local_models.pip_progress_event(line)
        self.assertEqual(event['runtimeFile'], 'torch-2.7.1+cpu.whl')
        self.assertEqual(event['runtimeTotalBytes'], 216_000_000)
        self.assertNotIn('secret', json.dumps(event))
        self.assertEqual(local_models.pip_progress_event('Downloading torch.whl.metadata (2.3 kB)'), {})
        self.assertEqual(local_models.pip_progress_event('Downloading https://example.com/[secret].whl (1 MB)'), {})
        self.assertEqual(local_models.pip_progress_event('Installing collected packages: torch')['runtimeFile'], '')
        self.assertEqual(local_models.pip_progress_event('Collecting transformers')['runtimeFile'], '')

    def test_runtime_progress_is_visible_while_installer_is_running(self):
        temporary = self.directory / 'pip-test'
        temporary.mkdir(parents=True)
        self.manager._pip_temp = temporary
        self.manager._state = {'status': 'running', 'modelId': 'lfm2.5-350m', 'phase': 'runtime',
                               'stage': '正在下载', 'error': ''}
        release = temporary / 'release'
        child = (
            "import pathlib, sys, time\n"
            "root = pathlib.Path(sys.argv[1])\n"
            "wheel = root / 'pip-unpack-test' / 'torch.whl'\n"
            "wheel.parent.mkdir()\n"
            "wheel.write_bytes(b'x' * 80)\n"
            "print('Downloading torch.whl (100 B)', flush=True)\n"
            "while not (root / 'release').exists(): time.sleep(0.02)\n"
        )
        errors = []
        def run():
            try:
                self.manager._run_pip([sys.executable, '-u', '-c', child, str(temporary)], 10)
            except Exception as exc:
                errors.append(exc)
        runner = threading.Thread(target=run, daemon=True)
        runner.start()
        try:
            deadline = time.monotonic() + 5
            while self.manager._state.get('runtimeFile') != 'torch.whl' and time.monotonic() < deadline:
                time.sleep(0.02)
            status = self.manager.status()['deployment']
            self.assertTrue(runner.is_alive())
            self.assertEqual(status['scope'], 'runtime-file')
            self.assertEqual(status['downloadedBytes'], 80)
            self.assertEqual(status['totalBytes'], 100)
        finally:
            release.touch()
            runner.join(timeout=5)
        self.assertFalse(runner.is_alive())
        self.assertEqual(errors, [])

    def test_status_tracks_current_runtime_package_without_counting_old_jobs(self):
        temporary = self.directory / 'pip-test'
        temporary.mkdir(parents=True)
        wheel = temporary / 'pip-unpack-test' / 'torch.whl'
        wheel.parent.mkdir()
        wheel.write_bytes(b'x' * 40)
        self.manager._pip_temp = temporary
        self.manager._state = {'status': 'running', 'modelId': 'lfm2.5-350m', 'phase': 'runtime', 'stage': '正在下载',
                               'error': '', 'runtimeFile': 'torch.whl', 'runtimeTotalBytes': 100}
        with patch.object(self.manager, 'hardware', return_value=self.hardware), patch('local_models.time.monotonic', side_effect=[10.0, 12.0]):
            first = self.manager.status()['deployment']
            wheel.write_bytes(b'x' * 60)
            second = self.manager.status()['deployment']
        self.assertEqual(first['scope'], 'runtime-file')
        self.assertEqual(first['downloadedBytes'], 40)
        self.assertEqual(second['downloadedBytes'], 60)
        self.assertEqual(second['bytesPerSecond'], 10)
        self.assertEqual(second['totalBytes'], 100)

    def test_model_byte_progress_tracks_hub_callbacks_and_completed_files(self):
        target = self.directory / 'weights' / 'lfm2.5-350m'
        target.mkdir(parents=True)
        (target / 'config.json').write_bytes(b'x' * 10)
        progress_path = target / '.spark-mind-progress.json'
        tracker = DownloadProgress(target, progress_path, 'job-1', {'config.json': 10, 'model.safetensors': 100})
        class Bar:
            def update(self, amount): return None
        @contextmanager
        def original(**kwargs):
            yield Bar()
        module = SimpleNamespace(_get_progress_bar_context=original)
        with observe_hub_downloads(module, tracker):
            with module._get_progress_bar_context(desc='model.safetensors', initial=20, total=100) as bar:
                bar.update(30)
                tracker.write()
                data = json.loads(progress_path.read_text(encoding='utf-8'))
                self.assertEqual(data['downloadedBytes'], 60)
                self.assertEqual(data['totalBytes'], 110)
                self.assertEqual(data['completedFiles'], 1)
                self.assertEqual(data['currentFiles'], ['model.safetensors'])
        self.assertIs(module._get_progress_bar_context, original)
        (target / 'model.safetensors').write_bytes(b'x' * 100)
        tracker.set_phase('verify')
        self.assertEqual(tracker.snapshot()['downloadedBytes'], 110)
        self.manager._state = {'status': 'running', 'modelId': 'lfm2.5-350m', 'phase': 'download',
                               'stage': '下载中', 'error': '', 'jobId': 'job-1'}
        status = self.manager.status()['deployment']
        self.assertEqual(status['phase'], 'verify')
        self.assertEqual(status['scope'], 'model-total')
        self.assertEqual(status['totalFiles'], 2)
        self.manager._state['jobId'] = 'another-job'
        self.assertEqual(self.manager.status()['deployment']['scope'], '')

    def test_interrupted_hub_download_does_not_double_count_retries(self):
        tracker = DownloadProgress(self.directory, self.directory / 'progress.json', 'job-retry',
                                   {'model.safetensors': 100})
        class Bar:
            def update(self, amount): return None
        @contextmanager
        def original(**kwargs):
            yield Bar()
        module = SimpleNamespace(_get_progress_bar_context=original)
        with observe_hub_downloads(module, tracker):
            with module._get_progress_bar_context(desc='model.safetensors', initial=20, total=100) as first:
                first.update(10)
                with module._get_progress_bar_context(desc='model.safetensors', initial=30, total=100) as retry:
                    retry.update(20)
                    self.assertEqual(tracker.snapshot()['downloadedBytes'], 50)

    def test_forced_download_does_not_count_existing_files_as_new_progress(self):
        target = self.directory / 'weights' / 'lfm2.5-350m'
        target.mkdir(parents=True)
        weights = target / 'model.safetensors'
        weights.write_bytes(b'x' * 100)
        os.utime(weights, (1, 1))
        tracker = DownloadProgress(target, target / 'progress.json', 'job-2', {'model.safetensors': 100}, force=True)
        self.assertEqual(tracker.snapshot()['downloadedBytes'], 0)
        key = tracker.begin('model.safetensors', 0, 100)
        tracker.advance(key, 25)
        self.assertEqual(tracker.snapshot()['downloadedBytes'], 25)

    def test_unknown_size_is_not_reported_as_a_percentage(self):
        target = self.directory / 'weights' / 'lfm2.5-350m'
        target.mkdir(parents=True)
        tracker = DownloadProgress(target, target / 'progress.json', 'job-3', {})
        key = tracker.begin('model.safetensors', 5, 100)
        tracker.advance(key, 25)
        self.assertEqual(tracker.snapshot()['downloadedBytes'], 30)
        self.assertIsNone(tracker.snapshot()['totalBytes'])
        tracker.end(key)
        self.assertEqual(tracker.snapshot()['downloadedBytes'], 30)

    def test_completed_deployment_keeps_its_elapsed_time(self):
        self.manager._state = {'status': 'ready', 'modelId': None, 'phase': 'ready', 'stage': '完成',
                               'error': '', 'startedAt': 10, 'finishedAt': 42}
        with patch.object(self.manager, 'hardware', return_value=self.hardware):
            self.assertEqual(self.manager.status()['deployment']['elapsedSeconds'], 32)

    def test_model_manifest_does_not_include_unsafe_filenames(self):
        for filename in ('../model.safetensors', '/model.safetensors', 'C:/model.safetensors',
                         'dir\\model.safetensors', '[secret].json', 'a*.json', 'a?.json'):
            self.assertFalse(safe_model_filename(filename), filename)
        self.assertTrue(safe_model_filename('weights/model-00001-of-00002.safetensors'))
        tracker = DownloadProgress(self.directory, self.directory / 'progress.json', 'job-4',
                                   {'../model.safetensors': 50, 'config.json': 10})
        self.assertEqual(tracker.snapshot()['totalBytes'], 10)


if __name__ == '__main__':
    unittest.main()
