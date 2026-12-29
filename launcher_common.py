"""Shared setup for the project's separate user and development entry points."""

from copy import deepcopy
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent


def prepare_project():
    """Make the project folder the working directory and import root."""
    os.chdir(ROOT)
    root_text = str(ROOT)
    if not sys.path or sys.path[0] != root_text:
        sys.path.insert(0, root_text)


def runtime_config(mode, port=None):
    """Load a fresh config copy and apply the entry point's mode overrides."""
    if mode not in {"gui", "mcp"}:
        raise ValueError(f"Unsupported launcher mode: {mode}")
    prepare_project()
    from config import config as project_config

    result = deepcopy(project_config)
    mcp = dict(result.get("mcp") or {})
    if mode == "gui":
        result["gui"] = {"type": "qt"}
        mcp["enabled"] = False
    else:
        result["gui"] = None
        mcp["enabled"] = True
        if port is not None:
            mcp["port"] = port
    result["mcp"] = mcp
    return result
