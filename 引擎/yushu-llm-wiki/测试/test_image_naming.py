import json
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "脚本"
sys.path.insert(0, str(SCRIPTS))

from 图片上下文命名 import analyze, apply_plan  # noqa: E402


def make_folder():
    directory = tempfile.mkdtemp()
    return Path(directory)


class AnalyzeTests(unittest.TestCase):
    def test_caption_by_figno_detects_context(self):
        folder = make_folder()
        (folder / "text.md").write_text(
            "# 第3章 蛋白质结构\n"
            "Page 42\n"
            "This is the paragraph before the figure.\n"
            "Figure 3.2 Actin filaments structure\n"
            "This is the paragraph after the figure.\n",
            encoding="utf-8",
        )
        (folder / "fig3_2.png").write_bytes(b"png")
        plan = analyze(folder)
        self.assertEqual(len(plan["entries"]), 1)
        entry = plan["entries"][0]
        self.assertEqual(entry["original"], "fig3_2.png")
        self.assertEqual(entry["match_method"], "caption_by_figno")
        self.assertEqual(entry["confidence"], "high")
        self.assertIn("Actin filaments", entry["caption"])
        self.assertIn("第3章", entry["chapter"])
        self.assertEqual(entry["page"], "42")
        self.assertIn("paragraph before", entry["before"])

    def test_filename_reference_in_text(self):
        folder = make_folder()
        (folder / "text.md").write_text(
            "正文段落，引用图 [img_007] 如下：\n",
            encoding="utf-8",
        )
        (folder / "img_007.png").write_bytes(b"png")
        plan = analyze(folder)
        entry = plan["entries"][0]
        self.assertEqual(entry["match_method"], "filename_reference")
        self.assertEqual(entry["confidence"], "medium")
        self.assertIn("img_007", entry["before"] + entry["after"])

    def test_order_guess_when_no_explicit_match(self):
        folder = make_folder()
        (folder / "text.md").write_text(
            "Figure 1.1 A general overview\n",
            encoding="utf-8",
        )
        (folder / "img_001.png").write_bytes(b"png")
        plan = analyze(folder)
        entry = plan["entries"][0]
        self.assertEqual(entry["match_method"], "order_guess")
        self.assertEqual(entry["confidence"], "low")
        self.assertIn("general overview", entry["caption"])

    def test_defer_when_no_context_at_all(self):
        folder = make_folder()
        (folder / "text.md").write_text("正文里没有任何图引用。\n", encoding="utf-8")
        (folder / "img_009.png").write_bytes(b"png")
        plan = analyze(folder)
        entry = plan["entries"][0]
        self.assertEqual(entry["confidence"], "none")
        self.assertEqual(entry["match_method"], "none")


class ApplyTests(unittest.TestCase):
    def test_apply_renames_and_defers(self):
        folder = make_folder()
        (folder / "a.png").write_bytes(b"a")
        (folder / "b.png").write_bytes(b"b")
        plan = {
            "entries": [
                {"original": "a.png", "ext": ".png", "proposed_name": "第3章-p042-图3.2-肌动蛋白丝", "defer": False,
                 "chapter": "第3章", "page": "42", "caption": "Actin filaments", "match_method": "caption_by_figno"},
                {"original": "b.png", "ext": ".png", "proposed_name": "", "defer": True, "match_method": "none"},
            ]
        }
        result = apply_plan(folder, plan)
        self.assertEqual(result["renamed"], 1)
        self.assertEqual(result["deferred"], 1)
        self.assertTrue((folder / "第3章-p042-图3.2-肌动蛋白丝.png").exists())
        self.assertTrue((folder / "图片待判定" / "b.png").exists())
        self.assertTrue((folder / "图片命名记录.md").is_file())
        log = (folder / "图片命名记录.md").read_text(encoding="utf-8")
        self.assertIn("已命名", log)
        self.assertIn("待判定", log)

    def test_apply_dedupe_on_name_conflict(self):
        folder = make_folder()
        (folder / "a.png").write_bytes(b"a")
        (folder / "c.png").write_bytes(b"c")
        plan = {
            "entries": [
                {"original": "a.png", "ext": ".png", "proposed_name": "相同名字", "defer": False},
                {"original": "c.png", "ext": ".png", "proposed_name": "相同名字", "defer": False},
            ]
        }
        apply_plan(folder, plan)
        self.assertTrue((folder / "相同名字.png").exists())
        self.assertTrue((folder / "相同名字-1.png").exists())

    def test_nested_images_use_relative_paths(self):
        folder = make_folder()
        (folder / "text.md").write_text(
            "Figure 1.1 A diagram example\n",
            encoding="utf-8",
        )
        images_dir = folder / "images"
        images_dir.mkdir()
        (images_dir / "img_001.png").write_bytes(b"png")
        plan = analyze(folder)
        entry = plan["entries"][0]
        self.assertEqual(entry["original"], "images/img_001.png")
        self.assertEqual(entry["match_method"], "order_guess")

    def test_apply_renames_nested_image_in_place(self):
        folder = make_folder()
        images_dir = folder / "images"
        images_dir.mkdir()
        (images_dir / "a.png").write_bytes(b"a")
        (images_dir / "b.png").write_bytes(b"b")
        plan = {
            "entries": [
                {"original": "images/a.png", "ext": ".png", "proposed_name": "第1章-图1-示例图", "defer": False},
                {"original": "images/b.png", "ext": ".png", "proposed_name": "", "defer": True},
            ]
        }
        result = apply_plan(folder, plan)
        self.assertEqual(result["renamed"], 1)
        self.assertEqual(result["deferred"], 1)
        self.assertTrue((images_dir / "第1章-图1-示例图.png").exists())
        self.assertTrue((folder / "图片待判定" / "b.png").exists())

    def test_apply_skips_missing_file(self):
        folder = make_folder()
        plan = {
            "entries": [
                {"original": "missing.png", "ext": ".png", "proposed_name": "某名", "defer": False},
            ]
        }
        result = apply_plan(folder, plan)
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["renamed"], 0)


if __name__ == "__main__":
    unittest.main()
