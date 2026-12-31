"""Look at the machine before claiming anything about a failure.

The exit code alone says very little: 1 covers a thousand different problems.
So each rule can call these helpers to turn a guess into a fact, for example
"the path really is missing" or "the file is there but has no +x".
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import List, Optional

from .context import Failure

# --- pulling names out of the error text -----------------------------------

PATH_PATTERNS = [
    re.compile(r"cannot (?:access|open|stat|create|move|remove|touch) '([^']+)'"),
    re.compile(r"(?:No such file or directory|Permission denied|Is a directory|Not a directory): '([^']+)'"),
    re.compile(r"open '([^']+)'"),
    re.compile(r": ([^\s:]+): (?:No such file or directory|Permission denied|Is a directory|Not a directory)"),
    re.compile(r"([^\s:]+): (?:No such file or directory|Permission denied)"),
]

MISSING_COMMAND_PATTERNS = [
    re.compile(r"([^\s:]+): command not found"),
    re.compile(r"command not found: ([^\s]+)"),
    re.compile(r"([^\s:]+): not found"),
    re.compile(r'exec: "([^"]+)": executable file not found'),
    re.compile(r"the term '([^']+)' is not recognized"),
]

MODULE_PATTERN = re.compile(r"No module named '?([A-Za-z_][\w\.]*)'?")
HOST_PATTERNS = [
    re.compile(r"could not resolve host: ([^\s]+)", re.I),
    re.compile(r"unknown host ([^\s]+)", re.I),
    re.compile(r"failed to resolve '?([^\s']+)'?", re.I),
    re.compile(r"name or service not known.*?([\w\.\-]+\.[a-z]{2,})", re.I),
]


INTERPRETER_PATTERN = re.compile(r": ([^\s:]+): bad interpreter:")


def first_interpreter(text: str) -> Optional[str]:
    """The interpreter named by a "bad interpreter" message, if there is one."""
    match = INTERPRETER_PATTERN.search(text)
    return match.group(1).strip() if match else None


def first_path(text: str) -> Optional[str]:
    for pattern in PATH_PATTERNS:
        match = pattern.search(text)
        if match:
            candidate = match.group(1).strip().strip("'\"")
            if candidate and candidate not in ("-", "/dev/null"):
                return candidate
    return None


def first_missing_command(text: str) -> Optional[str]:
    for pattern in MISSING_COMMAND_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1).strip()
    return None


def first_module(text: str) -> Optional[str]:
    match = MODULE_PATTERN.search(text)
    return match.group(1) if match else None


def first_host(text: str) -> Optional[str]:
    for pattern in HOST_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1).strip("'\".,")
    return None


# --- facts about the machine ----------------------------------------------


def resolve(path: Optional[str], cwd: str) -> Optional[str]:
    """Turn a path from an error message into something we can stat."""
    if not path:
        return None
    if path.startswith("~"):
        path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(cwd or os.getcwd(), path)
    return os.path.normpath(path)


def exists(path: Optional[str]) -> bool:
    return bool(path) and os.path.exists(path)


def is_executable(path: Optional[str]) -> bool:
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def looks_like_script(path: Optional[str]) -> bool:
    """True when the file starts with #! - a missing interpreter then explains ENOENT."""
    if not path or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as handle:
            return handle.read(2) == b"#!"
    except OSError:
        return False


def shebang(path: str) -> str:
    try:
        with open(path, "r", errors="replace") as handle:
            return handle.readline().strip()
    except OSError:
        return ""


def close_matches(path: Optional[str]) -> List[str]:
    """Sibling names that look like the one that was typed, for 'did you mean'."""
    if not path:
        return []
    parent, name = os.path.split(path)
    parent = parent or "."
    try:
        entries = os.listdir(parent)
    except OSError:
        return []
    lowered = {entry.lower(): entry for entry in entries}
    hits = difflib.get_close_matches(name, entries, n=2, cutoff=0.6)
    if not hits and name.lower() in lowered:
        hits = [lowered[name.lower()]]
    return hits


def owner_of(path: Optional[str]) -> str:
    if not path or not os.path.exists(path):
        return ""
    try:
        import pwd

        return pwd.getpwuid(os.stat(path).st_uid).pw_name
    except (KeyError, ImportError, OSError):
        return ""


def current_user() -> str:
    try:
        import pwd

        return pwd.getpwuid(os.geteuid()).pw_name
    except (KeyError, ImportError, OSError):
        return os.environ.get("USER", "المستخدم")


def is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def disk_of(path: Optional[str]) -> Optional[tuple]:
    """(total, used, free) in bytes for the filesystem holding the path."""
    target = path or os.getcwd()
    while target and not os.path.exists(target):
        parent = os.path.dirname(target)
        if parent == target:
            break
        target = parent
    try:
        usage = shutil.disk_usage(target or "/")
    except OSError:
        return None
    return usage.total, usage.used, usage.free


def memory() -> Optional[tuple]:
    """(total_mb, available_mb) from /proc/meminfo, or None off Linux."""
    try:
        with open("/proc/meminfo") as handle:
            values = {}
            for line in handle:
                key, _, rest = line.partition(":")
                values[key] = int(rest.split()[0])
    except (OSError, ValueError, IndexError):
        return None
    total = values.get("MemTotal", 0) / 1024
    available = values.get("MemAvailable", values.get("MemFree", 0)) / 1024
    return int(total), int(available)


def package_manager() -> Optional[str]:
    for name in ("apt-get", "dnf", "pacman", "zypper", "apk"):
        if shutil.which(name):
            return name
    return None


def install_hint(package: str) -> Optional[str]:
    manager = package_manager()
    prefix = "" if is_root() else "sudo "
    if manager == "apt-get":
        return "{}apt install {}".format(prefix, package)
    if manager == "dnf":
        return "{}dnf install {}".format(prefix, package)
    if manager == "pacman":
        return "{}pacman -S {}".format(prefix, package)
    if manager == "zypper":
        return "{}zypper install {}".format(prefix, package)
    if manager == "apk":
        return "{}apk add {}".format(prefix, package)
    return None


def search_prefix() -> str:
    manager = package_manager()
    if manager == "dnf":
        return "dnf search"
    if manager == "pacman":
        return "pacman -Ss"
    if manager == "apk":
        return "apk search"
    if manager == "zypper":
        return "zypper search"
    return "apt search"


def search_hint(name: str) -> str:
    return "{} {}".format(search_prefix(), name)


def pip_hint(module: str) -> str:
    return "python3 -m pip install --user {}".format(module)


def is_venv() -> bool:
    return bool(os.environ.get("VIRTUAL_ENV"))


def human_size(num_bytes: float) -> str:
    for unit in ("بايت", "كيلو", "ميجا", "جيجا", "تيرا"):
        if num_bytes < 1024 or unit == "تيرا":
            if unit == "بايت":
                return "{} {}".format(int(num_bytes), unit)
            return "{:.1f} {}".format(num_bytes, unit)
        num_bytes /= 1024.0
    return "{:.1f} تيرا".format(num_bytes)


# --- the facts bundle every rule receives ---------------------------------


@dataclass
class Facts:
    failure: Failure
    text: str = ""
    path: Optional[str] = None
    raw_path: Optional[str] = None
    path_exists: bool = False
    path_executable: bool = False
    missing_command: Optional[str] = None
    module: Optional[str] = None
    host: Optional[str] = None
    command_name: str = ""
    interpreter: Optional[str] = None
    cwd: str = ""
    notes: List[str] = field(default_factory=list)


def build(failure: Failure) -> Facts:
    cwd = failure.cwd or os.getcwd()
    text = failure.stderr or ""
    raw_path = first_path(text)
    path = resolve(raw_path, cwd)
    argv0 = failure.argv[0] if failure.argv else failure.command.split()[0] if failure.command.split() else ""
    return Facts(
        failure=failure,
        text=text,
        path=path,
        raw_path=raw_path,
        path_exists=exists(path),
        path_executable=is_executable(path),
        missing_command=first_missing_command(text),
        module=first_module(text),
        host=first_host(text),
        interpreter=first_interpreter(text),
        command_name=os.path.basename(argv0) if argv0 else "",
        cwd=cwd,
    )
