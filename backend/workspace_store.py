"""Local projects in draft/<name>/project.json, with a shared settings index."""

import hashlib
import json
import os
import re
import tempfile
import threading
from contextlib import ExitStack, suppress
from pathlib import Path

from download_proxy import DEFAULT_DOWNLOAD_PROXY, validate_download_proxy
from media_store import check_path as _check_path, media_store, validate_media

MAX_WORKSPACE_BYTES = 8 * 1024 * 1024
DEFAULT_MODEL = {"baseUrl": "http://127.0.0.1:11434/v1", "model": "gemma4:e2b"}
DEFAULT_PREFERENCES = {"defaultView": "map", "showHints": True}
_lock = threading.RLock()
_INDEX = ".workspace.json"
_PROJECT = "project.json"
_DEVICE = re.compile(r"^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|CLOCK\$|(?:COM|LPT)[1-9¹²³]) *(?:\.|$)", re.I)


class WorkspaceConflict(Exception):
    """Another writer changed the file since the client loaded it."""


def empty_workspace():
    return {"version": 1, "maps": [], "activeId": "", "model": DEFAULT_MODEL.copy(),
            "preferences": DEFAULT_PREFERENCES.copy(), "downloadProxy": DEFAULT_DOWNLOAD_PROXY.copy()}


def validate_workspace(workspace):
    required = {"version", "maps", "activeId", "model"}
    if not isinstance(workspace, dict) or not required <= set(workspace) or set(workspace) - (required | {"preferences", "downloadProxy"}) or workspace["version"] != 1:
        raise ValueError("工作区格式或版本无效。")
    maps = workspace["maps"]
    model = workspace["model"]
    if not isinstance(maps, list) or len(maps) > 100:
        raise ValueError("工作区最多支持 100 个导图。")
    model_required = {"baseUrl", "model"}
    model_optional = {"provider", "localModel", "ollama", "openai"}
    if not isinstance(model, dict) or not model_required <= set(model) or set(model) - (model_required | model_optional):
        raise ValueError("模型设置格式无效，API Key 不会保存到文件中。")
    if model.get("provider", "ollama") not in ("local", "ollama", "openai"):
        raise ValueError("模型服务类型无效。")
    if "localModel" in model and (not isinstance(model["localModel"], str) or not model["localModel"] or len(model["localModel"]) > 128):
        raise ValueError("本地模型设置无效。")
    preferences = workspace.get("preferences", DEFAULT_PREFERENCES)
    if (not isinstance(preferences, dict) or set(preferences) != {"defaultView", "showHints"}
            or preferences["defaultView"] not in ("map", "outline") or not isinstance(preferences["showHints"], bool)):
        raise ValueError("基础设置格式无效。")
    if "downloadProxy" in workspace:
        validate_download_proxy(workspace["downloadProxy"])
    for settings in [model] + [model[key] for key in ("ollama", "openai") if key in model]:
        if not isinstance(settings, dict) or (settings is not model and set(settings) != model_required):
            raise ValueError("模型设置格式无效，API Key 不会保存到文件中。")
        for field, limit in (("baseUrl", 2048), ("model", 200)):
            value = settings[field]
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                raise ValueError("模型设置格式无效。")

    required_map_fields = {"id", "title", "updatedAt", "root"}
    allowed_map_fields = required_map_fields | {"layout", "theme", "template"}
    required_node_fields = {"id", "content", "children"}
    allowed_node_fields = required_node_fields | {"collapsed", "media", "role"}
    map_ids = set()
    media_sizes = {}
    for mindmap in maps:
        if not isinstance(mindmap, dict) or not required_map_fields <= mindmap.keys() <= allowed_map_fields:
            raise ValueError("导图格式无效。")
        if "layout" in mindmap and mindmap["layout"] not in ("mindmap", "right", "left", "tree"):
            raise ValueError("导图结构无效。")
        if "theme" in mindmap and mindmap["theme"] not in ("iris", "ocean", "forest", "sunset"):
            raise ValueError("导图主题无效。")
        if "template" in mindmap and mindmap["template"] not in ("ideas", "plan", "notes"):
            raise ValueError("导图模板无效。")
        map_id, title, updated = mindmap["id"], mindmap["title"], mindmap["updatedAt"]
        if not isinstance(map_id, str) or not map_id or len(map_id) > 128 or map_id in map_ids:
            raise ValueError("导图 ID 无效或重复。")
        if not isinstance(title, str) or not title.strip() or len(title) > 80:
            raise ValueError("导图名称必须是 1 至 80 个字符。")
        if not isinstance(updated, int) or isinstance(updated, bool) or not 0 <= updated <= 9007199254740991:
            raise ValueError("导图更新时间无效。")
        map_ids.add(map_id)
        node_ids = set()

        def visit(node, depth):
            if not isinstance(node, dict) or not required_node_fields <= node.keys() <= allowed_node_fields:
                raise ValueError("节点格式无效。")
            if "role" in node and node["role"] not in (
                    "pool", "shortlist", "todo", "doing", "done", "chapter", "quote", "reflection"):
                raise ValueError("节点角色无效。")
            node_id, content, children = node["id"], node["content"], node["children"]
            if not isinstance(node_id, str) or not node_id or len(node_id) > 128 or node_id in node_ids:
                raise ValueError("节点 ID 无效或重复。")
            node_ids.add(node_id)
            if depth > 12 or len(node_ids) > 500:
                raise ValueError("导图最多支持 500 个节点和 12 层嵌套。")
            if not isinstance(content, str) or not content.strip() or len(content) > 160:
                raise ValueError("节点内容必须是 1 至 160 个字符。")
            if not isinstance(children, list) or ("collapsed" in node and not isinstance(node["collapsed"], bool)):
                raise ValueError("子节点格式无效。")
            if "media" in node:
                validate_media(node["media"], media_sizes)
            for child in children:
                visit(child, depth + 1)

        visit(mindmap["root"], 0)

    active_id = workspace["activeId"]
    if not isinstance(active_id, str) or (maps and active_id not in map_ids) or (not maps and active_id != ""):
        raise ValueError("当前导图 ID 无效。")


def _folder_name(title):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', '_', title.strip())
    name = re.sub(r'[.\s]+$', '', name) or "未命名项目"
    return "_" + name if _DEVICE.match(name) else name


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def _revision(workspace):
    validate_workspace(workspace)
    content = _json_bytes(workspace)
    if len(content) > MAX_WORKSPACE_BYTES:
        raise ValueError("工作区超过 8 MB，请减少项目数量或内容。")
    return hashlib.sha256(content).hexdigest()


def _read_json(path, limit):
    _check_path(path)
    with path.open("rb") as file:
        content = file.read(limit + 1)
    if len(content) > limit:
        raise ValueError("工作区文件超出大小限制，请检查或恢复备份。")
    try:
        value = json.loads(content)
    except (ValueError, RecursionError) as exc:
        raise ValueError("工作区文件格式无效，原文件未被修改。") from exc
    if not isinstance(value, dict):
        raise ValueError("工作区文件格式无效。")
    return value, len(content)


def _load(draft):
    _check_path(draft, directory=True)
    index = draft / _INDEX
    if not _check_path(index):
        media_store(draft).register({})
        return empty_workspace(), "missing", {}

    workspace, _ = _read_json(index, MAX_WORKSPACE_BYTES)
    projects = workspace.pop("projects", None)
    if not isinstance(projects, list) or len(projects) > 100 or "maps" in workspace:
        raise ValueError("项目索引格式无效。")
    workspace["maps"] = []
    folders = {}
    remaining = MAX_WORKSPACE_BYTES
    for item in projects:
        if not isinstance(item, dict) or set(item) != {"id", "folder"}:
            raise ValueError("项目索引格式无效。")
        folder = item["folder"]
        if (not isinstance(folder, str) or len(folder.encode("utf-8")) > 255
                or folder != _folder_name(folder) or folder.casefold() == _INDEX):
            raise ValueError("项目文件夹名称无效。")
        directory = draft / folder
        _check_path(directory, directory=True)
        project, size = _read_json(directory / _PROJECT, remaining)
        remaining -= size
        if not isinstance(item["id"], str) or project.get("id") != item["id"]:
            raise ValueError("项目与索引不一致，请检查项目文件。")
        folders[item["id"]] = folder
        workspace["maps"].append(project)
    revision = _revision(workspace)
    media = media_store(draft)
    media.register(media.inventory(workspace, folders))
    return workspace, revision, folders


def _allocate_folders(draft, maps, previous, old_folders):
    # Preserve suffixes across reorder/deletion. Never adopt an unindexed directory.
    taken = {entry.name.casefold() for entry in draft.iterdir()} | {_INDEX}
    folders = {}
    for project in maps:
        key = project["id"]
        title = project["title"]
        old_title = previous[key]["title"] if key in previous else None
        if old_title and (old_title == title or _folder_name(old_title).casefold() == _folder_name(title).casefold()):
            folders[key] = old_folders[key]
            continue
        # Leave room for the numeric suffix on filesystems with a 255-byte limit.
        base = name = _folder_name(title.encode("utf-8")[:240].decode("utf-8", "ignore"))
        number = 1
        while name.casefold() in taken:
            number += 1
            name = f"{base} ({number})"
        folders[key] = name
        taken.add(name.casefold())
    return folders


def _save_file(path, value):
    _check_path(path.parent, directory=True)
    _check_path(path)
    file = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".spark-", suffix=".tmp", delete=False)
    try:
        with file:
            file.write(_json_bytes(value))
            file.flush()
            os.fsync(file.fileno())
        os.replace(file.name, path)
    finally:
        Path(file.name).unlink(missing_ok=True)


def _remove_project(directory):
    # Only remove our own file. Never recursively delete a user's project folder.
    with suppress(OSError, ValueError):
        _check_path(directory, directory=True)
        path = directory / _PROJECT
        if _check_path(path):
            path.unlink()
        directory.rmdir()


def _metadata(workspace, folders):
    settings = {key: value for key, value in workspace.items() if key != "maps"}
    settings["projects"] = [{"id": key, "folder": name} for key, name in folders.items()]
    return settings


def _commit(draft, workspace, current, old_folders):
    draft.mkdir(parents=True, exist_ok=True)
    previous = {item["id"]: item for item in current["maps"]} if current else {}
    folders = _allocate_folders(draft, workspace["maps"], previous, old_folders)
    media = media_store(draft)
    files = media.inventory(workspace, folders)
    removed = media.projects.keys() - files.keys()

    # Publish the index last. Previous entries remain readable through a crash,
    # and a write error rolls back changes to existing projects.
    with ExitStack() as rollback:
        for key, name in folders.items():
            if old_folders.get(key) != name:
                directory = draft / name
                directory.mkdir()
                rollback.callback(_remove_project, directory)
        media.prepare(files, rollback)
        for item in workspace["maps"]:
            key = item["id"]
            if previous.get(key) == item:
                continue
            directory = draft / folders[key]
            path = directory / _PROJECT
            _save_file(path, item)
            if old_folders.get(key) == folders[key]:
                rollback.callback(_save_file, path, previous[key])
        metadata = _metadata(workspace, folders)
        if current is None or metadata != _metadata(current, old_folders):
            _save_file(draft / _INDEX, metadata)
            if removed:
                rollback.callback(_save_file, draft / _INDEX, _metadata(current, old_folders))
        media.retire(removed, rollback)
        rollback.pop_all()

    media.published(files, removed)
    for key, name in old_folders.items():
        if folders.get(key) != name:
            _remove_project(draft / name)
    return folders


def upload_media(draft, item, offset, data):
    with _lock:
        media_store(draft).upload(item, offset, data)


def read_media(draft, path, offset):
    with _lock:
        media = media_store(draft)
        if media.projects is None:
            _load(Path(draft))
        return media.read(path, offset)


def read_workspace(draft, *, folders=None):
    with _lock:
        workspace, revision, names = _load(Path(draft))
        if folders is not None:
            folders.update(names)
        return workspace, revision


def write_workspace(draft, workspace, revision, *, folders=None):
    new_revision = _revision(workspace)
    draft = Path(draft)
    with _lock:
        current, current_revision, names = _load(draft)
        if current_revision == "missing" or current != workspace:
            if revision != current_revision:
                raise WorkspaceConflict()
            names = _commit(draft, workspace, None if current_revision == "missing" else current, names)
        else:
            # Re-adding an identical file can repair missing bytes without changing the JSON.
            media = media_store(draft)
            if media.staged.keys() & media.locations.keys():
                names = _commit(draft, workspace, current, names)
        # Replaying the same snapshot after a lost response is safe.
        if folders is not None:
            folders.update(names)
        return new_revision
