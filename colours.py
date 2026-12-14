"""The one route colour table for the geometry build, the server and the map."""

import json
from pathlib import Path

COLOURS = json.loads((Path(__file__).parent / "public" / "colours.json").read_text(encoding="utf-8"))


def colour_of(code, fallback="#8B97A3"):
    return COLOURS.get(code) or fallback
