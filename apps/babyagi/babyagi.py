#!/usr/bin/env python3
"""BabyAGI on SATE.C's engine: the script that upstream's `python babyagi.py` was. See README.md."""
from dotenv import load_dotenv

load_dotenv()                                        # first, and from here: it looks for .env from this folder upwards

from taskloop.app import main                        # noqa: E402

if __name__ == "__main__":
    main()
