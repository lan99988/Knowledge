import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "脚本"
sys.path.insert(0, str(SCRIPTS))

from wiki_core import PAGE_TYPE_DIRS, default_paths, hash_file, parse_frontmatter, snapshot_source


class CoreTests(unittest.TestCase):
    def test_default_paths_are_chinese(self):
        paths = default_paths(Path("D:/FakeRoot"))
        self.assertEqual(paths.raw.name, "01-原始资料")
        self.assertEqual(paths.wiki.name, "02-知识图谱")
        self.assertEqual(paths.output.name, "03-输出")
        self.assertEqual(paths.clippings.name, "网页剪藏")

    def test_all_page_types_have_chinese_directories(self):
        self.assertEqual(PAGE_TYPE_DIRS["experience"], "11-经验")
        self.assertEqual(PAGE_TYPE_DIRS["decision"], "10-决策")
        self.assertEqual(PAGE_TYPE_DIRS["synthesis"], "17-综合")
        self.assertEqual(PAGE_TYPE_DIRS["topic"], "18-主题")
        self.assertEqual(PAGE_TYPE_DIRS["person"], "19-人物")
        self.assertEqual(PAGE_TYPE_DIRS["visual"], "20-视觉")
        self.assertEqual(len(PAGE_TYPE_DIRS), 20)

    def test_parse_frontmatter_reads_required_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "test.md"
            page.write_text(
                "---\n"
                'title: "测试页面"\n'
                "type: concept\n"
                "scope: world\n"
                "status: draft\n"
                "tags: [ai, knowledge]\n"
                "---\n\n正文\n",
                encoding="utf-8",
            )
            metadata = parse_frontmatter(page)
            self.assertEqual(metadata["title"], "测试页面")
            self.assertEqual(metadata["tags"], ["ai", "knowledge"])

    def test_snapshot_source_preserves_hash_named_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "网页剪藏" / "示例.md"
            source.parent.mkdir()
            source.write_text("第一版\n", encoding="utf-8")

            snapshot = snapshot_source(source, root / ".llm-wiki")

            digest = hash_file(source)
            self.assertEqual(
                snapshot,
                root / ".llm-wiki" / "缓存" / "来源快照" / digest / "示例.md",
            )
            self.assertEqual(snapshot.read_bytes(), source.read_bytes())

            source.write_text("第二版\n", encoding="utf-8")
            self.assertEqual(snapshot.read_text(encoding="utf-8"), "第一版\n")


if __name__ == "__main__":
    unittest.main()
