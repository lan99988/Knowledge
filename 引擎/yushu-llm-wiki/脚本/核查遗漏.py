#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
核查遗漏.py —— 信息遗漏核查（机械层）

用途：
    对 yushu-llm-wiki 知识库做"信息遗漏"的机械清点，产出结构化报告。
    覆盖两个维度：
      1) 准确性辅助：标记"无来源 wiki 页""断引""越树/重复文件"，让 AI 判断层聚焦逐条对照。
      2) 覆盖度辅助：源→Wiki 映射、欠摄取源、章节覆盖清单解析。

设计原则：
    - 自包含：不依赖项目内 wiki_core，自行解析 frontmatter 与 [[wikilink]]，可对任意库运行。
    - report-only：唯一写操作是产出报告文件（.md / .json），绝不修改知识库任何内容。
    - 与检查知识库.py 同标准：REQUIRED_FIELDS / ENUMS / type↔目录 / 断链 / 孤儿 判定一致。

用法：
    python 核查遗漏.py [--kb-root <知识库根>] [--wiki-root ...] [--ingest-cache ...]
                        [--out 报告.md] [--json]

普通 AI 使用说明见 skill 工作流/信息遗漏核查.md。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# 与 wiki_core.py 对齐的常量与解析工具（内联，保证可移植、标准一致）
# ---------------------------------------------------------------------------

PAGE_TYPE_DIRS = {
    "source": "01-来源",
    "concept": "02-概念",
    "entity": "03-实体",
    "framework": "04-框架",
    "method": "05-方法",
    "skill": "06-技能",
    "technology": "07-技术",
    "theory": "08-理论",
    "principle": "09-原则",
    "decision": "10-决策",
    "experience": "11-经验",
    "belief": "12-信念",
    "preference": "13-偏好",
    "idea": "14-想法",
    "question": "15-问题",
    "project": "16-项目",
    "synthesis": "17-综合",
    "topic": "18-主题",
    "person": "19-人物",
    "visual": "20-视觉",
}

REQUIRED_FIELDS = (
    "title", "type", "scope", "status", "language", "created", "modified",
    "confidence", "evidence_type", "domains", "tags", "aliases", "summary",
    "sources", "related", "visibility",
)

ENUMS = {
    "type": set(PAGE_TYPE_DIRS),
    "page_type": {"knowledge", "quick-reference", "navigation"},
    "scope": {"world", "personal", "project"},
    "status": {"draft", "active", "needs_review", "outdated", "disputed", "archived", "redirect"},
    "language": {"zh", "en", "bilingual"},
    "confidence": {"A", "B", "C", "D"},
    "evidence_type": {"primary", "secondary", "tertiary", "personal", "unknown"},
    "evidence_status": {"established", "supported", "limited", "conflicting", "unknown"},
    "visibility": {"private", "shareable"},
}

WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]")
FENCED_CODE_RE = re.compile(r"(?:```|~~~).*?(?:```|~~~)", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


def _looks_like_file(link: str) -> bool:
    """过滤掉文件型/路径型引用（图片嵌入、相对路径等），只保留页面型 wikilink。"""
    low = link.lower()
    return ("/" in link) or low.endswith(
        (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".pdf", ".md")
    )

# 知识库内应排除的目录（非 wiki 内容页）
EXCLUDED_DIRS = {
    "01-原始资料", "91-媒体", ".llm-wiki", "文档", "缓存",
    "Clippings", "__pycache__", "03-输出", ".workbuddy",
}

# 根目录系统文件（非内容页，越树扫描时跳过）
SYSTEM_ROOT_FILES = {
    "AGENTS.md", "README.md", "SOUL.md", "IDENTITY.md", "USER.md", "MEMORY.md",
}


class FrontmatterError(ValueError):
    pass


def _split_list(value: str) -> list[str]:
    items: list[str] = []
    current: list[str] = []
    quote_char: str | None = None
    for ch in value:
        if quote_char is not None:
            current.append(ch)
            if ch == quote_char:
                quote_char = None
        elif ch in {'"', "'"}:
            quote_char = ch
            current.append(ch)
        elif ch == ",":
            items.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        items.append("".join(current).strip())
    return items


def _parse_scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(item.strip()) for item in _split_list(inner)]
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if value.lower() in {"null", "none", "~"}:
        return None
    return value


def parse_frontmatter(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise FrontmatterError(f"{path}: 文件不是 UTF-8") from exc
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise FrontmatterError(f"{path}: 缺少前置元数据起始分隔符")
    try:
        end = next(idx for idx, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration as exc:
        raise FrontmatterError(f"{path}: 缺少前置元数据结束分隔符") from exc

    # 兼容 AIGC 水印块：某些文件以 `---\nAIGC:\n...\n---` 开头，真正的 frontmatter 在其后。
    # 若第一个块是水印块（含 AIGC:/ContentProducer:/ContentPropagator: 等键），跳过它继续找下一块。
    first_block = "\n".join(lines[1:end])
    if re.search(r"^(?:AIGC|ContentProducer|ContentPropagator|ProduceID|PropagateID|ReservedCode[12]):\s*", first_block, re.M):
        rest = lines[end + 1:]
        # 跳过水印块与真实 frontmatter 之间的空行
        while rest and not rest[0].strip():
            rest = rest[1:]
        if rest and rest[0].strip() == "---":
            try:
                end2 = next(idx for idx, line in enumerate(rest[1:], 1) if line.strip() == "---")
            except StopIteration:
                end2 = None
            if end2 is not None:
                # 重建 lines：['---'] + 真实 frontmatter 内容 + ['---']，end 指向新结尾
                lines = ["---"] + rest[1:end2] + ["---"]
                end = len(lines) - 1

    metadata: dict[str, Any] = {}
    for number, line in enumerate(lines[1:end], 2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in line:
            # 块列表风格（related: 后换行 - "[[..]]"）会让原生解析崩溃；这里容错记录
            raise FrontmatterError(f"{path}:{number}: 元数据行缺少冒号（疑似块列表 frontmatter）")
        key, value = line.split(":", 1)
        key = key.strip()
        if not key:
            raise FrontmatterError(f"{path}:{number}: 元数据字段名为空")
        metadata[key] = _parse_scalar(value)
    return metadata


def _as_tuple(value: Any) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(str(item) for item in value)
    if value in (None, ""):
        return ()
    return (str(value),)


def page_body(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for idx, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            return "\n".join(lines[idx + 1:])
    return text


def page_links(path: Path, metadata: dict[str, Any] | None = None) -> set[str]:
    text = FENCED_CODE_RE.sub("", page_body(path))
    text = INLINE_CODE_RE.sub("", text)
    links = {link.strip() for link in WIKILINK_RE.findall(text) if link.strip()}
    if metadata is None:
        try:
            metadata = parse_frontmatter(path)
        except FrontmatterError:
            metadata = {}
    for field in ("sources", "related"):
        for value in _as_tuple(metadata.get(field)):
            link = value.strip()
            match = WIKILINK_RE.fullmatch(link)
            if match:
                link = match.group(1).strip()
            if link:
                links.add(link)
    return links


# ---------------------------------------------------------------------------
# 扫描
# ---------------------------------------------------------------------------

def _safe_meta(path: Path) -> dict[str, Any]:
    try:
        return parse_frontmatter(path)
    except FrontmatterError as exc:
        return {"__parse_error__": str(exc)}


def _classify(kb_root: Path, wiki_root: Path, path: Path) -> str:
    rel = path.relative_to(kb_root)
    if wiki_root in path.parents or path == wiki_root:
        return "wiki"
    if rel.parts and rel.parts[0] == "01-来源":
        return "source_extra"
    if rel.parts and rel.parts[0] in EXCLUDED_DIRS:
        return "excluded"
    return "stray"


def scan(kb_root: Path, wiki_root: Path) -> dict[str, Any]:
    wiki_pages: list[dict[str, Any]] = []
    source_pages: list[dict[str, Any]] = []  # 含规范树内 + 越树 01-来源
    strays: list[dict[str, Any]] = []
    slug_locations: dict[str, list[str]] = {}

    for path in sorted(kb_root.rglob("*.md")):
        # 跳过任何以点开头的目录（.llm-wiki / .workbuddy 等）
        if any(part.startswith(".") for part in path.relative_to(kb_root).parts):
            continue
        kind = _classify(kb_root, wiki_root, path)
        if kind == "excluded":
            continue
        meta = _safe_meta(path)
        rec = {
            "path": path,
            "rel": path.relative_to(kb_root).as_posix(),
            "slug": path.stem,
            "title": str(meta.get("title", "")),
            "type": str(meta.get("type", "")),
            "status": str(meta.get("status", "")),
            "sources": _as_tuple(meta.get("sources")),
            "related": _as_tuple(meta.get("related")),
            "aliases": _as_tuple(meta.get("aliases")),
            "parse_error": meta.get("__parse_error__"),
        }
        slug_locations.setdefault(rec["slug"], []).append(rec["rel"])
        under_wiki = (wiki_root in path.parents) or (path == wiki_root)
        # 根目录系统文件（AGENTS.md 等）不算越树内容页
        if (not under_wiki) and (not rec["type"] == "source") and path.name in SYSTEM_ROOT_FILES:
            continue
        if rec["type"] == "source":
            rec["loc"] = "规范树" if under_wiki else "越树"
            source_pages.append(rec)
        elif under_wiki:
            wiki_pages.append(rec)
        else:  # 非 source 且不在 Wiki 树内 → 越树内容页
            strays.append(rec)

    return {
        "wiki_pages": wiki_pages,
        "source_pages": source_pages,
        "strays": strays,
        "slug_locations": slug_locations,
    }


# ---------------------------------------------------------------------------
# 分析
# ---------------------------------------------------------------------------

def build_valid_set(data: dict[str, Any]) -> set[str]:
    valid: set[str] = set()
    for rec in data["wiki_pages"] + data["source_pages"] + data["strays"]:
        if rec["slug"]:
            valid.add(rec["slug"])
        for alias in rec["aliases"]:
            if alias:
                valid.add(alias)
    return valid


def source_to_wiki_map(data: dict[str, Any]) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for rec in data["source_pages"]:
        mapping.setdefault(rec["slug"], [])
    for rec in data["wiki_pages"]:
        for src in rec["sources"]:
            link = src.strip()
            m = WIKILINK_RE.fullmatch(link)
            if m:
                link = m.group(1).strip()
            if link:
                mapping.setdefault(link, []).append(rec["rel"])
    return mapping


def parse_volumes(source_body: str) -> list[str]:
    """从源页正文解析『卷册清单』条目（若有）。"""
    lines = source_body.splitlines()
    in_section = False
    vols: list[str] = []
    for line in lines:
        s = line.strip()
        if s.startswith("##") and "卷册" in s:
            in_section = True
            continue
        if in_section:
            if s.startswith("##") or s.startswith("#"):
                break
            m = re.match(r"^\s*(?:\d+[.、]\s*|[-*]\s+)(.+)$", s)
            if m:
                vols.append(m.group(1).strip())
    return vols


def check_structure(wiki_pages: list[dict[str, Any]], wiki_root: Path,
                    all_pages: list[dict[str, Any]]) -> dict[str, Any]:
    errors: list[str] = []
    orphans_incoming: set[str] = set()
    for rec in all_pages:
        orphans_incoming.update(page_links(rec["path"]))
    for rec in wiki_pages:
        rel = rec["rel"]
        if rec["parse_error"]:
            errors.append(f"{rel}: frontmatter 解析失败 —— {rec['parse_error']}")
            continue
        meta = _safe_meta(rec["path"])
        for field in REQUIRED_FIELDS:
            if field not in meta:
                # 重定向页（status: redirect）豁免 summary：仅登记跳转目标，语义上无需摘要
                if field == "summary" and meta.get("status") == "redirect":
                    continue
                errors.append(f"{rel}: 缺少字段 {field}")
        for field, allowed in ENUMS.items():
            value = meta.get(field)
            if value is not None and value not in allowed:
                errors.append(f"{rel}: {field} 的值 {value!r} 无效")
        expected = PAGE_TYPE_DIRS.get(rec["type"])
        rel_wiki = rec["path"].relative_to(wiki_root).as_posix()
        if expected and rel_wiki.split("/")[0] != expected:
            errors.append(f"{rel}: type={rec['type']} 应位于 {expected}")
    orphans = sorted(r["slug"] for r in wiki_pages
                     if r["type"] != "source" and r["slug"] not in orphans_incoming)
    parse_failures = sum(1 for r in wiki_pages if r.get("parse_error"))
    return {"errors": errors, "orphans": orphans, "parse_failures": parse_failures}


def parse_coverage_manifests(ingest_cache: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if not ingest_cache.exists():
        return results
    for manifest in sorted(ingest_cache.rglob("覆盖清单.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            results.append({"file": manifest.as_posix(), "error": str(exc)})
            continue
        chapters = data.get("chapters", [])
        non_full = [c for c in chapters if c.get("mode") != "full"]
        results.append({
            "file": manifest.as_posix(),
            "source": data.get("source", ""),
            "hash": data.get("hash", ""),
            "text_path": data.get("path", ""),
            "total_chapters": len(chapters),
            "non_full_chapters": [
                {"id": c.get("id"), "title": c.get("title"), "mode": c.get("mode")}
                for c in non_full
            ],
            "chapter_titles": [c.get("title") for c in chapters],
        })
    return results


# ---------------------------------------------------------------------------
# 报告生成
# ---------------------------------------------------------------------------

def gen_report(kb_root: Path, wiki_root: Path, data: dict[str, Any],
               manifests: list[dict[str, Any]]) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    wiki_pages = data["wiki_pages"]
    source_pages = data["source_pages"]
    strays = data["strays"]
    slug_locations = data["slug_locations"]

    valid = build_valid_set(data)
    mapping = source_to_wiki_map(data)
    all_pages = wiki_pages + source_pages + strays
    struct = check_structure(wiki_pages, wiki_root, all_pages)

    lines: list[str] = []
    lines.append("# 信息遗漏核查报告（机械层）")
    lines.append("")
    lines.append(f"- 生成时间：{now}")
    lines.append(f"- 知识库根：{kb_root}")
    lines.append(f"- Wiki 根：{wiki_root}")
    lines.append(f"- 模式：report-only（未改动知识库任何文件）")
    lines.append("")
    lines.append("> 本报告由 `核查遗漏.py` 产出，覆盖『准确性辅助』与『覆盖度辅助』两个维度。"
                 "准确性逐条对照与全书覆盖判断由 AI 按 SOP（工作流/信息遗漏核查.md）在阶段 2–3 完成。")
    lines.append("")

    # 0. 概览
    lines.append("## 0. 概览")
    lines.append("")
    dup_slugs = {s: locs for s, locs in slug_locations.items() if len(locs) > 1}
    lines.append(f"- 规范 wiki 页：**{len(wiki_pages)}**")
    lines.append(f"- 源页（合并规范树 + 越树 01-来源）：**{len(source_pages)}**")
    lines.append(f"- 越树/重复内容页：**{len(strays)}**")
    lines.append(f"- 重复 slug（同 slug 出现在多处）：**{len(dup_slugs)}**")
    lines.append(f"- 有章节覆盖清单的源：**{len(manifests)}**")
    lines.append(f"- 结构错误（缺字段/枚举/目录错）：**{len(struct['errors'])}**")
    lines.append(f"- 孤儿页：**{len(struct['orphans'])}**")
    lines.append("")

    # 1. 源 → Wiki 映射与欠摄取
    lines.append("## 1. 源 → Wiki 映射与欠摄取")
    lines.append("")
    lines.append("| 源 slug | 位置 | 摄取方式/备注 | 卷册数 | 引用它的 wiki 页数 | 状态 |")
    lines.append("|---|---|---|---|---|---|")
    under_ingested: list[str] = []
    for rec in sorted(source_pages, key=lambda r: r["slug"]):
        body = page_body(rec["path"])
        vols = parse_volumes(body)
        citing = mapping.get(rec["slug"], [])
        loc = rec.get("loc", "规范树")
        ingest_note = ""
        m = re.search(r"摄取方式[：:]\s*(.+)", body)
        if m:
            ingest_note = m.group(1).strip()[:40]
        status = "OK"
        if len(citing) == 0:
            status = "⚠ 欠摄取(0 引用)"
            under_ingested.append(rec["slug"])
        lines.append(
            f"| {rec['slug']} | {loc} | {ingest_note} | {len(vols)} | {len(citing)} | {status} |"
        )
    lines.append("")
    if under_ingested:
        lines.append("**欠摄取源（无任何 wiki 页引用，疑似整源漏摄取）：**")
        for s in under_ingested:
            lines.append(f"- {s}")
        lines.append("")

    # 2. 无来源 wiki 页
    lines.append("## 2. 无来源 wiki 页（无法溯源）")
    lines.append("")
    no_source = [r for r in wiki_pages if not r["sources"] and "/01-来源/" not in r["rel"]]
    lines.append(f"共 **{len(no_source)}** 个 wiki 页 `sources` 为空：")
    for r in sorted(no_source, key=lambda x: x["rel"]):
        lines.append(f"- {r['rel']} （type={r['type']}）")
    lines.append("")

    # 3. 断引
    lines.append("## 3. 断引（引用不存在的 slug）")
    lines.append("")
    broken: list[tuple[str, list[str]]] = []
    for rec in wiki_pages + source_pages + strays:
        links = page_links(rec["path"])
        missing = sorted(l for l in links if l not in valid and not _looks_like_file(l))
        if missing:
            broken.append((rec["rel"], missing))
    if broken:
        lines.append(f"共 **{len(broken)}** 个文件存在断引：")
        for rel, missing in broken:
            lines.append(f"- `{rel}` → 缺失：{', '.join(missing)}")
    else:
        lines.append("未发现断引。")
    lines.append("")

    # 4. 章节覆盖清单解析
    lines.append("## 4. 章节覆盖清单解析")
    lines.append("")
    if manifests:
        lines.append(f"全库共发现 **{len(manifests)}** 个覆盖清单：")
        for mf in manifests:
            if "error" in mf:
                lines.append(f"- `{mf['file']}`：解析失败 {mf['error']}")
                continue
            flag = "✅ 全章 full" if not mf["non_full_chapters"] else \
                   f"⚠ 非 full 章节 {len(mf['non_full_chapters'])} 个"
            lines.append(f"- **{mf['source']}**（hash `{mf['hash'][:12]}…`）")
            lines.append(f"  - 章节数：**{mf['total_chapters']}** ｜ {flag}")
            lines.append(f"  - 文字基线路径：`{mf['text_path']}`")
            if mf["non_full_chapters"]:
                for c in mf["non_full_chapters"]:
                    lines.append(f"    - {c['id']} {c['title']} → mode={c['mode']}")
    else:
        lines.append("未发现任何 `覆盖清单.json`。所有源的章节级覆盖需由 AI 在阶段 3 "
                     "依据源页『卷册清单』/『[[卷导航]]』与引用页数人工判定。")
    lines.append("")

    # 5. 越树 / 重复
    lines.append("## 5. 越树 / 重复文件（每一份文件都要入账）")
    lines.append("")
    if strays:
        lines.append(f"发现 **{len(strays)}** 个位于 Wiki 树之外的内容页：")
        for r in sorted(strays, key=lambda x: x["rel"]):
            dup = "🔁 与规范树同 slug 重复" if len(slug_locations.get(r["slug"], [])) > 1 else "⚠ 规范树无对应"
            lines.append(f"- `{r['rel']}` （slug={r['slug']}，{dup}）")
    else:
        lines.append("未发现越树内容页。")
    if dup_slugs:
        lines.append("")
        lines.append("**重复 slug 明细：**")
        for s, locs in sorted(dup_slugs.items()):
            lines.append(f"- `{s}` → {', '.join(locs)}")
    lines.append("")

    # 6. 结构完整性
    lines.append("## 6. 结构完整性（规范 wiki 页）")
    lines.append("")
    if struct["errors"]:
        pf = struct.get("parse_failures", 0)
        fe = len(struct["errors"]) - pf
        lines.append(f"共 **{len(struct['errors'])}** 条结构问题"
                     f"（其中 frontmatter 解析失败 {pf} 条，缺字段/枚举/目录错 {fe} 条；样例前 30 条）：")
        for e in struct["errors"][:30]:
            lines.append(f"- {e}")
        if len(struct["errors"]) > 30:
            lines.append(f"- …（其余 {len(struct['errors']) - 30} 条略）")
    else:
        lines.append("规范 wiki 页无结构错误。")
    lines.append("")
    if struct["orphans"]:
        lines.append(f"孤儿页（无入链，非 source）：{len(struct['orphans'])} 个")
        for o in struct["orphans"][:30]:
            lines.append(f"- {o}")
    else:
        lines.append("无孤儿页。")
    lines.append("")

    # 7. AI 判断层指引
    lines.append("## 7. 待 AI 准确性核查指引")
    lines.append("")
    lines.append("以下源已有结构化文字基线（覆盖清单），可优先做逐条对照准确性核查：")
    for mf in manifests:
        if "source" in mf:
            lines.append(f"- {mf['source']}（章节 {mf['total_chapters']} 全，mode=full）")
    lines.append("")
    lines.append("其余源（无覆盖清单）按 SOP 阶段 2–3：用源页 `来源文件哈希` / `卷册清单` "
                 "在 `01-原始资料` 或 `全书文字版` 定位文字基线后逐条对照；"
                 "图片源无可读文本者标记「需 OCR / 人审」，不得臆造。")
    lines.append("")
    lines.append("---")
    lines.append("*report-only 产物，仅供人工/AI 复核，不构成对知识库的修改。*")

    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="信息遗漏核查（机械层，report-only）")
    parser.add_argument("--kb-root", type=Path, default=Path.cwd(),
                        help="知识库根目录（默认当前工作目录）")
    parser.add_argument("--wiki-root", type=Path, default=None,
                        help="Wiki 树根（默认 <kb-root>\\02-知识图谱）")
    parser.add_argument("--ingest-cache", type=Path, default=None,
                        help="长文摄取分析缓存（默认 <kb-root>\\.llm-wiki\\缓存\\摄取分析）")
    parser.add_argument("--out", type=Path, default=None,
                        help="报告输出路径（默认 <kb-root>\\文档\\信息遗漏核查报告.md）")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="同时输出 .json 报告")
    args = parser.parse_args()

    kb_root = args.kb_root.resolve()
    wiki_root = (args.wiki_root or (kb_root / "02-知识图谱")).resolve()
    ingest_cache = (args.ingest_cache or (kb_root / ".llm-wiki" / "缓存" / "摄取分析")).resolve()
    out_path = (args.out or (kb_root / "文档" / "信息遗漏核查报告.md")).resolve()

    if not wiki_root.exists():
        print(f"[错误] Wiki 根不存在：{wiki_root}", file=sys.stderr)
        return 2

    print(f"[扫描] kb-root={kb_root}")
    print(f"[扫描] wiki-root={wiki_root}")
    data = scan(kb_root, wiki_root)
    manifests = parse_coverage_manifests(ingest_cache)

    report = gen_report(kb_root, wiki_root, data, manifests)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(f"[报告] 已写入 {out_path}")

    if args.as_json:
        json_path = out_path.with_suffix(".json")
        payload = {
            "kb_root": str(kb_root),
            "wiki_root": str(wiki_root),
            "counts": {
                "wiki_pages": len(data["wiki_pages"]),
                "source_pages": len(data["source_pages"]),
                "strays": len(data["strays"]),
                "manifests": len(manifests),
            },
            "manifests": manifests,
            "strays": [r["rel"] for r in data["strays"]],
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[报告] 已写入 {json_path}")

    print(f"[完成] wiki 页 {len(data['wiki_pages'])} / 源页 {len(data['source_pages'])} "
          f"/ 越树 {len(data['strays'])} / 覆盖清单 {len(manifests)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
