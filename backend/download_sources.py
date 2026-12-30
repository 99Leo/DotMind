"""Choose download sources without changing the application's network settings."""

import concurrent.futures
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


TUNA_PYPI = "https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple"
ALIYUN_TORCH = "https://mirrors.aliyun.com/pytorch-wheels"
HF_MIRROR = "https://hf-mirror.com"
NETWORK_ERROR = "无法连接谷歌和百度，无法选择下载源。请检查网络或下载代理后重试。"


def source_for_connectivity(google, baidu):
    if google:
        return "official"
    if baidu:
        return "mirror"
    return "offline"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _probe(url, google=False):
    opener = urllib.request.build_opener(_NoRedirect())
    request = urllib.request.Request(url, headers={"User-Agent": "DotMind-Setup/1.0"})
    try:
        with opener.open(request, timeout=5) as response:
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
    except (OSError, ValueError):
        return False
    return status == 204 if google else 200 <= status < 400


def _check_connectivity():
    # Separate openers and threads keep the two independent checks bounded.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        google = pool.submit(_probe, "https://www.google.com/generate_204", True)
        baidu = pool.submit(_probe, "https://www.baidu.com/")
        return {"google": google.result(), "baidu": baidu.result()}


def detect_download_source(env):
    """Probe in a child process so its proxy environment cannot affect other requests."""
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--probe"],
                                env=env, capture_output=True, text=True, encoding="utf-8",
                                timeout=15, check=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        connectivity = json.loads(result.stdout)
        google, baidu = connectivity["google"], connectivity["baidu"]
        if not isinstance(google, bool) or not isinstance(baidu, bool):
            raise ValueError("Invalid network probe result")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        google, baidu = False, False
    return {"mode": source_for_connectivity(google, baidu), "google": google, "baidu": baidu}


def apply_pip_source(env, mode):
    result = dict(env)
    if mode == "mirror":
        # An inherited extra index could otherwise override the selected mirror.
        result.pop("PIP_EXTRA_INDEX_URL", None)
        result["PIP_INDEX_URL"] = TUNA_PYPI
    return result


if __name__ == "__main__" and sys.argv[1:] == ["--probe"]:
    print(json.dumps(_check_connectivity()))
