import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "脚本"
sys.path.insert(0, str(SCRIPTS))

from wiki_core import build_index, collect_pages, find_broken_links, find_orphans, index_is_stale


def write_page(path: Path, title="页面", page_type="concept", body=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        f'title: "{title}"\n'
        f"type: {page_type}\n"
        "scope: world\n"
        "status: draft\n"
        "language: zh\n"
        "created: 2026-08-10\n"
        "modified: 2026-08-10\n"
        "confidence: C\n"
        "evidence_type: secondary\n"
        "domains: []\n"
        "tags: []\n"
        "aliases: []\n"
        'summary: "测试摘要"\n'
        "sources: []\n"
        "related: []\n"
        "visibility: private\n"
        "---\n\n"
        f"{body}\n",
        encoding="utf-8",
    )


class IndexTests(unittest.TestCase):
    def test_collect_pages_reads_nested_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_page(root / "02-概念" / "bayes.md", title="贝叶斯推理")
            rows = collect_pages(root)
            self.assertEqual(rows[0].relative_path, "02-概念/bayes.md")

    def test_broken_links_are_reported_by_slug(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_page(root / "02-概念" / "a.md", body="[[missing-page]]")
            self.assertEqual(find_broken_links(root), {"a": ["missing-page"]})

    def test_broken_links_ignore_markdown_code(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_page(
                root / "02-概念" / "a.md",
                body="语法示例：`[[inline-example]]`\n\n```markdown\n[[fenced-example]]\n```",
            )
            self.assertEqual(find_broken_links(root), {})

    def test_broken_links_include_frontmatter_relations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            page = root / "02-概念" / "a.md"
            write_page(page)
            text = page.read_text(encoding="utf-8").replace(
                "related: []", "related: [missing-related]"
            )
            page.write_text(text, encoding="utf-8")

            self.assertEqual(find_broken_links(root), {"a": ["missing-related"]})

    def test_orphans_ignore_source_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_page(root / "01-来源" / "source-a.md", page_type="source", body="[[bayes]]")
            write_page(root / "02-概念" / "bayes.md", title="贝叶斯推理")
            self.assertEqual(find_orphans(root), [])

    def test_build_index_writes_chinese_index(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_page(root / "02-概念" / "bayes.md", title="贝叶斯推理")
            index_path = build_index(root)
            self.assertEqual(index_path, root / ".llm-wiki" / "索引.md")
            self.assertIn("贝叶斯推理", index_path.read_text(encoding="utf-8"))

    def test_index_becomes_stale_when_page_body_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            page = root / "02-概念" / "bayes.md"
            write_page(page, title="贝叶斯推理", body="第一版")
            build_index(root)
            self.assertFalse(index_is_stale(root))

            page.write_text(
                page.read_text(encoding="utf-8").replace("第一版", "第二版"),
                encoding="utf-8",
            )
            self.assertTrue(index_is_stale(root))


if __name__ == "__main__":
    unittest.main()
