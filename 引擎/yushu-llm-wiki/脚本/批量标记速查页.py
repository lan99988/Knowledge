"""批量标记速查页：为速查形态页面补 page_type: quick-reference + 写 Change Event。

依据：知识粒度契约 v1「速查页豁免」+ 审计清单（正文<60词但含数字与行号引用）。
用法：python 批量标记速查页.py [--dry-run]
注意：一次性维护脚本。路径相对当前工作目录派生——请在知识库根目录运行
（02-知识图谱 与 03-输出 均位于知识库根下）。
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd()
WIKI = ROOT / "02-知识图谱"
LISTFILE = ROOT / "03-输出" / "补缺清单-2026-08-16.md"
CHANGE_ROOT = WIKI / ".llm-wiki" / "变更记录"
AGENT = "WorkBuddy-甲乙簿(批量标记速查页)"
REASON = "知识粒度契约 v1 速查页豁免：正文<60词但含数字与行号引用，属速查形态，显式标记 page_type: quick-reference"
SOURCE = "参考/知识模式.md「知识粒度契约 v1」+ 知识粒度审计-2026-08-16.md"


def current_max_change_id() -> int:
    max_id = 0
    if not CHANGE_ROOT.exists():
        return 0
    for d in CHANGE_ROOT.iterdir():
        if d.is_dir():
            for f in d.glob("CHANGE_*.md"):
                m = re.search(r"CHANGE_(\d+)", f.stem)
                if m:
                    max_id = max(max_id, int(m.group(1)))
    return max_id


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    targets: list[str] = []
    for line in LISTFILE.read_text(encoding="utf-8").splitlines():
        if "| 标记 quick-reference |" in line:
            targets.append(line.split("|")[1].strip())
    print(f"待标记页面：{len(targets)}")

    next_id = current_max_change_id() + 1
    done, skipped = 0, 0
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    for rel in targets:
        path = WIKI / rel
        text = path.read_text(encoding="utf-8")
        head, sep, rest = text.partition("---\n")
        if not sep:
            print(f"跳过（无 frontmatter）：{rel}")
            continue
        fm, _, _ = rest.partition("---\n")
        if "page_type:" in fm:
            skipped += 1
            continue
        if args.dry_run:
            print(f"[dry-run] {rel}")
            done += 1
            continue
        new_fm = re.sub(r"(^visibility: [^\n]+)", r"\1\npage_type: quick-reference", fm, count=1, flags=re.M)
        if new_fm == fm:
            print(f"跳过（无法定位 visibility 行）：{rel}")
            skipped += 1
            continue
        path.write_text(head + new_fm + "---\n" + rest, encoding="utf-8", newline="\n")

        slug_dir = CHANGE_ROOT / Path(rel).stem
        slug_dir.mkdir(parents=True, exist_ok=True)
        change_id = f"CHANGE_{next_id:05d}"
        event = f"""---
change_id: {change_id}
page: "{Path(rel).stem}"
type: update
created: {now}
agent: {AGENT}
reviewer: User
---

## Old
（frontmatter 原无 page_type 字段，正文未改动）

## New
frontmatter 新增 `page_type: quick-reference`（正文未改动）

## Reason
{REASON}

## Source
{SOURCE}

## 相关
- 知识粒度审计-2026-08-16.md（C 级速查形态条目）
"""
        (slug_dir / f"{change_id}.md").write_text(event, encoding="utf-8", newline="\n")
        next_id += 1
        done += 1

    print(f"完成：{done}（跳过：{skipped}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
