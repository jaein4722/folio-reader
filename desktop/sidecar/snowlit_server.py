"""Entry point of the packaged server (PyInstaller): the desktop app's sidecar. See snowlit/desktop.py."""
import sys

from snowlit.desktop import main

if __name__ == "__main__":
    sys.exit(main())
