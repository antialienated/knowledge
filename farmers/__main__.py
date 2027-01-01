"""CLI entrypoint for `python3 -m farmers`."""

from __future__ import annotations

import sys

from farmers.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
