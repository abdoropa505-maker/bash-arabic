"""The one object every rule reads: what was run and what came back."""

from __future__ import annotations

import signal
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Failure:
    """A command that exited non-zero, plus whatever it printed."""

    command: str
    exit_code: int
    stderr: str = ""
    stdout: str = ""
    cwd: str = ""
    argv: List[str] = field(default_factory=list)
    # The signal the process died from, when it really was killed by one.
    # None means "we do not know": a bare exit code 130 is not proof of SIGINT.
    signaled: Optional[int] = None

    @property
    def signal_number(self) -> Optional[int]:
        """The signal that killed the process, when the shell reported one."""
        if self.signaled is not None:
            return self.signaled
        if self.exit_code >= 128:
            number = self.exit_code - 128
            if number in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL, signal.SIGHUP):
                return number
        return None

    @property
    def signal_name(self) -> str:
        number = self.signal_number
        if number is None:
            return ""
        try:
            return signal.Signals(number).name
        except ValueError:
            return "SIG{}".format(number)

    @property
    def last_line(self) -> str:
        """The last line that actually says something."""
        for line in reversed(self.stderr.strip().splitlines()):
            if line.strip():
                return line.strip()
        return ""
