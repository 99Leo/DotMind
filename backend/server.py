"""Private application handlers for the desktop bridge."""

import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests
from flask import Flask, jsonify, request
from http_response import read_limited
from local_models import LocalModelBusy, LocalModelError, LocalModelManager
from prompt_design import MODES, build_messages, local_branches
from research import search_web
from workspace_store import MAX_WORKSPACE_BYTES, WorkspaceConflict, read_media, read_workspace, upload_media, write_workspace

PROJECT = Path(__file__).resolve().parent.parent
app = Flask(__name__, static_folder=None)
app.json.ensure_ascii = False
app.json.sort_keys = False
app.config["MAX_CONTENT_LENGTH"] = MAX_WORKSPACE_BYTES + 64 * 1024
app.config["DRAFT_DIR"] = PROJECT / "draft"
app.config["LOCAL_MODEL_MANAGER"] = LocalModelManager(PROJECT / "models")


def is_loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def completion_url(base_url):
    """Allow HTTPS providers and HTTP only for a local model server."""
    if not isinstance(base_url, str) or len(base_url) > 2048:
        raise ValueError("请输入有效的 API 地址。")
    try:
        parts = urlsplit(base_url.strip())
        host = parts.hostname
        # Accessing port also validates malformed port numbers.
        _ = parts.port
    except ValueError as exc:
        raise ValueError("请输入有效的 API 地址。") from exc
    if (not host or parts.username or parts.password or parts.query or parts.fragment
            or parts.scheme not in ("http", "https")):
        raise ValueError("API 地址格式无效，请使用以 /v1 结尾的地址。")
    if parts.scheme == "http" and not is_loopback(host):
        raise ValueError("远程模型服务必须使用 HTTPS；HTTP 仅支持本机服务。")
    path = parts.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _json_suggestions(content):
    try:
        return json.loads(content)
    except (json.JSONDecodeError, RecursionError) as exc:
        # Some models surround a valid JSON answer with a sentence.
        decoder = json.JSONDecoder()
        for index, match in enumerate(re.finditer(r"[\[{]", content)):
            if index >= 32:
                break
            try:
                candidate, _end = decoder.raw_decode(content, match.start())
                if isinstance(candidate, (list, dict)):
                    return candidate
            except (json.JSONDecodeError, RecursionError):
                continue
        raise ValueError("模型返回的内容不是有效的 JSON，请重试或更换模型。") from exc


def parse_suggestions(content, valid_source_ids=(), *, local=False):
    if not isinstance(content, str):
        raise ValueError("模型没有返回可读取的文本。")
    content = re.sub(r"<think>.*?(?:</think>|$)", "", content, flags=re.S).strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.I).strip()
    if local and not content.startswith(("[", "{")):
        data = local_branches(content)
    else:
        data = _json_suggestions(content)
    if isinstance(data, dict):
        data = data.get("ideas", data.get("suggestions", data.get("children")))
    if not isinstance(data, list):
        raise ValueError("模型没有返回建议列表，请重试。")

    count = 0

    def clean(item, depth=0):
        nonlocal count
        if count >= 40 or depth > 3:
            return None
        if isinstance(item, str):
            item = {"content": item, "children": []}
        if not isinstance(item, dict) or not isinstance(item.get("content"), str):
            return None
        title = item["content"].strip()[:160]
        if not title:
            return None
        count += 1
        children = item.get("children", [])
        if not isinstance(children, list):
            children = []
        result = {"content": title, "children": [n for child in children[:12] if (n := clean(child, depth + 1))]}
        source_ids = item.get("source_ids", item.get("sourceIds", []))
        if isinstance(source_ids, list):
            safe_ids = []
            for source_id in source_ids[:12]:
                if isinstance(source_id, str) and len(source_id) <= 3 and source_id.isascii() and source_id.isdigit():
                    source_id = int(source_id)
                if isinstance(source_id, int) and not isinstance(source_id, bool) and source_id in valid_source_ids and source_id not in safe_ids:
                    safe_ids.append(source_id)
            if safe_ids:
                result["sourceIds"] = safe_ids[:3]
        return result

    result = [n for item in data[:12] if (n := clean(item))]
    if not result:
        raise ValueError("模型没有返回有效建议，请重试。")
    return result


@app.before_request
def private_requests_only():
    # The desktop bridge constructs requests in-process and never forwards browser headers.
    if request.host != "localhost" or "Origin" in request.headers:
        return jsonify(error="只允许应用内部请求。"), 403


def uncached_json(data):
    response = jsonify(data)
    response.cache_control.no_store = True
    return response


@app.get("/api/health")
def health():
    return jsonify(status="ok")


@app.post("/api/media/<any(upload,read):operation>")
def transfer_media(operation):
    upload = operation == "upload"
    if request.content_length and request.content_length > (528 * 1024 if upload else 4096):
        return jsonify(error="附件分块过大。"), 413
    data = request.get_json(silent=True)
    expected = {"item", "offset", "data"} if upload else {"path", "offset"}
    if not isinstance(data, dict) or data.keys() != expected:
        return jsonify(error="附件请求格式无效。"), 400
    try:
        if upload:
            upload_media(app.config["DRAFT_DIR"], **data)
            return jsonify(ok=True)
        return uncached_json({"data": read_media(app.config["DRAFT_DIR"], **data)})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except FileNotFoundError:
        return jsonify(error="附件不存在或已损坏，请重新添加。"), 404
    except OSError:
        return jsonify(error="无法访问附件，请检查磁盘空间和目录权限。"), 500


@app.get("/api/local-models")
def local_models():
    status = app.config["LOCAL_MODEL_MANAGER"].status(refresh_hardware=request.args.get("refresh") == "1")
    return uncached_json(status)


@app.post("/api/local-models/<any(deploy,pause,resume,delete):action>")
def manage_local_model(action):
    data = request.get_json(silent=True)
    allowed = {"modelId"}
    if action in ("deploy", "resume"):
        allowed.add("downloadProxy")
    if action == "deploy":
        allowed.add("force")
    if not isinstance(data, dict) or not isinstance(data.get("modelId"), str) or data.keys() - allowed:
        return jsonify(error="请选择要操作的本地模型。"), 400
    manager = app.config["LOCAL_MODEL_MANAGER"]
    model_id = data["modelId"]
    try:
        if action == "pause":
            manager.pause_deploy(model_id)
            return jsonify(status="paused")
        if action == "delete":
            manager.delete_model(model_id)
            return jsonify(status="deleted")
        if action == "resume":
            manager.resume_deploy(model_id, data.get("downloadProxy"))
        else:
            manager.start_deploy(model_id, data.get("force", False), data.get("downloadProxy"))
    except LocalModelBusy as exc:
        return jsonify(error=str(exc)), 409
    except LocalModelError as exc:
        return jsonify(error=str(exc)), 400
    except OSError:
        return jsonify(error="无法访问模型文件，请检查磁盘空间和文件夹权限。"), 500
    return jsonify(status="started"), 202


@app.post("/api/research")
def research():
    if request.content_length is not None and request.content_length > 4096:
        return jsonify(error="搜索请求过大。"), 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"query"}:
        return jsonify(error="请输入搜索词。"), 400
    try:
        result = search_web(data["query"])
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return uncached_json(result)


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(error="请求内容过大。"), 413


@app.get("/api/workspace")
def get_workspace():
    folders = {}
    try:
        workspace, revision = read_workspace(app.config["DRAFT_DIR"], folders=folders)
    except (OSError, ValueError):
        return jsonify(error="无法打开项目库，请检查 draft 目录及项目文件的格式和访问权限。"), 500
    return uncached_json({"workspace": workspace, "revision": revision, "folders": folders})


@app.put("/api/workspace")
def put_workspace():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"workspace", "revision"} or not isinstance(data["revision"], str):
        return jsonify(error="工作区请求格式无效。"), 400
    try:
        # Validate the address before it can be persisted, including embedded credentials.
        model = data["workspace"].get("model", {}) if isinstance(data["workspace"], dict) else {}
        if isinstance(model, dict):
            completion_url(model.get("baseUrl"))
            for provider in ("ollama", "openai"):
                if isinstance(model.get(provider), dict):
                    completion_url(model[provider].get("baseUrl"))
        folders = {}
        revision = write_workspace(app.config["DRAFT_DIR"], data["workspace"], data["revision"], folders=folders)
    except WorkspaceConflict:
        return jsonify(code="conflict", error="项目库已被其他程序修改。请先导出当前修改，再重新打开应用。"), 409
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except OSError:
        return jsonify(error="无法保存到 draft 目录，请检查访问权限和磁盘空间。"), 500
    return jsonify(revision=revision, folders=folders)


@app.post("/api/brainstorm")
def brainstorm():
    if request.content_length is not None and request.content_length > 128 * 1024:
        return jsonify(error="请求内容过大。"), 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="请求内容必须是 JSON 对象。"), 400
    config = data.get("config")
    if not isinstance(config, dict):
        return jsonify(error="请先配置模型服务。"), 400
    provider = config.get("provider", "ollama")
    if provider not in ("local", "ollama", "openai"):
        return jsonify(error="请选择有效的模型服务。"), 400
    if provider != "local":
        try:
            url = completion_url(config.get("baseUrl"))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        model = config.get("model")
        if not isinstance(model, str) or not model.strip() or len(model) > 200:
            return jsonify(error="请输入模型名称。"), 400
    api_key = config.get("apiKey", "")
    topic = data.get("topic")
    mode = data.get("mode")
    if not isinstance(api_key, str) or len(api_key) > 4096 or "\n" in api_key or "\r" in api_key:
        return jsonify(error="API Key 格式无效。"), 400
    if not isinstance(topic, str) or not topic.strip() or len(topic) > 500:
        return jsonify(error="请选择有效的节点。"), 400
    if not isinstance(mode, str) or mode not in MODES:
        return jsonify(error="请选择有效的思考方式。"), 400
    context = data.get("context", "")
    instruction = data.get("instruction", "")
    if not isinstance(context, str) or not isinstance(instruction, str):
        return jsonify(error="上下文格式无效。"), 400
    path = data.get("path", [])
    if not isinstance(path, list) or len(path) > 13 or any(not isinstance(item, str) or len(item) > 160 for item in path):
        return jsonify(error="节点路径格式无效。"), 400
    use_web = data.get("webSearch", False)
    if not isinstance(use_web, bool):
        return jsonify(error="联网搜索设置无效。"), 400
    research_result = None
    if use_web:
        query = data.get("searchQuery", "")
        if not isinstance(query, str) or len(query.strip()) > 160:
            return jsonify(error="搜索词需要是 1 至 160 个字符。"), 400
        try:
            research_result = search_web(query.strip() or topic.strip())
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
    prompt_sources = research_result["sources"][:3] if research_result else []
    valid_source_ids = {source["id"] for source in prompt_sources}
    messages = build_messages(topic, mode, context, instruction, path, prompt_sources, local=provider == "local")
    if provider == "local":
        try:
            result = app.config["LOCAL_MODEL_MANAGER"].infer(config.get("localModel"), messages)
            suggestions = parse_suggestions(result["content"], valid_source_ids, local=True)
        except LocalModelBusy as exc:
            return jsonify(error=str(exc)), 409
        except (LocalModelError, ValueError) as exc:
            return jsonify(error=str(exc)), 502
        return jsonify(suggestions=suggestions, device=result["device"], research=research_result)

    api_key = api_key.strip()
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    payload = {"model": model.strip(), "temperature": 0.7, "messages": messages}
    try:
        with requests.post(url, json=payload, headers=headers, timeout=(10, 90),
                           allow_redirects=False, stream=True) as response:
            if not 200 <= response.status_code < 300:
                return jsonify(error=f"模型服务返回 HTTP {response.status_code}，请检查地址、模型和 API Key。"), 502
            response_data = json.loads(read_limited(response, "模型响应过大。"))
        content = response_data["choices"][0]["message"]["content"]
        suggestions = parse_suggestions(content, valid_source_ids)
    except requests.Timeout:
        return jsonify(error="模型响应超时，请检查服务是否运行或稍后重试。"), 504
    except requests.RequestException:
        return jsonify(error="无法连接模型服务，请检查 API 地址和网络。"), 502
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        message = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("模型") else "模型响应格式无效，请检查服务是否兼容 Chat Completions。"
        return jsonify(error=message), 502
    return jsonify(suggestions=suggestions, research=research_result)
