from __future__ import annotations

import argparse
import json
from pathlib import Path

from wiki_core import PAGE_TYPE_DIRS, atomic_write, build_index, default_paths


def _write_if_missing(path: Path, content: str) -> None:
    if not path.exists():
        atomic_write(path, content)


def initialize(base: Path | str) -> Path:
    paths = default_paths(base)
    paths.raw.mkdir(parents=True, exist_ok=True)
    paths.clippings.mkdir(parents=True, exist_ok=True)
    paths.output.mkdir(parents=True, exist_ok=True)
    paths.wiki.mkdir(parents=True, exist_ok=True)
    for folder in PAGE_TYPE_DIRS.values():
        (paths.wiki / folder).mkdir(parents=True, exist_ok=True)

    metadata = paths.metadata
    for folder in ("缓存", "缓存/摄取记录", "摄取分析", "日志"):
        (metadata / folder).mkdir(parents=True, exist_ok=True)

    config = f"""# 知识库配置

- 系统根目录: `{paths.base}`
- 原始资料: `{paths.raw}`
- 网页剪藏: `{paths.clippings}`
- 知识图谱: `{paths.wiki}`
- 输出目录: `{paths.output}`
- 默认语言: `zh`
- 需要审核: `true`
- 个人内容必须确认: `true`
- 默认可见性: `private`
- QMD 配置: `{paths.base / '.qmd' / 'index.yml'}`
"""
    _write_if_missing(metadata / "配置.md", config)

    schema_source = Path(__file__).resolve().parents[1] / "参考" / "知识模式.md"
    schema_text = schema_source.read_text(encoding="utf-8") if schema_source.exists() else "# 知识模式\n"
    _write_if_missing(metadata / "模式.md", schema_text)
    _write_if_missing(
        metadata / "审核队列.json",
        json.dumps({"pending": [], "resolved": []}, ensure_ascii=False, indent=2) + "\n",
    )
    _write_if_missing(metadata / "缓存" / "来源清单.json", "{}\n")
    build_index(paths.wiki)
    return paths.wiki


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化个人通用知识操作系统")
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    wiki = initialize(args.root)
    print(f"知识库已初始化：{wiki}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
