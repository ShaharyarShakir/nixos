"""Creates a cloud VM in its own process, so the TUI can show progress and cancel it.

usage: python -m quickemu_tui.build DISTRO  (the form values arrive as JSON on stdin)
"""
import json, sys

from . import cloud
from .vm import VM_DIR


def main() -> None:
    try:
        cloud.create(VM_DIR, sys.argv[1], json.load(sys.stdin))
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as err:
        print(f"Failed: {err}")
        sys.exit(1)


if __name__ == "__main__":
    main()
