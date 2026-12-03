#!/usr/bin/env python3
"""HF entry point: runs the showcase app in demo/hf.

ZeroGPU hardware requires at least one @spaces.GPU function to be
detected at startup. The showcase itself is CPU-only, so the function
below is never called; it exists to satisfy the platform check and is
a no-op outside ZeroGPU (the spaces package is only present there).
"""
import os
import runpy
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

try:
    import spaces

    @spaces.GPU
    def _zerogpu_warmup():
        return None
except Exception:
    pass

runpy.run_path(os.path.join(ROOT, "demo", "hf", "app.py"),
               run_name="__main__")
