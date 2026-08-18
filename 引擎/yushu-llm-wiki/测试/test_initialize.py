import hashlib
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "脚本"
sys.path.insert(0, str(SCRIPTS))

from 初始化知识库 import initialize
from wiki_core import PAGE_TYPE_DIRS


class InitializeTests(unittest.TestCase):
    def test_initialize_creates_chinese_structure(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            initialize(base)
            wiki = base / "02-知识图谱"
            for folder in PAGE_TYPE_DIRS.values():
                self.assertTrue((wiki / folder).is_dir(), folder)
            self.assertTrue((wiki / ".llm-wiki" / "配置.md").is_file())
            self.assertTrue((wiki / ".llm-wiki" / "审核队列.json").is_file())

    def test_initialize_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            initialize(base)
            config = base / "02-知识图谱" / ".llm-wiki" / "配置.md"
            config.write_text(config.read_text(encoding="utf-8") + "\n用户设置: 保留\n", encoding="utf-8")
            before = hashlib.sha256(config.read_bytes()).hexdigest()
            initialize(base)
            after = hashlib.sha256(config.read_bytes()).hexdigest()
            self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
