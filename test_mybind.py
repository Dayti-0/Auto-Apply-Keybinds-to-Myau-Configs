"""Tests of mybind.py. Run with: python -m unittest"""

import json
import os
import tempfile
import unittest
from unittest import mock

import mybind

SOURCE = {
    "KillAura": {"toggled": False, "key": 19, "range": 3.0},
    "Scaffold": {"toggled": False, "key": 47},
    "Fly": {"toggled": False, "key": 0},
}
TARGET = {
    "KillAura": {"toggled": True, "key": 5, "range": 3.5, "mode": "§cSwitch é"},
    "Scaffold": {"toggled": True},
    "Speed": {"toggled": True, "key": 33},
    "version": 2,
}


class ApplyBindsTest(unittest.TestCase):
    def setUp(self):
        self.result = mybind.apply_binds(SOURCE, json.loads(json.dumps(TARGET)))

    def test_binds_come_from_the_source(self):
        self.assertEqual(self.result["KillAura"]["key"], 19)
        self.assertEqual(self.result["Scaffold"]["key"], 47)

    def test_other_settings_stay_those_of_the_target(self):
        self.assertEqual(self.result["KillAura"]["range"], 3.5)
        self.assertTrue(self.result["KillAura"]["toggled"])
        self.assertEqual(self.result["version"], 2)

    def test_binds_missing_from_the_source_are_removed(self):
        self.assertEqual(self.result["Speed"], {"toggled": True})

    def test_no_module_is_added(self):
        self.assertNotIn("Fly", self.result)

    def test_a_value_that_is_not_a_module_is_left_untouched(self):
        result = mybind.apply_binds({"version": {"key": 1}}, {"version": 2})
        self.assertEqual(result, {"version": 2})


class FilesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def path(self, name):
        return os.path.join(self.folder, name)

    def write(self, name, content):
        data = content if isinstance(content, bytes) else json.dumps(content).encode("utf-8")
        with open(self.path(name), "wb") as f:
            f.write(data)
        return self.path(name)

    def read(self, name):
        with open(self.path(name), encoding="utf-8") as f:
            return json.load(f)

    def test_saved_next_to_the_target_and_originals_untouched(self):
        src, dst = self.write("src.json", SOURCE), self.write("dst.json", TARGET)
        paths, errors = mybind.apply_to_files(src, [dst])
        self.assertEqual((paths, errors), ([self.path("dst_mybind.json")], []))
        self.assertEqual(self.read("dst_mybind.json")["KillAura"]["key"], 19)
        self.assertEqual(self.read("dst_mybind.json")["KillAura"]["mode"], "§cSwitch é")
        self.assertEqual(self.read("src.json"), SOURCE)
        self.assertEqual(self.read("dst.json"), TARGET)

    def test_source_that_has_the_output_name_is_not_overwritten(self):
        src, dst = self.write("dst_mybind.json", SOURCE), self.write("dst.json", TARGET)
        paths, _ = mybind.apply_to_files(src, [dst])
        self.assertEqual(paths, [self.path("dst_mybind_2.json")])
        self.assertEqual(self.read("dst_mybind.json"), SOURCE)

    def test_target_that_has_the_output_name_is_not_overwritten(self):
        src = self.write("src.json", SOURCE)
        dsts = [self.write("a.json", TARGET), self.write("a_mybind.json", {"KillAura": {"range": 9}})]
        paths, _ = mybind.apply_to_files(src, dsts)
        self.assertEqual(paths, [self.path("a_mybind_2.json"), self.path("a_mybind_mybind.json")])
        self.assertEqual(self.read("a_mybind.json"), {"KillAura": {"range": 9}})
        self.assertEqual(self.read("a_mybind_mybind.json"), {"KillAura": {"range": 9, "key": 19}})

    def test_targets_with_the_same_name_in_one_output_folder(self):
        src = self.write("src.json", SOURCE)
        for folder in ("one", "two", "out"):
            os.mkdir(self.path(folder))
        dsts = [self.write(os.path.join(d, "a.json"), TARGET) for d in ("one", "two")]
        paths, _ = mybind.apply_to_files(src, dsts, out_dir=self.path("out"))
        self.assertEqual([os.path.basename(p) for p in paths], ["a_mybind.json", "a_mybind_2.json"])

    def test_chosen_output_file(self):
        src, dst = self.write("src.json", SOURCE), self.write("dst.json", TARGET)
        paths, _ = mybind.apply_to_files(src, [dst], out_file=self.path("mine.json"))
        self.assertEqual(paths, [self.path("mine.json")])
        self.assertEqual(self.read("mine.json")["Scaffold"]["key"], 47)

    def test_older_output_is_kept_as_bak(self):
        src, dst = self.write("src.json", SOURCE), self.write("dst.json", TARGET)
        self.write("dst_mybind.json", {"old": {}})
        mybind.apply_to_files(src, [dst])
        self.assertEqual(self.read("dst_mybind.json.bak"), {"old": {}})
        # Same content a second time: the copy of the older file stays.
        mybind.apply_to_files(src, [dst])
        self.assertEqual(self.read("dst_mybind.json.bak"), {"old": {}})

    def test_failed_write_leaves_the_older_output(self):
        path = self.write("out.json", {"old": {}})
        with mock.patch("mybind.os.replace", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                mybind.save_json(TARGET, path)
        self.assertEqual(self.read("out.json"), {"old": {}})
        self.assertFalse(os.path.exists(path + ".tmp"))

    def test_bom_is_accepted(self):
        src = self.write("src.json", b"\xef\xbb\xbf" + json.dumps(SOURCE).encode("utf-8"))
        paths, errors = mybind.apply_to_files(src, [self.write("dst.json", TARGET)])
        self.assertEqual((len(paths), errors), (1, []))

    def test_unusable_source_changes_nothing(self):
        dst = self.write("dst.json", TARGET)
        sources = [
            self.write("no_bind.json", {"KillAura": {"range": 3}}),
            self.write("list.json", [1, 2]),
            self.write("broken.json", b'{"KillAura": '),
            self.path("missing.json"),
        ]
        before = sorted(os.listdir(self.folder))
        for src in sources:
            with self.subTest(src=os.path.basename(src)):
                paths, errors = mybind.apply_to_files(src, [dst])
                self.assertEqual((paths, len(errors)), ([], 1))
        self.assertEqual(sorted(os.listdir(self.folder)), before)

    def test_a_bad_target_does_not_stop_the_others(self):
        src = self.write("src.json", SOURCE)
        dsts = [
            self.write("broken.json", b"{"),
            self.write("other.json", {"unknown": {"a": 1}}),
            self.write("binary.json", b"\xff\xfe\x00"),
            self.write("dst.json", TARGET),
        ]
        paths, errors = mybind.apply_to_files(src, dsts)
        self.assertEqual(paths, [self.path("dst_mybind.json")])
        self.assertEqual(len(errors), 3)


class TextsTest(unittest.TestCase):
    def test_both_languages_have_the_same_texts(self):
        self.assertEqual(set(mybind.TXT["fr"]), set(mybind.TXT["en"]))


if __name__ == "__main__":
    unittest.main()
