"""The one thing the tool remembers between runs: the chosen language."""

from __future__ import annotations

import json
import os
import tempfile
from typing import Optional

APP_NAME = "bash-arabic"


def config_dir() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, APP_NAME)


def config_path() -> str:
    return os.path.join(config_dir(), "config.json")


def load() -> dict:
    try:
        with open(config_path(), encoding="utf-8") as handle:
            data = json.load(handle)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data: dict) -> str:
    directory = config_dir()
    os.makedirs(directory, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=directory, prefix=".config-", suffix=".json")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    os.replace(temporary, config_path())
    return config_path()


def saved_language() -> Optional[str]:
    value = load().get("language")
    return value if isinstance(value, str) and value else None


def set_language(code: str) -> str:
    data = load()
    data["language"] = code
    return save(data)
