"""Lay the diagnosis out on the terminal.

Every word comes from the catalog. This module only decides where it goes,
which is why it never mentions a language.
"""

from __future__ import annotations

import os
import sys
from typing import List, Optional

from .catalog import Catalog, Entry
from .context import Failure
from .rules import Diagnosis


class Paint:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        if not self.enabled or not text:
            return text
        return "\033[{}m{}\033[0m".format(code, text)

    def red(self, text: str) -> str:
        return self._wrap("31;1", text)

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)


def use_color(stream=None) -> bool:
    stream = stream or sys.stderr
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return bool(getattr(stream, "isatty", lambda: False)())


def report(failure: Failure, diagnosis: Diagnosis, entry: Entry, catalog: Catalog,
           paint: Optional[Paint] = None) -> str:
    paint = paint or Paint(use_color())
    lines: List[str] = [""]
    header = "not_failed" if diagnosis.kind == "note" else "failed"
    text = catalog.ui(header, {"code": failure.exit_code})
    lines.append(paint.red(text) if header == "failed" else paint.cyan(text))

    if entry.title:
        lines.append("")
        lines.append("  {} {}".format(paint.bold(catalog.ui("problem") + ":"), entry.title))
    if entry.cause:
        lines.append("  {} {}".format(paint.bold(catalog.ui("why") + ":"), entry.cause))
    for note in entry.notes:
        lines.append("  {} {}".format(paint.dim(catalog.ui("notes") + ":"), note))

    if entry.steps:
        lines.append("")
        lines.append("  " + paint.bold(catalog.ui("steps") + ":"))
        for number, step in enumerate(entry.steps, start=1):
            lines.append("    {}. {}".format(number, step))

    if diagnosis.command:
        lines.append("")
        lines.append("  " + paint.bold(catalog.ui("try_command") + ":"))
        lines.append("    " + paint.cyan(diagnosis.command))

    raw = failure.last_line
    lines.append("")
    lines.append("  {} {}".format(
        paint.dim(catalog.ui("raw") + ":"),
        raw if raw else catalog.ui("no_stderr"),
    ))
    label = catalog.ui("confidence." + diagnosis.confidence)
    if label:
        lines.append("  " + paint.dim(label))
    lines.append("")
    return "\n".join(lines)


def as_dict(failure: Failure, diagnosis: Diagnosis, entry: Entry, catalog: Catalog) -> dict:
    return {
        "language": catalog.code,
        "key": diagnosis.key,
        "confidence": diagnosis.confidence,
        "exit_code": failure.exit_code,
        "title": entry.title,
        "cause": entry.cause,
        "steps": entry.steps,
        "notes": entry.notes,
        "command": diagnosis.command,
        "raw": failure.last_line,
    }
