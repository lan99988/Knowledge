from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ARTIFACT_SUFFIX = "-分析物.md"

# 行号定位：行 123 / 行 123-140 / L123 / line 123
LINE_RE = re.compile(r"(?:行|line|L)\s*(\d+)(?:\s*[-–~]\s*(\d+))?", re.I)
# 页码定位：p.45 / page 45 / 第45页
PAGE_RE = re.compile(r"(?:p|page|页)\.?\s*(\d+)", re.I)

# 章级分析物顶部 frontmatter（--- 块，后面可能还有正文）
FM_BLOCK_RE = re.compile(r"^---\s*\n(.*?)\n---\s*$", re.S | re.M)
# read_ranges 区间：401-550
RANGE_RE = re.compile(r"(\d+)\s*[-–]\s*(\d+)")

MISSING_PAGE_LIST_LIMIT = 20


@dataclass
class ChapterReport:
    id: str
    title: str
    status: str  # ok | missing | empty | boundary_review | fail
    claims: int = 0
    read_ranges: list[tuple[int, int]] = field(default_factory=list)
    declared_status: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class CoverageResult:
    ok: bool = False
    reports: list[ChapterReport] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[str]:
        return [e for r in self.reports for e in r.errors]


def _is_table_row(line: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return False
    # 分隔行如 |---|---|，不是数据行
    cells = [c.strip() for c in stripped.strip("|").split("|")]
    return not all(re.fullmatch(r":?-{2,}:?", c) for c in cells)


def _claim_rows(text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in text.splitlines():
        if not _is_table_row(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        # 模板列：# / Claim / 章节 / 页码行号 / 摘录 / 可信度
        if len(cells) >= 6 and cells[0].lstrip("#").strip().isdigit():
            rows.append(cells)
    return rows


def _extract_line_no(pos_cell: str) -> int | None:
    match = LINE_RE.search(pos_cell)
    return int(match.group(1)) if match else None


def _to_int(value) -> int | None:
    """清单由 LLM 生成时行区间可能是字符串数字，统一容错。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_frontmatter(text: str) -> dict:
    """解析产物顶部 frontmatter，仅取 source_line_start/end、read_ranges、coverage_status。"""
    match = FM_BLOCK_RE.match(text)
    if not match:
        return {}
    result: dict = {}
    for line in match.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        result[key.strip()] = value.strip()
    return result


def parse_read_ranges(raw) -> list[tuple[int, int]] | None:
    """read_ranges: '401-550, 551-700' → [(401,550),(551,700)]。非法返回 None。"""
    if not raw:
        return None
    ranges: list[tuple[int, int]] = []
    for part in str(raw).split(","):
        match = RANGE_RE.search(part.strip())
        if not match:
            return None
        ranges.append((int(match.group(1)), int(match.group(2))))
    return ranges or None


def validate_read_ranges(
    ranges: list[tuple[int, int]], source_start: int, source_end: int
) -> tuple[bool, list[str]]:
    """并集必须完整覆盖 [source_start, source_end]；逆序/越界/空洞/未覆盖末尾均报错。"""
    errors: list[str] = []
    sorted_ranges = sorted(ranges)
    for s, e in sorted_ranges:
        if s > e:
            errors.append(f"逆序区间 [{s}, {e}]")
        if s < source_start or e > source_end:
            errors.append(f"区间 [{s}, {e}] 超出来源范围 [{source_start}, {source_end}]")
    if errors:
        return False, errors
    prev_end: int | None = None
    for s, e in sorted_ranges:
        if prev_end is not None and s > prev_end + 1:
            errors.append(f"未读空洞：行 {prev_end + 1}-{s - 1}")
        prev_end = max(prev_end or 0, e)
    if sorted_ranges[0][0] > source_start:
        errors.append(f"起始空洞：行 {source_start}-{sorted_ranges[0][0] - 1}")
    if prev_end is not None and prev_end < source_end:
        errors.append(f"未覆盖末尾：行 {prev_end + 1}-{source_end} 未被读取")
    return (not errors), errors


def check_chapter_artifact(chapter: dict, artifact: Path) -> ChapterReport:
    report = ChapterReport(id=chapter.get("id", "?"), title=chapter.get("title", ""), status="ok")
    if not artifact.exists():
        report.status = "missing"
        report.errors.append(f"缺章节产物：{artifact.name}")
        return report

    text = artifact.read_text(encoding="utf-8", errors="replace")
    rows = _claim_rows(text)
    report.claims = len(rows)
    if not rows:
        report.status = "empty"
        report.errors.append(f"空产物：{artifact.name} 无 Claim 行")
        return report

    fm = parse_frontmatter(text)
    report.declared_status = fm.get("coverage_status", "")
    ranges = parse_read_ranges(fm.get("read_ranges"))
    if ranges is None:
        report.status = "fail"
        report.errors.append(
            f"{artifact.name} 缺少合法 read_ranges 声明（格式：401-550, 551-700）"
        )
        return report
    report.read_ranges = ranges

    manifest_start = _to_int(chapter.get("line_start"))
    manifest_end = _to_int(chapter.get("line_end"))
    declared_start = _to_int(fm.get("source_line_start"))
    declared_end = _to_int(fm.get("source_line_end"))

    if manifest_start is not None and manifest_end is not None:
        # 产物声明区间必须与覆盖清单一致，防止改区间逃避校验
        if declared_start != manifest_start or declared_end != manifest_end:
            report.status = "fail"
            report.errors.append(
                f"{artifact.name} 声明区间 [{declared_start}, {declared_end}] 与清单 "
                f"[{manifest_start}, {manifest_end}] 不一致"
            )
            return report
        source_start, source_end = manifest_start, manifest_end
    elif declared_start is not None and declared_end is not None:
        # 弱校验：清单未给行区间时，以产物声明区间为准
        source_start, source_end = declared_start, declared_end
    else:
        report.status = "fail"
        report.errors.append(f"{artifact.name} 缺少来源行区间（清单与产物均未提供）")
        return report

    # 逆序区间（s > e）在任何情况下都是产物错误
    if any(s > e for s, e in ranges):
        report.status = "fail"
        report.errors.append(f"{artifact.name}：存在逆序区间（{ranges}）")
        return report

    # 越界分类：起点早于来源起点 = 读入前一章/前文（真正越界 → fail）
    extend_before = [r for r in ranges if r[0] < source_start]
    if extend_before:
        report.status = "fail"
        for s, e in extend_before:
            report.errors.append(
                f"{artifact.name}：区间 [{s}, {e}] 起点早于来源起点 {source_start}"
                f"（疑似读入前一章/前文，真正越界）"
            )
        return report

    # 终点超出清单末尾 = Manifest 边界可能偏窄（OCR 章节识别/行数估计误差）→ BOUNDARY_REVIEW
    extend_after = [r for r in ranges if r[1] > source_end]
    if extend_after:
        report.status = "boundary_review"
        max_end = max(e for _, e in extend_after)
        report.errors.append(
            f"{artifact.name}：读取延伸至行 {max_end}，超出清单末尾 {source_end}"
            f"（BOUNDARY_REVIEW）"
        )
        report.errors.append(
            f"  处置：先核查 Source 是否存在未纳入清单的连续正文；确认边界偏窄后扩展 "
            f"line_end 至实际章节末尾并记录 coverage_revision，再重跑本检查"
        )
        # 空洞与谎报信息作为参考一并列出（不改变状态）
        clipped = []
        for s, e in ranges:
            cs, ce = max(s, source_start), min(e, source_end)
            if cs <= ce:  # 在来源范围内有有效部分才纳入
                clipped.append((cs, ce))
        _, gap_errors = validate_read_ranges(clipped, source_start, source_end)
        for error in gap_errors:
            report.errors.append(f"{artifact.name}：{error}（参考）")
        if fm.get("coverage_status", "").lower() == "complete":
            report.errors.append(
                f"{artifact.name} 声明 coverage_status=complete 但存在延伸读取（参考）"
            )
        return report

    # 无延伸：并集覆盖校验（空洞 → fail）
    ok, range_errors = validate_read_ranges(ranges, source_start, source_end)
    if not ok:
        report.status = "fail"
        report.errors.extend(f"{artifact.name}：{e}" for e in range_errors)
    # 谎报检测：声明 complete 但实际存在空洞
    if report.status == "fail" and fm.get("coverage_status", "").lower() == "complete":
        report.errors.append(f"{artifact.name} 声明 coverage_status=complete 但存在覆盖空洞")

    # Claim 行号越界（仅清单提供行区间时校验；boundary_review 状态下跳过，由延伸场景覆盖）
    if report.status == "ok" and manifest_start is not None and manifest_end is not None:
        for i, cells in enumerate(rows, start=1):
            pos = cells[3]  # 页码/行号列
            line_no = _extract_line_no(pos)
            if line_no is not None and not (manifest_start <= line_no <= manifest_end):
                report.status = "fail"
                report.errors.append(
                    f"{artifact.name} 第 {i} 条 Claim 行号 {line_no} 超出章节区间 "
                    f"[{manifest_start}, {manifest_end}]（{pos}）"
                )
    return report


def scan_page_continuity(chapter: dict, manifest_dir: Path) -> list[str]:
    """来源文件行区间内页码跳号扫描。只产生警告，不判失败。"""
    rel = chapter.get("path", "")
    if not rel:
        return [f"{chapter.get('id')}：清单未提供 path，跳过页码连续性扫描"]
    source = Path(rel)
    if not source.is_absolute():
        source = manifest_dir / source
    if not source.exists():
        return [f"{chapter.get('id')}：来源文件不存在（{source}），跳过页码连续性扫描"]
    start = _to_int(chapter.get("line_start"))
    end = _to_int(chapter.get("line_end"))
    try:
        lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return [f"{chapter.get('id')}：来源文件读取失败，跳过页码连续性扫描"]
    if start is None or end is None:
        start, end = 1, len(lines)
    pages: list[int] = []
    for line in lines[start - 1 : end]:
        match = PAGE_RE.search(line)
        if match:
            pages.append(int(match.group(1)))
    pages = sorted(set(pages))
    if not pages:
        return [f"{chapter.get('id')}：行 {start}-{end} 内无页码标记，无法做连续性校验"]
    missing = [p for p in range(pages[0], pages[-1] + 1) if p not in pages]
    if missing:
        shown = missing[:MISSING_PAGE_LIST_LIMIT]
        summary = f"共 {len(missing)} 个缺失，前 {len(shown)} 个：{'、'.join(map(str, shown))}"
        return [f"{chapter.get('id')}：页码跳号，{summary}"]
    return []


def check_coverage(manifest_path: Path, outdir: Path) -> CoverageResult:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    chapters = manifest.get("chapters", [])
    result = CoverageResult()
    manifest_dir = manifest_path.parent

    known_ids = {ch.get("id") for ch in chapters if ch.get("id")}
    for chapter in chapters:
        cid = chapter.get("id", "")
        report = check_chapter_artifact(chapter, outdir / f"{cid}{ARTIFACT_SUFFIX}")
        report.warnings.extend(scan_page_continuity(chapter, manifest_dir))
        result.reports.append(report)

    # 多余产物（清单外 id）→ 警告，不判失败
    if outdir.is_dir():
        for path in sorted(outdir.glob(f"*{ARTIFACT_SUFFIX}")):
            artifact_id = path.name[: -len(ARTIFACT_SUFFIX)]
            if artifact_id not in known_ids:
                result.extra.append(path.name)

    result.ok = all(r.status == "ok" for r in result.reports)
    return result


def _print_report(result: CoverageResult) -> None:
    print(f"章节总数：{len(result.reports)}")
    for report in result.reports:
        mark = {"ok": "OK  ", "boundary_review": "REVW"}.get(report.status, "FAIL")
        ranges = "、".join(f"{s}-{e}" for s, e in report.read_ranges) or "无声明"
        print(f"  [{mark}] {report.id} {report.title}（Claim {report.claims} 条，已读 {ranges}）")
        for error in report.errors:
            print(f"         {error}")
        for warning in report.warnings:
            print(f"         警告：{warning}")
    if result.extra:
        print(f"警告：{len(result.extra)} 个清单外产物（不判失败）")
        for name in result.extra:
            print(f"       {name}")


def _write_batch_report(result: CoverageResult, manifest: dict, path: Path) -> None:
    lines = [
        "# 摄取批次覆盖报告",
        "",
        f"- 来源：{manifest.get('source', '?')}",
        f"- 哈希：{manifest.get('hash', '?')}",
        f"- 生成时间：{manifest.get('generated_at', '?')}",
        f"- 结论：{'覆盖完整（exit 0）' if result.ok else '覆盖不完整（exit 1/2，禁止进入汇总）'}",
        "",
        "## 逐章结果",
        "",
    ]
    chapters_by_id = {ch.get("id"): ch for ch in manifest.get("chapters", [])}
    for report in result.reports:
        mark = {"ok": "OK", "boundary_review": "REVIEW"}.get(report.status, "FAIL")
        lines.append(f"- **[{mark}] {report.id} {report.title}**（Claim {report.claims} 条）")
        if report.read_ranges:
            fmt = "、".join(f"{s}-{e}" for s, e in report.read_ranges)
            lines.append(f"  - 已读声明：{fmt}")
        if report.declared_status:
            lines.append(f"  - coverage_status：{report.declared_status}")
        for error in report.errors:
            lines.append(f"  - 错误：{error}")
        for warning in report.warnings:
            lines.append(f"  - 警告：{warning}")
        revision = chapters_by_id.get(report.id, {}).get("coverage_revision")
        if revision:
            original = revision.get("original", {})
            revised = revision.get("revised", {})
            lines.append(
                f"  - 边界修正记录：{original.get('line_start')}-{original.get('line_end')}"
                f" → {revised.get('line_start')}-{revised.get('line_end')}"
            )
            lines.append(f"    - 原因：{revision.get('reason', '?')}")
            lines.append(f"    - 依据：{revision.get('evidence', '?')}")
            lines.append(
                f"    - 修订时间：{revision.get('revised_at', '?')}"
                f" / 确认人：{revision.get('approved_by', '?')}"
            )
    if result.extra:
        lines.append("")
        lines.append("## 清单外产物（警告）")
        for name in result.extra:
            lines.append(f"- {name}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验长文摄取的章节覆盖度（read_ranges 并集必须无空洞）")
    parser.add_argument("--manifest", required=True, help="章节覆盖清单 JSON 路径")
    parser.add_argument("--outdir", required=True, help="章级分析物目录")
    parser.add_argument("--report", help="批次报告输出路径（markdown），所有检查结果写入该文件")
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest)
    if not manifest_path.exists():
        print(f"清单文件不存在：{manifest_path}", file=sys.stderr)
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    result = check_coverage(manifest_path, Path(args.outdir))
    _print_report(result)
    if args.report:
        _write_batch_report(result, manifest, Path(args.report))
        print(f"批次报告已写入：{args.report}")
    has_fail = any(r.status in ("fail", "missing", "empty") for r in result.reports)
    has_review = any(r.status == "boundary_review" for r in result.reports)
    if has_fail:
        print("覆盖失败：存在缺章/空产物/空洞/越界/声明不符，禁止进入汇总阶段。", file=sys.stderr)
        return 1
    if has_review:
        print(
            "BOUNDARY_REVIEW：存在延伸读取待人工裁决——"
            "核查 Source 是否有未纳入清单的连续正文，扩展 line_end 并记录 coverage_revision 后重跑。",
            file=sys.stderr,
        )
        return 2
    print("覆盖完整：各章 read_ranges 并集无空洞且覆盖全文。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
