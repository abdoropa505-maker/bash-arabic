"""The rules.

A rule looks at the facts and returns a key plus the values that key needs.
It never returns a sentence: every word the user reads lives in a locale file.
Order matters. Rules that read a real error message come first, and the ones
that only know the exit code sit at the bottom, so a bare exit code never wins
over a message that says what happened.
"""

from __future__ import annotations

import os
import shlex
import signal
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from . import checks
from .checks import Facts

CONFIRMED = "confirmed"
LIKELY = "likely"
GUESS = "guess"


@dataclass
class Diagnosis:
    """What went wrong, in a form the catalog can turn into any language."""

    key: str
    values: Dict[str, object] = field(default_factory=dict)
    flags: Dict[str, bool] = field(default_factory=dict)
    command: Optional[str] = None
    confidence: str = LIKELY
    kind: str = "failure"  # "note" when the exit code is an answer, not a problem


# Commands people install and then forget they do not have yet.
PACKAGES = {
    "ffmpeg": "ffmpeg",
    "ffprobe": "ffmpeg",
    "jq": "jq",
    "rg": "ripgrep",
    "fd": "fd-find",
    "tree": "tree",
    "curl": "curl",
    "wget": "wget",
    "unzip": "unzip",
    "zip": "zip",
    "htop": "htop",
    "tmux": "tmux",
    "less": "less",
    "vim": "vim",
    "nano": "nano",
    "python3": "python3",
    "pip": "python3-pip",
    "pip3": "python3-pip",
    "node": "nodejs",
    "npm": "npm",
    "yarn": "yarnpkg",
    "docker": "docker.io",
    "git": "git",
    "make": "build-essential",
    "gcc": "build-essential",
    "g++": "build-essential",
    "sqlite3": "sqlite3",
    "convert": "imagemagick",
    "pdftotext": "poppler-utils",
    "nc": "netcat-openbsd",
    "dig": "dnsutils",
    "ping": "iputils-ping",
    "ifconfig": "net-tools",
    "ip": "iproute2",
    "psql": "postgresql-client",
    "redis-cli": "redis-tools",
    "ssh": "openssh-client",
    "crontab": "cron",
    "java": "default-jre",
    "mvn": "maven",
    "go": "golang-go",
    "cargo": "cargo",
    "php": "php",
    "ruby": "ruby",
}


# --- things that are not really failures ----------------------------------


def expected_nonzero(f: Facts) -> Optional[Diagnosis]:
    """grep and diff return 1 to mean 'nothing found' / 'files differ'."""
    if f.failure.exit_code != 1:
        return None
    name = f.command_name
    if name in ("grep", "egrep", "fgrep", "rg", "ag", "ack"):
        return Diagnosis("no_match", confidence=CONFIRMED, kind="note")
    if name in ("diff", "cmp"):
        return Diagnosis("files_differ", confidence=CONFIRMED, kind="note")
    if name in ("test", "[", "[["):
        return Diagnosis("test_false", confidence=CONFIRMED, kind="note")
    return None


def interrupted(f: Facts) -> Optional[Diagnosis]:
    """Only a wait status that carries a signal is proof; a bare code is a guess.

    A program can exit 130 by itself. The runner records the signal it saw in
    Failure.signaled, so "you stopped the command" is confirmed only then.
    """
    if f.failure.signaled == signal.SIGINT:
        return Diagnosis("interrupted", confidence=CONFIRMED, kind="note")
    if f.failure.signaled == signal.SIGTERM:
        return Diagnosis("terminated", confidence=CONFIRMED, kind="note")
    if f.failure.exit_code == 130:
        return Diagnosis("interrupted", confidence=GUESS, kind="note")
    if f.failure.exit_code == 143:
        return Diagnosis("terminated", confidence=GUESS, kind="note")
    return None


# --- commands ---------------------------------------------------------------


def command_not_found(f: Facts) -> Optional[Diagnosis]:
    name = f.missing_command
    if not name and f.failure.exit_code == 127 and "not found" in f.text.lower():
        name = f.command_name
    if not name:
        return None

    near = checks.close_matches(os.path.join("/usr/bin", name))
    package = PACKAGES.get(name)
    install = checks.install_hint(package) if package else None
    search = checks.search_prefix()

    return Diagnosis(
        "command_not_found",
        values={
            "name": name,
            "near": near[0] if near else "",
            "package": package or "",
            "install": install or "",
            "search": search,
        },
        flags={
            "has_near": bool(near),
            "has_package": bool(package),
            "has_install": bool(install),
            "is_path": "/" in name,
        },
        command=install or (near[0] if near else checks.search_hint(name)),
        confidence=CONFIRMED if f.missing_command else LIKELY,
    )


INTERPRETERS = ("bash", "sh", "zsh", "dash", "ksh", "python", "python3", "node", "perl", "ruby", "php")


def execution_target(f: Facts) -> str:
    """The path the shell itself tried to run, as an absolute path."""
    if not f.failure.argv:
        return ""
    first = f.failure.argv[0]
    resolved = first if os.path.isabs(first) else os.path.join(f.cwd, first)
    return os.path.normpath(resolved)


def is_execution_attempt(f: Facts) -> bool:
    """True only when the failing command was the file itself.

    `cat /etc/shadow` also fails with permission denied, and that is a read.
    Suggesting chmod +x there would be wrong and could be harmful, so every
    rule that talks about the execute bit has to ask this first.
    """
    if not f.path:
        return False
    path = os.path.normpath(f.path)
    if execution_target(f) == path:
        return True
    first = f.failure.argv[0] if f.failure.argv else ""
    # A bare name that the shell found on PATH, e.g. "myscript" -> /usr/local/bin/myscript
    return "/" not in first and bool(first) and os.path.basename(path) == first


def sudo_version(f: Facts) -> Optional[str]:
    """The same command with sudo in front, when that is the actual fix."""
    command = (f.failure.command or "").strip()
    if not command or command.startswith("sudo "):
        return None
    return "sudo " + command


def not_executable(f: Facts) -> Optional[Diagnosis]:
    if not f.path or not f.path_exists or f.path_executable:
        return None
    if "permission denied" not in f.text.lower():
        return None
    if not os.path.isfile(f.path):
        return None
    if not is_execution_attempt(f):
        return None
    return Diagnosis(
        "not_executable",
        values={"path": f.path, "name": os.path.basename(f.path)},
        command="chmod +x {}".format(shlex.quote(f.path)),
        confidence=CONFIRMED,
    )


def permission_denied(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    if "permission denied" not in lowered and "operation not permitted" not in lowered:
        return None

    path = f.path or ""
    owner = checks.owner_of(path) if path else ""
    user = checks.current_user()
    root_owned = bool(owner) and owner != user and owner == "root"

    if not path:
        return Diagnosis(
            "permission_denied_no_path",
            values={"name": f.command_name or ""},
            confidence=LIKELY,
        )

    if not f.path_exists:
        # The message says permission; the path is not there and neither is the
        # folder it would live in. A create inside a folder that does exist is
        # the ordinary "permission denied" case, so that one stays as it was.
        parent = os.path.dirname(path) or "."
        try:
            os.stat(parent)
        except FileNotFoundError:
            return Diagnosis(
                "message_says_denied_but_path_missing",
                values={"path": path, "parent": parent},
                confidence=LIKELY,
            )
        except OSError:
            # The folder may be there and simply unreadable to us; then the
            # message is not contradicted and nothing here can be concluded.
            pass

    is_dir = os.path.isdir(path)
    can_read = os.access(path, os.R_OK)
    can_write = os.access(path, os.W_OK)
    mine = not root_owned
    return Diagnosis(
        "permission_denied",
        values={"path": path, "name": os.path.basename(path), "owner": owner, "user": user},
        flags={
            "root_owned": root_owned,
            "user_owned": mine,
            "is_dir": is_dir,
            "has_owner": bool(owner),
            "read_hint": mine and not can_read,
            "write_hint": mine and not can_write,
        },
        command=sudo_version(f) if root_owned and not checks.is_root() else None,
        confidence=CONFIRMED,
    )


def missing_interpreter(f: Facts) -> Optional[Diagnosis]:
    """A script whose shebang points at something that is not installed."""
    lowered = f.text.lower()
    if "bad interpreter" in lowered and f.interpreter:
        # bash: ./job.py: /usr/bin/python9: bad interpreter: No such file or directory
        # The script exists; the program its first line names does not.
        return Diagnosis(
            "missing_interpreter",
            values={"path": execution_target(f), "interpreter": f.interpreter},
            flags={"has_interpreter": True},
            confidence=CONFIRMED,
        )
    if "no such file or directory" not in lowered:
        return None
    if not f.path or not f.path_exists:
        return None
    if not checks.looks_like_script(f.path):
        return None
    if not is_execution_attempt(f):
        return None
    line = checks.shebang(f.path)
    interpreter = line[2:].split()[0] if line.startswith("#!") else ""
    if interpreter.endswith("/env") and len(line.split()) > 1:
        interpreter = line.split()[1]
    return Diagnosis(
        "missing_interpreter",
        values={"path": f.path, "interpreter": interpreter},
        flags={"has_interpreter": bool(interpreter)},
        confidence=CONFIRMED,
    )


def no_such_file(f: Facts) -> Optional[Diagnosis]:
    if "no such file or directory" not in f.text.lower():
        return None
    path = f.path or ""
    if path and f.path_exists:
        # The message says the path is missing, and the filesystem says it is there.
        return Diagnosis(
            "message_says_missing_but_path_exists",
            values={"path": path, "parent": os.path.dirname(path) or "."},
            confidence=LIKELY,
        )
    near = checks.close_matches(path)
    parent = os.path.dirname(path) or "." if path else ""
    return Diagnosis(
        "no_such_file",
        values={
            "path": path,
            "parent": parent,
            "cwd": f.cwd,
            "near": near[0] if near else "",
        },
        flags={
            "has_path": bool(path),
            "has_near": bool(near),
            "relative": bool(f.raw_path) and not os.path.isabs(f.raw_path),
        },
        command="ls -l {}".format(shlex.quote(parent)) if parent else None,
        confidence=CONFIRMED,
    )


def not_a_directory(f: Facts) -> Optional[Diagnosis]:
    if "not a directory" not in f.text.lower():
        return None
    return Diagnosis("not_a_directory", values={"path": f.path or ""}, confidence=CONFIRMED)


def is_a_directory(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    if "is a directory" not in lowered and "omitting directory" not in lowered:
        return None
    path = f.path or ""
    return Diagnosis(
        "is_a_directory",
        values={"path": path},
        flags={"has_path": bool(path)},
        command="cp -r {}".format(shlex.quote(path)) if path else None,
        confidence=CONFIRMED,
    )


def read_only_filesystem(f: Facts) -> Optional[Diagnosis]:
    if "read-only file system" not in f.text.lower():
        return None
    return Diagnosis(
        "read_only_fs",
        values={"dir": os.path.dirname(f.path or "/") or "/"},
        confidence=CONFIRMED,
    )


# --- resources --------------------------------------------------------------


def disk_full(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    if "no space left on device" not in lowered and "disk quota exceeded" not in lowered:
        return None
    usage = checks.disk_of(f.path or f.cwd)
    values = {"used": "", "total": "", "free": ""}
    if usage:
        total, used, free = usage
        values = {
            "used": checks.human_size(used),
            "total": checks.human_size(total),
            "free": checks.human_size(free),
        }
    return Diagnosis(
        "disk_full",
        values=values,
        flags={"has_usage": usage is not None},
        command="du -sh * | sort -h | tail -20",
        confidence=CONFIRMED,
    )


def out_of_memory(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    killed = f.failure.exit_code == 137 or f.failure.signal_number == 9
    if not killed and "cannot allocate memory" not in lowered and "out of memory" not in lowered:
        return None
    mem = checks.memory()
    return Diagnosis(
        "out_of_memory",
        values={
            "total": "{}".format(mem[0]) if mem else "",
            "available": "{}".format(mem[1]) if mem else "",
        },
        flags={"has_memory": mem is not None, "killed": killed},
        command="free -h",
        confidence=CONFIRMED if not killed else LIKELY,
    )


def too_many_files(f: Facts) -> Optional[Diagnosis]:
    if "too many open files" not in f.text.lower():
        return None
    return Diagnosis("too_many_open_files", command="ulimit -n", confidence=CONFIRMED)


def argument_list_too_long(f: Facts) -> Optional[Diagnosis]:
    if "argument list too long" not in f.text.lower():
        return None
    return Diagnosis(
        "argument_list_too_long",
        command="find . -name '*.txt' -exec rm {} +",
        confidence=CONFIRMED,
    )


def text_file_busy(f: Facts) -> Optional[Diagnosis]:
    if "text file busy" not in f.text.lower():
        return None
    return Diagnosis(
        "text_file_busy",
        values={"path": f.path or ""},
        confidence=CONFIRMED,
    )


# --- network ----------------------------------------------------------------


def dns_failure(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    markers = ("could not resolve host", "temporary failure in name resolution", "name or service not known")
    if not any(marker in lowered for marker in markers) and "getaddrinfo failed" not in lowered:
        return None
    return Diagnosis(
        "dns_failure",
        values={"host": f.host or ""},
        flags={"has_host": bool(f.host)},
        command="ping -c1 1.1.1.1",
        confidence=CONFIRMED,
    )


def connection_refused(f: Facts) -> Optional[Diagnosis]:
    if "connection refused" not in f.text.lower():
        return None
    return Diagnosis("connection_refused", confidence=CONFIRMED)


def connection_timeout(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    if "timed out" not in lowered and "timeout" not in lowered:
        return None
    if "connection" not in lowered and "operation" not in lowered:
        return None
    return Diagnosis("connection_timeout", confidence=CONFIRMED)


def network_unreachable(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    if "network is unreachable" not in lowered and "no route to host" not in lowered:
        return None
    return Diagnosis("network_unreachable", command="ip route", confidence=CONFIRMED)


def tls_failure(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    markers = (
        "certificate verify failed",
        "ssl certificate problem",
        "certificate has expired",
        "self signed certificate",
    )
    if not any(marker in lowered for marker in markers):
        return None
    return Diagnosis("tls_failure", command="date", confidence=LIKELY)


# --- language and package tooling ------------------------------------------


def python_module_missing(f: Facts) -> Optional[Diagnosis]:
    module = f.module
    if not module:
        return None
    top = module.split(".")[0]
    local = os.path.exists(os.path.join(f.cwd, top + ".py")) or os.path.isdir(os.path.join(f.cwd, top))
    return Diagnosis(
        "python_module_missing",
        values={"module": top, "install": checks.pip_hint(top)},
        flags={"local": local, "in_venv": checks.is_venv()},
        command=checks.pip_hint(top),
        confidence=CONFIRMED,
    )


def apt_package_missing(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    if "unable to locate package" in lowered or "has no installation candidate" in lowered:
        name = ""
        for line in f.failure.stderr.splitlines():
            if "unable to locate package" in line.lower():
                name = line.split()[-1]
        return Diagnosis(
            "apt_package_missing",
            values={"name": name, "search": checks.search_prefix()},
            flags={"has_name": bool(name)},
            command="sudo apt update",
            confidence=CONFIRMED,
        )
    if "could not open lock file" in lowered or "unable to acquire the dpkg frontend lock" in lowered:
        return Diagnosis(
            "apt_lock",
            command="ps aux | grep -E 'apt|dpkg'",
            confidence=CONFIRMED,
        )
    return None


def npm_failure(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    if "npm err" not in lowered:
        return None
    if "e404" in lowered or "404 not found" in lowered:
        return Diagnosis("npm_not_found", confidence=CONFIRMED)
    if "eacces" in lowered or "permission denied" in lowered:
        return Diagnosis(
            "npm_permissions",
            command="npm config set prefix ~/.npm-global",
            confidence=CONFIRMED,
        )
    return None


def git_failure(f: Facts) -> Optional[Diagnosis]:
    lowered = f.text.lower()
    if "not a git repository" in lowered:
        return Diagnosis("git_not_repo", command="git init", confidence=CONFIRMED)
    if "permission denied (publickey)" in lowered:
        return Diagnosis("git_publickey", command="ssh -T git@github.com", confidence=CONFIRMED)
    if "remote origin already exists" in lowered:
        return Diagnosis("git_remote_exists", command="git remote -v", confidence=CONFIRMED)
    if "would be overwritten by" in lowered or "your local changes" in lowered:
        return Diagnosis("git_local_changes", command="git status", confidence=CONFIRMED)
    if "unrelated histories" in lowered:
        return Diagnosis("git_unrelated", confidence=CONFIRMED)
    return None


# --- last resort ------------------------------------------------------------


def exit_code_only(f: Facts) -> Optional[Diagnosis]:
    code = f.failure.exit_code
    if code == 127:
        return Diagnosis(
            "exit_127",
            values={"name": f.command_name or ""},
            confidence=GUESS,
        )
    return Diagnosis(
        "exit_code",
        values={"code": code, "command": f.failure.command or ""},
        confidence=GUESS,
    )


RULES: List[Callable[[Facts], Optional[Diagnosis]]] = [
    expected_nonzero,
    interrupted,
    command_not_found,
    missing_interpreter,
    not_executable,
    python_module_missing,
    apt_package_missing,
    npm_failure,
    git_failure,
    disk_full,
    out_of_memory,
    too_many_files,
    argument_list_too_long,
    text_file_busy,
    read_only_filesystem,
    dns_failure,
    connection_refused,
    connection_timeout,
    network_unreachable,
    tls_failure,
    permission_denied,
    not_a_directory,
    is_a_directory,
    no_such_file,
    exit_code_only,
]
