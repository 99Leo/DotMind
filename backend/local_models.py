"""Curated on-device model installation and inference, independent of Ollama."""

import json
import logging
import os
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from urllib.parse import unquote, urlsplit

from model_catalog import MODELS, REQUIRED_FILES, is_model_file, weight_files
from download_proxy import proxy_environment, validate_download_proxy
from download_sources import ALIYUN_TORCH, HF_MIRROR, NETWORK_ERROR, apply_pip_source, detect_download_source

LOG = logging.getLogger(__name__)
WORKER = Path(__file__).with_name("local_model_worker.py")
TRANSFORMERS_VERSION = "5.6.2"
HUB_VERSION = "1.12.1"
INFERENCE_VERSION = f"torch-2.7.1-transformers-{TRANSFORMERS_VERSION}-hub-{HUB_VERSION}"
RUNTIME_VERSION = f"{INFERENCE_VERSION}-socks"
TRACKING_FILES = {".spark-mind-model.json", ".spark-mind-progress.json", ".spark-mind-progress.json.tmp"}


def _hub_sidecar(entry):
    if entry.suffix in (".metadata", ".lock", ".incomplete") and is_model_file(entry.stem):
        return True
    # The Hub also names partial downloads with a URL-safe file hash and an ETag.
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{27}=\.[A-Za-z0-9_-]+\.incomplete", entry.name))


def _check_plain(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or stat.S_ISREG(info.st_mode) and info.st_nlink > 1):
        raise LocalModelError("模型目录包含链接，请检查 models/weights 中的文件。")


class LocalModelError(Exception):
    pass


class LocalModelBusy(LocalModelError):
    pass


class _Cancelled(Exception):
    pass


def _guard_download_reads(installing, checkpoint):
    """In a download child, hold both the next read and a read that was in flight."""
    if installing:
        import socket
        original_read = socket.SocketIO.readinto

        def read(stream, buffer):
            checkpoint()
            count = original_read(stream, buffer)
            checkpoint()
            return count

        socket.SocketIO.readinto = read
    else:
        # Hub uses HTTPX, which bypasses SocketIO. Keep raw reads small even
        # if a caller requests a large chunk of model weights in a single step.
        import httpx
        original_raw = httpx.Response.iter_raw

        def iter_raw(response, chunk_size=None):
            if chunk_size is not None:
                chunk_size = min(chunk_size, 64 * 1024)
            chunks = original_raw(response, chunk_size=chunk_size)
            while True:
                checkpoint()
                try:
                    chunk = next(chunks)
                except StopIteration:
                    return
                checkpoint()
                yield chunk

        httpx.Response.iter_raw = iter_raw


def _download_child():
    """Only our pip / Hub subprocess runs here. Hold its network reads during a pause."""
    import runpy

    gate = threading.Event()
    gate.set()
    cancelled = threading.Event()
    installing = sys.argv[1] == "pip"

    def control():
        while True:
            signal = os.read(0, 1)
            if signal == b"p":
                gate.clear()
            elif signal == b"r":
                gate.set()
            elif signal == b"x" and installing:
                # Let pip finish local installation writes if the transfer already ended.
                cancelled.set()
                gate.set()
                return
            else:
                # Cancel or parent exit. A new attempt can reuse Hub's .incomplete files.
                os._exit(75)

    def checkpoint():
        gate.wait()
        if cancelled.is_set():
            os._exit(75)

    if sys.argv[1] not in ("pip", "download"):
        raise ValueError("无效的下载操作。")
    threading.Thread(target=control, daemon=True).start()
    _guard_download_reads(installing, checkpoint)
    if installing:
        sys.argv.pop(0)
        runpy.run_module("pip", run_name="__main__", alter_sys=True)
    else:
        runpy.run_path(str(WORKER), run_name="__main__")


def _command(args, deployment=None, **kwargs):
    if deployment is not None:
        timeout = kwargs.pop("timeout")
        process = deployment._spawn_download([args[0], __file__, *args[2:]], **kwargs)
        return subprocess.CompletedProcess(args, deployment._wait_download(process, timeout))
    # Model tools must never read the desktop application's request pipe.
    if "input" not in kwargs:
        kwargs.setdefault("stdin", subprocess.DEVNULL)
    if os.name == "nt":
        kwargs.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
    return subprocess.run(args, **kwargs)


def pip_progress_event(line):
    line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line).strip()
    match = re.search(r"(?:Downloading|Using cached)\s+(\S+?)(?:\s+\(([\d.]+)\s*(B|kB|MB|GB)\))?(?:\s|$)", line, re.I)
    if match:
        try:
            name = unquote(urlsplit(match.group(1)).path).replace("\\", "/").split("/")[-1]
        except ValueError:
            name = ""
        if re.fullmatch(r"[A-Za-z0-9_.+-]{1,160}", name) and name.lower().endswith((".whl", ".tar.gz", ".zip")):
            total = None
            if match.group(2) and match.group(3):
                multiplier = {"b": 1, "kb": 1000, "mb": 1000 ** 2, "gb": 1000 ** 3}[match.group(3).lower()]
                total = int(float(match.group(2)) * multiplier)
            return {"runtimeFile": name, "runtimeTotalBytes": total, "runtimeDetail": "正在下载运行环境组件"}
    if "Installing collected packages" in line:
        return {"runtimeFile": "", "runtimeTotalBytes": None, "runtimeDetail": "正在安装已下载的组件"}
    if line.startswith("Collecting "):
        return {"runtimeFile": "", "runtimeTotalBytes": None, "runtimeDetail": "正在解析运行环境依赖"}
    return {}


def pip_failure_detail(lines):
    """Identify common installation failures without exposing credentials or URLs."""
    text = "\n".join(lines).lower()
    if any(term in text for term in ("proxyerror", "cannot connect to proxy", "proxy server", "tunnel connection failed", "407 proxy")):
        return "无法连接下载代理，请检查代理软件是否运行、HTTP 代理端口和网络设置。"
    if any(term in text for term in ("sslerror", "certificate_verify_failed", "certificate verify failed", "ssl certificate")):
        return "下载源的安全证书验证失败，请检查系统时间、代理证书和网络。"
    if any(term in text for term in ("nameresolutionerror", "getaddrinfo failed", "temporary failure in name resolution", "name or service not known")):
        return "无法解析下载源域名，请检查网络和 DNS。"
    if any(term in text for term in ("readtimeout", "connecttimeout", "timed out", "timeouterror")):
        return "连接下载源超时，请检查网络和代理后重试。"
    if any(term in text for term in ("connection refused", "failed to establish a new connection", "network is unreachable", "winerror 10061", "winerror 10013")):
        return "无法连接下载源，请检查网络、防火墙和代理端口。"
    if any(term in text for term in ("no space left on device", "winerror 112", "not enough space on the disk")):
        return "磁盘空间不足，请释放应用所在磁盘或系统临时目录的空间。"
    if any(term in text for term in ("permissionerror", "permission denied", "winerror 5", "access is denied")):
        return "写入文件被拒绝，请检查应用所在目录的写入权限及安全软件。"
    if any(term in text for term in ("hashes do not match", "hash mismatch")):
        return "下载文件校验失败，请检查网络后重试。"
    if "inconsistent name" in text:
        return "安装工具版本过旧，无法正确识别运行组件。请检查下载源和网络后重新安装。"
    if any(term in text for term in ("no matching distribution found", "could not find a version that satisfies", "not a supported wheel")):
        missing = re.search(r"(?i)(?:no matching distribution found for|could not find a version that satisfies the requirement)\s+([a-z0-9][a-z0-9_.-]{0,100})", "\n".join(lines))
        name = f"缺少的安装包：{missing.group(1)}。" if missing else ""
        return name + "未找到兼容的安装包，或下载源无法访问。请检查网络及代理。"
    errors = [line.strip() for line in lines if line.strip().lower().startswith(("error:", "fatal:"))]
    if errors:
        detail = re.sub(r"(?i)\b(?:https?|ftp|file)://[^\s'\"<>]+", "[地址]", errors[-1])
        detail = re.sub(r"(?i)\b(bearer\s+)\S+", r"\1[已隐藏]", detail)
        detail = re.sub(r"(?i)\b(token|api[_-]?key|authorization|password|passwd|pwd|secret)(\s*[:=]\s*|\s+)\S+", r"\1\2[已隐藏]", detail)
        detail = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", detail)
        return "安装器提示：" + detail[:300]
    return "请检查网络、下载代理和磁盘空间后重试。"


def _windows_adapters():
    import ctypes
    from ctypes import wintypes

    class DisplayDevice(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                    ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                    ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]

    enum_devices = ctypes.WinDLL("user32").EnumDisplayDevicesW
    enum_devices.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(DisplayDevice), wintypes.DWORD)
    enum_devices.restype = wintypes.BOOL
    device = DisplayDevice(cb=ctypes.sizeof(DisplayDevice))
    index = 0
    while enum_devices(None, index, ctypes.byref(device), 0):
        yield device.DeviceString.strip()
        index += 1


def detect_hardware():
    gpus = []
    try:
        result = _command(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=6, check=True,
        )
        for line in result.stdout.splitlines():
            parts = [part.strip() for part in line.rsplit(",", 2)]
            if len(parts) == 3:
                try:
                    memory_mb = int(parts[1])
                except ValueError:
                    memory_mb = None
                gpus.append({"name": parts[0], "vendor": "NVIDIA", "memoryMb": memory_mb, "driver": parts[2]})
    except (OSError, subprocess.SubprocessError):
        pass

    try:
        if sys.platform == "win32":
            for name in _windows_adapters():
                if not name or any(gpu["name"].lower() == name.lower() for gpu in gpus):
                    continue
                lowered = name.lower()
                vendor = "NVIDIA" if "nvidia" in lowered else ("AMD" if "amd" in lowered or "radeon" in lowered else ("Intel" if "intel" in lowered else "其他"))
                gpus.append({"name": name, "vendor": vendor, "memoryMb": None, "driver": None})
        elif sys.platform == "darwin":
            output = _command(["system_profiler", "SPDisplaysDataType", "-json"], capture_output=True, text=True, timeout=8, check=True).stdout
            for adapter in json.loads(output).get("SPDisplaysDataType", []):
                name = adapter.get("sppci_model") or adapter.get("_name")
                if name:
                    gpus.append({"name": name, "vendor": "Apple" if "apple" in name.lower() else "其他", "memoryMb": None, "driver": None})
        elif sys.platform.startswith("linux"):
            output = _command(["lspci"], capture_output=True, text=True, timeout=6, check=True).stdout
            for line in output.splitlines():
                if "VGA compatible controller" in line or "3D controller" in line:
                    name = line.split(": ", 1)[-1]
                    if not any(gpu["name"].lower() in name.lower() for gpu in gpus):
                        vendor = "AMD" if "amd" in name.lower() else ("Intel" if "intel" in name.lower() else "其他")
                        gpus.append({"name": name, "vendor": vendor, "memoryMb": None, "driver": None})
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
        pass

    flavor = "cpu"
    nvidia = next((gpu for gpu in gpus if gpu["vendor"] == "NVIDIA"), None)
    if nvidia:
        try:
            driver_major = int(nvidia["driver"].split(".")[0])
            flavor = "cu128" if driver_major >= 570 else ("cu118" if driver_major >= 522 else "cpu")
        except (ValueError, AttributeError, TypeError):
            pass
    if sys.platform == "darwin" and platform.machine().lower() in ("arm64", "aarch64"):
        flavor = "apple"
    supported_python = (3, 10) <= sys.version_info[:2] <= (3, 13) and struct.calcsize("P") == 8
    return {"gpus": gpus, "runtime": flavor, "supportedPython": supported_python,
            "pythonVersion": ".".join(str(part) for part in sys.version_info[:3])}


class LocalModelManager:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.runtime = self.directory / (".runtime-project" if os.environ.get("SPARK_MIND_PROJECT_RUNTIME") == "1" else ".runtime")
        self._lock = threading.RLock()
        self._resume = threading.Condition(self._lock)
        self._child = None
        self._thread = None
        self._cancelled = False
        self._work_lock = threading.Lock()
        self._state = {"status": "idle", "modelId": None, "stage": "", "error": ""}
        self._pip_temp = None
        self._runtime_sample = None
        self._download_proxy = None
        self._download_mode = "official"
        self._hardware_lock = threading.Lock()
        self._hardware = None
        self._hardware_time = 0

    def hardware(self, refresh=False):
        with self._hardware_lock:
            if refresh or self._hardware is None or time.monotonic() - self._hardware_time > 60:
                self._hardware = detect_hardware()
                self._hardware_time = time.monotonic()
            return dict(self._hardware)

    def _python(self):
        return self.runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def _weight_path(self, model_id):
        if not isinstance(model_id, str) or model_id not in MODELS:
            raise LocalModelError("请选择列表中的本地模型。")
        return self.directory / "weights" / model_id

    def _model_files(self, model_id):
        """Only the curated files and Hub sidecars inside this exact model folder."""
        target = self._weight_path(model_id)
        cache = target / ".cache" / "huggingface" / "download"
        folders = [target, target / ".cache", cache.parent, cache]
        for path in (self.directory, target.parent, *folders):
            _check_plain(path)
        files = []
        for folder in folders:
            if not folder.exists():
                continue
            for entry in folder.iterdir():
                _check_plain(entry)
                name = entry.name
                if not entry.is_file():
                    continue
                if folder == target and (name in TRACKING_FILES or is_model_file(name)):
                    files.append(entry)
                elif folder == cache.parent and name == ".gitignore" and entry.stat().st_size <= 4 and entry.read_bytes().strip() == b"*":
                    files.append(entry)
                elif (folder == cache.parent and name == "CACHEDIR.TAG" and entry.stat().st_size < 1024
                      and b"cache directory tag created by huggingface_hub." in entry.read_bytes()):
                    files.append(entry)
                elif folder == cache and _hub_sidecar(entry):
                    files.append(entry)
        return folders, files

    def _runtime_uses_project_python(self):
        if os.environ.get("SPARK_MIND_PROJECT_RUNTIME") != "1":
            return True
        try:
            lines = (self.runtime / "pyvenv.cfg").read_text(encoding="utf-8").splitlines()
            home = next(line.split("=", 1)[1].strip() for line in lines if line.lower().startswith("home ="))
            return os.path.samefile(home, sys.base_prefix)
        except (OSError, ValueError, StopIteration):
            return False

    def _preserve_old_project_runtime(self):
        root = self.directory.resolve()
        if self.runtime.is_symlink():
            raise LocalModelError("模型运行环境目录是链接，请检查 models 目录后重试。")
        source = self.runtime.resolve()
        target = root / (".runtime-project-backup-" + uuid.uuid4().hex)
        if source.parent != root or target.parent != root or target.exists():
            raise LocalModelError("无法安全保留旧的模型运行环境，请检查 models 目录。")
        source.rename(target)

    def _runtime_ready(self, flavor=None, *, for_download=False):
        try:
            info = json.loads((self.runtime / ".spark-mind-runtime.json").read_text(encoding="utf-8"))
            version = info.get("python")
            # A download-only dependency must not disable existing offline models.
            compatible = info.get("version") == RUNTIME_VERSION or (
                not for_download and info.get("version") == INFERENCE_VERSION)
            return (self._python().is_file() and compatible
                    and (flavor is None or info.get("flavor") == flavor)
                    and self._runtime_uses_project_python()
                    and isinstance(version, list) and len(version) == 2
                    and all(isinstance(part, int) and not isinstance(part, bool) for part in version)
                    and (3, 10) <= tuple(version) <= (3, 13))
        except (OSError, ValueError, AttributeError):
            return False

    def _runtime_python_version(self):
        try:
            result = _command([str(self._python()), "-c",
                               "import json,struct,sys; print(json.dumps([list(sys.version_info[:2]), struct.calcsize('P') * 8]))"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                              env=self._environment(for_download=True))
            version, bits = json.loads(result.stdout.strip()) if result.returncode == 0 else (None, None)
            if (isinstance(version, list) and len(version) == 2 and all(isinstance(part, int) for part in version)
                    and (3, 10) <= tuple(version) <= (3, 13) and bits == 64):
                return version
        except (OSError, subprocess.SubprocessError, ValueError, TypeError):
            pass
        return None

    def _model_ready(self, model_id):
        directory = self._weight_path(model_id)
        try:
            marker = json.loads((directory / ".spark-mind-model.json").read_text(encoding="utf-8"))
            if marker.get("modelId") != model_id or marker.get("repo") != MODELS[model_id]["repo"]:
                return False
            return all((directory / name).is_file() and (directory / name).stat().st_size
                       for name in REQUIRED_FILES | weight_files(directory))
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            return False

    def status(self, refresh_hardware=False):
        hardware = self.hardware(refresh_hardware)
        try:
            free = shutil.disk_usage(self.directory if self.directory.exists() else self.directory.parent).free
        except OSError:
            free = None
        with self._lock:
            state = dict(self._state)
            pip_temp = self._pip_temp
        progress = {"downloadedBytes": 0, "totalBytes": None, "bytesPerSecond": None,
                    "completedFiles": None, "totalFiles": None, "currentFiles": [], "scope": ""}
        if state.get("phase") == "runtime" and state.get("runtimeFile") and pip_temp:
            current = 0
            try:
                for path in pip_temp.rglob(state["runtimeFile"]):
                    if path.is_file():
                        current = max(current, path.stat().st_size)
            except OSError:
                pass
            now = time.monotonic()
            with self._lock:
                sample = self._runtime_sample
                speed = None
                if sample and sample[0] == state["runtimeFile"] and now > sample[1] and current >= sample[2]:
                    speed = int((current - sample[2]) / (now - sample[1]))
                self._runtime_sample = (state["runtimeFile"], now, current)
            progress.update({"downloadedBytes": current, "totalBytes": state.get("runtimeTotalBytes"),
                             "bytesPerSecond": speed, "currentFiles": [state["runtimeFile"]], "scope": "runtime-file"})
        elif state.get("phase") in ("download", "verify", "ready", "error") and state.get("modelId"):
            try:
                file = self._weight_path(state["modelId"]) / ".spark-mind-progress.json"
                recorded = json.loads(file.read_text(encoding="utf-8"))
                if recorded.get("jobId") == state.get("jobId"):
                    for key in ("downloadedBytes", "totalBytes", "bytesPerSecond", "completedFiles", "totalFiles", "currentFiles"):
                        progress[key] = recorded.get(key, progress[key])
                    updated_at = recorded.get("updatedAt")
                    if not isinstance(updated_at, (int, float)) or time.time() - updated_at > 5:
                        progress["bytesPerSecond"] = None
                    progress["scope"] = "model-total"
                    if state["status"] == "running" and recorded.get("phase") == "verify":
                        state["phase"] = "verify"
                        state["stage"] = "正在校验模型文件"
            except (OSError, ValueError, AttributeError):
                pass
        if state["status"] == "paused":
            state["stage"] = "下载已暂停"
            progress["bytesPerSecond"] = None
        if state.get("startedAt") is not None:
            finished_at = state.get("finishedAt")
            end = finished_at if isinstance(finished_at, (int, float)) else state.get("pausedAt", time.monotonic())
            progress["elapsedSeconds"] = max(0, int(end - state["startedAt"]))
        runtime_ready = self._runtime_ready()
        models = []
        for model_id, info in MODELS.items():
            try:
                has_files = bool(self._model_files(model_id)[1])
                downloaded = self._model_ready(model_id)
            except (OSError, LocalModelError):
                has_files = downloaded = False
            models.append({"id": model_id, **info, "hasFiles": has_files or downloaded,
                           "downloaded": downloaded, "ready": runtime_ready and downloaded})
        return {"hardware": hardware, "models": models, "deployment": {**state, **progress},
                "runtimeReady": runtime_ready, "freeBytes": free, "directory": "models/weights"}

    def _set_state(self, **changes):
        with self._lock:
            self._state.update(changes)

    def start_deploy(self, model_id, force=False, download_proxy=None):
        if not isinstance(model_id, str) or model_id not in MODELS or not isinstance(force, bool):
            raise LocalModelError("请选择列表中的本地模型。")
        try:
            proxy = validate_download_proxy(download_proxy)
        except ValueError as exc:
            raise LocalModelError(str(exc)) from exc
        hardware = self.hardware()
        if not hardware["supportedPython"]:
            raise LocalModelError("内置运行环境不兼容，请使用 64 位 Windows 版 DotMind。")
        with self._lock:
            if self._state["status"] in ("running", "paused") or self._work_lock.locked():
                raise LocalModelBusy("本地模型正在部署或推理，请等待完成。")
            self._state = {"status": "running", "modelId": model_id, "phase": "prepare", "stage": "正在准备运行环境",
                           "error": "", "jobId": uuid.uuid4().hex, "startedAt": time.monotonic(),
                           "runtimeDetail": "", "runtimeFile": "", "runtimeTotalBytes": None}
            self._runtime_sample = None
            self._cancelled = False
            self._download_proxy = proxy
            self._thread = threading.Thread(target=self._deploy, args=(model_id, hardware["runtime"], force), daemon=True)
            self._thread.start()

    def _signal(self, action):
        if self._child and self._child.stdin:
            try:
                self._child.stdin.write(action)
                self._child.stdin.flush()
            except OSError:
                pass  # The child has finished. The parent also checks at stage boundaries.

    def _checkpoint(self):
        with self._resume:
            while self._state["status"] == "paused" and not self._cancelled:
                self._resume.wait()
            if self._cancelled:
                raise _Cancelled

    def pause_deploy(self, model_id):
        self._weight_path(model_id)
        with self._resume:
            if self._state["status"] != "running" or model_id != self._state["modelId"]:
                raise LocalModelBusy("该模型没有正在进行的下载。")
            self._state.update(status="paused", pausedAt=time.monotonic())
            self._signal("p")

    def resume_deploy(self, model_id, download_proxy=None):
        self._weight_path(model_id)
        if download_proxy is not None:
            try:
                proxy = validate_download_proxy(download_proxy)
            except ValueError as exc:
                raise LocalModelError(str(exc)) from exc
        with self._resume:
            if self._state["status"] != "paused" or model_id != self._state["modelId"] or self._cancelled:
                raise LocalModelBusy("该模型没有暂停的下载。")
            if download_proxy is not None:
                self._download_proxy = proxy
            self._state["startedAt"] += time.monotonic() - self._state.pop("pausedAt")
            self._state["status"] = "running"
            self._runtime_sample = None
            self._signal("r")
            self._resume.notify_all()

    def _reserve_model(self):
        with self._lock:
            if self._state["status"] in ("running", "paused") or not self._work_lock.acquire(blocking=False):
                raise LocalModelBusy("本地模型正在使用，请稍后重试。")

    def delete_model(self, model_id):
        self._weight_path(model_id)
        thread = None
        with self._resume:
            if self._state["status"] == "paused" and self._state["modelId"] == model_id:
                self._cancelled = True
                self._signal("x")
                self._resume.notify_all()
                thread = self._thread
            elif self._state["status"] in ("running", "paused"):
                raise LocalModelBusy("请先暂停当前模型下载或等待其完成。")
        if thread:
            thread.join(timeout=20)
        self._reserve_model()
        try:
            folders, files = self._model_files(model_id)
            for path in files:
                path.unlink(missing_ok=True)
            for folder in reversed(folders):
                if folder.exists() and not any(folder.iterdir()):
                    folder.rmdir()
            with self._lock:
                if self._state["modelId"] == model_id:
                    self._state = {"status": "idle", "modelId": None, "stage": "", "error": ""}
        except OSError as exc:
            raise LocalModelError("无法删除模型，请检查文件占用情况和目录权限。") from exc
        finally:
            self._work_lock.release()

    def _spawn_download(self, command, **kwargs):
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        with self._resume:
            self._checkpoint()
            self._child = subprocess.Popen(command, stdin=subprocess.PIPE, text=True,
                                           encoding="utf-8", errors="replace", **kwargs)
            return self._child

    def _wait_download(self, process, timeout):
        # Suspend the timeout budget too. A long pause need not restart a large wheel.
        try:
            while True:
                with self._resume:
                    while self._state["status"] == "paused" and not self._cancelled:
                        self._resume.wait()
                start = time.monotonic()
                try:
                    code = process.wait(timeout=min(timeout, 0.5))
                    self._checkpoint()
                    return code
                except subprocess.TimeoutExpired:
                    timeout -= time.monotonic() - start
                    if timeout <= 0:
                        process.kill()
                        process.wait()
                        self._checkpoint()
                        raise
        finally:
            with self._lock:
                self._child = None
                if getattr(process, "stdin", None):
                    process.stdin.close()

    def _environment(self, for_download=False, for_model=False):
        env = os.environ.copy()
        for key in ("PYTHONHOME", "PYTHONPATH", "PYTHONSAFEPATH", "PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER"):
            env.pop(key, None)
        env.update({"HF_HOME": str(self.directory / ".cache"), "HF_HUB_DISABLE_TELEMETRY": "1",
                    "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "PYTHONIOENCODING": "utf-8",
                    "PYTHONUTF8": "1", "TOKENIZERS_PARALLELISM": "false", "PIP_NO_INPUT": "1",
                    "PYTHONNOUSERSITE": "1"})
        with self._lock:
            proxy = dict(self._download_proxy or {})
        if for_download:
            env = apply_pip_source(proxy_environment(env, proxy or None), self._download_mode)
            if for_model:
                env["HF_ENDPOINT"] = HF_MIRROR if self._download_mode == "mirror" else "https://huggingface.co"
                # Keep resumable HTTP transfers under the same pause control as pip.
                env["HF_HUB_DISABLE_XET"] = "1"
        return env

    def _install_command(self, command, timeout):
        if len(command) >= 4 and command[1:4] == ["-m", "pip", "install"]:
            return self._run_pip(command, timeout)
        try:
            result = _command(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout, env=self._environment(for_download=True))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LocalModelError("运行环境准备失败或超时，请检查应用目录权限和磁盘空间后重试。") from exc
        if result.returncode:
            detail = pip_failure_detail((result.stderr or "").splitlines())
            LOG.warning("Local model setup command failed (exit code %s): %s", result.returncode, detail)
            raise LocalModelError(f"运行环境准备失败（退出码 {result.returncode}）。{detail}")

    def _run_pip(self, command, timeout):
        env = self._environment(for_download=True)
        if self._pip_temp:
            env.update({"TMP": str(self._pip_temp), "TEMP": str(self._pip_temp), "TMPDIR": str(self._pip_temp)})
        env["PYTHONUNBUFFERED"] = "1"
        if command[1:3] == ["-m", "pip"]:
            command = [command[0], __file__, *command[2:]]
        try:
            process = self._spawn_download(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1, env=env)
        except OSError as exc:
            raise LocalModelError("无法安装模型运行组件，请检查应用目录权限后重试。") from exc

        recent = deque(maxlen=80)

        def read_output():
            if process.stdout:
                for line in process.stdout:
                    recent.append(line[:2048])
                    event = pip_progress_event(line)
                    if event:
                        self._set_state(**event)

        reader = threading.Thread(target=read_output, daemon=True)
        reader.start()
        try:
            code = self._wait_download(process, timeout)
        except subprocess.TimeoutExpired as exc:
            raise LocalModelError("运行环境下载超时，请检查网络后重试。") from exc
        finally:
            reader.join(timeout=2)
            if process.stdout:
                process.stdout.close()
        if code:
            detail = pip_failure_detail(recent)
            LOG.warning("Local runtime installation failed (exit code %s): %s", code, detail)
            stage = self._state.get("stage") or "运行环境准备"
            raise LocalModelError(f"{stage}失败（退出码 {code}）。{detail}")

    def _prepare_runtime(self, flavor, force=False):
        marker = self.runtime / ".spark-mind-runtime.json"
        self.directory.mkdir(parents=True, exist_ok=True)
        if os.environ.get("SPARK_MIND_PROJECT_RUNTIME") == "1" and self.runtime.exists() and not self._runtime_uses_project_python():
            self._preserve_old_project_runtime()
        marker.unlink(missing_ok=True)
        if not self._python().is_file():
            self._install_command([sys.executable, "-m", "venv", str(self.runtime)], 300)
        elif os.name == "nt" and not (self.runtime / "Lib/site-packages/pip/__main__.py").is_file():
            # Closing the app during the first installation can interrupt ensurepip.
            self._install_command([str(self._python()), "-m", "ensurepip", "--upgrade", "--default-pip"], 300)
        runtime_version = self._runtime_python_version()
        if runtime_version is None:
            raise LocalModelError("模型运行环境无法启动，请检查应用目录权限并重试。原有模型文件仍保留。")
        python = str(self._python())
        pip = [python, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--progress-bar", "off"]
        torch_version = "torch==2.7.1" if sys.platform == "darwin" else f"torch==2.7.1+{flavor}"
        torch = pip + (["--force-reinstall"] if force else []) + [torch_version]
        if flavor != "apple":
            if self._download_mode == "mirror":
                torch += ["--find-links", f"{ALIYUN_TORCH}/{flavor}/"]
            else:
                torch += ["--index-url", f"https://download.pytorch.org/whl/{flavor}"]
        stages = (
            ("正在更新安装工具", pip + ["pip>=25.3,<27"], 600),
            ("正在下载并安装 PyTorch", torch, 3600),
            # HTTPX reads ALL_PROXY even when HTTP_PROXY and HTTPS_PROXY are set.
            ("正在下载并安装模型运行组件", pip + [f"transformers=={TRANSFORMERS_VERSION}",
                                                    f"huggingface_hub=={HUB_VERSION}", "httpx[socks]", "jinja2>=3.1"], 1800),
        )
        with tempfile.TemporaryDirectory(prefix=".spark-pip-", dir=self.directory) as temporary:
            self._pip_temp = Path(temporary)
            try:
                for stage, command, timeout in stages:
                    self._checkpoint()
                    self._set_state(phase="runtime", stage=stage, runtimeDetail="正在连接下载源",
                                    runtimeFile="", runtimeTotalBytes=None)
                    self._install_command(command, timeout)
            finally:
                self._pip_temp = None
        self._checkpoint()
        self._set_state(phase="verify-runtime", stage="正在检查运行环境", runtimeFile="", runtimeTotalBytes=None)
        self._install_command([python, "-c", "import socksio; from transformers import LlamaForCausalLM, Lfm2ForCausalLM"], 120)
        marker.write_text(json.dumps({"version": RUNTIME_VERSION, "flavor": flavor, "python": runtime_version}), encoding="utf-8")

    def _deploy(self, model_id, flavor, force=False):
        try:
            with self._work_lock:
                self._checkpoint()
                self._model_files(model_id)
                needs_weights = force or not self._model_ready(model_id)
                needs_runtime = force or not self._runtime_ready(flavor, for_download=needs_weights)
                if needs_runtime or needs_weights:
                    self._set_state(stage="正在检测网络连接")
                    result = detect_download_source(proxy_environment(os.environ, self._download_proxy))
                    self._checkpoint()
                    self._download_mode = result["mode"]
                    if self._download_mode == "offline":
                        raise LocalModelError(NETWORK_ERROR)
                    source = "清华源（Python）、阿里云（PyTorch）、HF 镜像（模型）" if self._download_mode == "mirror" else "默认源"
                    self._set_state(downloadSource=source)
                if needs_runtime:
                    self._prepare_runtime(flavor, force)
                if needs_weights:
                    self._checkpoint()
                    target = self._weight_path(model_id)
                    target.mkdir(parents=True, exist_ok=True)
                    (target / ".spark-mind-model.json").unlink(missing_ok=True)
                    self._set_state(phase="download", stage="正在下载模型文件")
                    command = [str(self._python()), str(WORKER), "download", MODELS[model_id]["repo"], str(target)]
                    with self._lock:
                        job_id = self._state.get("jobId", "")
                    command += ["--progress-file", str(target / ".spark-mind-progress.json"), "--job-id", job_id]
                    if force:
                        command.append("--force")
                    try:
                        result = _command(command, deployment=self, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          timeout=21600, env=self._environment(for_download=True, for_model=True))
                    except (OSError, subprocess.TimeoutExpired) as exc:
                        raise LocalModelError("模型下载失败或超时，请检查网络和磁盘空间后重试。") from exc
                    if result.returncode:
                        LOG.warning("Local model download failed (exit code %s)", result.returncode)
                        if self._download_mode == "mirror":
                            raise LocalModelError("模型下载或检查失败。HF 镜像可能受代理出口或文件 CDN 影响，请检查网络、调整下载代理后重试。")
                        raise LocalModelError("模型下载或检查失败，请检查网络、下载代理和磁盘空间后重试。")
                    (target / ".spark-mind-model.json").write_text(json.dumps({"modelId": model_id, "repo": MODELS[model_id]["repo"]}), encoding="utf-8")
                    if not self._model_ready(model_id):
                        raise LocalModelError("模型文件不完整，请重新部署。")
                with self._resume:
                    self._checkpoint()
                    self._set_state(status="ready", phase="ready", stage="部署完成，可以使用本地模型", error="", finishedAt=time.monotonic())
        except _Cancelled:
            with self._lock:
                self._state = {"status": "idle", "modelId": None, "stage": "", "error": ""}
        except (LocalModelError, OSError) as exc:
            self._set_state(status="error", phase="error", stage="部署未完成", error=str(exc) if isinstance(exc, LocalModelError) else "无法写入应用的模型目录，请检查权限和磁盘空间。", finishedAt=time.monotonic())
        except Exception:
            LOG.exception("Unexpected local model deployment failure")
            self._set_state(status="error", phase="error", stage="部署未完成", error="本地部署发生意外错误，请重试。", finishedAt=time.monotonic())

    def infer(self, model_id, messages):
        if not isinstance(model_id, str) or model_id not in MODELS:
            raise LocalModelError("请选择列表中的本地模型。")
        self._reserve_model()
        try:
            if not self._runtime_ready() or not self._model_ready(model_id):
                raise LocalModelError("请先在模型设置中下载所选的本地模型。")
            command = [str(self._python()), str(WORKER), "infer", str(self._weight_path(model_id)), str(MODELS[model_id]["vramMb"])]
            try:
                result = _command(command, input=json.dumps({"messages": messages}, ensure_ascii=False),
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, env=self._environment())
            except subprocess.TimeoutExpired as exc:
                raise LocalModelError("本地模型运行超时，请尝试较小的模型或释放内存。") from exc
            except OSError as exc:
                raise LocalModelError("无法启动本地推理环境，请重新部署该模型。") from exc
            if result.returncode:
                LOG.warning("Local inference failed (exit code %s)", result.returncode)
                raise LocalModelError("本地推理失败，请检查可用内存、显存或重新部署模型。")
            try:
                output = json.loads(result.stdout.strip().splitlines()[-1])
                if not isinstance(output.get("content"), str) or not isinstance(output.get("device"), str):
                    raise ValueError
                return output
            except (ValueError, IndexError, AttributeError) as exc:
                raise LocalModelError("本地模型返回的内容无法读取，请重试。") from exc
        finally:
            self._work_lock.release()


if __name__ == "__main__":
    _download_child()
