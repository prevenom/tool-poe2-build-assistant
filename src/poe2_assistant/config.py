"""Settings from config.toml (template: config.example.toml)."""
import os
import tomllib
from dataclasses import dataclass

# Repository root (src/poe2_assistant/config.py -> two levels up)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    pob_path: str
    ollama_url: str
    model: str
    characters_dir: str
    language: str
    builds_dir: str | None = None  # optional extra folder with PoB builds
    tls_cert: str | None = None   # optional: certificate and key so the browser UI also answers https
    tls_key: str | None = None
    update_pob: bool = True       # keep the Path of Building that setup installed up to date (updater.py)
    update_exchange: bool = True  # keep Exiled Exchange 2 up to date, if it was installed (exchange.py)
    update_tool: bool = True      # update the tool itself from GitHub and restart (updater.py)


def read_toml(path: str) -> dict:
    """Reads a TOML file; a UTF-8 byte order mark (written by some Windows editors) is ignored."""
    with open(path, encoding="utf-8-sig") as f:
        return tomllib.loads(f.read())


# Where setup.ps1 puts Path of Building if config.toml names no other folder
DEFAULT_POB = os.path.join(REPO, "pob")


def load(path: str | None = None) -> Config:
    """Reads config.toml. Without it (or without [pob] path) the defaults of a fresh install apply:
    Path of Building in <repo>/pob, Ollama on this PC, characters in <repo>/characters."""
    path = path or os.path.join(REPO, "config.toml")
    d = {}
    if os.path.exists(path):
        d = read_toml(path)
    pob = d.get("pob", {}).get("path") or DEFAULT_POB
    if not os.path.isabs(pob):
        pob = os.path.join(REPO, pob)
    if not os.path.isdir(os.path.join(pob, "src")):
        raise ConfigError(f"Path of Building was not found in {pob}. Run setup (setup.cmd) once, or set "
                          "[pob] path in config.toml to a Path of Building folder (with runtime/ and src/).")
    characters = d.get("characters", {}).get("dir", "characters")
    if not os.path.isabs(characters):
        characters = os.path.join(REPO, characters)
    ollama = d.get("ollama", {})
    return Config(
        pob_path=pob,
        ollama_url=ollama.get("url", "http://127.0.0.1:11434").rstrip("/"),
        model=ollama.get("model", "qwen3:30b"),
        characters_dir=characters,
        language=d.get("assistant", {}).get("language", "English"),
        builds_dir=d.get("pob", {}).get("builds_dir"),
        tls_cert=_path(d.get("server", {}).get("tls_cert")),
        tls_key=_path(d.get("server", {}).get("tls_key")),
        update_pob=bool(d.get("updates", {}).get("pob", True)),
        update_exchange=bool(d.get("updates", {}).get("exiled_exchange", True)),
        update_tool=bool(d.get("updates", {}).get("tool", True)),
    )


def _path(p: str | None) -> str | None:
    if not p:
        return None
    p = p if os.path.isabs(p) else os.path.join(REPO, p)
    if not os.path.isfile(p):
        raise ConfigError(f"File from [server] in config.toml does not exist: {p}")
    return p
