import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "脚本"
sys.path.insert(0, str(SCRIPTS))

from 迁移目录 import MigrationConflict, _create_junction, _replace_qmd_path, plan_migration


class MigrationTests(unittest.TestCase):
    def test_migration_stops_when_target_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "01-原始资料 Raw").mkdir()
            (root / "01-原始资料").mkdir()
            with self.assertRaises(MigrationConflict):
                plan_migration(root)

    def test_clippings_is_moved_to_chinese_canonical_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Clippings").mkdir()
            plan = plan_migration(root)
            self.assertEqual(
                plan.clippings_target,
                root / "01-原始资料" / "00-收件箱" / "网页剪藏",
            )

    def test_qmd_path_replacement_accepts_windows_backslashes(self):
        text = 'collections:\n  wiki:\n    path: D:\\Old\\Wiki\n    pattern: "**/*.md"\n'
        updated = _replace_qmd_path(text, Path("D:/FakeRoot"))
        self.assertIn(r"path: D:\FakeRoot\02-知识图谱", updated)

    @patch("迁移目录.subprocess.run")
    def test_junction_creation_does_not_decode_command_output(self, run):
        _create_junction(Path("D:/FakeRoot/Clippings"), Path("D:/FakeRoot/01-原始资料/网页剪藏"))
        kwargs = run.call_args.kwargs
        self.assertNotIn("text", kwargs)
        self.assertNotIn("encoding", kwargs)

    def test_existing_clippings_junction_is_idempotent(self):
        if sys.platform != "win32":
            self.skipTest("目录联接仅在 Windows 验证")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "01-原始资料" / "00-收件箱" / "网页剪藏"
            target.mkdir(parents=True)
            (target / "sample.md").write_text("sample", encoding="utf-8")
            _create_junction(root / "Clippings", target)
            plan = plan_migration(root)
            self.assertEqual(plan.clippings_target, target)

    def test_nested_raw_directories_are_planned_in_chinese(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            nested = root / "01-原始资料" / "03-计算与信息科学" / "01-计算机组成 Computer Architecture"
            nested.mkdir(parents=True)
            plan = plan_migration(root)
            targets = {move.target for move in plan.moves}
            self.assertIn(root / "01-原始资料" / "03-计算与信息科学" / "01-计算机组成", targets)


if __name__ == "__main__":
    unittest.main()
