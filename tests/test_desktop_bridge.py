import io
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
import desktop_bridge as bridge
from workspace_store import empty_workspace


def frame(request_id, path, method="GET", body=""):
    payload = {"id": request_id, "method": method, "path": path, "body": body}
    return (json.dumps(payload, ensure_ascii=False) + "\r\n").encode()


def exchange(source):
    sink = io.BytesIO()
    bridge.serve(io.BytesIO(source), sink)
    return [json.loads(line) for line in sink.getvalue().splitlines()]


class DesktopBridgeTests(unittest.TestCase):
    def test_isolated_python_reads_and_saves_in_order_next_to_application(self):
        project = {"id": "m", "title": "读书 笔记", "updatedAt": 1, "layout": "tree", "theme": "forest",
                   "root": {"id": "r", "content": '章节一\n"测试" 📚', "children": []}}
        workspace = dict(empty_workspace(), maps=[project], activeId="m")
        body = json.dumps({"workspace": workspace, "revision": "missing"}, ensure_ascii=False)
        stale = json.dumps({"workspace": empty_workspace(), "revision": "missing"})
        requests = (frame(1, "/api/health") + frame(2, "/api/workspace", "PUT", body) +
                    frame(3, "/api/workspace") + frame(4, "/api/workspace", "PUT", stale))
        with tempfile.TemporaryDirectory(prefix="桌面 检查 ") as folder:
            env = dict(os.environ, SPARK_MIND_HOME=folder)
            result = subprocess.run([sys.executable, "-I", "-B", "-u", str(BACKEND / "desktop_bridge.py")],
                                    cwd=folder, env=env, input=requests, capture_output=True, timeout=15,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.assertEqual(result.returncode, 0, result.stderr)
            replies = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual([(r["id"], r["status"]) for r in replies], [(1, 200), (2, 200), (3, 200), (4, 409)])
            self.assertEqual(json.loads(replies[2]["body"])["workspace"], workspace)
            self.assertEqual(json.loads(replies[3]["body"])["code"], "conflict")
            file = Path(folder) / "draft" / project["title"] / "project.json"
            self.assertEqual(json.loads(file.read_bytes()), project)

    def test_only_known_methods_and_local_paths_reach_the_application(self):
        bad = [b"\xff\n", b"[]\r\n", b'{"id":true}\n', frame(1, "https://host/api/health"),
               frame(2, "/api/../api/workspace"), frame(3, "/api/workspace", "DELETE"),
               frame(4, "/api/local-models?refresh=1&extra=1"), frame(5, "/api/research", "POST", {}),
               frame(6, "/api/research", "POST", "测" * 1400)]
        with patch.object(bridge, "_dispatch") as dispatch:
            replies = exchange(b"".join(bad))
            dispatch.assert_not_called()
        self.assertEqual([r["status"] for r in replies], [400] * 8 + [413])
        self.assertTrue(all("error" in json.loads(r["body"]) for r in replies))

    def test_oversized_line_is_drained_before_next_frame(self):
        with patch.object(bridge, "_MAX_LINE", 128):
            replies = exchange(b"x" * 66000 + b"\n" + frame(7, "/api/health"))
        self.assertEqual([(r["id"], r["status"]) for r in replies], [(0, 413), (7, 200)])

    def test_unexpected_failure_does_not_expose_request_or_traceback(self):
        with patch.object(bridge.app, "wsgi_app", side_effect=RuntimeError("private text")):
            reply, = exchange(frame(42, "/api/health"))
        self.assertEqual(reply["status"], 500)
        self.assertNotIn("private text", reply["body"])

    @contextmanager
    def connected_pipe(self):
        # Keep stdin open until the background model replies have arrived.
        requests, replies = queue.Queue(), queue.Queue()

        class Pipe:
            def readline(self, limit):
                return requests.get(timeout=5)

            def write(self, line):
                replies.put(json.loads(line))

            def flush(self):
                pass

        pipe = Pipe()
        reader = threading.Thread(target=bridge.serve, args=(pipe, pipe))
        reader.start()
        try:
            yield requests, replies
        finally:
            requests.put(b"")
            reader.join(timeout=3)
            self.assertFalse(reader.is_alive())

    def test_window_controls_for_model_downloads_allow_only_matching_parameters(self):
        manager = Mock(spec=bridge.LocalModelManager)
        model_id = "minicpm5-1b"
        proxy = {"enabled": False, "httpProxy": "", "httpsProxy": ""}
        with patch.dict(bridge.app.config, LOCAL_MODEL_MANAGER=manager), self.connected_pipe() as (requests, replies):
            for index, (action, payload, status) in enumerate([
                ("pause", {"modelId": model_id}, 200),
                ("resume", {"modelId": model_id, "downloadProxy": proxy}, 202),
                ("delete", {"modelId": model_id}, 200),
                ("delete", {"modelId": model_id, "path": "other"}, 400),
                ("resume", {"modelId": model_id, "force": True}, 400),
                ("pause", {}, 400),
            ]):
                requests.put(frame(index, "/api/local-models/" + action, "POST", json.dumps(payload)))
                result = replies.get(timeout=3)
                self.assertEqual((result["id"], result["status"]), (index, status))
        manager.pause_deploy.assert_called_once_with(model_id)
        manager.resume_deploy.assert_called_once_with(model_id, proxy)
        manager.delete_model.assert_called_once_with(model_id)

    def test_model_switch_on_one_desktop_connection_keeps_providers_and_key_separate(self):
        model_id = "lfm2.5-350m"
        manager = Mock(spec=bridge.LocalModelManager)
        manager.status.return_value = {"models": [{"id": model_id}]}
        manager.infer.return_value = {"content": '["本地建议"]', "device": "cpu"}
        remote = {"baseUrl": "https://provider.invalid/v1", "model": "cloud-model"}
        key = "temporary-test-credential"

        def call(index, path, method="GET", data=None, status=200):
            body = "" if data is None else json.dumps(data, ensure_ascii=False)
            requests.put(frame(index, path, method, body))
            reply = replies.get(timeout=3)
            self.assertEqual((reply["id"], reply["status"]), (index, status))
            self.assertNotIn(key, reply["body"])
            return json.loads(reply["body"])

        with tempfile.TemporaryDirectory() as folder, \
             patch.dict(bridge.app.config, LOCAL_MODEL_MANAGER=manager, DRAFT_DIR=Path(folder)), \
             patch("server.requests.post") as post, self.connected_pipe() as (requests, replies):
            response = post.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_content.return_value = [
                json.dumps({"choices": [{"message": {"content": '["云端建议"]'}}]}).encode()
            ]
            catalog = call(1, "/api/local-models")
            selected = catalog["models"][0]["id"]
            call(2, "/api/local-models/deploy", "POST", {"modelId": selected}, 202)
            manager.start_deploy.assert_called_once_with(model_id, False, None)
            post.assert_not_called()

            cloud = call(3, "/api/brainstorm", "POST", {
                "config": dict(remote, provider="openai", apiKey=key), "topic": "云端问题", "mode": "questions",
            })
            self.assertEqual(cloud["suggestions"][0]["content"], "云端建议")
            manager.infer.assert_not_called()
            self.assertEqual(post.call_args.args[0], remote["baseUrl"] + "/chat/completions")
            self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer " + key})
            self.assertEqual(post.call_args.kwargs["json"]["model"], remote["model"])
            self.assertNotIn(key, str(post.call_args.kwargs["json"]))

            local = call(4, "/api/brainstorm", "POST", {
                "config": {"provider": "local", "localModel": selected}, "topic": "本地问题", "mode": "questions",
            })
            post.assert_called_once()
            manager.infer.assert_called_once()
            self.assertEqual(manager.infer.call_args.args[0], model_id)
            self.assertNotIn(key, str(manager.infer.call_args))
            self.assertNotIn("云端问题", str(manager.infer.call_args))
            self.assertEqual(local["suggestions"][0]["content"], "本地建议")

            project = {"id": "m", "title": "想法", "updatedAt": 1,
                       "root": {"id": "r", "content": "想法", "children": [dict(local["suggestions"][0], id="n")]}}
            workspace = dict(empty_workspace(), maps=[project], activeId="m")
            workspace["model"].update(provider="local", localModel=selected, openai=remote)
            saved = call(5, "/api/workspace", "PUT", {"workspace": workspace, "revision": "missing"})
            workspace["model"]["openai"]["apiKey"] = key
            call(6, "/api/workspace", "PUT", {"workspace": workspace, "revision": saved["revision"]}, 400)
            for name in (".workspace.json", "想法/project.json"):
                self.assertNotIn(key, (Path(folder) / name).read_text(encoding="utf-8"))

    def test_pending_hardware_detection_does_not_block_saving_or_mix_replies(self):
        release = threading.Event()

        class Manager:
            def status(self, refresh_hardware):
                release.wait(5)
                return {"refresh": refresh_hardware}

        with tempfile.TemporaryDirectory() as folder, \
             patch.dict(bridge.app.config, LOCAL_MODEL_MANAGER=Manager(), DRAFT_DIR=Path(folder) / "draft"), \
             self.connected_pipe() as (requests, replies):
            try:
                for index in range(1, 6):
                    requests.put(frame(index, "/api/local-models?refresh=1"))
                body = json.dumps({"workspace": empty_workspace(), "revision": "missing"})
                requests.put(frame(6, "/api/workspace", "PUT", body))
                pending = [replies.get(timeout=3) for _ in range(2)]
                self.assertEqual([(r["id"], r["status"]) for r in pending], [(5, 503), (6, 200)])
                release.set()
                finished = [replies.get(timeout=3) for _ in range(4)]
                self.assertEqual({r["id"] for r in finished}, {1, 2, 3, 4})
                self.assertTrue(all(json.loads(r["body"])["refresh"] for r in finished))
            finally:
                release.set()


if __name__ == "__main__":
    unittest.main()
