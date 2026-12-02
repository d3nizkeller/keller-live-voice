"""Локальная сборка .exe на Windows: python build_exe.py"""

import subprocess
import sys


def main() -> int:
    if not sys.platform.startswith("win"):
        print("Сборка .exe имеет смысл на Windows. В GitHub Actions она запускается автоматически.")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt", "-r", "requirements-build.txt"])
    subprocess.check_call([sys.executable, "-m", "PyInstaller", "klv.spec", "--noconfirm", "--clean"])
    print("\nГотово: dist/KellerLiveVoice.exe")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
