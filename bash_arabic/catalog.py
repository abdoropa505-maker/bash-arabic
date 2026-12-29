"""Load a language file and turn a diagnosis key into words.

Nothing in this module knows any particular language. It reads a JSON file,
fills the placeholders the rule handed over, and falls back to English when a
key or a line is missing, so a half-finished translation still runs.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

LOCALES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales")
BASE_LANGUAGE = "en"
DEFAULT_LANGUAGE = "en"


class CatalogError(Exception):
    pass


class _Keep(dict):
    """Leave {placeholders} that nobody filled visible instead of crashing."""

    def __missing__(self, key):
        return "{" + key + "}"


@dataclass
class Entry:
    title: str = ""
    cause: str = ""
    steps: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    found: bool = True


def available(directory: Optional[str] = None) -> List[str]:
    folder = directory or LOCALES_DIR
    if not os.path.isdir(folder):
        return []
    return sorted(name[:-5] for name in os.listdir(folder) if name.endswith(".json"))


def load_file(code: str, directory: Optional[str] = None) -> dict:
    path = os.path.join(directory or LOCALES_DIR, code + ".json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except ValueError as error:
        raise CatalogError("{}: {}".format(path, error))


def normalize(code: Optional[str]) -> Optional[str]:
    """'ar_EG.UTF-8' and 'ar-EG' both mean 'ar'."""
    if not code:
        return None
    code = code.strip().lower()
    for separator in ("_", "-", "."):
        code = code.split(separator)[0]
    return code or None


def resolve(requested: Optional[str] = None, directory: Optional[str] = None) -> str:
    """Pick a language: the flag, then the environment, then the default."""
    known = available(directory)
    for candidate in (requested, os.environ.get("BASH_ARABIC_LANG"), os.environ.get("LC_ALL"),
                      os.environ.get("LANG")):
        code = normalize(candidate)
        if code and code in known:
            return code
    if DEFAULT_LANGUAGE in known:
        return DEFAULT_LANGUAGE
    return known[0] if known else BASE_LANGUAGE


class Catalog:
    def __init__(self, language: Optional[str] = None, directory: Optional[str] = None):
        self.directory = directory or LOCALES_DIR
        self.code = resolve(language, self.directory)
        self.data = self._load(self.code)
        self.base = self.data if self.code == BASE_LANGUAGE else self._load(BASE_LANGUAGE)
        if not self.data:
            raise CatalogError("no language files in {}".format(self.directory))

    def _load(self, code: str) -> dict:
        return load_file(code, self.directory)

    # -- lookups -----------------------------------------------------------

    @staticmethod
    def _walk(source: dict, dotted: str):
        node = source
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        return node

    def _get(self, dotted: str, default=None):
        for source in (self.data, self.base):
            value = self._walk(source, dotted)
            if value is not None:
                return value
        return default

    def ui(self, key: str, values: Optional[dict] = None) -> str:
        template = self._get("ui." + key, "")
        return self._fill(template, values or {})

    @staticmethod
    def _fill(template, values: Dict[str, object]) -> str:
        if not isinstance(template, str):
            return ""
        try:
            return template.format_map(_Keep(values))
        except (IndexError, ValueError):
            return template

    # -- rendering a diagnosis --------------------------------------------

    def entry(self, key: str, values: Optional[dict] = None, flags: Optional[dict] = None) -> Entry:
        values = dict(values or {})
        flags = dict(flags or {})
        node = self._get("diagnoses." + key)
        if node is None:
            node = self._get("diagnoses.unknown") or {}
            return Entry(
                title=self._fill(node.get("title", ""), values),
                cause=self._blocks(node.get("cause"), flags, values),
                steps=self._list(node.get("steps"), flags, values),
                notes=self._list(node.get("notes"), flags, values),
                found=False,
            )
        return Entry(
            title=self._fill(node.get("title", ""), values),
            cause=self._blocks(node.get("cause"), flags, values),
            steps=self._list(node.get("steps"), flags, values),
            notes=self._list(node.get("notes"), flags, values),
        )

    def _blocks(self, node, flags: dict, values: dict) -> str:
        """A cause is a string, or a list of strings and conditional pieces."""
        if isinstance(node, str):
            return self._fill(node, values)
        if isinstance(node, list):
            parts = [self._piece(item, flags, values) for item in node]
            return " ".join(part for part in parts if part)
        return ""

    def _list(self, node, flags: dict, values: dict) -> List[str]:
        if not isinstance(node, list):
            return []
        lines = [self._piece(item, flags, values) for item in node]
        return [line for line in lines if line]

    def _piece(self, item, flags: dict, values: dict) -> str:
        if isinstance(item, str):
            return self._fill(item, values)
        if not isinstance(item, dict):
            return ""
        if "if" in item and not flags.get(item["if"]):
            return ""
        if "unless" in item and flags.get(item["unless"]):
            return ""
        return self._fill(item.get("text", ""), values)

    # -- small extras ------------------------------------------------------

    def lines(self, key: str) -> List[str]:
        node = self._get(key, []) or []
        return [self._fill(line, {}) for line in node if isinstance(line, str)]

    def diagnosis_keys(self) -> List[str]:
        node = self._get("diagnoses", {}) or {}
        return [key for key in node if key != "unknown"]

    def languages(self) -> List[dict]:
        rows = []
        for code in available(self.directory):
            data = self._load(code)
            rows.append({"code": code, "name": data.get("name", code)})
        return rows

    def exit_meaning(self, code: int) -> str:
        meanings = self._get("ui.exit_meanings", {}) or {}
        return self._fill(meanings.get(str(code), meanings.get("other", "")), {"code": code})
