"""Create the backend's project-local virtual environment and install dependencies."""

import json
import os
import subprocess
import sys
from pathlib import Path

from download_proxy import proxy_environment
from download_sources import NETWORK_ERROR, apply_pip_source, detect_download_source


BACKEND = Path(__file__).resolve().parent
VENV = BACKEND / (".venv-project" if os.environ.get("SPARK_MIND_PROJECT_RUNTIME") == "1" else ".venv")
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def install_environment(project):
    workspace = project / "draft" / ".workspace.json"
    proxy = None
    try:
        proxy = json.loads(workspace.read_text(encoding="utf-8")).get("downloadProxy")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        print(f"无法读取 {workspace} 中的代理设置，后端依赖安装将使用当前网络环境。", flush=True)
    try:
        return proxy_environment(os.environ, proxy)
    except ValueError as exc:
        raise RuntimeError(f"下载代理设置无效，请检查 {workspace}。") from exc


def setup():
    if not VENV.exists():
        print(f"正在创建 {VENV.name}…", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
    if not PYTHON.is_file():
        raise RuntimeError(f"{VENV} 已存在但不完整，请检查该目录后重新运行。")
    env = install_environment(BACKEND.parent)
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    env["PYTHONNOUSERSITE"] = "1"
    mode = os.environ.get("SPARK_MIND_DOWNLOAD_MODE")
    if mode not in ("official", "mirror"):
        print("正在检测网络连接…", flush=True)
        mode = detect_download_source(env)["mode"]
    if mode == "offline":
        raise RuntimeError(NETWORK_ERROR)
    env = apply_pip_source(env, mode)
    print("后端依赖下载源：" + ("清华源" if mode == "mirror" else "默认源"), flush=True)
    print(f"正在为 {VENV.name} 安装后端依赖…", flush=True)
    subprocess.run([str(PYTHON), "-m", "pip", "install", "-r", str(BACKEND / "requirements.txt")], env=env, check=True)
    print("后端环境准备完成。", flush=True)


if __name__ == "__main__":
    try:
        setup()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"后端环境准备失败：{exc}", file=sys.stderr)
        sys.exit(1)
