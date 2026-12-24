"""Entry point for PyInstaller builds (it cannot target `python -m`)."""
import sys

from usd.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
