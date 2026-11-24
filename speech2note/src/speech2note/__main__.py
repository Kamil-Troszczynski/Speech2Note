"""Entry point for ``python -m speech2note``."""

import sys

from speech2note.cli import main

if __name__ == "__main__":
    sys.exit(main())
