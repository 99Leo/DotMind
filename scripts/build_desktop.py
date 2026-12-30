"""Build one Windows GUI executable. No developer tools are needed at runtime."""
import argparse
import hashlib
import os
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

from desktop_payload import PROJECT, build_payload, payload_files

DESKTOP = PROJECT / "desktop"
COMPILER = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
SDK_FILES = {
    "Microsoft.Web.WebView2.Core.dll": "lib/net462/Microsoft.Web.WebView2.Core.dll",
    "Microsoft.Web.WebView2.WinForms.dll": "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
    "WebView2Loader.dll": "runtimes/win-x64/native/WebView2Loader.dll",
    "licenses/WebView2.txt": "LICENSE.txt",
    "licenses/WebView2-Notice.txt": "NOTICE.txt",
}


def compile_app(sdk_path: Path, destination: Path):
    staging = PROJECT / "tools-local/staging"
    staging.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging) as temporary:
        temp = Path(temporary)
        executable = temp / "DotMind.exe"
        options = ["/nologo", "/codepage:65001", "/target:winexe", "/platform:x64", "/optimize+",
                   f"/out:{executable}", f"/win32manifest:{DESKTOP / 'app.manifest'}",
                   f"/win32icon:{PROJECT / 'frontend/public/favicon.ico'}"]
        for assembly in ("System.Windows.Forms", "System.Drawing", "System.IO.Compression",
                         "System.IO.Compression.FileSystem", "System.Web.Extensions"):
            options.append(f"/reference:{assembly}.dll")

        engine, application = [], []
        for name, source in payload_files():
            (engine if name.startswith("python/") else application).append((name, source))
        with ZipFile(sdk_path) as sdk:
            for name, member in SDK_FILES.items():
                path = temp / Path(name).name
                path.write_bytes(sdk.read(member))
                application.append((name, path))
                if name.startswith("Microsoft.Web."):
                    options.append(f"/reference:{path}")

        for key, files in (("engine", engine), ("app", application)):
            archive = build_payload(temp / (key + ".zip"), files)
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()[:24]
            options.append(f"/resource:{archive},{key}-{digest}")
        subprocess.run([COMPILER, *options, *sorted(DESKTOP.glob("*.cs"))], check=True)
        executable.replace(destination)
        print(f"{destination}  ({destination.stat().st_size / 1024**2:.1f} MiB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("webview_sdk", type=Path)
    compile_app(parser.parse_args().webview_sdk, PROJECT / "DotMind.exe")
