"""Starts the assistant in the terminal.

    python -m poe2_assistant [--character NAME] [--ask TEXT]

Each character has a folder under characters/ with exactly one build XML from PoB
and optional notes as .md files.
"""
import argparse
import glob
import os
import sys
import tomllib

from . import config
from .agent import Assistant
from .tools import Toolbox

MAX_NOTES = 12000  # characters, so the context does not overflow


def pick_character(folder: str, name: str | None) -> str:
    if not os.path.isdir(folder):
        sys.exit(f"Characters folder is missing: {folder}")
    found = sorted(d for d in os.listdir(folder) if os.path.isdir(os.path.join(folder, d)))
    if name:
        if name not in found:
            sys.exit(f"Character '{name}' not found. Available: {', '.join(found) or '(none)'}")
        return os.path.join(folder, name)
    if len(found) == 1:
        return os.path.join(folder, found[0])
    sys.exit(f"Please pass --character. Available: {', '.join(found) or '(none)'}")


def character_settings(path: str) -> dict:
    """Settings from the character folder's character.toml (empty if there is none).

    build:        path to the build XML (absolute or relative to the folder)
    poe_character: optional character name in game: Reload imports it from the PoE API with the login
                  saved in Path of Building, keeps the build's Configuration and rewrites the build file
    realm:        optional, default "poe2"
    pob_gui_build: optional PoB build file that gets a copy after each import (only while PoB is closed)
    refresh_url:  optional local address that re-imports the character and rewrites the build file
                  (used instead of poe_character); the UI's Reload calls it with POST
    """
    ct = os.path.join(path, "character.toml")
    if not os.path.exists(ct):
        return {}
    with open(ct, encoding="utf-8-sig") as f:  # a byte order mark from Windows editors is ignored
        try:
            return tomllib.loads(f.read())
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"{ct} is not valid TOML: {e}") from None


def build_xml(path: str) -> str:
    """The character's build file: the one named in character.toml (build = "..."), so a build that
    PoB or another tool keeps up to date can be used directly; otherwise the only .xml in the folder."""
    ct = os.path.join(path, "character.toml")
    if os.path.exists(ct):
        build = character_settings(path).get("build")
        if build:
            build = build if os.path.isabs(build) else os.path.join(path, build)
            if not os.path.isfile(build):
                raise ValueError(f"The build file named in {ct} does not exist: {build}")
            return build
    xmls = glob.glob(os.path.join(path, "*.xml"))
    if len(xmls) != 1:
        raise ValueError(f"{path} must contain exactly one build XML (found: {len(xmls)}), "
                         f"or a character.toml with build = \"path to the XML\".")
    return xmls[0]


def read_notes(path: str) -> str:
    parts = []
    for md in sorted(glob.glob(os.path.join(path, "*.md"))):
        with open(md, encoding="utf-8") as f:
            parts.append(f"## {os.path.basename(md)}\n{f.read()}")
    return "\n\n".join(parts)[:MAX_NOTES]


def read_input() -> str | None:
    """Multi-line input that ends with an empty line (so item texts can be pasted)."""
    print("\nYou (empty line to send, 'exit' to quit):")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            return None
        if not lines and line.strip().lower() in ("exit", "quit"):
            return None
        if line.strip() == "" and lines:
            return "\n".join(lines)
        if line.strip() or lines:
            lines.append(line)


def main() -> int:
    ap = argparse.ArgumentParser(description="Local PoE2 build assistant")
    ap.add_argument("--character")
    ap.add_argument("--ask", help="Ask a single question and exit (text or @file)")
    ap.add_argument("--serve", action="store_true", help="Start the browser UI")
    ap.add_argument("--host", default="127.0.0.1", help="Address for --serve (default 127.0.0.1, this PC only)")
    ap.add_argument("--port", type=int, default=8766, help="Port for --serve (default 8766)")
    ap.add_argument("--no-updates", action="store_true", help="Do not update Path of Building or the tool (e.g. a test server)")
    a = ap.parse_args()

    try:
        cfg = config.load()
    except config.ConfigError as e:
        sys.exit(str(e))
    if a.no_updates:
        cfg.update_pob = cfg.update_tool = cfg.update_exchange = False
    if a.serve:
        from .server import serve
        serve(cfg, a.host, a.port)
        return 0
    path = pick_character(cfg.characters_dir, a.character)
    try:
        xml = build_xml(path)
    except ValueError as e:
        sys.exit(str(e))
    assistant = Assistant(cfg.ollama_url, cfg.model, Toolbox(cfg.pob_path, xml, path), read_notes(path),
                          language=cfg.language, log=lambda s: print(s, file=sys.stderr))
    print(f"Character: {os.path.basename(path)} · Model: {cfg.model}", file=sys.stderr)

    if a.ask:
        text = a.ask
        if text.startswith("@"):
            with open(text[1:], encoding="utf-8") as f:
                text = f.read()
        print(assistant.ask(text))
        return 0

    while (text := read_input()) is not None:
        print("\nAssistant:\n" + assistant.ask(text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
