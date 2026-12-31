# bash-arabic

A thin wrapper around the shell that explains why a command failed.

On PyPI: [bash-arabic](https://pypi.org/project/bash-arabic/).

```
$ bash-arabic cat /etc/paswd
cat: /etc/paswd: No such file or directory

✗ Failed (exit code 1)

  Problem: Nothing at /etc/paswd
  Why: The command tried to open that path and the kernel said it is not there.
       The name is wrong, or the file was never created.

  What to do:
    1. Did you mean passwd?
    2. List what is actually there: ls -l /etc
    3. If the path comes from a variable or a config file, check that the variable is not empty.

  Ready to run:
    ls -l /etc

  Original message: cat: /etc/paswd: No such file or directory
  This one is certain: the message says it.
```

It runs your command, lets the output through untouched, and only when the exit
code is not zero does it add a few lines: what went wrong, why, and what to try
next. The exit code is passed back unchanged, so it drops into scripts and
aliases without changing how anything behaves.

Every word of the explanation lives in a language file. The code knows nothing
about Arabic or English, which means a new language is one JSON file and no code.

## Install

```
pipx install bash-arabic
```

Or into a virtualenv:

```
pip install bash-arabic
```

From a checkout of this repository (not needed to install it):
`pip install -e .`, or run it without installing anything with
`python3 -m bash_arabic`.

## Usage

```
bash-arabic <command>        run a command and explain the failure
bash-arabic explain          explain an error you paste or pipe in
bash-arabic lang [code]      show or change the language
bash-arabic languages        list the available languages
bash-arabic rules            list every case the tool understands
```

One string is run through the shell, so pipes work. Several words are run as
argv, so quoting behaves like any normal program.

```
bash-arabic "ls /nope | head"
bash-arabic ls -la /nope
cat build.log | bash-arabic explain --code 2
```

Options: `--lang CODE`, `--json`, `--no-color`, `--no-explain`, `--shell`,
`--no-shell`, `--cwd DIR`.

`explain` takes `--code N` for the exit code, `--command "..."` for the command
line it came from, and `--file PATH` to read the error from a file instead of a
pipe.

## How it decides

Three things, in this order:

1. **The real message.** Most rules match the text the program printed
   (`command not found`, `Permission denied`, `No space left on device`, ...).
2. **Facts about the machine.** A rule checks before it speaks: does that path
   exist, is it executable, is the file a script with a missing interpreter,
   how much disk is left, is a virtualenv active, which package manager is here.
3. **The exit code.** Used last, and only when there is nothing else.

That order matters. Exit code 1 covers a thousand different problems, so on its
own it is not evidence. When the output matches nothing known, the answer says
so and is marked as a guess instead of pretending.

## What it covers

| Area | Cases |
| --- | --- |
| Commands | not found, not executable, missing interpreter in a shebang, path given instead of a name |
| Files | missing path (with a "did you mean" from the real folder), permission denied, owned by root, not a directory, is a directory, read-only filesystem |
| Resources | disk full, out of memory and killed, too many open files, argument list too long, text file busy |
| Network | DNS failure, connection refused, timeout, no route, bad TLS certificate |
| Python | missing module, running from the wrong folder, virtualenv not active |
| Packages | apt package missing or locked, npm 404, npm permissions |
| git | not a repository, SSH key rejected, remote exists, local changes, unrelated histories |
| Not failures | grep with no match, diff with a difference, `test` false, Ctrl+C, SIGTERM |

`bash-arabic rules` prints the same list from whichever language file is loaded.

## Languages

Two ship with it: `ar` (Egyptian Arabic) and `en` (English). The language is
picked in this order: `--lang`, then `BASH_ARABIC_LANG` in the environment, then
the saved choice, then the one question, then English. The first time you run it
in a terminal it asks once, with a numbered list, and saves the answer in
`~/.config/bash-arabic/config.json` (`$XDG_CONFIG_HOME/bash-arabic/config.json`
when that variable is set). After that it never asks again. Change it later with
`bash-arabic lang ar`, or override for one command with `--lang en`. With no choice
saved and no terminal attached, it uses English.

Adding a language means dropping one file in `bash_arabic/locales/`:

```json
{
  "language": "fr",
  "name": "Français",
  "ui": {
    "failed": "✗ Échec (code {code})",
    "problem": "Problème",
    "why": "Pourquoi",
    "steps": "Quoi faire",
    "try_command": "À essayer",
    "raw": "Message d'origine",
    "notes": "Notes"
  },
  "diagnoses": {
    "no_such_file": {
      "title": "Rien à {path}",
      "cause": "La commande a essayé d'ouvrir ce chemin et le noyau a répondu qu'il n'existe pas.",
      "steps": [
        "Vérifiez le nom : ls -l {parent}",
        { "if": "has_near", "text": "Vous vouliez peut-être {near}." }
      ]
    }
  }
}
```

A few rules of the format:

- `{name}` style placeholders are filled from the values the rule collected.
- A step can be an object with `if` or `unless` and a flag name, so it only
  shows when that fact is true. This is how one entry covers both "the file is
  yours" and "the file belongs to root" without two code paths.
- `cause` can be a string, or a list of strings and conditional pieces joined
  with spaces.
- Anything you leave out falls back to English, so a half finished file still
  runs. That is tested, not just claimed.
- `bash-arabic rules` lists the keys you need to translate.

The only module that reads these files is `bash_arabic/catalog.py` (191 lines).
Nothing else in the package opens a locale file.

## Limits

- It needs Python 3.8 or newer and a POSIX shell: Linux, macOS and WSL, and it is
  tested on Linux. One rule is Linux-only: the memory figures come from
  `/proc/meminfo`, so elsewhere the out-of-memory answer still appears, without the
  totals. It never runs `ulimit` itself; it only suggests it.
- The patterns match the English text that programs print. On a system with
  translated program messages, fewer rules will fire and you get the honest
  "I could not pin down the cause" answer.
- It explains commands, it does not translate them. `bash-arabic اعرض الملفات`
  is not a thing yet.
- The suggested commands are suggestions. Read them before running them,
  especially the ones with `sudo`.

## Tests

```
python3 -m unittest discover -s tests
```

57 tests: rule matching on real error strings, language file parity between the
shipped languages, fallback for a partial language, and end to end runs of the
command line against real failing commands.

`examples/demo.sh` runs six of them by hand. It is a script, not a program, so
run it with `bash examples/demo.sh`.

## From source

```
git clone https://github.com/abdoropa505-maker/bash-arabic
cd bash-arabic
pip install -e .
python -m unittest discover -s tests
```

## License

Apache License 2.0. See `LICENSE`.

Free to use, commercial or not, as long as you keep the `NOTICE` file with it.
That file carries the copyright line, and Apache-2.0 asks for it to travel with
the work.
