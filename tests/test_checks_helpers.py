"""Helpers in checks.py that nothing was pinning: each one could be broken and the suite stayed green."""

import os
import stat
import tempfile
import unittest
from unittest import mock

from bash_arabic import checks


class HumanSizeTests(unittest.TestCase):
    def test_bytes(self):
        self.assertEqual(checks.human_size(0), "0 بايت")
        self.assertEqual(checks.human_size(999), "999 بايت")

    def test_kilobytes_and_up(self):
        self.assertEqual(checks.human_size(1536), "1.5 كيلو")
        self.assertEqual(checks.human_size(5 * 1024 ** 3), "5.0 جيجا")


class PathFactsTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="bash-arabic-")
        self.addCleanup(lambda: [os.remove(os.path.join(self.dir, f)) for f in os.listdir(self.dir)] and os.rmdir(self.dir))
        self.file = os.path.join(self.dir, "script.sh")
        with open(self.file, "w") as fh:
            fh.write("#!/bin/sh\necho hi\n")

    def test_exists(self):
        self.assertTrue(checks.exists(self.file))
        self.assertFalse(checks.exists(os.path.join(self.dir, "nope.sh")))
        self.assertFalse(checks.exists(None))

    def test_is_executable(self):
        os.chmod(self.file, stat.S_IRUSR | stat.S_IWUSR)
        self.assertFalse(checks.is_executable(self.file))
        os.chmod(self.file, stat.S_IRWXU)
        self.assertTrue(checks.is_executable(self.file))
        self.assertFalse(checks.is_executable(os.path.join(self.dir, "nope.sh")))


class VenvTests(unittest.TestCase):
    def test_not_a_venv_without_the_variable(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("VIRTUAL_ENV", None)
            self.assertFalse(checks.is_venv())

    def test_a_venv_when_the_variable_is_set(self):
        with mock.patch.dict(os.environ, {"VIRTUAL_ENV": "/tmp/venv"}):
            self.assertTrue(checks.is_venv())
