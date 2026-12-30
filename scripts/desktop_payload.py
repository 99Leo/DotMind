"""Build the offline Windows application payload from the prepared project."""

import argparse
import os
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

PROJECT = Path(__file__).resolve().parents[1]

# Package only the app's dependencies, never development tools in the build venv.
PACKAGES = {
    "blinker", "certifi", "charset_normalizer", "click", "colorama", "flask",
    "idna", "itsdangerous", "jinja2", "markupsafe", "requests", "urllib3", "werkzeug",
}


def files_under(directory):
    for folder, dirs, names in os.walk(directory):
        dirs[:] = [d for d in dirs if d not in {"__pycache__", "test", "tests", "site-packages"}
                   and not os.path.isjunction(Path(folder) / d)]
        for name in names:
            path = Path(folder) / name
            if path.suffix not in {".pyc", ".pyo"} and name != "direct_url.json" and not path.is_symlink():
                yield path


def payload_files():
    runtime = PROJECT / "tools-local/python-3.12.10/tools"
    packages = PROJECT / "backend/.venv-project/Lib/site-packages"
    ui = PROJECT / "frontend/dist"
    for required in (runtime / "python.exe", runtime / "python312.dll",
                     packages / "flask/__init__.py", packages / "requests/__init__.py",
                     PROJECT / "backend/desktop_bridge.py", ui / "index.html"):
        if not required.is_file():
            raise FileNotFoundError(required)

    # The standard library includes ensurepip's wheel for offline model venv creation.
    # Omit the redundant installed copy of pip and the CPython development headers.
    for path in runtime.iterdir():
        if path.is_file() and path.suffix.lower() in {".exe", ".dll", ".txt"}:
            yield "python/" + path.name, path
    for folder in ("Lib", "DLLs"):
        for path in files_under(runtime / folder):
            yield "python/" + path.relative_to(runtime).as_posix(), path
    for folder in packages.iterdir():
        name = folder.name.split("-", 1)[0] if folder.name.endswith(".dist-info") else folder.name
        if name in PACKAGES and folder.is_dir() and not folder.is_symlink() and not folder.is_junction():
            for path in files_under(folder):
                yield "python/Lib/site-packages/" + path.relative_to(packages).as_posix(), path
    for path in (PROJECT / "backend").glob("*.py"):
        if path.name not in {"run.py", "setup.py"} and not path.is_symlink():
            yield "backend/" + path.name, path
    for path in files_under(ui):
        yield "ui/" + path.relative_to(ui).as_posix(), path
    yield "licenses/Vue.txt", PROJECT / "frontend/node_modules/vue/LICENSE"


def build_payload(output: str | Path, entries=None) -> Path:
    destination = Path(output).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    entries = sorted(payload_files() if entries is None else entries)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        archive = Path(temp) / "payload.zip"
        with ZipFile(archive, "w") as bundle:
            for name, source in entries:
                # ZipInfo uses a fixed timestamp instead of the local build time.
                bundle.writestr(ZipInfo(name), source.read_bytes(), compress_type=ZIP_DEFLATED)
        archive.replace(destination)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(build_payload(parser.parse_args().output))
