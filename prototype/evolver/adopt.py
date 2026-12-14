#!/usr/bin/env python3
"""Adopt change for an Evolver's run (evolver_tools.adopt): python evolver/adopt.py RESULT --doc DOC --built DIR"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evolver_tools import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
