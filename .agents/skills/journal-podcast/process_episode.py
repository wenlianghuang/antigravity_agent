#!/usr/bin/env python3
"""Backward-compatible launcher: The Journal. → podcast-summary --feed journal."""

from __future__ import annotations

import sys
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent.parent / "podcast-summary"
sys.path.insert(0, str(_SKILL_DIR))
sys.argv = [sys.argv[0], "--feed", "journal", *sys.argv[1:]]

from process_episode import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
