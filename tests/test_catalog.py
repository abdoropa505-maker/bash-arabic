"""Catalog tests: the language files have to stay in step, and fall back well."""

import json
import os
import re
import shutil
import tempfile
import unittest

from bash_arabic import catalog, rules

PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


def strings_of(node):
    """Every string in a diagnosis entry, wherever it sits."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from strings_of(item)
    elif isinstance(node, dict):
        for value in node.values():
            yield from strings_of(value)


def placeholders(node):
    found = set()
    for text in strings_of(node):
        found.update(PLACEHOLDER.findall(text))
    return found


class LocaleParityTests(unittest.TestCase):
    def setUp(self):
        self.ar = catalog.load_file("ar")
        self.en = catalog.load_file("en")

    def test_same_diagnosis_keys(self):
        self.assertEqual(sorted(self.ar["diagnoses"]), sorted(self.en["diagnoses"]))

    def test_same_placeholders_per_diagnosis(self):
        for key in self.en["diagnoses"]:
            with self.subTest(key=key):
                self.assertEqual(
                    placeholders(self.ar["diagnoses"][key]),
                    placeholders(self.en["diagnoses"][key]),
                    "{}: placeholders differ between ar and en".format(key),
                )

    def test_same_ui_keys(self):
        def flatten(node, prefix=""):
            keys = set()
            for name, value in node.items():
                path = prefix + name
                if isinstance(value, dict):
                    keys |= flatten(value, path + ".")
                else:
                    keys.add(path)
            return keys

        self.assertEqual(flatten(self.ar["ui"]), flatten(self.en["ui"]))

    def test_every_rule_key_exists_in_both_files(self):
        with open(rules.__file__, encoding="utf-8") as handle:
            source = handle.read()
        used = set(re.findall(r'Diagnosis\(\s*"([a-z_0-9]+)"', source))
        self.assertTrue(used)
        self.assertEqual(used - set(self.en["diagnoses"]), set())
        self.assertEqual(used - set(self.ar["diagnoses"]), set())

    def test_placeholders_are_filled_by_the_rule(self):
        """A template may only ask for values that its rule actually sends."""
        samples = {
            "command_not_found": {"name": "x", "near": "", "package": "", "install": "", "search": "apt search"},
            "no_such_file": {"path": "/x", "parent": "/", "cwd": "/", "near": ""},
            "permission_denied": {"path": "/x", "name": "x", "owner": "", "user": "me"},
            "disk_full": {"used": "1", "total": "2", "free": "0"},
            "out_of_memory": {"total": "1", "available": "1"},
            "python_module_missing": {"module": "x", "install": "pip install x"},
            "missing_interpreter": {"path": "/x", "interpreter": "python3"},
            "dns_failure": {"host": "example.com"},
            "exit_code": {"code": 1, "command": "ls", "meaning": "?"},
            "exit_127": {"name": "x"},
        }
        for key, values in samples.items():
            wanted = placeholders(self.en["diagnoses"][key])
            with self.subTest(key=key):
                self.assertTrue(wanted.issubset(set(values)), wanted - set(values))



class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        shutil.copy(os.path.join(catalog.LOCALES_DIR, "en.json"), self.folder)
        partial = {
            "language": "xx",
            "name": "Testish",
            "ui": {"failed": "XX failed {code}", "picker": {"title": "Pick one"}},
            "diagnoses": {
                "no_such_file": {"title": "XX: no file at {path}", "cause": "XX cause", "steps": []}
            },
        }
        with open(os.path.join(self.folder, "xx.json"), "w", encoding="utf-8") as handle:
            json.dump(partial, handle)

    def tearDown(self):
        shutil.rmtree(self.folder)

    def test_partial_language_uses_its_own_lines(self):
        cat = catalog.Catalog("xx", self.folder)
        entry = cat.entry("no_such_file", {"path": "/tmp/a"})
        self.assertEqual(entry.title, "XX: no file at /tmp/a")
        self.assertEqual(cat.ui("failed", {"code": 3}), "XX failed 3")

    def test_partial_language_falls_back_to_english(self):
        cat = catalog.Catalog("xx", self.folder)
        entry = cat.entry("disk_full", {"used": "1", "total": "2", "free": "0"})
        self.assertIn("disk is full", entry.title)
        self.assertEqual(cat.ui("steps"), "What to do")

    def test_unknown_key_is_flagged(self):
        cat = catalog.Catalog("en", self.folder)
        entry = cat.entry("something_new", {})
        self.assertFalse(entry.found)
        self.assertTrue(entry.title)

    def test_unfilled_placeholder_stays_visible(self):
        cat = catalog.Catalog("en", self.folder)
        entry = cat.entry("no_such_file", {})
        self.assertIn("{path}", entry.title)

    def test_conditional_steps(self):
        cat = catalog.Catalog("en", self.folder)
        with_hint = cat.entry("no_such_file", {"path": "/a", "parent": "/", "cwd": "/", "near": "b"},
                              {"has_near": True, "has_path": True, "relative": False})
        without = cat.entry("no_such_file", {"path": "/a", "parent": "/", "cwd": "/", "near": ""},
                            {"has_near": False, "has_path": True, "relative": False})
        self.assertTrue(any("Did you mean b" in step for step in with_hint.steps))
        self.assertFalse(any("Did you mean" in step for step in without.steps))


if __name__ == "__main__":
    unittest.main()
