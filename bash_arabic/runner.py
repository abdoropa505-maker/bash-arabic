"""Run a command, let its output through untouched, and keep the tail.

The output is echoed as it arrives rather than collected and printed at the
end, so long commands still feel alive and interactive ones still work.
"""

from __future__ import annotations

import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
from collections import deque
from typing import List, Optional, Sequence, Union

from .context import Failure

KEEP_LINES = 200
KEEP_CHARS = 64 * 1024


class Tail:
    """A bounded buffer: the last lines are what a diagnosis is built from."""

    def __init__(self, max_lines: int = KEEP_LINES, max_chars: int = KEEP_CHARS):
        self.lines = deque(maxlen=max_lines)
        self.chars = 0
        self.max_chars = max_chars
        self.truncated = False

    def add(self, line: str) -> None:
        if self.chars + len(line) > self.max_chars:
            self.truncated = True
            return
        self.lines.append(line)
        self.chars += len(line)

    def text(self) -> str:
        return "".join(self.lines)


def _pump(stream, sink, tail: Tail) -> None:
    try:
        for line in iter(stream.readline, ""):
            tail.add(line)
            try:
                sink.write(line)
                sink.flush()
            except (ValueError, OSError):
                pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def working_directory_is_missing(cwd: Optional[str], missing: Optional[str]) -> bool:
    """True when the path that failed is the working directory, not the command.

    Popen raises the same FileNotFoundError for both, so the only honest way to
    tell them apart is to look at which path the error names.
    """
    if not cwd:
        return False
    if not os.path.isdir(cwd):
        return True
    return bool(missing) and os.path.abspath(missing) == os.path.abspath(cwd)


def display_of(args: Union[str, Sequence[str]], shell: bool) -> str:
    if shell:
        return args if isinstance(args, str) else " ".join(args)
    return " ".join(shlex.quote(part) for part in args)


def run(args: Union[str, Sequence[str]], shell: bool = False, cwd: Optional[str] = None,
        echo: bool = True) -> Failure:
    """Execute and come back with a Failure record, whatever the exit code."""
    shown = display_of(args, shell)
    argv = [args] if isinstance(args, str) else list(args)

    try:
        process = subprocess.Popen(
            args,
            shell=shell,
            cwd=cwd,
            stdin=None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            executable="/bin/bash" if shell else None,
        )
    except FileNotFoundError as error:
        # Exec without a shell: the kernel never ran anything, so fake the shell's answer.
        # The missing path is not always the command: a working directory that is gone
        # fails with the same errno, and reporting that as "command not found" sends
        # people looking for a program they already have.
        if working_directory_is_missing(cwd, error.filename):
            return Failure(command=shown, argv=argv, exit_code=1,
                           stderr="cd: {}: No such file or directory\n".format(cwd),
                           cwd=os.getcwd())
        name = argv[0] if argv else shown
        return Failure(command=shown, argv=argv, exit_code=127,
                       stderr="{}: command not found\n".format(name), cwd=cwd or os.getcwd())
    except PermissionError:
        # Some systems report a missing binary as EACCES rather than ENOENT,
        # so look before blaming the permissions.
        name = argv[0] if argv else shown
        found = name if os.path.sep in name else shutil.which(name)
        if not found or not os.path.exists(found):
            return Failure(command=shown, argv=argv, exit_code=127,
                           stderr="{}: command not found\n".format(name), cwd=cwd or os.getcwd())
        return Failure(command=shown, argv=argv, exit_code=126,
                       stderr="{}: Permission denied\n".format(name), cwd=cwd or os.getcwd())
    except OSError as error:
        return Failure(command=shown, argv=argv, exit_code=126,
                       stderr=str(error) + "\n", cwd=cwd or os.getcwd())

    out, err = Tail(), Tail()
    threads = [
        threading.Thread(target=_pump, args=(process.stdout, sys.stdout if echo else _null(), out), daemon=True),
        threading.Thread(target=_pump, args=(process.stderr, sys.stderr if echo else _null(), err), daemon=True),
    ]
    for thread in threads:
        thread.start()

    try:
        code = process.wait()
    except KeyboardInterrupt:
        process.send_signal(signal.SIGINT)
        try:
            code = process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            code = process.wait()
    for thread in threads:
        thread.join(timeout=2)

    signaled = None
    if code < 0:
        signaled = -code
        code = 128 + signaled

    return Failure(
        command=shown,
        argv=argv,
        exit_code=code,
        stderr=err.text(),
        stdout=out.text(),
        cwd=cwd or os.getcwd(),
        signaled=signaled,
    )


class _null:
    def write(self, _):
        return 0

    def flush(self):
        return None
