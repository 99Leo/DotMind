"""Collect download progress without relying on terminal progress bars."""

import contextlib
import json
import os
import threading
import time
from pathlib import Path, PurePosixPath
from stat import S_ISREG
from urllib.parse import unquote, urlsplit


def safe_model_filename(filename):
    if not isinstance(filename, str) or not filename or len(filename) > 512 or any(char in filename for char in "\\:*?[]"):
        return False
    if any(ord(char) < 32 for char in filename):
        return False
    path = PurePosixPath(filename)
    return not path.is_absolute() and all(part not in (".", "..") for part in path.parts)


class DownloadProgress:
    def __init__(self, directory, progress_path, job_id, files, force=False):
        self.directory = Path(directory)
        self.progress_path = Path(progress_path)
        self.job_id = job_id
        self.files = {name: size for name, size in files.items() if safe_model_filename(name)}
        self.force = force
        self.started_at = time.time()
        self.phase = "download"
        self.active = {}
        self.next_id = 0
        self.network_bytes = 0
        self.observed_closed = 0
        self.previous_bytes = 0
        self.previous_time = time.monotonic()
        self.rate = 0
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.total = sum(size for size in self.files.values()) if self.files and all(isinstance(size, int) and size >= 0 for size in self.files.values()) else None

    def start(self):
        self.write()
        self.thread = threading.Thread(target=self._heartbeat, daemon=True)
        self.thread.start()

    def _heartbeat(self):
        while not self.stop_event.wait(1):
            self.write()

    def _display_name(self, description):
        description = str(description or "")
        try:
            name = unquote(urlsplit(description).path).replace("\\", "/").split("/")[-1]
        except ValueError:
            name = ""
        return next((filename for filename in self.files if filename.split("/")[-1] == name), "")

    def begin(self, description, initial=0, total=None):
        with self.lock:
            self.next_id += 1
            key = self.next_id
            self.active[key] = {"name": self._display_name(description), "bytes": max(0, int(initial or 0)),
                                "total": int(total) if isinstance(total, (int, float)) and total > 0 else None}
            return key

    def advance(self, key, amount):
        if not isinstance(amount, (int, float)) or amount <= 0:
            return
        with self.lock:
            current = self.active.get(key)
            if current is None:
                return
            previous = current["bytes"]
            current["bytes"] += int(amount)
            if current["total"] is not None:
                current["bytes"] = min(current["bytes"], current["total"])
            self.network_bytes += max(0, current["bytes"] - previous)

    def end(self, key):
        with self.lock:
            item = self.active.pop(key, None)
            if item is not None and not self.files:
                self.observed_closed += item["bytes"]

    def set_phase(self, phase):
        with self.lock:
            self.phase = phase
        self.write()

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            elapsed = now - self.previous_time
            if elapsed >= 0.5:
                self.rate = max(0, int((self.network_bytes - self.previous_bytes) / elapsed))
                self.previous_time = now
                self.previous_bytes = self.network_bytes
            completed, completed_files = 0, 0
            for filename, expected in self.files.items():
                try:
                    stat = (self.directory / filename).stat()
                    if not S_ISREG(stat.st_mode) or (self.force and stat.st_mtime < self.started_at):
                        continue
                    completed += min(stat.st_size, expected) if isinstance(expected, int) and expected >= 0 else stat.st_size
                    if expected is None or stat.st_size >= expected:
                        completed_files += 1
                except OSError:
                    continue
            active_bytes = sum(item["bytes"] for item in self.active.values())
            prepared = completed + active_bytes + self.observed_closed
            if self.total is not None:
                prepared = min(prepared, self.total)
            names = list(dict.fromkeys(item["name"] for item in self.active.values() if item["name"]))[:3]
            return {"jobId": self.job_id, "phase": self.phase, "downloadedBytes": prepared,
                    "totalBytes": self.total, "bytesPerSecond": self.rate,
                    "completedFiles": completed_files, "totalFiles": len(self.files) if self.files else None,
                    "currentFiles": names, "updatedAt": time.time()}

    def write(self):
        with self.lock:
            data = self.snapshot()
            temporary = self.progress_path.with_name(self.progress_path.name + ".tmp")
            try:
                temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(temporary, self.progress_path)
            except OSError:
                pass

    def close(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=2)
        self.write()


@contextlib.contextmanager
def observe_hub_downloads(module, progress):
    """Observe the Hub's byte callbacks; normal downloading still belongs to the Hub."""
    original = getattr(module, "_get_progress_bar_context", None)
    if original is None:
        yield
        return
    active_download = threading.local()

    class ProgressBar:
        def __init__(self, inner, key):
            self.inner, self.key = inner, key

        def update(self, amount=1):
            progress.advance(self.key, amount)
            return self.inner.update(amount)

        def __getattr__(self, name):
            return getattr(self.inner, name)

    @contextlib.contextmanager
    def tracked(*args, **kwargs):
        with original(*args, **kwargs) as inner:
            active_key = getattr(active_download, "key", None)
            if active_key is not None:
                yield inner if isinstance(inner, ProgressBar) else ProgressBar(inner, active_key)
                return
            if kwargs.get("_tqdm_bar") is not None:
                yield inner
                return
            key = progress.begin(kwargs.get("desc"), kwargs.get("initial", 0), kwargs.get("total"))
            active_download.key = key
            try:
                yield ProgressBar(inner, key)
            finally:
                del active_download.key
                progress.end(key)

    module._get_progress_bar_context = tracked
    try:
        yield
    finally:
        module._get_progress_bar_context = original
