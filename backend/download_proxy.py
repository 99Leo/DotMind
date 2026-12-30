"""Validate the optional, non-credentialed proxy used for model downloads."""

import os
import re
from urllib.parse import urlsplit


DEFAULT_DOWNLOAD_PROXY = {"enabled": False, "httpProxy": "", "httpsProxy": ""}


def normalize_proxy_address(value):
    if not isinstance(value, str) or len(value) > 512:
        raise ValueError("代理地址格式无效。")
    value = value.strip()
    if not value:
        return ""
    if any(char.isspace() or ord(char) < 32 for char in value) or any(char in value for char in "\\?#"):
        raise ValueError("代理地址格式无效，请输入地址和端口。")
    if re.fullmatch(r"[0-9]+", value):
        value = "127.0.0.1:" + value
    if "://" not in value:
        value = "http://" + value
    try:
        parsed = urlsplit(value)
        port = parsed.port
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or "%" in parsed.netloc or port is None or port == 0
                or parsed.username is not None or parsed.password is not None or parsed.path not in ("", "/")):
            raise ValueError
    except ValueError as exc:
        raise ValueError("代理地址需要使用 HTTP 或 HTTPS，包含有效端口，且不能包含账号、密码或路径。") from exc
    return f"{parsed.scheme}://{parsed.netloc}"


def validate_download_proxy(value):
    if value is None:
        return DEFAULT_DOWNLOAD_PROXY.copy()
    if not isinstance(value, dict) or set(value) != set(DEFAULT_DOWNLOAD_PROXY) or not isinstance(value["enabled"], bool):
        raise ValueError("下载代理设置格式无效。")
    http_proxy = normalize_proxy_address(value["httpProxy"])
    https_proxy = normalize_proxy_address(value["httpsProxy"])
    if value["enabled"] and not (http_proxy or https_proxy):
        raise ValueError("启用下载代理时，请至少填写一个代理地址。")
    return {"enabled": value["enabled"], "httpProxy": http_proxy, "httpsProxy": https_proxy}


def proxy_environment(base_environment, value):
    """Return a child-process environment; never alter the parent process."""
    env = dict(base_environment)
    proxy = validate_download_proxy(value)
    if not proxy["enabled"]:
        return env
    http_proxy = proxy["httpProxy"] or proxy["httpsProxy"]
    https_proxy = proxy["httpsProxy"] or proxy["httpProxy"]
    for key in list(env):
        if key.lower() in ("http_proxy", "https_proxy", "all_proxy", "no_proxy", "pip_proxy"):
            env.pop(key, None)
    env.update({"HTTP_PROXY": http_proxy, "HTTPS_PROXY": https_proxy, "NO_PROXY": ""})
    if os.name != "nt":
        env.update({"http_proxy": http_proxy, "https_proxy": https_proxy, "no_proxy": ""})
    return env
