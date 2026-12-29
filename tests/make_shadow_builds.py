"""Writes the synthetic Shadow builds for the build analysis (needs Path of Building).

    python tests/make_shadow_builds.py <folder>
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from poe2_assistant import config, pob  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    os.makedirs(sys.argv[1], exist_ok=True)
    for b in pob.run(config.load().pob_path, os.path.join(HERE, "make_shadow_builds.lua"), os.path.abspath(sys.argv[1])):
        print(b)
