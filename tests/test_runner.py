"""The two ways Popen says "no such file": a missing command, a missing directory."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bash_arabic import runner  # noqa: E402


class MissingCommandTests(unittest.TestCase):
    def test_bare_unknown_command_is_127(self):
        failure = runner.run(["bash-arabic-no-such-command"], echo=False)
        self.assertEqual(failure.exit_code, 127)
        self.assertIn("command not found", failure.stderr)

    def test_absolute_missing_binary_is_127(self):
        failure = runner.run(["/nonexistent/bin/tool"], echo=False)
        self.assertEqual(failure.exit_code, 127)
        self.assertIn("command not found", failure.stderr)

    def test_command_that_exists_still_runs(self):
        failure = runner.run(["sh", "-c", "exit 0"], echo=False)
        self.assertEqual(failure.exit_code, 0)


class MissingWorkingDirectoryTests(unittest.TestCase):
    def test_missing_directory_is_not_a_missing_command(self):
        failure = runner.run(["echo", "hi"], cwd="/nonexistent/nowhere", echo=False)
        self.assertEqual(failure.exit_code, 1)
        self.assertIn("No such file or directory", failure.stderr)
        self.assertIn("/nonexistent/nowhere", failure.stderr)
        self.assertNotIn("command not found", failure.stderr)

    def test_shell_mode_reports_the_directory_too(self):
        failure = runner.run("echo hi", shell=True, cwd="/nonexistent/nowhere", echo=False)
        self.assertEqual(failure.exit_code, 1)
        self.assertNotIn("command not found", failure.stderr)

    def test_a_healthy_directory_still_reports_a_missing_command(self):
        with tempfile.TemporaryDirectory() as directory:
            failure = runner.run(["bash-arabic-no-such-command"], cwd=directory, echo=False)
        self.assertEqual(failure.exit_code, 127)
        self.assertIn("command not found", failure.stderr)

    def test_relative_directory_is_resolved(self):
        failure = runner.run(["echo", "hi"], cwd="no-such-relative-dir", echo=False)
        self.assertEqual(failure.exit_code, 1)
        self.assertNotIn("command not found", failure.stderr)


if __name__ == "__main__":
    unittest.main()
