"""Load a script from a skill folder (the folder names have hyphens).

The tools default to India mode (TRADER_MARKET=IN). The original tests pin the
New York behaviour, so load() uses market="US" unless a test asks for "IN"."""

import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures")


def load(folder, name, market="US"):
    path = os.path.join(ROOT, folder, name + ".py")
    spec = importlib.util.spec_from_file_location("trader_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    old = os.environ.get("TRADER_MARKET")
    os.environ["TRADER_MARKET"] = market
    try:
        spec.loader.exec_module(mod)
    finally:
        if old is None:
            os.environ.pop("TRADER_MARKET", None)
        else:
            os.environ["TRADER_MARKET"] = old
    return mod
