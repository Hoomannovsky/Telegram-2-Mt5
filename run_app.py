"""Launcher (also the PyInstaller entry script)."""
import sys

from tg2mt5.main import main

if __name__ == "__main__":
    sys.exit(main())
