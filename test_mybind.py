"""Tests of mybind.py. Run with: python -m unittest"""

import json
import os
import tempfile
import tkinter as tk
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


class FolderTestCase(unittest.TestCase):
    """A temporary folder with a few helpers."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        # Never touch the real settings of the user.
        settings = mock.patch("mybind.settings_path", return_value=self.path("mybind/settings.json"))
        settings.start()
        self.addCleanup(settings.stop)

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


class FilesTest(FolderTestCase):
    def apply(self, src, dsts, **options):
        """apply_to_files, with only the paths of the results."""
        results, errors = mybind.apply_to_files(src, dsts, **options)
        return [r.path for r in results], errors

    def test_saved_next_to_the_target_and_originals_untouched(self):
        src, dst = self.write("src.json", SOURCE), self.write("dst.json", TARGET)
        paths, errors = self.apply(src, [dst])
        self.assertEqual((paths, errors), ([self.path("dst_mybind.json")], []))
        self.assertEqual(self.read("dst_mybind.json")["KillAura"]["key"], 19)
        self.assertEqual(self.read("dst_mybind.json")["KillAura"]["mode"], "§cSwitch é")
        self.assertEqual(self.read("src.json"), SOURCE)
        self.assertEqual(self.read("dst.json"), TARGET)

    def test_source_that_has_the_output_name_is_not_overwritten(self):
        src, dst = self.write("dst_mybind.json", SOURCE), self.write("dst.json", TARGET)
        paths, _ = self.apply(src, [dst])
        self.assertEqual(paths, [self.path("dst_mybind_2.json")])
        self.assertEqual(self.read("dst_mybind.json"), SOURCE)

    def test_target_that_has_the_output_name_is_not_overwritten(self):
        src = self.write("src.json", SOURCE)
        dsts = [self.write("a.json", TARGET), self.write("a_mybind.json", {"KillAura": {"range": 9}})]
        paths, _ = self.apply(src, dsts)
        self.assertEqual(paths, [self.path("a_mybind_2.json"), self.path("a_mybind_mybind.json")])
        self.assertEqual(self.read("a_mybind.json"), {"KillAura": {"range": 9}})
        self.assertEqual(self.read("a_mybind_mybind.json"), {"KillAura": {"range": 9, "key": 19}})

    def test_targets_with_the_same_name_in_one_output_folder(self):
        src = self.write("src.json", SOURCE)
        for folder in ("one", "two", "out"):
            os.mkdir(self.path(folder))
        dsts = [self.write(os.path.join(d, "a.json"), TARGET) for d in ("one", "two")]
        paths, _ = self.apply(src, dsts, out_dir=self.path("out"))
        self.assertEqual([os.path.basename(p) for p in paths], ["a_mybind.json", "a_mybind_2.json"])

    def test_chosen_output_file(self):
        src, dst = self.write("src.json", SOURCE), self.write("dst.json", TARGET)
        paths, _ = self.apply(src, [dst], out_file=self.path("mine.json"))
        self.assertEqual(paths, [self.path("mine.json")])
        self.assertEqual(self.read("mine.json")["Scaffold"]["key"], 47)

    def test_older_output_is_kept_as_bak(self):
        src, dst = self.write("src.json", SOURCE), self.write("dst.json", TARGET)
        self.write("dst_mybind.json", {"old": {}})
        self.apply(src, [dst])
        self.assertEqual(self.read("dst_mybind.json.bak"), {"old": {}})
        # Same content a second time: the copy of the older file stays.
        self.apply(src, [dst])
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
        paths, errors = self.apply(src, [self.write("dst.json", TARGET)])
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
                paths, errors = self.apply(src, [dst])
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
        paths, errors = self.apply(src, dsts)
        self.assertEqual(paths, [self.path("dst_mybind.json")])
        self.assertEqual(len(errors), 3)


    def test_report_of_what_was_done(self):
        source = dict(SOURCE, Blink={"key": 48}, Speed={"toggled": True})
        src, dst = self.write("src.json", source), self.write("dst.json", TARGET)
        (result,), _ = mybind.apply_to_files(src, [dst])
        self.assertEqual(result.applied, 2)
        self.assertEqual(result.not_in_target, ["Blink"])  # not Fly: its key is 0, no bind
        self.assertEqual(result.unbound, ["Speed"])


class LastSourceTest(FolderTestCase):
    def test_remembered(self):
        self.assertEqual(mybind.load_last_source(), "")
        src = self.write("é.json", SOURCE)
        mybind.save_last_source(src)
        self.assertEqual(mybind.load_last_source(), src)
        os.remove(src)
        self.assertEqual(mybind.load_last_source(), "")

    def test_unreadable_settings_are_ignored(self):
        os.mkdir(self.path("mybind"))
        for content in (b"{", b"[]", b'{"source": 3}', b"{}"):
            self.write("mybind/settings.json", content)
            self.assertEqual(mybind.load_last_source(), "")

    def test_a_failed_save_is_ignored(self):
        self.write("mybind", b"")  # a file where the folder should be
        mybind.save_last_source(self.path("src.json"))
        self.assertEqual(mybind.load_last_source(), "")


class WindowTest(FolderTestCase):
    """The real window, with only the file dialogs replaced."""

    def setUp(self):
        super().setUp()
        try:
            root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"no display: {e}")
        self.addCleanup(root.destroy)
        self.app = mybind.App(root)
        self.src = self.write("src.json", SOURCE)
        self.dst = self.write("dst.json", TARGET)

    def choose(self, src, dsts):
        with mock.patch("mybind.filedialog.askopenfilename", return_value=src):
            self.app.src_button.invoke()
        with mock.patch("mybind.filedialog.askopenfilenames", return_value=dsts):
            self.app.add_button.invoke()

    def output(self):
        return self.app.output.get("1.0", "end")

    def test_choose_then_apply(self):
        self.assertTrue(self.app.apply_button.instate(["disabled"]))
        self.choose(self.src, (self.dst,))
        self.assertTrue(self.app.apply_button.instate(["!disabled"]))
        self.app.apply_button.invoke()
        self.assertEqual(self.read("dst_mybind.json")["KillAura"]["key"], 19)
        self.assertIn(self.path("dst_mybind.json"), self.output())
        self.assertIn("Speed", self.output())

    def test_source_remembered_only_when_it_worked(self):
        self.choose(self.write("broken.json", b"{"), (self.dst,))
        self.app.apply_button.invoke()
        self.assertEqual(mybind.load_last_source(), "")
        self.choose(self.src, ())
        self.app.apply_button.invoke()
        self.assertEqual(mybind.load_last_source(), self.src)

    def test_start_with_a_known_source_and_dropped_targets(self):
        window = tk.Toplevel(self.app.root)
        app = mybind.App(window, self.src, [self.dst])
        self.assertTrue(app.apply_button.instate(["!disabled"]))
        app.apply_button.invoke()
        self.assertTrue(os.path.exists(self.path("dst_mybind.json")))

    def test_cancelled_dialogs_change_nothing(self):
        self.choose(self.src, (self.dst,))
        self.choose("", "")
        self.assertEqual((self.app.src_path, self.app.dst_paths), (self.src, [self.dst]))

    def test_same_target_added_once_and_removed(self):
        self.choose(self.src, (self.dst, self.src))
        self.choose(self.src, (self.dst,))
        self.assertEqual(self.app.dst_list.size(), 2)
        self.app.dst_list.selection_set(0)
        self.app.remove_selected()
        self.assertEqual(self.app.dst_paths, [self.src])
        self.app.dst_list.selection_set(0)
        self.app.remove_selected()
        self.assertTrue(self.app.apply_button.instate(["disabled"]))

    def test_errors_are_shown(self):
        self.choose(self.src, (self.write("broken.json", b"{"), self.dst))
        self.app.apply_button.invoke()
        self.assertIn("broken.json", self.output())
        self.assertIn(self.path("dst_mybind.json"), self.output())

    def test_ask_where_to_save(self):
        self.choose(self.src, (self.dst,))
        with mock.patch("mybind.ASK_WHERE_TO_SAVE", True):
            with mock.patch("mybind.filedialog.asksaveasfilename", return_value=self.path("mine.json")):
                self.app.apply_button.invoke()
            self.assertTrue(os.path.exists(self.path("mine.json")))
            # Cancelled: next to the target, as before.
            with mock.patch("mybind.filedialog.asksaveasfilename", return_value=""):
                self.app.apply_button.invoke()
            self.assertTrue(os.path.exists(self.path("dst_mybind.json")))
            os.mkdir(self.path("out"))
            self.choose(self.src, (self.write("b.json", TARGET),))
            with mock.patch("mybind.filedialog.askdirectory", return_value=self.path("out")):
                self.app.apply_button.invoke()
        self.assertEqual(sorted(os.listdir(self.path("out"))), ["b_mybind.json", "dst_mybind.json"])


class TextsTest(unittest.TestCase):
    def test_both_languages_have_the_same_texts(self):
        self.assertEqual(set(mybind.TXT["fr"]), set(mybind.TXT["en"]))


if __name__ == "__main__":
    unittest.main()
