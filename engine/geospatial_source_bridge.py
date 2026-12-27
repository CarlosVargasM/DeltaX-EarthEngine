"""Opt-in EarthEngine bridge to the reviewed, local DeltaX-MRV source adapters.

No network installation, central SQL modification, or acquisition workflow is enabled.
Caller supplies a local authorized MRV checkout. The approved master root is a separate
argument and remains dynamic. Both engines and their independent archives stay intact.
"""
import argparse
import hashlib
import importlib
import json
import sys
from pathlib import Path

MANIFEST = Path(__file__).with_name("geospatial_source_bridge_manifest.json")
MODULES = ("master_aoi", "sentinel_ndvi", "http_range_reader", "geospatial_adapters",
           "geospatial_hdf5", "geospatial_sql_preflight")


def load_shared(mrv_root):
    engine = (Path(mrv_root).resolve() / "engine")
    manifest = json.loads(MANIFEST.read_text())
    for name, expected in manifest["sha256"].items():
        file = engine / name
        if not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"MRV adapter not the reviewed revision: {name}")
    # Do not silently import stale modules from a different checkout.
    for name in MODULES:
        if name in sys.modules:
            path = Path(sys.modules[name].__file__).resolve()
            if path != engine / (name + ".py"):
                raise RuntimeError(f"Conflicting local module: {name}")
    sys.path.insert(0, str(engine))
    try:
        loaded = {name: importlib.import_module(name) for name in MODULES}
        for name, module in loaded.items():
            if Path(module.__file__).resolve() != engine / (name + ".py"):
                raise RuntimeError(f"Unexpected MRV module origin: {name}")
    finally:
        sys.path.remove(str(engine))
    return loaded


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--mrv-root", required=True, type=Path)
    args, remaining = parser.parse_known_args(argv)
    shared = load_shared(args.mrv_root)
    shared["geospatial_adapters"].main(remaining)


if __name__ == "__main__":
    main()
