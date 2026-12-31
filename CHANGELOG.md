# Changelog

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
