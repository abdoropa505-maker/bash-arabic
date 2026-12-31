"""Rule tests: feed a fake failure in, check which rule claimed it."""

import os
import tempfile
import unittest

from bash_arabic import checks, rules
from bash_arabic.context import Failure


def diagnose(command, code, stderr="", argv=None, cwd=None):
    failure = Failure(
        command=command,
        argv=argv if argv is not None else command.split(),
        exit_code=code,
        stderr=stderr,
        cwd=cwd or os.getcwd(),
    )
    facts = checks.build(failure)
    for rule in rules.RULES:
        result = rule(facts)
        if result is not None:
            return result
    return None


class RuleTests(unittest.TestCase):
    def test_command_not_found(self):
        result = diagnose("ffmpg -i clip.mp4", 127, "bash: ffmpg: command not found\n")
        self.assertEqual(result.key, "command_not_found")
        self.assertEqual(result.values["name"], "ffmpg")

    def test_command_not_found_is_certain(self):
        result = diagnose("ffmpg", 127, "bash: ffmpg: command not found\n")
        self.assertEqual(result.confidence, rules.CONFIRMED)

    def test_exit_code_alone_is_only_a_guess(self):
        result = diagnose("mytool --run", 127, "")
        self.assertEqual(result.key, "exit_127")
        self.assertEqual(result.confidence, rules.GUESS)

    def test_generic_exit_code(self):
        result = diagnose("mytool --run", 1, "something odd happened\n")
        self.assertEqual(result.key, "exit_code")
        self.assertEqual(result.confidence, rules.GUESS)

    def test_missing_file(self):
        result = diagnose("cat /etc/paswd", 1, "cat: /etc/paswd: No such file or directory\n")
        self.assertEqual(result.key, "no_such_file")
        self.assertEqual(result.values["path"], "/etc/paswd")
        self.assertTrue(result.flags["has_near"])
        self.assertEqual(result.values["near"], "passwd")

    def test_missing_relative_file_knows_the_folder(self):
        result = diagnose("cat notes.txt", 1, "cat: notes.txt: No such file or directory\n",
                          cwd="/tmp")
        self.assertEqual(result.key, "no_such_file")
        self.assertTrue(result.flags["relative"])
        self.assertEqual(result.values["path"], "/tmp/notes.txt")

    def test_permission_denied(self):
        result = diagnose("cat /root/secret", 1, "cat: /root/secret: Permission denied\n")
        self.assertEqual(result.key, "permission_denied")

    def test_not_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            script = os.path.join(folder, "run.sh")
            with open(script, "w") as handle:
                handle.write("echo hi\n")
            os.chmod(script, 0o644)
            result = diagnose("./run.sh", 126, "bash: ./run.sh: Permission denied\n", cwd=folder)
            self.assertEqual(result.key, "not_executable")
            self.assertEqual(result.command, "chmod +x " + script)

    def test_reading_a_file_is_not_executing_it(self):
        """cat /etc/shadow fails on read permission. chmod +x would be nonsense there."""
        result = diagnose("cat /etc/shadow", 1, "cat: /etc/shadow: Permission denied\n")
        self.assertEqual(result.key, "permission_denied")
        self.assertNotIn("chmod", result.command or "")
        self.assertEqual(result.command, "sudo cat /etc/shadow")

    def test_interpreter_running_a_file_is_a_read(self):
        result = diagnose("bash deploy.sh", 1, "bash: deploy.sh: Permission denied\n",
                          cwd="/tmp")
        self.assertEqual(result.key, "permission_denied")

    def test_execution_attempt_on_a_plain_file(self):
        result = diagnose("./notes.txt", 126, "bash: ./notes.txt: Permission denied\n",
                          cwd="/tmp")
        self.assertEqual(result.key, "permission_denied")

    def test_copy_into_a_protected_folder_is_a_write(self):
        result = diagnose("cp notes.txt /root/notes.txt", 1,
                          "cp: cannot create regular file '/root/notes.txt': Permission denied\n")
        self.assertEqual(result.key, "permission_denied")


    def test_missing_interpreter(self):
        with tempfile.TemporaryDirectory() as folder:
            script = os.path.join(folder, "job.py")
            with open(script, "w") as handle:
                handle.write("#!/usr/bin/env python9\nprint(1)\n")
            os.chmod(script, 0o755)
            result = diagnose("./job.py", 127, "bash: ./job.py: No such file or directory\n", cwd=folder)
            self.assertEqual(result.key, "missing_interpreter")
            self.assertEqual(result.values["interpreter"], "python9")

    def test_is_a_directory(self):
        result = diagnose("cp build /tmp/x", 1,
                          "cp: -r not specified; omitting directory 'build'\n")
        self.assertEqual(result.key, "is_a_directory")

    def test_not_a_directory(self):
        result = diagnose("cat /etc/passwd/notes", 1,
                          "cat: /etc/passwd/notes: Not a directory\n")
        self.assertEqual(result.key, "not_a_directory")

    def test_python_module(self):
        result = diagnose("python3 app.py", 1,
                          "ModuleNotFoundError: No module named 'requests'\n")
        self.assertEqual(result.key, "python_module_missing")
        self.assertEqual(result.values["module"], "requests")
        self.assertIn("pip install", result.command)

    def test_dns(self):
        result = diagnose("curl https://api.example.invalid", 6,
                          "curl: (6) Could not resolve host: api.example.invalid\n")
        self.assertEqual(result.key, "dns_failure")
        self.assertEqual(result.values["host"], "api.example.invalid")

    def test_connection_refused(self):
        result = diagnose("curl localhost:8080", 7,
                          "curl: (7) Failed to connect to localhost port 8080: Connection refused\n")
        self.assertEqual(result.key, "connection_refused")

    def test_connection_timeout(self):
        result = diagnose("curl https://slow.example", 28,
                          "curl: (28) Connection timed out after 10001 milliseconds\n")
        self.assertEqual(result.key, "connection_timeout")

    def test_tls(self):
        result = diagnose("curl https://old.example", 60,
                          "curl: (60) SSL certificate problem: self signed certificate\n")
        self.assertEqual(result.key, "tls_failure")

    def test_disk_full(self):
        result = diagnose("cp big.iso /mnt/usb/", 1,
                          "cp: error writing '/mnt/usb/big.iso': No space left on device\n")
        self.assertEqual(result.key, "disk_full")

    def test_out_of_memory(self):
        result = diagnose("python3 train.py", 137, "")
        self.assertEqual(result.key, "out_of_memory")
        self.assertTrue(result.flags["killed"])

    def test_too_many_open_files(self):
        result = diagnose("myapp", 1, "OSError: [Errno 24] Too many open files\n")
        self.assertEqual(result.key, "too_many_open_files")

    def test_apt_lock(self):
        result = diagnose("apt install ffmpeg", 100,
                          "E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission denied)\n")
        self.assertEqual(result.key, "apt_lock")

    def test_apt_missing_package(self):
        result = diagnose("apt install ffmpg", 100,
                          "E: Unable to locate package ffmpg\n")
        self.assertEqual(result.key, "apt_package_missing")
        self.assertEqual(result.values["name"], "ffmpg")

    def test_npm_404(self):
        result = diagnose("npm install reactt", 1,
                          "npm ERR! code E404\nnpm ERR! 404 Not Found\n")
        self.assertEqual(result.key, "npm_not_found")

    def test_git_not_repo(self):
        result = diagnose("git status", 128,
                          "fatal: not a git repository (or any of the parent directories): .git\n")
        self.assertEqual(result.key, "git_not_repo")

    def test_git_publickey(self):
        result = diagnose("git push", 128,
                          "git@github.com: Permission denied (publickey).\n")
        self.assertEqual(result.key, "git_publickey")

    def test_grep_no_match_is_not_a_failure(self):
        result = diagnose("grep TODO notes.txt", 1, "", argv=["grep", "TODO", "notes.txt"])
        self.assertEqual(result.key, "no_match")
        self.assertEqual(result.confidence, rules.CONFIRMED)

    def test_interrupted(self):
        result = diagnose("long-job", 130, "")
        self.assertEqual(result.key, "interrupted")

    def test_message_beats_exit_code(self):
        """Exit code 1 on its own says nothing; a real message must win."""
        with_message = diagnose("cp a b", 1, "cp: cannot stat 'a': No such file or directory\n")
        self.assertEqual(with_message.key, "no_such_file")
        without = diagnose("cp a b", 1, "")
        self.assertEqual(without.key, "exit_code")


if __name__ == "__main__":
    unittest.main()


class UntestedRulesTests(unittest.TestCase):
    """التلات قواعد اللي مالهاش اختبار: طفرة «return None» في كل واحدة منهم كانت بتعدي."""

    def test_argument_list_too_long(self):
        result = diagnose("rm *", 1, "bash: /bin/rm: Argument list too long\n")
        self.assertIsNotNone(result)
        self.assertEqual(result.key, "argument_list_too_long")

    def test_text_file_busy(self):
        result = diagnose("make", 1, "make: exec: Text file busy\n")
        self.assertIsNotNone(result)
        self.assertEqual(result.key, "text_file_busy")

    def test_network_unreachable(self):
        result = diagnose("curl https://example.com", 7,
                          "curl: (7) Failed to connect: Network is unreachable\n")
        self.assertIsNotNone(result)
        self.assertEqual(result.key, "network_unreachable")
