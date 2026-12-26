"""Start JARVIS when you sign in to Windows.  python autostart.py [--remove]"""
from __future__ import annotations

import os
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def command(python: str = sys.executable) -> str:
    """pythonw runs without a console window; output still goes to jarvis.log."""
    windowless = Path(python).with_name("pythonw.exe")
    exe = windowless if windowless.is_file() else Path(python)
    return f'"{exe}" "{Path(__file__).resolve().with_name("main.py")}"'


def main(argv: list[str]) -> None:
    if os.name != "nt":
        raise SystemExit("Autostart needs Windows.")
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if "--remove" in argv:
            try:
                winreg.DeleteValue(key, "JARVIS")
            except FileNotFoundError:
                pass
            print("JARVIS will no longer start with Windows.")
        else:
            winreg.SetValueEx(key, "JARVIS", 0, winreg.REG_SZ, command())
            print(f"JARVIS will start when you sign in:\n{command()}")


if __name__ == "__main__":
    main(sys.argv[1:])
