import json
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "脚本"
sys.path.insert(0, str(SCRIPTS))

from 检查章节覆盖 import check_coverage, main  # noqa: E402


def make_manifest(chapters, source_text=None):
    directory = Path(tempfile.mkdtemp())
    if source_text is not None:
        (directory / "来源.md").write_text(source_text, encoding="utf-8")
        for chapter in chapters:
            chapter.setdefault("path", "来源.md")
    manifest = {
        "source": "测试来源",
        "hash": "abc123",
        "generated_at": "2026-08-16T00:30:00+08:00",
        "chapters": chapters,
    }
    path = directory / "覆盖清单.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    outdir = directory / "分章分析"
    outdir.mkdir()
    return path, outdir


def write_artifact(
    outdir,
    cid,
    claim_line,
    rows=1,
    declared=(1, 900),
    read_ranges=None,
    coverage_status="complete",
):
    start, end = declared
    if read_ranges is None:
        read_ranges = f"{start}-{end}"
    lines = [
        "---",
        f"source_line_start: {start}",
        f"source_line_end: {end}",
        f"read_ranges: {read_ranges}",
        f"coverage_status: {coverage_status}",
        "---",
        "",
        f"# 章级分析物：{cid}",
        "",
        "## 关键 Claim（逐条）",
        "| # | 拟写入 Claim | 章节 | 页码/行号 | 原文摘录 | 可信度 |",
        "|---|---|---|---|---|---|",
    ]
    for i in range(rows):
        lines.append(f"| {i+1} | 某主张 | 第1章 | {claim_line} | 原文 | 高 |")
    (outdir / f"{cid}-分析物.md").write_text("\n".join(lines), encoding="utf-8")


class CoverageTests(unittest.TestCase):
    def test_all_covered_ok(self):
        manifest, outdir = make_manifest(
            [
                {"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900},
                {"id": "ch02", "title": "第二章", "line_start": 901, "line_end": 1800},
            ]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900))
        write_artifact(outdir, "ch02", "行 1200", declared=(901, 1800))
        result = check_coverage(manifest, outdir)
        self.assertTrue(result.ok)
        self.assertEqual([r.status for r in result.reports], ["ok", "ok"])

    def test_missing_chapter_fails(self):
        manifest, outdir = make_manifest(
            [
                {"id": "ch01", "title": "第一章"},
                {"id": "ch02", "title": "第二章"},
            ]
        )
        write_artifact(outdir, "ch01", "行 5")
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertEqual(result.reports[1].status, "missing")

    def test_empty_artifact_fails(self):
        manifest, outdir = make_manifest([{"id": "ch01", "title": "第一章"}])
        (outdir / "ch01-分析物.md").write_text("# 章级分析物\n无内容\n", encoding="utf-8")
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertEqual(result.reports[0].status, "empty")

    def test_claim_out_of_range_fails(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 5000", declared=(1, 900))
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertIn("超出章节区间", " ".join(result.errors))

    def test_no_manifest_range_skips_claim_check(self):
        manifest, outdir = make_manifest([{"id": "ch01", "title": "第一章"}])
        write_artifact(outdir, "ch01", "行 5000", declared=(1, 900))
        result = check_coverage(manifest, outdir)
        self.assertTrue(result.ok)

    def test_page_only_position_ok(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "p.45", declared=(1, 900))
        result = check_coverage(manifest, outdir)
        self.assertTrue(result.ok)

    def test_extra_artifact_warns_not_fail(self):
        manifest, outdir = make_manifest([{"id": "ch01", "title": "第一章"}])
        write_artifact(outdir, "ch01", "行 5")
        write_artifact(outdir, "ch99", "行 5")
        result = check_coverage(manifest, outdir)
        self.assertTrue(result.ok)
        self.assertIn("ch99-分析物.md", result.extra)

    def test_claims_count_parsed(self):
        manifest, outdir = make_manifest([{"id": "ch01", "title": "第一章"}])
        write_artifact(outdir, "ch01", "行 5", rows=3)
        result = check_coverage(manifest, outdir)
        self.assertTrue(result.ok)
        self.assertEqual(result.reports[0].claims, 3)

    def test_string_line_range_accepted(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": "1", "line_end": "900"}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900))
        result = check_coverage(manifest, outdir)
        self.assertTrue(result.ok)

    def test_gap_in_read_ranges_fails(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900), read_ranges="1-550, 700-900")
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertIn("未读空洞", " ".join(result.errors))

    def test_reversed_range_fails(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900), read_ranges="550-401")
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertIn("逆序区间", " ".join(result.errors))

    def test_read_into_previous_chapter_fails(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 701, "line_end": 1000}]
        )
        write_artifact(outdir, "ch01", "行 800", declared=(701, 1000), read_ranges="500-900")
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertIn("起点早于来源起点", " ".join(result.errors))

    def test_last_range_not_covering_end_fails(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900), read_ranges="1-550, 551-899")
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertIn("未覆盖末尾", " ".join(result.errors))

    def test_declared_complete_but_gap_fails(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(
            outdir, "ch01", "行 123", declared=(1, 900),
            read_ranges="1-550", coverage_status="complete",
        )
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertIn("声明 coverage_status=complete 但存在覆盖空洞", " ".join(result.errors))

    def test_declared_range_mismatch_fails(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 500))
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertIn("与清单", " ".join(result.errors))

    def test_no_frontmatter_fails(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        (outdir / "ch01-分析物.md").write_text(
            "| 1 | 某主张 | 第1章 | 行 5 | 原文 | 高 |\n", encoding="utf-8"
        )
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertIn("缺少合法 read_ranges 声明", " ".join(result.errors))

    def test_page_jump_warns_not_fail(self):
        source = "Page 41\n正文\nPage 42\n正文\nPage 45\n正文\n"
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 6}],
            source_text=source,
        )
        write_artifact(outdir, "ch01", "行 2", declared=(1, 6))
        result = check_coverage(manifest, outdir)
        self.assertTrue(result.ok)
        self.assertTrue(any("页码跳号" in w for r in result.reports for w in r.warnings))

    def test_no_page_marks_warns(self):
        source = "没有页码标记的文本\n" * 4
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 4}],
            source_text=source,
        )
        write_artifact(outdir, "ch01", "行 2", declared=(1, 4))
        result = check_coverage(manifest, outdir)
        self.assertTrue(result.ok)
        self.assertTrue(any("无页码标记" in w for r in result.reports for w in r.warnings))

    def test_batch_report_written(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900))
        report_path = outdir.parent / "批次报告.md"
        code = main(["--manifest", str(manifest), "--outdir", str(outdir),
                     "--report", str(report_path)])
        self.assertEqual(code, 0)
        self.assertTrue(report_path.exists())
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("# 摄取批次覆盖报告", content)
        self.assertIn("覆盖完整", content)

    def test_extension_triggers_boundary_review(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900), read_ranges="1-1000")
        result = check_coverage(manifest, outdir)
        self.assertFalse(result.ok)
        self.assertEqual(result.reports[0].status, "boundary_review")
        self.assertIn("BOUNDARY_REVIEW", " ".join(result.errors))

    def test_motta_style_boundary_regression(self):
        """莫塔批次回归：manifest 偏窄（1-1000），agent 读到真实正文延伸 1-1087。
        首轮 BOUNDARY_REVIEW（非 FAIL）→ 人工修订 line_end + coverage_revision → 重跑 PASS。"""
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 1000}]
        )
        write_artifact(outdir, "ch01", "行 1050", declared=(1, 1000), read_ranges="1-1087")
        first = check_coverage(manifest, outdir)
        self.assertEqual(first.reports[0].status, "boundary_review")
        # 人工修订：扩展 line_end 至实际章节末尾 1087，并记录 provenance
        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
        manifest_data["chapters"][0]["line_end"] = 1087
        manifest_data["chapters"][0]["coverage_revision"] = {
            "original": {"line_start": 1, "line_end": 1000},
            "revised": {"line_start": 1, "line_end": 1087},
            "reason": "OCR chapter body extended beyond estimated boundary",
            "evidence": {"next_chapter_starts_at": 1088},
            "revised_at": "2026-08-16",
            "approved_by": "human",
        }
        manifest.write_text(json.dumps(manifest_data, ensure_ascii=False), encoding="utf-8")
        write_artifact(outdir, "ch01", "行 1050", declared=(1, 1087), read_ranges="1-1087")
        second = check_coverage(manifest, outdir)
        self.assertTrue(second.ok)
        self.assertEqual(second.reports[0].status, "ok")

    def test_boundary_review_keeps_gap_info(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900), read_ranges="1-500, 700-900, 950-1000")
        result = check_coverage(manifest, outdir)
        self.assertEqual(result.reports[0].status, "boundary_review")
        self.assertIn("未读空洞", " ".join(result.errors))

    def test_main_exit_code_boundary_review(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 900}]
        )
        write_artifact(outdir, "ch01", "行 123", declared=(1, 900), read_ranges="1-1000")
        code = main(["--manifest", str(manifest), "--outdir", str(outdir)])
        self.assertEqual(code, 2)

    def test_coverage_revision_in_report(self):
        manifest, outdir = make_manifest(
            [{"id": "ch01", "title": "第一章", "line_start": 1, "line_end": 1087}]
        )
        write_artifact(outdir, "ch01", "行 1050", declared=(1, 1087), read_ranges="1-1087")
        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
        manifest_data["chapters"][0]["coverage_revision"] = {
            "original": {"line_start": 1, "line_end": 1000},
            "revised": {"line_start": 1, "line_end": 1087},
            "reason": "OCR chapter body extended beyond estimated boundary",
            "evidence": {"next_chapter_starts_at": 1088},
            "revised_at": "2026-08-16",
            "approved_by": "human",
        }
        manifest.write_text(json.dumps(manifest_data, ensure_ascii=False), encoding="utf-8")
        report_path = outdir.parent / "批次报告.md"
        main(["--manifest", str(manifest), "--outdir", str(outdir),
              "--report", str(report_path)])
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("边界修正记录：1-1000 → 1-1087", content)
        self.assertIn("原因：OCR chapter body extended beyond estimated boundary", content)
        self.assertIn("确认人：human", content)


if __name__ == "__main__":
    unittest.main()
