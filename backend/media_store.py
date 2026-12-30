"""Content-addressed project media and the desktop session's upload / undo cache."""

import base64
import binascii
import hashlib
import os
import re
import shutil
import stat
import tempfile
import weakref
from contextlib import suppress
from functools import lru_cache
from pathlib import Path

CHUNK_SIZE = 384 * 1024
MAX_FILE_SIZE = 32 * 1024 * 1024
MIME_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp",
    "mp3": "audio/mpeg", "wav": "audio/wav", "mp4": "video/mp4", "webm": "video/webm",
}
_MEDIA_FIELDS = {"path", "name", "type", "size"}
_SIZED_IMAGE_FIELDS = _MEDIA_FIELDS | {"displayWidth", "displayHeight"}


def check_path(path, *, directory=False):
    """Reject symlinks, hard-linked files, Windows junctions and reparse points."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if not valid or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("项目路径无效，请检查文件和目录是否为链接。")
    return True


def _parse_path(path):
    match = isinstance(path, str) and re.fullmatch(r"media/([0-9a-f]{64})\.([a-z0-9]+)", path)
    if not match or match[2] not in MIME_TYPES:
        raise ValueError("附件路径或文件类型无效。")
    return match.groups()


def _validate_item(item):
    if not isinstance(item, dict) or item.keys() not in (_MEDIA_FIELDS, _SIZED_IMAGE_FIELDS):
        raise ValueError("附件信息无效，图片显示宽高需同时提供或同时省略。")
    _, ext = _parse_path(item["path"])
    name, size = item["name"], item["size"]
    if (not isinstance(name, str) or not name.strip() or len(name) > 160 or name in (".", "..")
            or re.search(r"[/\\:\x00-\x1f\x7f\ud800-\udfff]", name)):
        raise ValueError("附件名称必须是 1 至 160 个字符，不能包含路径。")
    if type(size) is not int or not 1 <= size <= MAX_FILE_SIZE or item["type"] != MIME_TYPES[ext]:
        raise ValueError("附件类型或大小无效，单个附件最大为 32 MB。")
    if "displayWidth" in item:
        width, height = item["displayWidth"], item["displayHeight"]
        if not item["type"].startswith("image/"):
            raise ValueError("仅图片可设置显示尺寸。")
        if (type(width) is not int or not 64 <= width <= 480
                or type(height) is not int or not 40 <= height <= 360):
            raise ValueError("图片显示尺寸须为整数像素，宽度为 64 至 480，高度为 40 至 360。")


def validate_media(items, sizes):
    if not isinstance(items, list) or len(items) > 8:
        raise ValueError("每个主题最多添加 8 个附件。")
    seen = set()
    for item in items:
        _validate_item(item)
        path = item["path"]
        if path in seen or sizes.setdefault(path, item["size"]) != item["size"]:
            raise ValueError("附件重复或大小不一致。")
        seen.add(path)


def _signature(head, ext):
    if ext in ("webp", "wav"):
        return head.startswith(b"RIFF") and head[8:12] == (b"WEBP" if ext == "webp" else b"WAVE")
    if ext == "mp4":
        return head[4:8] == b"ftyp" and head[8:12] in (
            b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6", b"iso7", b"iso8", b"iso9",
            b"mp41", b"mp42", b"avc1", b"MSNV", b"M4V ", b"dash",
        )
    if ext == "webm":
        return head.startswith(b"\x1aE\xdf\xa3") and b"webm" in head
    signatures = {
        "png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff", "gif": (b"GIF87a", b"GIF89a"),
        "mp3": (b"ID3", b"\xff\xfb", b"\xff\xfa", b"\xff\xf3", b"\xff\xf2", b"\xff\xe3", b"\xff\xe2"),
    }
    return head.startswith(signatures[ext])


def _copy(source, target):
    # Never replace a pre-existing file. The project JSON becomes visible only
    # after this copy completes, under the workspace writer lock.
    with source.open("rb") as src, target.open("xb") as dest:
        try:
            shutil.copyfileobj(src, dest, CHUNK_SIZE)
            dest.flush()
            os.fsync(dest.fileno())
        except OSError:
            dest.close()
            target.unlink(missing_ok=True)
            raise


class MediaStore:
    def __init__(self, draft, temporary_root):
        self.draft = draft
        self.temporary_root = temporary_root
        self.stage = None
        self.uploading = {}
        self.staged = {}
        self.projects = None
        self.locations = {}
        self.verified = {}

    def _temporary(self, path):
        if self.temporary_root:
            root = Path(self.temporary_root)
            if not root.is_absolute():
                raise ValueError("附件暂存目录无效。")
            if not check_path(root, directory=True):
                root.mkdir(parents=True)
        if self.stage is None:
            temp = tempfile.TemporaryDirectory(prefix="spark-media-", dir=self.temporary_root)
            weakref.finalize(self, temp.cleanup)
            self.stage = Path(temp.name)
        check_path(self.stage, directory=True)
        return self.stage / Path(path).name

    def _exists(self, file):
        if file.parent == self.stage:
            if self.temporary_root:
                check_path(Path(self.temporary_root), directory=True)
            check_path(self.stage, directory=True)
        else:
            for folder in (self.draft, file.parent.parent, file.parent):
                if not check_path(folder, directory=True):
                    return False
        return check_path(file)

    def _matches(self, file, path, size):
        if not self._exists(file):
            return False
        info = file.stat()
        if info.st_size != size:
            return False
        stamp = (info.st_ino, info.st_mtime_ns, info.st_ctime_ns, size)
        if self.verified.get(file) == stamp:
            return True
        digest, ext = _parse_path(path)
        with file.open("rb") as stream:
            if not _signature(stream.read(4096), ext):
                return False
            stream.seek(0)
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                return False
        self.verified[file] = stamp
        return True

    def upload(self, item, offset, data):
        _validate_item(item)
        path, size = item["path"], item["size"]
        if not isinstance(data, str) or not data or len(data) > CHUNK_SIZE * 4 // 3:
            raise ValueError("请按不超过 384 KB 的分块传输附件。")
        try:
            block = base64.b64decode(data, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("附件分块编码无效。") from exc
        if type(offset) is not int or offset < 0 or offset + len(block) > size:
            raise ValueError("附件分块位置或大小无效。")
        target = self._temporary(path)
        partial = target.with_name(target.name + ".part")
        exists = self._exists(partial)
        if offset and (not exists or self.uploading.get(path) != size or partial.stat().st_size != offset):
            raise ValueError("附件分块顺序不正确，请重新添加附件。")
        self.uploading[path] = size
        self.verified.pop(partial, None)
        with partial.open("ab" if offset else "wb") as stream:
            stream.write(block)
        if offset + len(block) == size:
            self.uploading.pop(path)
            try:
                if not self._matches(partial, path, size):
                    raise ValueError("附件内容与文件类型或校验值不符。")
                self._exists(target)
                os.replace(partial, target)
                self.staged[path] = size
            finally:
                partial.unlink(missing_ok=True)
                self.verified.pop(partial, None)

    def _source(self, path, size=None):
        for file in self.locations.get(path, ()):
            expected = self.projects[file][2]
            if (size is None or expected == size) and self._matches(file, path, expected):
                return file
        if path in self.staged and (size is None or size == self.staged[path]):
            file = self._temporary(path)
            if self._matches(file, path, self.staged[path]):
                return file
        raise FileNotFoundError("找不到附件或内容已损坏，请重新添加。")

    def read(self, path, offset):
        _parse_path(path)
        if type(offset) is not int or not 0 <= offset < MAX_FILE_SIZE:
            raise ValueError("附件分块位置无效。")
        file = self._source(path)
        with file.open("rb") as stream:
            stream.seek(offset)
            block = stream.read(CHUNK_SIZE)
        if not block:
            raise ValueError("附件分块位置超出文件范围。")
        return base64.b64encode(block).decode("ascii")

    def inventory(self, workspace, folders):
        files = {}
        for project in workspace["maps"]:
            key = project["id"]
            folder = self.draft / folders[key]
            nodes = [project["root"]]
            while nodes:
                node = nodes.pop()
                nodes.extend(node["children"])
                for item in node.get("media", ()):
                    files[folder / item["path"]] = (key, item["path"], item["size"])
        return files

    def register(self, files):
        self.projects = files
        self.locations = {}
        for file, (_, path, _) in files.items():
            self.locations.setdefault(path, []).append(file)

    def prepare(self, files, rollback):
        """Create destination files before publishing new/renamed project metadata."""
        for file, (key, path, size) in files.items():
            if file in self.projects:
                if self.projects[file][2] != size:
                    raise ValueError("附件大小与原文件不符。")
                if path not in self.staged or self._matches(file, path, size):
                    continue
            if self._exists(file):
                raise ValueError("附件位置已有其他文件，无法覆盖。")
            try:
                source = self._source(path, size)
            except FileNotFoundError as exc:
                if any(self.projects[old] == (key, path, size) for old in self.locations.get(path, ())):
                    continue  # A missing attachment must not prevent renaming its project.
                raise ValueError("找不到新附件，请先添加附件再保存。") from exc
            if not check_path(file.parent, directory=True):
                file.parent.mkdir()
                rollback.callback(file.parent.rmdir)
            _copy(source, file)
            rollback.callback(file.unlink)

    def retire(self, removed, rollback):
        """Keep removed content available for undo and cross-project paste."""
        for file in removed:
            _, path, size = self.projects[file]
            if not self._matches(file, path, size):
                continue  # Never delete a file the user has replaced.
            cached = self._temporary(path)
            if not self._matches(cached, path, size):
                _copy(file, cached)
            self.staged[path] = size
            file.unlink()
            self.verified.pop(file, None)
            rollback.callback(_copy, cached, file)

    def published(self, files, removed):
        self.register(files)
        for folder in {file.parent for file in removed}:
            with suppress(OSError, ValueError):
                if check_path(folder, directory=True):
                    folder.rmdir()
        # Once the project owns the bytes, no second copy is needed for this session.
        for path in self.staged.keys() & self.locations.keys():
            with suppress(OSError, ValueError):
                if not any(self._matches(file, path, self.staged[path]) for file in self.locations[path]):
                    continue
                cached = self._temporary(path)
                if self._exists(cached):
                    cached.unlink()
                self.staged.pop(path)
                self.verified.pop(cached, None)


@lru_cache(maxsize=1)
def _session(draft, temporary_root):
    return MediaStore(draft, temporary_root)


def media_store(draft):
    return _session(Path(draft).absolute(), os.environ.get("SPARK_MIND_MEDIA_TEMP") or None)
