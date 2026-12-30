import base64
import copy
import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import server
import desktop_bridge
import workspace_store


CHUNK = 384 * 1024
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes(16)


def attachment(data, extension="png", mime="image/png"):
    digest = hashlib.sha256(data).hexdigest()
    return {"path": f"media/{digest}.{extension}", "name": f"素材.{extension}",
            "type": mime, "size": len(data)}


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.draft = self.temp / "draft"
        self.enterContext(patch.dict(os.environ, SPARK_MIND_MEDIA_TEMP=str(self.temp / "session")))
        self.enterContext(patch.dict(server.app.config, DRAFT_DIR=self.draft, TESTING=True))
        self.client = server.app.test_client()
        self.revision = "missing"
        self.node = {"id": "child", "content": "想法", "children": []}
        self.project = {"id": "a", "title": "笔记", "updatedAt": 1,
                        "root": {"id": "root", "content": "主题", "children": [self.node]}}
        self.workspace = dict(workspace_store.empty_workspace(), maps=[self.project], activeId="a")

    def save(self, status=200):
        response = self.client.put("/api/workspace", json={"workspace": self.workspace, "revision": self.revision})
        self.assertEqual(response.status_code, status, response.json)
        if status == 200:
            self.revision = response.json["revision"]

    def send(self, item, offset, data):
        encoded = base64.b64encode(data).decode("ascii")
        return self.client.post("/api/media/upload", json={"item": item, "offset": offset, "data": encoded})

    def upload(self, data=PNG, extension="png", mime="image/png"):
        item = attachment(data, extension, mime)
        for offset in range(0, len(data), CHUNK):
            response = self.send(item, offset, data[offset:offset + CHUNK])
            self.assertEqual(response.status_code, 200, response.json)
            self.assertTrue(response.json["ok"])
        return item

    def read(self, path, offset=0):
        return self.client.post("/api/media/read", json={"path": path, "offset": offset})

    def test_chunked_transfer_and_reopen_use_project_relative_files(self):
        data = PNG + bytes(range(256)) * (CHUNK // 256)
        item = self.upload(data)
        self.node["media"] = [item]
        self.save()
        project = self.draft / "笔记"
        self.assertEqual((project / item["path"]).read_bytes(), data)
        self.assertEqual(json.loads((project / "project.json").read_bytes()), self.project)
        with patch.dict(os.environ, SPARK_MIND_MEDIA_TEMP=str(self.temp / "new-session")):
            self.assertEqual(self.client.get("/api/workspace").json["workspace"], self.workspace)
            for offset in (0, CHUNK):
                response = self.read(item["path"], offset)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(base64.b64decode(response.json["data"], validate=True), data[offset:offset + CHUNK])

    def test_bridge_queues_thumbnail_reads_and_indexes_projects_once(self):
        item = attachment(PNG)
        def frame(index, operation, body):
            return json.dumps({"id": index, "method": "POST", "path": "/api/media/" + operation,
                               "body": json.dumps(body)}) + "\n"
        frames = frame(1, "upload", {"item": item, "offset": 0, "data": base64.b64encode(PNG).decode()})
        for index in range(2, 14):
            frames += frame(index, "read", {"path": item["path"], "offset": 0})
        sink = io.BytesIO()
        with patch("workspace_store._load", wraps=workspace_store._load) as load:
            desktop_bridge.serve(io.BytesIO(frames.encode()), sink)
            self.assertLessEqual(load.call_count, 1)
        replies = [json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual([reply["id"] for reply in replies], list(range(1, 14)))
        self.assertTrue(all(reply["status"] == 200 for reply in replies))
        for reply in replies[1:]:
            self.assertEqual(base64.b64decode(json.loads(reply["body"])["data"]), PNG)

    def test_eight_supported_formats_can_share_a_node(self):
        samples = [
            ("png", "image/png", PNG), ("jpg", "image/jpeg", b"\xff\xd8\xff\xe0\x00\x10JFIF"),
            ("gif", "image/gif", b"GIF89a"), ("webp", "image/webp", b"RIFF\x18\0\0\0WEBPVP8 "),
            ("mp3", "audio/mpeg", b"ID3\x04"), ("wav", "audio/wav", b"RIFF\x18\0\0\0WAVEfmt "),
            ("mp4", "video/mp4", b"\0\0\0\x18ftypisom"), ("webm", "video/webm", b"\x1aE\xdf\xa3\x42\x82\x84webm"),
        ]
        self.node["media"] = [self.upload(header + bytes(32), ext, mime) for ext, mime, header in samples]
        self.save()
        self.assertEqual(len(list((self.draft / "笔记" / "media").iterdir())), 8)

    def test_image_dimensions_persist_per_node_without_rewriting_shared_file(self):
        item = attachment(PNG)
        small = dict(item, displayWidth=64, displayHeight=40)
        self.assertEqual(self.send(small, 0, PNG).status_code, 200)
        self.project["root"]["media"] = [small]
        self.node["media"] = [item]
        self.save()
        file = self.draft / "笔记" / item["path"]
        before = file.stat()
        self.node["media"] = [dict(item, displayWidth=480, displayHeight=360)]
        with patch("media_store._copy") as copy_file:
            self.save()
            copy_file.assert_not_called()
        after = file.stat()
        self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        self.assertEqual(list(file.parent.iterdir()), [file])
        self.assertEqual(file.read_bytes(), PNG)
        with patch.dict(os.environ, SPARK_MIND_MEDIA_TEMP=str(self.temp / "new-session")):
            self.assertEqual(self.client.get("/api/workspace").json["workspace"], self.workspace)

    def test_display_dimensions_require_a_valid_pair_on_images_only(self):
        item = attachment(PNG)
        sized = dict(item, displayWidth=160, displayHeight=120)
        invalid = [
            dict(item, displayWidth=160), dict(item, displayHeight=120), dict(sized, extra=1),
            dict(attachment(b"ID3", "mp3", "audio/mpeg"), displayWidth=160, displayHeight=120),
            dict(attachment(b"\0\0\0\x18ftypisom", "mp4", "video/mp4"), displayWidth=160, displayHeight=120),
        ]
        invalid.extend(dict(sized, displayWidth=w) for w in (63, 481, 160.0, True, "160", None))
        invalid.extend(dict(sized, displayHeight=h) for h in (39, 361, 120.0, False, "120", None))
        for media in invalid:
            with self.subTest(media=media):
                self.node["media"] = [media]
                with self.assertRaises(ValueError):
                    workspace_store.validate_workspace(self.workspace)
        self.assertEqual(self.send(dict(item, displayWidth=160), 0, PNG).status_code, 400)

    def test_invalid_metadata_is_rejected_before_any_file_commit(self):
        item = attachment(PNG)
        invalid = [None, {}, [item, dict(item, name="重复.png")],
                   [attachment(PNG + bytes(i)) for i in range(9)]]
        for field, values in {
            "path": ["../file.png", item["path"].upper(), "media/x.png", item["path"] + ".exe"],
            "name": ["", "a" * 161, "../x.png", "x\\y.png"],
            "type": ["image/jpeg", "text/html"], "size": [0, True, 1.5, 32 * 1024 * 1024 + 1],
        }.items():
            invalid.extend([[{**item, field: value}] for value in values])
        for value in invalid:
            with self.subTest(media=value):
                self.node["media"] = value
                with self.assertRaises(ValueError):
                    workspace_store.validate_workspace(self.workspace)
        self.assertFalse(self.draft.exists())

    def test_rejects_bad_offsets_encoding_hash_signature_and_paths(self):
        item = attachment(PNG)
        huge = PNG + bytes(CHUNK)
        for response in (
            self.send(item, 1, PNG[1:]), self.send(item, -1, PNG), self.send(item, 0, PNG + b"x"),
            self.send(attachment(huge), 0, huge), self.send(item, 0, PNG[:-1] + b"x"),
            self.send(attachment(b"not a picture"), 0, b"not a picture"),
            self.client.post("/api/media/upload", json={"item": item, "offset": 0, "data": "!!!"}),
            self.send(dict(item, path="../outside.png"), 0, PNG), self.read("../outside.png"),
        ):
            self.assertIn(response.status_code, (400, 404, 413), response.json)
        self.assertFalse((self.temp / "outside.png").exists())
        self.assertEqual(self.upload(), item)

    def test_rename_copy_cross_project_paste_remove_and_undo(self):
        item = self.upload()
        self.node["media"] = [item]
        self.save()
        with patch.dict(os.environ, SPARK_MIND_MEDIA_TEMP=str(self.temp / "second-session")):
            self.project["title"] = "改名"
            duplicate = dict(copy.deepcopy(self.project), id="b", title="副本")
            self.workspace["maps"].append(duplicate)
            self.save()
            first = self.draft / "改名" / item["path"]
            second = self.draft / "副本" / item["path"]
            self.assertFalse((self.draft / "笔记" / item["path"]).exists())
            self.assertEqual(first.read_bytes(), PNG)
            self.assertEqual(second.read_bytes(), PNG)
            unrelated = second.parent / "私人文件.png"
            unrelated.write_bytes(b"keep")
            self.node.pop("media")
            self.save()
            self.assertFalse(first.exists())
            self.assertEqual(second.read_bytes(), PNG)
            self.project["root"]["media"] = [item]
            self.workspace["maps"].remove(duplicate)
            self.save()
            self.assertEqual(first.read_bytes(), PNG)
            self.assertFalse(second.exists())
            self.assertEqual(unrelated.read_bytes(), b"keep")
            self.project["root"].pop("media")
            self.save()
            self.assertFalse(first.exists())
            self.project["root"]["media"] = [item]
            self.save()
            self.assertEqual(first.read_bytes(), PNG)

    def test_missing_attachment_does_not_prevent_opening_saved_projects(self):
        item = self.upload()
        self.node["media"] = [item]
        self.save()
        (self.draft / "笔记" / item["path"]).unlink()
        with patch.dict(os.environ, SPARK_MIND_MEDIA_TEMP=str(self.temp / "empty")):
            self.assertEqual(self.client.get("/api/workspace").json["workspace"], self.workspace)
            self.assertIn(self.read(item["path"]).status_code, (400, 404))
            self.assertEqual(self.upload(), item)
            self.save()
            self.assertEqual((self.draft / "笔记" / item["path"]).read_bytes(), PNG)

    def test_only_complete_staged_files_or_registered_paths_can_be_used(self):
        self.save()
        item = attachment(PNG)
        path = self.draft / "笔记" / item["path"]
        path.parent.mkdir()
        path.write_bytes(PNG)
        self.assertEqual(self.send(item, 0, PNG[:-1]).status_code, 200)
        self.assertEqual(self.read(item["path"]).status_code, 404)
        self.node["media"] = [item]
        self.save(400)
        self.assertEqual(path.read_bytes(), PNG)
        path.unlink()
        self.save(400)
        self.assertFalse(path.exists())
        self.assertEqual(self.send(item, len(PNG) - 1, PNG[-1:]).status_code, 200)
        self.save()
        self.assertEqual(path.read_bytes(), PNG)
        path.write_bytes(b"unrelated replacement")
        self.assertEqual(self.read(item["path"]).status_code, 404)
        self.node.pop("media")
        self.save()
        self.assertEqual(path.read_bytes(), b"unrelated replacement")

    def test_reads_refuse_reparse_directories_and_hardlinked_files(self):
        item = self.upload()
        self.node["media"] = [item]
        self.save()
        path = self.draft / "笔记" / item["path"]
        lstat = Path.lstat
        for target, mode, links, attrs in [(path.parent, stat.S_IFDIR, 1, stat.FILE_ATTRIBUTE_REPARSE_POINT),
                                           (path, stat.S_IFREG, 2, 0)]:
            linked = SimpleNamespace(st_mode=mode, st_nlink=links, st_file_attributes=attrs)
            with self.subTest(target=target), patch.dict(os.environ, SPARK_MIND_MEDIA_TEMP=str(self.temp / "empty")), \
                 patch.object(Path, "lstat", lambda p: linked if p == target else lstat(p)):
                self.assertIn(self.read(item["path"]).status_code, (400, 404))
            self.assertEqual(path.read_bytes(), PNG)

    def test_failed_index_commit_restores_old_media_and_removes_new_copies(self):
        original = self.upload()
        self.node["media"] = [original]
        self.save()
        before = copy.deepcopy(self.workspace)
        replacement = self.upload(PNG + b"replacement")
        self.node["media"] = [replacement]
        self.workspace["maps"].append(dict(self.project, id="b", title="副本"))
        replace = os.replace

        def fail_index(source, target):
            if Path(target) == self.draft / ".workspace.json":
                raise OSError("simulated write failure")
            replace(source, target)

        with patch("workspace_store.os.replace", side_effect=fail_index):
            self.save(500)
        self.assertEqual(self.client.get("/api/workspace").json["workspace"], before)
        self.assertEqual((self.draft / "笔记" / original["path"]).read_bytes(), PNG)
        self.assertFalse((self.draft / "笔记" / replacement["path"]).exists())
        self.assertFalse((self.draft / "副本").exists())

    def test_failed_attachment_removal_rolls_back_previous_removals_and_index(self):
        items = [self.upload(PNG + bytes([i])) for i in (1, 2)]
        self.node["media"] = items
        self.save()
        before = copy.deepcopy(self.workspace)
        self.workspace = workspace_store.empty_workspace()
        paths = {self.draft / "笔记" / item["path"] for item in items}
        unlink = Path.unlink
        attempted = set()
        def fail_second(path, *args, **kwargs):
            if path in paths:
                attempted.add(path)
                if len(attempted) == 2:
                    raise PermissionError("simulated locked attachment")
            return unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", fail_second):
            self.save(500)
        self.assertEqual(self.client.get("/api/workspace").json["workspace"], before)
        self.assertEqual(attempted, paths)
        self.assertTrue(all(attachment(path.read_bytes())["path"] == "media/" + path.name for path in paths))


if __name__ == "__main__":
    unittest.main()
