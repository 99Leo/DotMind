"""Private UTF-8 JSON lines between the desktop window and DotMind's API."""

import json
import os
import sys
import threading
from pathlib import Path

from werkzeug.test import create_environ
from werkzeug.wrappers import Response

# The desktop application starts its bundled interpreter in isolated mode (-I).
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from server import LocalModelManager, app

_LIMITS = {
    ("GET", "/api/health"): 0,
    ("GET", "/api/workspace"): 0,
    ("PUT", "/api/workspace"): app.config["MAX_CONTENT_LENGTH"],
    ("POST", "/api/media/upload"): 528 * 1024,
    ("POST", "/api/media/read"): 4096,
    ("GET", "/api/local-models"): 0,
    ("GET", "/api/local-models?refresh=1"): 0,
    ("POST", "/api/local-models/deploy"): 64 * 1024,
    ("POST", "/api/local-models/pause"): 4096,
    ("POST", "/api/local-models/resume"): 64 * 1024,
    ("POST", "/api/local-models/delete"): 4096,
    ("POST", "/api/research"): 4096,
    ("POST", "/api/brainstorm"): 128 * 1024,
}
# The outer envelope may encode each byte of the body as a \uXXXX escape.
_MAX_LINE = 6 * max(_LIMITS.values()) + 1024


def _error(status, message):
    return status, json.dumps({"error": message}, ensure_ascii=False)


def _dispatch(method, path, data):
    try:
        environ = create_environ(path, method=method, data=data, content_type="application/json")
        with Response.from_app(app, environ, buffered=True) as response:
            if response.is_json:
                return response.status_code, response.get_data(as_text=True)
    except Exception:
        # Do not return tracebacks, request bodies or model credentials over the pipe.
        pass
    return _error(500, "无法处理请求，请重试。")


def serve(source, sink):
    write_lock = threading.Lock()
    available = threading.BoundedSemaphore(4)
    closed = False

    def reply(request_id, status, body):
        frame = {"id": request_id, "status": status, "body": body}
        line = (json.dumps(frame, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        with write_lock:
            if not closed:
                sink.write(line)
                sink.flush()

    def background(request_id, method, path, data):
        try:
            reply(request_id, *_dispatch(method, path, data))
        finally:
            available.release()

    try:
        while line := source.readline(_MAX_LINE + 1):
            if len(line) > _MAX_LINE:
                while line and not line.endswith(b"\n"):
                    line = source.readline(65536)
                reply(0, *_error(413, "请求过大。"))
                continue
            request_id = 0
            try:
                frame = json.loads(line.decode("utf-8-sig"))
                if not isinstance(frame, dict) or type(frame.get("id")) is not int or not 0 <= frame["id"] < 2**53:
                    raise ValueError
                request_id = frame["id"]
                method, path, body = frame.get("method"), frame.get("path"), frame.get("body", "")
                if not all(isinstance(value, str) for value in (method, path, body)):
                    raise ValueError
                if (method, path) not in _LIMITS or frame.keys() - {"id", "method", "path", "body"}:
                    raise ValueError
                data = body.encode("utf-8")
            except (ValueError, RecursionError):
                reply(request_id, *_error(400, "无效的桌面请求。"))
                continue
            if len(data) > _LIMITS[method, path]:
                reply(request_id, *_error(413, "请求过大。"))
            elif path in ("/api/workspace", "/api/health", "/api/media/upload", "/api/media/read"):
                # Keep project and attachment operations ordered without occupying model workers.
                reply(request_id, *_dispatch(method, path, data))
            elif available.acquire(blocking=False):
                threading.Thread(target=background, args=(request_id, method, path, data), daemon=True).start()
            else:
                reply(request_id, *_error(503, "正在处理其他请求，请稍后再试。"))
    except BrokenPipeError:
        pass
    finally:
        with write_lock:
            closed = True


def main():
    home = Path(os.environ["SPARK_MIND_HOME"])
    if not home.is_absolute() or not home.is_dir():
        raise ValueError("应用目录无效。")
    os.environ["SPARK_MIND_PROJECT_RUNTIME"] = "1"
    app.config.update(DRAFT_DIR=home / "draft", LOCAL_MODEL_MANAGER=LocalModelManager(home / "models"))
    serve(sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
