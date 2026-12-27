#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compatibility entry point for the shared offline QA verifier."""
from pathlib import Path
import runpy

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/candidate_inputs.py"), run_name="__main__")
