import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import desktop_payload


class DesktopPayloadTests(unittest.TestCase):
    def test_payload_is_reproducible_and_excludes_build_tools_and_personal_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            runtime = "tools-local/python-3.12.10/tools/"
            packages = "backend/.venv-project/Lib/site-packages/"
            files = (
                runtime + "python.exe", runtime + "python312.dll", runtime + "LICENSE.txt",
                runtime + "Lib/venv/scripts/nt/python.exe",
                runtime + "Lib/ensurepip/_bundled/pip-25.whl", runtime + "Lib/site-packages/pip/__init__.py",
                packages + "flask/__init__.py", packages + "requests/__init__.py",
                packages + "flask-3.0.dist-info/licenses/LICENSE.txt",
                packages + "requests/__pycache__/fake.pyc", packages + "requests/tests/test.py",
                packages + "pip/__init__.py", packages + "development_tool/__init__.py",
                "frontend/dist/index.html", "frontend/dist/assets/app.js", "frontend/node_modules/vue/LICENSE",
                "backend/desktop_bridge.py", "backend/server.py", "backend/setup.py", "backend/run.py",
                "backend/.env", "draft/test/project.json", "models/model.bin",
            )
            for rel in files:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"sample")
            with patch.object(desktop_payload, "PROJECT", root):
                first = desktop_payload.build_payload(root / "out/first.zip")
                second = desktop_payload.build_payload(root / "out/second.zip")
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with ZipFile(first) as payload:
                self.assertCountEqual(payload.namelist(), [
                    "python/python.exe", "python/python312.dll", "python/LICENSE.txt",
                    "python/Lib/venv/scripts/nt/python.exe", "python/Lib/ensurepip/_bundled/pip-25.whl",
                    "python/Lib/site-packages/flask/__init__.py", "python/Lib/site-packages/requests/__init__.py",
                    "python/Lib/site-packages/flask-3.0.dist-info/licenses/LICENSE.txt",
                    "backend/desktop_bridge.py", "backend/server.py",
                    "ui/index.html", "ui/assets/app.js", "licenses/Vue.txt",
                ])

    def test_missing_build_does_not_replace_previous_payload(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "payload.zip"
            output.write_bytes(b"previous")
            with patch.object(desktop_payload, "PROJECT", Path(temp)), self.assertRaises(FileNotFoundError):
                desktop_payload.build_payload(output)
            self.assertEqual(output.read_bytes(), b"previous")
