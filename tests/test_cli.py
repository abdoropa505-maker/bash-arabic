"""End to end: run the real command line against real failures."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(args, stdin=None, home=None, extra_env=None):
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT
    env.pop("BASH_ARABIC_LANG", None)
    env["LC_ALL"] = "C.UTF-8"
    if home:
        env["HOME"] = home
        env["XDG_CONFIG_HOME"] = os.path.join(home, ".config")
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "bash_arabic"] + args,
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )


class CliTests(unittest.TestCase):
    def test_arabic_explanation_for_missing_file(self):
        result = run(["--lang", "ar", "cat", "/etc/this-file-does-not-exist"])
        self.assertEqual(result.returncode, 1)
        self.assertIn("مفيش حاجة بالمسار", result.stderr)
        self.assertIn("cat: /etc/this-file-does-not-exist", result.stderr)

    def test_english_explanation_for_unknown_command(self):
        result = run(["--lang", "en", "bash-arabic-no-such-command"])
        self.assertEqual(result.returncode, 127)
        self.assertIn("There is no command called", result.stderr)

    def test_exit_code_is_passed_through(self):
        result = run(["--lang", "en", "--no-explain", "sh", "-c", "exit 42"])
        self.assertEqual(result.returncode, 42)

    def test_stdout_stays_clean(self):
        result = run(["--lang", "en", "sh", "-c", "echo hello; exit 1"])
        self.assertEqual(result.stdout.strip(), "hello")
        self.assertIn("Failed", result.stderr)

    def test_success_prints_no_diagnosis(self):
        result = run(["--lang", "en", "echo", "all good"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "all good")
        self.assertNotIn("✗", result.stderr)
        self.assertEqual(result.stderr.strip(), "")

    def test_shadow_read_is_not_an_execute_problem(self):
        result = run(["--lang", "en", "--json", "cat", "/etc/shadow"])
        if result.returncode == 0:
            self.skipTest("running as root: /etc/shadow is readable here")
        payload = json.loads(result.stdout)
        self.assertEqual(payload["key"], "permission_denied")
        self.assertNotIn("chmod +x", json.dumps(payload, ensure_ascii=False))

    def test_json_output(self):
        result = run(["--lang", "ar", "--json", "cat", "/nope"])
        payload = json.loads(result.stdout)
        self.assertEqual(payload["key"], "no_such_file")
        self.assertEqual(payload["language"], "ar")
        self.assertEqual(payload["exit_code"], 1)
        self.assertTrue(payload["title"])

    def test_explain_from_stdin(self):
        result = run(["explain", "--lang", "en", "--code", "127"],
                     stdin="bash: ripgrep: command not found\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("ripgrep", result.stderr)

    def test_languages_lists_both(self):
        result = run(["languages", "--lang", "en"])
        self.assertIn("English", result.stdout)
        self.assertIn("العربية", result.stdout)

    def test_rules_list_is_not_empty(self):
        result = run(["rules", "--lang", "en"])
        self.assertIn("no_such_file", result.stdout)
        self.assertIn("python_module_missing", result.stdout)

    def test_unknown_language_is_rejected(self):
        result = run(["--lang", "zz", "ls", "/nope"])
        self.assertEqual(result.returncode, 2)

    def test_single_argument_goes_through_the_shell(self):
        result = run(["--lang", "en", "ls /nope | head -1"])
        self.assertEqual(result.returncode, 0)


class LanguageMemoryTests(unittest.TestCase):
    def test_first_run_without_a_terminal_stays_english(self):
        with tempfile.TemporaryDirectory() as home:
            result = run(["cat", "/nope"], home=home)
            self.assertIn("Failed", result.stderr)
            self.assertFalse(os.path.exists(os.path.join(home, ".config", "bash-arabic", "config.json")))

    def test_saved_choice_is_used_next_time(self):
        with tempfile.TemporaryDirectory() as home:
            set_result = run(["lang", "ar"], home=home)
            self.assertEqual(set_result.returncode, 0)
            saved = os.path.join(home, ".config", "bash-arabic", "config.json")
            self.assertTrue(os.path.exists(saved))
            with open(saved, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["language"], "ar")

            result = run(["cat", "/nope"], home=home)
            self.assertIn("مفيش حاجة بالمسار", result.stderr)

    def test_flag_wins_over_saved_choice(self):
        with tempfile.TemporaryDirectory() as home:
            run(["lang", "ar"], home=home)
            result = run(["--lang", "en", "cat", "/nope"], home=home)
            self.assertIn("Nothing at", result.stderr)

    def test_environment_variable_is_honoured(self):
        with tempfile.TemporaryDirectory() as home:
            result = run(["cat", "/nope"], home=home, extra_env={"BASH_ARABIC_LANG": "ar"})
            self.assertIn("مفيش حاجة بالمسار", result.stderr)


if __name__ == "__main__":
    unittest.main()
