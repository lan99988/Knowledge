"""薄页面分级审计（知识粒度契约 v1 的存量治理工具）。

对正文偏薄的页面自动分级：
  A 级 = 严重粒度流失，需人工回源补细节
  B 级 = 信息基本完整但缺数字/示例/机制，可批量补
  C 级 = 合理短页（速查/导航/来源本身简短），不动

用法：
  python 分级薄页面.py <wiki_root> [--threshold 60] [--out 输出路径]

输出：Markdown 审计清单（默认 03-输出/知识粒度审计-{日期}.md）。
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wiki_core import (  # noqa: E402
    CLAIM_HEAD_RE,
    QUANT_DOMAINS,
    WIKILINK_RE,
    collect_pages,
    page_body,
    parse_frontmatter,
)

EXEMPT_TYPES = {"source", "visual", "topic", "question", "idea", "belief", "preference", "decision", "experience", "project", "person"}
EXAMPLE_RE = re.compile(r"^##?\s*(示例|实例)", re.MULTILINE)
ROW_REF_RE = re.compile(r"\[行\s*\d+\]")


def stats_of(body: str) -> tuple[int, int, int, bool]:
    stripped = body
    words = len(stripped.split())
    chars = len(re.sub(r"\s", "", stripped))
    numbers = len(re.findall(r"\d", stripped))
    has_example = bool(EXAMPLE_RE.search(stripped))
    return words, chars, numbers, has_example


def grade_page(page, metadata, body, source_claims: int) -> tuple[str, str]:
    words, chars, numbers, has_example = stats_of(body)
    page_type = page.page_type
    if page_type in ("source", "visual", "topic"):
        return "C", "导航/来源/视觉页，允许短正文"
    if metadata.get("page_type") in ("quick-reference", "navigation"):
        return "C", "已显式标记速查/导航页"
    quant_domain = any(d in QUANT_DOMAINS for d in page.domains)
    has_row_ref = bool(ROW_REF_RE.search(body))

    if words < 60:
        if numbers >= 5 and has_row_ref:
            return "C", f"速查页形态：{words} 词但含 {numbers} 个数字与行号引用，内容已编译（建议标记 page_type: quick-reference）"
        if source_claims >= 3 or quant_domain:
            if numbers == 0 or (chars < 250 and numbers < 5):
                return "A", f"来源含 {source_claims} 条主张而正文仅 {words} 词 / {numbers} 个数字，粒度流失需回源"
            return "B", f"正文仅 {words} 词（含 {numbers} 个数字），缺机制/示例展开"
        if chars < 200:
            return "A", f"正文仅 {words} 词 / {chars} 字符且无数字，疑似空洞"
        return "C", "正文短但来源本身内容简短，属合理短页"
    if words < 150:
        missing = []
        if quant_domain and numbers == 0:
            missing.append("数字")
        if page_type in ("concept", "framework", "method") and not has_example:
            missing.append("示例")
        if missing:
            return "B", f"主体存在（{words} 词）但缺：{'、'.join(missing)}"
        return "C", "信息基本完整"
    return "C", "正常"


def main() -> int:
    parser = argparse.ArgumentParser(description="薄页面分级审计")
    parser.add_argument("wiki_root", type=Path)
    parser.add_argument("--threshold", type=int, default=150, help="正文词数阈值（默认 150）")
    parser.add_argument("--out", type=Path, default=None, help="输出路径（默认 03-输出/知识粒度审计-{日期}.md）")
    args = parser.parse_args()

    root = Path(args.wiki_root)
    pages = collect_pages(root)
    by_slug = {page.slug: page for page in pages}

    rows = []
    for page in pages:
        metadata = parse_frontmatter(page.path)
        body = page_body(page.path)
        if page.page_type in EXEMPT_TYPES:
            continue
        source_claims = 0
        for source in _as_tuple(metadata.get("sources")):
            match = WIKILINK_RE.fullmatch(str(source).strip())
            slug = match.group(1).strip() if match else str(source).strip()
            sp = by_slug.get(slug)
            if sp and sp.page_type == "source":
                source_claims += len(CLAIM_HEAD_RE.findall(page_body(sp.path)))
        grade, reason = grade_page(page, metadata, body, source_claims)
        words, chars, numbers, has_example = stats_of(body)
        if words >= args.threshold and grade == "C":
            continue
        rows.append((grade, page.relative_path, words, chars, numbers, reason))

    rows.sort(key=lambda r: (r[0], r[2]))
    counts = {"A": sum(1 for r in rows if r[0] == "A"), "B": sum(1 for r in rows if r[0] == "B"), "C": sum(1 for r in rows if r[0] == "C")}

    lines = [
        "# 知识粒度审计",
        "",
        f"- 生成日期：{date.today().isoformat()}",
        f"- 扫描页面：{len(pages)}（排除导航/来源/视觉/个人类）",
        f"- 阈值：正文 {args.threshold} 词以下进入审计",
        "",
        f"## 汇总：A={counts['A']}（需人工回源） B={counts['B']}（可批量补） C={counts['C']}（合理短页）",
        "",
        "## A 级：严重粒度流失（优先人工回源）",
        "",
        "| 页面 | 词数 | 字符 | 数字 | 理由 |",
        "|---|---|---|---|---|",
    ]
    for grade in ("A", "B", "C"):
        if grade != "A":
            lines += ["", f"## {grade} 级：{'可批量补细节' if grade == 'B' else '合理短页（不动）'}", "", "| 页面 | 词数 | 字符 | 数字 | 理由 |", "|---|---|---|---|---|"]
        for r in rows:
            if r[0] != grade:
                continue
            lines.append(f"| {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} |")

    out = args.out
    if out is None:
        out = root.parent / "03-输出" / f"知识粒度审计-{date.today().isoformat()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"A={counts['A']}  B={counts['B']}  C={counts['C']}  共 {len(rows)} 条")
    print(f"输出：{out}")
    return 0


def _as_tuple(value) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(str(item) for item in value)
    if value in (None, ""):
        return ()
    return (str(value),)


if __name__ == "__main__":
    raise SystemExit(main())
