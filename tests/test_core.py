import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from folder_merger import core, state


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def put(self, rel, data):
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        return p

    def pairs(self):
        index = core.scan([self.tmp])
        return index, core.find_pairs(index, core.duplicate_groups(index))

    def plan(self):
        return {str(i.rel): i for i in core.build_plan(self.tmp / "b/set", self.tmp / "a/set")}

    def sample(self):
        for side in "ab":
            self.put(f"{side}/set/one.stl", "solid one")
            self.put(f"{side}/set/sub/two.stl", "solid two!!")
        self.put("a/set/read.txt", "hello\nworld\n")
        self.put("b/set/read.txt", "hello\r\nworld\r\n")
        self.put("b/set/extra.png", "only in b")

    def test_pairs_whole_tree_once(self):
        self.sample()
        _index, pairs = self.pairs()
        self.assertEqual(len(pairs), 1)
        self.assertEqual({pairs[0].source.name, pairs[0].target.name}, {"set"})

    def test_parallel_trees_pair_at_the_top(self):
        for side in ("x/pack", "y/pack"):
            self.put(f"{side}/parts/a.stl", "solid a")
        _index, pairs = self.pairs()
        self.assertEqual([(p.source.name, p.target.name) for p in pairs], [("pack", "pack")])

    def test_one_parent_folder_finds_all_pairs(self):
        for i, (x, y) in enumerate((("web/Dragon", "mail/Dragon (1)"), ("usb/deep/er/Cat", "old/kedi"))):
            self.put(f"{x}/m.stl", "solid " * (i + 2))
            self.put(f"{y}/m.stl", "solid " * (i + 2))
        _index, pairs = self.pairs()
        self.assertEqual({frozenset((p.source.name, p.target.name)) for p in pairs},
                         {frozenset(("Dragon", "Dragon (1)")), frozenset(("Cat", "kedi"))})

    def test_classification(self):
        self.sample()
        self.put("a/set/note.dat", "v1")
        self.put("b/set/note.dat", "v2 changed")
        plan = self.plan()
        self.assertEqual(plan["one.stl"].state, core.IDENTICAL)
        self.assertEqual((plan["read.txt"].state, plan["read.txt"].reason), (core.SAME_CONTENT, "text"))
        self.assertEqual(plan["note.dat"].state, core.CHANGED)
        self.assertEqual(plan["extra.png"].state, core.UNIQUE)

    def test_apply_keeps_undecided_then_removes_folder(self):
        self.sample()
        src, dst = self.tmp / "b/set", self.tmp / "a/set"
        result = core.apply_plan(src, dst, core.build_plan(src, dst), [self.tmp], remove=Path.unlink)
        self.assertEqual((result["deleted"], result["moved"], result["errors"]), (2, 1, []))
        self.assertEqual([p.name for p in result["kept"]], ["read.txt"])
        self.assertTrue((dst / "extra.png").exists())
        items = core.build_plan(src, dst)
        items[0].action = core.DELETE
        core.apply_plan(src, dst, items, [self.tmp], remove=Path.unlink)
        self.assertFalse(src.exists())

    def test_changed_after_compare_is_not_deleted(self):
        self.sample()
        src, dst = self.tmp / "b/set", self.tmp / "a/set"
        items = core.build_plan(src, dst)
        (dst / "one.stl").write_text("SOLID ONE")
        result = core.apply_plan(src, dst, items, [self.tmp], remove=Path.unlink)
        self.assertTrue((src / "one.stl").exists())
        self.assertEqual(len(result["errors"]), 1)

    def test_move_never_overwrites(self):
        self.put("a/set/x.bin", "old")
        self.put("b/set/x.bin", "new!")
        items = core.build_plan(self.tmp / "b/set", self.tmp / "a/set")
        items[0].action = core.MOVE
        core.apply_plan(self.tmp / "b/set", self.tmp / "a/set", items, [self.tmp], remove=Path.unlink)
        self.assertEqual((self.tmp / "a/set/x.bin").read_text(), "old")
        self.assertEqual((self.tmp / "a/set/x (2).bin").read_text(), "new!")

    def test_same_name_folders_without_identical_files(self):
        self.put("a/dragon/model.stl", "aaa")
        self.put("b/dragon (1)/model.stl", "bbbb")
        _index, pairs = self.pairs()
        self.assertTrue(pairs[0].by_name)
        self.assertEqual(pairs[0].source.name, "dragon (1)")

    def test_archive_content(self):
        for side, date in (("a", (2020, 1, 1, 0, 0, 0)), ("b", (2024, 5, 5, 0, 0, 0))):
            (self.tmp / side / "set").mkdir(parents=True)
            with zipfile.ZipFile(self.tmp / side / "set/m.3mf", "w") as z:
                z.writestr(zipfile.ZipInfo("model", date), "same")
        self.assertEqual(self.plan()["m.3mf"].reason, "archive")

    def test_overlap_refused(self):
        self.put("a/b/f", "x")
        with self.assertRaises(ValueError):
            core.build_plan(self.tmp / "a", self.tmp / "a/b")

    def test_saved_choice_is_dropped_when_file_changes(self):
        self.sample()
        allowed = {s: (core.KEEP, core.DELETE, core.MOVE) for s in
                   (core.IDENTICAL, core.SAME_CONTENT, core.CHANGED, core.UNIQUE)}
        items = core.build_plan(self.tmp / "b/set", self.tmp / "a/set")
        next(i for i in items if str(i.rel) == "read.txt").action = core.DELETE
        saved = state.remember(items)
        again = core.build_plan(self.tmp / "b/set", self.tmp / "a/set")
        state.restore(again, saved, allowed)
        self.assertEqual(next(i for i in again if str(i.rel) == "read.txt").action, core.DELETE)
        self.put("b/set/read.txt", "hello\r\nworld\r\n\r\n")
        again = core.build_plan(self.tmp / "b/set", self.tmp / "a/set")
        state.restore(again, saved, allowed)
        self.assertEqual(next(i for i in again if str(i.rel) == "read.txt").action, core.KEEP)


if __name__ == "__main__":
    unittest.main()
