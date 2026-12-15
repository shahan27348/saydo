"""Build Saydo for this OS with PyInstaller.

    python packaging/build.py

Windows: dist/Saydo.exe (the app) and dist/cli/saydo.exe (the command line).
macOS:   dist/Saydo.app (the app, with microphone and Apple Events usage notes)
         and dist/cli/saydo (the command line).
Linux:   dist/Saydo and dist/cli/saydo.
"""

import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "packaging"
COMMON = ["--noconfirm", "--clean", "--paths", str(ROOT / "src"),
          "--collect-submodules", "saydo", "--collect-data", "saydo", "--collect-submodules", "pynput",
          "--hidden-import", "pyttsx3.drivers", "--hidden-import", "pyttsx3.drivers.sapi5",
          "--hidden-import", "pyttsx3.drivers.nsss", "--hidden-import", "pyttsx3.drivers.espeak"]


def pyinstaller(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "PyInstaller", *COMMON, *args], check=True, cwd=ROOT)


def main() -> int:
    icon = []
    if sys.platform.startswith("win") and (HERE / "saydo.ico").exists():
        icon = ["--icon", str(HERE / "saydo.ico")]
    if sys.platform == "darwin":
        pyinstaller("--windowed", "--name", "Saydo", "--osx-bundle-identifier",
                    "io.github.shahan27348.saydo", str(HERE / "entry_app.py"))
        plist_path = ROOT / "dist" / "Saydo.app" / "Contents" / "Info.plist"
        plist = plistlib.loads(plist_path.read_bytes())
        plist["NSMicrophoneUsageDescription"] = "Saydo listens while you hold the talk shortcut."
        plist["NSAppleEventsUsageDescription"] = "Saydo presses keys and clicks for you when you ask."
        plist["LSUIElement"] = False
        plist_path.write_bytes(plistlib.dumps(plist))
    else:
        pyinstaller("--onefile", "--windowed", "--name", "Saydo", *icon, str(HERE / "entry_app.py"))
    # The command line goes to dist/cli: "saydo" and "Saydo" are the same name on
    # Windows and on default macOS disks.
    pyinstaller("--onefile", "--console", "--name", "saydo", "--distpath", str(ROOT / "dist" / "cli"),
                "--collect-submodules", "mcp.server", "--collect-submodules", "mcp.shared",
                "--hidden-import", "mcp.types", *icon, str(HERE / "entry_cli.py"))
    print("built:", ", ".join(p.name for p in (ROOT / "dist").iterdir()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
