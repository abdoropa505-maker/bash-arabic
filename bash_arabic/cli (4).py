"""Command line entry point."""

from __future__ import annotations

import json
import os
import sys
from typing import List, Optional

from . import __version__, catalog, checks, config, render, rules, runner
from .catalog import Catalog, CatalogError
from .context import Failure


def _force_utf8() -> None:
    """Arabic does not survive a POSIX locale unless we say so."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _default_catalog() -> Catalog:
    try:
        return Catalog(catalog.BASE_LANGUAGE)
    except CatalogError:
        return Catalog(catalog.DEFAULT_LANGUAGE)


def _picker_titles() -> str:
    """Every language file names the picker in its own words."""
    seen: List[str] = []
    for code in catalog.available():
        try:
            data = catalog.load_file(code)
        except CatalogError:
            continue
        title = (data.get("ui", {}).get("picker", {}) or {}).get("title")
        if title and title not in seen:
            seen.append(title)
    return " / ".join(seen)


def _picker_prompt() -> str:
    seen: List[str] = []
    for code in catalog.available():
        try:
            data = catalog.load_file(code)
        except CatalogError:
            continue
        word = (data.get("ui", {}).get("picker", {}) or {}).get("prompt")
        if word and word not in seen:
            seen.append(word)
    return " / ".join(seen) or "?"


def ask_language() -> Optional[str]:
    """One question, one numbered list, saved once."""
    codes = catalog.available()
    if not codes:
        return None
    base = _default_catalog()
    ordered = [catalog.BASE_LANGUAGE] + [code for code in codes if code != catalog.BASE_LANGUAGE]
    ordered = [code for code in ordered if code in codes]

    print("")
    print("  " + _picker_titles())
    print("")
    for number, code in enumerate(ordered, start=1):
        data = catalog.load_file(code)
        print("   {}) {}".format(number, data.get("name", code)))
    print("")

    for _ in range(3):
        try:
            answer = input("  {} > ".format(_picker_prompt())).strip()
        except (EOFError, KeyboardInterrupt):
            print("")
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(ordered):
            choice = ordered[int(answer) - 1]
            config.set_language(choice)
            chosen = Catalog(choice)
            print("  " + chosen.ui("picker.saved"))
            print("")
            return choice
        print("  " + base.ui("picker.invalid"))
    return None


def language_for(requested: Optional[str], interactive: bool) -> Catalog:
    """Flag, then environment, then the saved choice, then ask once, then default."""
    if requested:
        code = catalog.normalize(requested)
        if code not in catalog.available():
            raise SystemExit(_unknown_language(requested))
        return Catalog(code)
    if catalog.normalize(os.environ.get("BASH_ARABIC_LANG")):
        return Catalog(catalog.resolve())

    saved = config.saved_language()
    if saved and catalog.normalize(saved) in catalog.available():
        return Catalog(saved)

    if interactive:
        picked = ask_language()
        if picked:
            return Catalog(picked)
    return Catalog(catalog.DEFAULT_LANGUAGE)


def _unknown_language(requested: str) -> int:
    base = _default_catalog()
    known = ", ".join(catalog.available())
    print(base.ui("lang.unknown", {"code": requested, "known": known}) or
          "Unknown language: {}. Available: {}".format(requested, known), file=sys.stderr)
    return 2


# --- commands ---------------------------------------------------------------


def parse(argv: List[str]) -> tuple:
    options = {
        "lang": None,
        "json": False,
        "color": None,
        "explain": True,
        "shell": None,
        "cwd": None,
    }
    index = 0
    while index < len(argv):
        item = argv[index]
        if item == "--":
            index += 1
            break
        if item in ("--json",):
            options["json"] = True
        elif item == "--no-color":
            options["color"] = False
        elif item == "--no-explain":
            options["explain"] = False
        elif item == "--shell":
            options["shell"] = True
        elif item == "--no-shell":
            options["shell"] = False
        elif item in ("--lang", "-l"):
            index += 1
            options["lang"] = argv[index] if index < len(argv) else None
        elif item.startswith("--lang="):
            options["lang"] = item.split("=", 1)[1]
        elif item in ("--cwd", "-C"):
            index += 1
            options["cwd"] = argv[index] if index < len(argv) else None
        elif item.startswith("--cwd="):
            options["cwd"] = item.split("=", 1)[1]
        elif item in ("-h", "--help"):
            options["help"] = True
        elif item.startswith("-") and len(item) > 1:
            print("bash-arabic: unknown option {}".format(item), file=sys.stderr)
            raise SystemExit(2)
        else:
            break
        index += 1
    return options, argv[index:]


def cmd_run(rest: List[str], options: dict, cat: Catalog) -> int:
    shell = options["shell"]
    if shell is None:
        shell = len(rest) == 1
    failure = runner.run(rest[0] if shell else rest, shell=shell, cwd=options["cwd"])

    if failure.exit_code == 0 or not options["explain"]:
        return failure.exit_code

    diagnosis, entry = diagnose(failure, cat)
    if options["json"]:
        print(json.dumps(render.as_dict(failure, diagnosis, entry, cat), ensure_ascii=False, indent=2))
    else:
        paint = render.Paint(render.use_color() if options["color"] is None else options["color"])
        sys.stderr.write(render.report(failure, diagnosis, entry, cat, paint))
    return failure.exit_code


def diagnose(failure: Failure, cat: Catalog):
    facts = checks.build(failure)
    for rule in rules.RULES:
        result = rule(facts)
        if result is None:
            continue
        values = dict(result.values)
        if result.key == "exit_code":
            values["meaning"] = cat.exit_meaning(failure.exit_code)
        entry = cat.entry(result.key, values, result.flags)
        return result, entry
    entry = cat.entry("unknown", {"code": failure.exit_code})
    return rules.Diagnosis("unknown", confidence=rules.GUESS), entry


def cmd_explain(rest: List[str], options: dict, cat: Catalog) -> int:
    code = 1
    command = ""
    source = None
    index = 0
    while index < len(rest):
        item = rest[index]
        if item == "--code":
            index += 1
            code = int(rest[index]) if index < len(rest) else 1
        elif item == "--command":
            index += 1
            command = rest[index] if index < len(rest) else ""
        elif item in ("--file", "-f"):
            index += 1
            source = rest[index] if index < len(rest) else None
        else:
            command = command or item
        index += 1

    if source:
        try:
            with open(source, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError as error:
            print(str(error), file=sys.stderr)
            return 2
    elif not sys.stdin.isatty():
        text = sys.stdin.read()
    else:
        text = ""

    if not text.strip():
        print(cat.ui("explain.empty") or "Nothing to explain: pipe the error in or pass --file.",
              file=sys.stderr)
        return 2

    failure = Failure(command=command or "", argv=[], exit_code=code, stderr=text, cwd=os.getcwd())
    diagnosis, entry = diagnose(failure, cat)
    if options["json"]:
        print(json.dumps(render.as_dict(failure, diagnosis, entry, cat), ensure_ascii=False, indent=2))
    else:
        paint = render.Paint(render.use_color() if options["color"] is None else options["color"])
        sys.stderr.write(render.report(failure, diagnosis, entry, cat, paint))
    return 0


def cmd_lang(rest: List[str], cat: Catalog) -> int:
    if not rest:
        print("")
        print("  " + cat.ui("picker.current", {"name": cat.data.get("name", cat.code)}))
        return cmd_languages(cat)

    target = rest[-1]
    code = catalog.normalize(target)
    if code not in catalog.available():
        return _unknown_language(target)
    config.set_language(code)
    chosen = Catalog(code)
    print("")
    print("  " + chosen.ui("lang.saved", {"name": chosen.data.get("name", code),
                                          "path": config.config_path()}))
    print("")
    return 0


def cmd_languages(cat: Catalog) -> int:
    print("")
    for number, code in enumerate(catalog.available(), start=1):
        data = catalog.load_file(code)
        mark = "*" if code == cat.code else " "
        print("  {} {}) {}".format(mark, number, data.get("name", code)))
    print("")
    return 0


def cmd_rules(cat: Catalog) -> int:
    print("")
    for key in cat.diagnosis_keys():
        entry = cat.entry(key, {}, {})
        print("  {:<28} {}".format(key, entry.title))
    print("")
    return 0


def show_help(cat: Catalog) -> int:
    print("bash-arabic {}".format(__version__))
    print("")
    for line in cat.lines("ui.help"):
        print(line)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    _force_utf8()
    argv = list(sys.argv[1:] if argv is None else argv)

    if not argv:
        return show_help(_default_catalog())

    if argv[0] in ("-V", "--version", "version"):
        print("bash-arabic {}".format(__version__))
        return 0

    options, rest = parse(argv)
    interactive = sys.stdin.isatty() and sys.stdout.isatty()

    if options.get("help"):
        return show_help(_default_catalog())

    try:
        cat = language_for(options["lang"], interactive)
    except CatalogError as error:
        print("bash-arabic: {}".format(error), file=sys.stderr)
        return 2

    if rest and rest[0] == "explain":
        return cmd_explain(rest[1:], options, cat)
    if rest and rest[0] == "lang":
        return cmd_lang(rest[1:], cat)
    if rest and rest[0] == "languages":
        return cmd_languages(cat)
    if rest and rest[0] == "rules":
        return cmd_rules(cat)

    if not rest:
        return show_help(cat)
    return cmd_run(rest, options, cat)


if __name__ == "__main__":
    raise SystemExit(main())
