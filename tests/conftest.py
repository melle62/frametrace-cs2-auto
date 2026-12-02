"""Load this repo as the package Frametrace would install it as (frametrace_ext_cs2_auto)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "frametrace_ext_cs2_auto"

sys.path.insert(0, str(Path(__file__).resolve().parent))  # tests share the fakes in test_runner

if NAME not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        NAME, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[NAME] = module
    spec.loader.exec_module(module)
