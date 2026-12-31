"""Tests that run a real shell and diagnose what it actually printed.

The other rule tests build their messages by hand. That is how a rule can look
right and still fail on the message bash really prints, so every test here
starts a process and uses its own output and its own exit status.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

from bash_arabic import checks, rules, runner
from bash_arabic.context import Failure

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def diagnose_failure(failure):
    facts = checks.build(failure)
    for rule in rules.RULES:
        result = rule(facts)
        if result is not None:
            return result
    return None


def write_script(folder, name, body, mode=0o755):
    path = os.path.join(folder, name)
    with open(path, "w") as handle:
        handle.write(body)
    os.chmod(path, mode)
    return path


def run_and_fail(argv, cwd):
    """Run argv for real and hand back the Failure the shell produced."""
    done = subprocess.run(argv, capture_output=True, text=True, cwd=cwd)
    return Failure(
        command=" ".join(argv),
        argv=list(argv),
        exit_code=done.returncode,
        stderr=done.stderr,
        stdout=done.stdout,
        cwd=cwd,
    )


class RealShellTests(unittest.TestCase):
    def test_missing_interpreter_from_a_real_shebang(self):
        with tempfile.TemporaryDirectory() as folder:
            script = write_script(folder, "job.sh", "#!/nonexistent/interp\necho hi\n")
            # One argument: this is the path a user takes, and the shell is what
            # prints the "bad interpreter" line we have to understand.
            done = subprocess.run(
                [sys.executable, "-m", "bash_arabic", "--lang", "en", "--no-color", "--json", script],
                capture_output=True, text=True, cwd=folder,
                env=dict(os.environ, PYTHONPATH=ROOT, BASH_ARABIC_LANG="en"))
            self.assertEqual(done.returncode, 126)
            self.assertIn("bad interpreter", done.stderr)
            report = json.loads(done.stdout)
            self.assertEqual(report["key"], "missing_interpreter")
            self.assertEqual(report["confidence"], "confirmed")

    def test_only_a_real_signal_is_confirmed(self):
        """One test, both directions: a killed process is certain, a bare 130 is not."""
        real = runner.run(["bash", "-c", "kill -INT $$"])
        self.assertEqual(real.exit_code, 130)
        self.assertEqual(getattr(real, "signaled", None), 2)
        self.assertEqual(diagnose_failure(real).confidence, rules.CONFIRMED)

        fake = runner.run(["bash", "-c", "exit 130"])
        self.assertEqual(fake.exit_code, 130)
        self.assertIsNone(getattr(fake, "signaled", None))
        self.assertEqual(diagnose_failure(fake).confidence, rules.GUESS)

    def test_no_such_file_for_a_path_that_exists(self):
        with tempfile.TemporaryDirectory() as folder:
            script = write_script(
                folder, "liar.sh",
                '#!/bin/sh\necho "cat: /etc/passwd: No such file or directory" >&2\nexit 1\n')
            failure = run_and_fail([script], folder)
            result = diagnose_failure(failure)
            self.assertEqual(result.key, "message_says_missing_but_path_exists")
            self.assertEqual(result.values["path"], "/etc/passwd")

    def test_permission_denied_for_a_path_that_is_not_there(self):
        with tempfile.TemporaryDirectory() as folder:
            script = write_script(
                folder, "liar2.sh",
                '#!/bin/sh\necho "cat: /nope/missing: Permission denied" >&2\nexit 1\n')
            failure = run_and_fail([script], folder)
            result = diagnose_failure(failure)
            self.assertEqual(result.key, "message_says_denied_but_path_missing")
            self.assertEqual(result.values["path"], "/nope/missing")

    def test_explain_with_empty_stdin_says_there_is_nothing_to_explain(self):
        done = subprocess.run(
            [sys.executable, "-m", "bash_arabic", "--lang", "en", "--no-color", "explain"],
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
            cwd=ROOT, env=dict(os.environ, PYTHONPATH=ROOT, BASH_ARABIC_LANG="en"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("Nothing to explain", done.stderr)


if __name__ == "__main__":
    unittest.main()
