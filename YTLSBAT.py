#!/usr/bin/env python3
"""Backwards-compatible entry point. Same as `ytlsbat audit` (or `python -m ytlsbat`)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ytlsbat.cli import main  # noqa: E402

if __name__ == '__main__':
    raise SystemExit(main())
