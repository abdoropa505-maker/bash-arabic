# Changelog

## Unreleased

Diagnosis fixes found by running the tool against a real shell. Every test in
`tests/test_audit_real.py` starts a process and uses what it actually printed;
the old hand-written messages could not tell these apart.

- **A script with a missing interpreter is named as such.** `bash: ./job.py:
  /usr/bin/python9: bad interpreter: No such file or directory` used to be read
  as a missing file called `interpreter`, with advice to list the current
  folder. The interpreter is now taken from the message and the script from the
  command.
- **"You stopped the command" is confirmed only when the process was really
  signalled.** A program that exits 130 by itself is now a guess, because a bare
  exit code is not a signal. The runner records the signal it saw in
  `Failure.signaled`.
- **`bash-arabic explain` with nothing on stdin** now says there is nothing to
  explain and exits 2. It used to invent a failure from an empty message.
- **When the message and the filesystem disagree, the answer says so.** A path
  reported missing that exists, and a permission error on a path that is not
  there and whose folder is not there either, now get their own diagnosis
  instead of a confident copy of the message.
- Quoted paths in messages are unquoted before they are checked.

## 0.1.1 — documentation only

No code changed in this release; the package behaves exactly as 0.1.0 does. What
changed is what the README says, and so what the PyPI page shows:

- Install: the published package is the way in (`pipx install bash-arabic`, or
  `pip install bash-arabic`). `pip install .` is now marked as the checkout
  route only.
- Languages: the order the language is chosen in is written down (`--lang`, then
  `BASH_ARABIC_LANG`, then the saved choice, then the one question, then
  English), and the config path notes that `XDG_CONFIG_HOME` is honoured.
- Limits: the old line said the tool "uses `ulimit`". It never runs it; it only
  suggests it. The platform line now says what is true: Python 3.8+ and a POSIX
  shell, tested on Linux, with the memory figures Linux-only because they come
  from `/proc/meminfo`.
- `explain`: documents `--command` and `--file`, which were always there and
  were never mentioned.

## 0.1.0 — first release

Runs a shell command, passes its output through, and explains a failure in the
chosen language. Two languages ship with it (`ar`, `en`), and a new one is a
single JSON file. 57 tests.
