"""PyInstaller entry script for the desktop app."""

import sys

from speech2note.gui.app import main

if __name__ == "__main__":
    sys.exit(main())
