from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

TEXT_EXTS = {".md", ".txt", ".html", ".htm", ".markdown"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".bmp"}
SKIP_PREFIXES = ("图片命名",)

CAPTION_RE = re.compile(
    r"^\s*(?:figure|fig\.?|图)\s*(\d+(?:[.\-]\d+)?)[.:，、:：]?\s*(.*)$", re.I | re.M
)
PAGE_RE = re.compile(r"^\s*(?:page|p\.?|第)\s*(\d+)\s*(?:页)?\s*$", re.I | re.M)
HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s+.+|第\s*[0-9一二三四五六七八九十百]+\s*[章节部]|chapter\s+\d+)",
    re.I | re.M,
)
FILENAME_FIG_RE = re.compile(r"(?:fig|figure|图)[._\-]?(\d+)(?:[._\-](\d+))?", re.I)
FILENAME_PAGE_RE = re.compile(r"(?:p|page|页)[._\-]?(\d+)", re.I)
PLACEHOLDER_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)|\[(?:img|image|图片)[._\- ]*(\d+)\]", re.I)

CONTEXT_RADIUS = 3
CONTEXT_MAX = 400


@dataclass
class TextUnit:
    source: str
    line_no: int
    kind: str  # caption | page | content
    fig_no: str | None = None
    page: str | None = None
    text: str = ""


def _normalize_fig(value: str) -> str:
    return re.sub(r"[._\-]+", ".", value.strip().lower()).rstrip(".")


def _classify_line(line: str) -> tuple[str, str | None, str | None, str]:
    match = CAPTION_RE.match(line)
    if match:
        return "caption", _normalize_fig(match.group(1)), None, match.group(2).strip()
    match = PAGE_RE.match(line)
    if match:
        return "page", None, match.group(1), line.strip()
    return "content", None, None, line.strip()


def parse_text_file(path: Path, rel: str) -> tuple[list[TextUnit], list[tuple[int, str]]]:
    units: list[TextUnit] = []
    headings: list[tuple[int, str]] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return units, headings
    for index, raw in enumerate(text.splitlines(), start=1):
        kind, fig, page, clean = _classify_line(raw)
        units.append(TextUnit(source=rel, line_no=index, kind=kind, fig_no=fig, page=page, text=clean))
        if kind == "content" and HEADING_RE.match(raw):
            headings.append((index, clean))
    return units, headings


def collect_files(folder: Path) -> tuple[list[Path], list[Path]]:
    texts: list[Path] = []
    images: list[Path] = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith(SKIP_PREFIXES):
            continue
        if path.suffix.lower() in TEXT_EXTS:
            texts.append(path)
        elif path.suffix.lower() in IMAGE_EXTS:
            images.append(path)
    return texts, images


def _fig_from_filename(name: str) -> str | None:
    match = FILENAME_FIG_RE.search(name)
    if not match:
        return None
    if match.group(2):
        return _normalize_fig(f"{match.group(1)}.{match.group(2)}")
    return _normalize_fig(match.group(1))


def _page_from_filename(name: str) -> str | None:
    match = FILENAME_PAGE_RE.search(name)
    return match.group(1) if match else None


def _build_context(
    corpus: list[TextUnit],
    lines_by_file: dict[str, list[str]],
    headings_by_file: dict[str, list[tuple[int, str]]],
    source: str,
    line_no: int,
) -> dict:
    chapter = ""
    for heading_line, heading_text in headings_by_file.get(source, []):
        if heading_line <= line_no:
            chapter = heading_text
        else:
            break
    page = ""
    for unit in corpus:
        if unit.source == source and unit.kind == "page" and unit.line_no <= line_no:
            page = unit.page or page
    lines = lines_by_file.get(source, [])
    index = line_no - 1
    before_lines = lines[max(0, index - CONTEXT_RADIUS): index]
    after_lines = lines[index: index + 1 + CONTEXT_RADIUS]
    before = "\n".join(before_lines).strip()[-CONTEXT_MAX:]
    after = "\n".join(after_lines).strip()[:CONTEXT_MAX]
    caption = ""
    for unit in corpus:
        if unit.source == source and unit.kind == "caption" and unit.line_no == line_no:
            caption = unit.text
            break
    return {"chapter": chapter, "page": page, "caption": caption, "before": before, "after": after}


def _find_filename_reference(stem: str, name: str, corpus: list[TextUnit]) -> tuple[str, int] | None:
    for unit in corpus:
        if unit.kind != "content":
            continue
        if name in unit.text or stem in unit.text:
            return unit.source, unit.line_no
        placeholder = PLACEHOLDER_RE.search(unit.text)
        if placeholder and (placeholder.group(1) or placeholder.group(2)):
            token = placeholder.group(1) or placeholder.group(2)
            if token.lower() in (name.lower(), stem.lower()):
                return unit.source, unit.line_no
    return None


def analyze(folder: Path | str) -> dict:
    folder = Path(folder)
    texts, images = collect_files(folder)
    corpus: list[TextUnit] = []
    lines_by_file: dict[str, list[str]] = {}
    headings_by_file: dict[str, list[tuple[int, str]]] = {}
    fig_index: dict[str, list[tuple[str, int]]] = {}

    for text_file in texts:
        rel = text_file.relative_to(folder).as_posix()
        units, headings = parse_text_file(text_file, rel)
        headings_by_file[rel] = headings
        try:
            lines_by_file[rel] = text_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines_by_file[rel] = []
        for unit in units:
            corpus.append(unit)
            if unit.kind == "caption" and unit.fig_no:
                fig_index.setdefault(unit.fig_no, []).append((unit.source, unit.line_no))

    caption_queue = [unit for unit in corpus if unit.kind == "caption"]
    used_captions: set[int] = set()
    entries: list[dict] = []

    def _entry(name: str, ext: str, method: str, confidence: str, context: dict) -> dict:
        return {
            "original": name,
            "ext": ext,
            "match_method": method,
            "confidence": confidence,
            "chapter": context.get("chapter", ""),
            "page": context.get("page", ""),
            "caption": context.get("caption", ""),
            "before": context.get("before", ""),
            "after": context.get("after", ""),
            "proposed_name": "",
            "defer": False,
        }

    for image in images:
        rel = image.relative_to(folder).as_posix()
        name = image.name
        ext = image.suffix
        fig = _fig_from_filename(name)
        stem = image.stem

        if fig and fig in fig_index:
            for source, line_no in fig_index[fig]:
                unit_id = id(next((u for u in corpus if u.source == source and u.line_no == line_no), None))
                if unit_id in used_captions:
                    continue
                used_captions.add(unit_id)
                context = _build_context(corpus, lines_by_file, headings_by_file, source, line_no)
                confidence = "high" if context["caption"] else "medium"
                entries.append(_entry(rel, ext, "caption_by_figno", confidence, context))
                break
            else:
                entries.append(_entry(rel, ext, "none", "none", {}))
            continue

        hit = _find_filename_reference(stem, name, corpus)
        if hit:
            source, line_no = hit
            context = _build_context(corpus, lines_by_file, headings_by_file, source, line_no)
            entries.append(_entry(rel, ext, "filename_reference", "medium", context))
            continue

        while caption_queue and id(caption_queue[0]) in used_captions:
            caption_queue.pop(0)
        if caption_queue:
            unit = caption_queue.pop(0)
            used_captions.add(id(unit))
            context = _build_context(corpus, lines_by_file, headings_by_file, unit.source, unit.line_no)
            entries.append(_entry(rel, ext, "order_guess", "low", context))
        else:
            entries.append(_entry(rel, ext, "none", "none", {}))

    return {
        "folder": str(folder),
        "generated": datetime.now(timezone.utc).isoformat(),
        "entries": entries,
    }


def _sanitize_stem(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip().strip(".")
    return cleaned[:120]


def _unique_target(directory: Path, stem: str, ext: str) -> Path:
    candidate = directory / f"{stem}{ext}"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{stem}-{counter}{ext}"
        counter += 1
    return candidate


def apply_plan(folder: Path | str, plan: dict, defer_dir: str = "图片待判定") -> dict:
    folder = Path(folder)
    defer_path = folder / defer_dir
    rows: list[dict] = []
    renamed = 0
    deferred = 0
    skipped = 0

    for entry in plan.get("entries", []):
        original = entry.get("original", "")
        source = folder / original
        if not source.exists():
            rows.append({"original": original, "new_name": "-", "status": "跳过（文件不存在）", "basis": ""})
            skipped += 1
            continue
        if entry.get("defer") or not entry.get("proposed_name"):
            defer_path.mkdir(parents=True, exist_ok=True)
            target = _unique_target(defer_path, Path(original).stem, entry.get("ext") or source.suffix)
            os.replace(source, target)
            rows.append({
                "original": original,
                "new_name": target.name,
                "status": "待判定",
                "basis": "无文本依据，移入待判定目录，由用户决定是否调用视觉模型",
            })
            deferred += 1
            continue
        stem = _sanitize_stem(entry["proposed_name"])
        target = _unique_target(source.parent, stem, entry.get("ext") or source.suffix)
        os.replace(source, target)
        basis_parts = []
        if entry.get("chapter"):
            basis_parts.append(entry["chapter"])
        if entry.get("page"):
            basis_parts.append(f"p{entry['page']}")
        if entry.get("caption"):
            basis_parts.append(entry["caption"])
        basis_parts.append(entry.get("match_method", ""))
        rows.append({
            "original": original,
            "new_name": target.name,
            "status": "已命名",
            "basis": " | ".join(part for part in basis_parts if part),
        })
        renamed += 1

    lines = [
        "# 图片命名记录",
        "",
        f"- 生成时间：{datetime.now(timezone.utc).isoformat()}",
        f"- 来源文件夹：{folder}",
        "",
        "| 原文件名 | 新文件名 | 状态 | 依据 |",
        "|---|---|---|---|",
    ]
    for row in rows:
        lines.append(f"| {row['original']} | {row['new_name']} | {row['status']} | {row['basis']} |")
    log_path = folder / "图片命名记录.md"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "renamed": renamed,
        "deferred": deferred,
        "skipped": skipped,
        "log": str(log_path),
    }


def _main() -> int:
    parser = argparse.ArgumentParser(description="依据文本上下文命名图片（书籍/资料文件夹）")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--analyze", action="store_true", help="仅分析：抽取上下文并生成命名计划 JSON")
    parser.add_argument("--apply", action="store_true", help="执行：按计划重命名，未命名的移入待判定目录")
    parser.add_argument("--out", type=Path, default=None, help="计划 JSON 输出路径（默认 <folder>/图片命名计划.json）")
    parser.add_argument("--plan", type=Path, default=None, help="计划 JSON 输入路径（--apply 用）")
    parser.add_argument("--defer-dir", default="图片待判定", help="待判定图片目录名（默认 图片待判定）")
    args = parser.parse_args()

    if args.analyze == args.apply:
        parser.error("必须且只能指定 --analyze 或 --apply 之一")
    if args.analyze:
        plan = analyze(args.folder)
        out = args.out or (args.folder / "图片命名计划.json")
        out.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"分析完成：图片 {len(plan['entries'])} 张，计划写入 {out}")
        for entry in plan["entries"]:
            flag = "defer" if entry["confidence"] == "none" else entry["confidence"]
            print(f"  [{flag:6}] {entry['original']} -> 方法={entry['match_method']} 章节={entry['chapter']} 页码={entry['page']} caption={entry['caption'][:40]}")
        return 0
    if args.apply:
        plan_path = args.plan or (args.folder / "图片命名计划.json")
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        result = apply_plan(args.folder, plan, args.defer_dir)
        print(
            f"执行完成：已命名 {result['renamed']}，待判定 {result['deferred']}，跳过 {result['skipped']}，日志 {result['log']}"
        )
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
