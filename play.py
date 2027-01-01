#!/usr/bin/env python3
"""Press Play on this file in Pydroid 3 (or run `python play.py`).

With no file it runs the demos, then opens the Agni prompt.
To run your own program, edit FILE below, e.g. FILE = "examples/rocket.agni".
"""
import os
import sys

FILE = ""   # e.g. "examples/rocket.agni"

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agni.cli import main  # noqa: E402

if len(sys.argv) > 1:
    sys.exit(main(sys.argv[1:]))
if FILE:
    sys.exit(main(["run", FILE]))
main(["demo"])
sys.exit(main(["repl"]))
