from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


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
    "title",
    "type",
    "scope",
    "status",
    "language",
    "created",
    "modified",
    "confidence",
    "evidence_type",
    "domains",
    "tags",
    "aliases",
    "summary",
    "sources",
    "related",
    "visibility",
)

ENUMS = {
    "type": set(PAGE_TYPE_DIRS),
    "page_type": {"knowledge", "quick-reference", "navigation"},
    "scope": {"world", "personal", "project"},
    "status": {"draft", "active", "needs_review", "outdated", "disputed", "archived"},
    "language": {"zh", "en", "bilingual"},
    "confidence": {"A", "B", "C", "D"},
    "evidence_type": {"primary", "secondary", "tertiary", "personal", "unknown"},
    "evidence_status": {"established", "supported", "limited", "conflicting", "unknown"},
    "visibility": {"private", "shareable"},
}

# ─────────────────────────────────────────────────────────────────────────
# 模块 / 命名空间注册表
# 知识库可能包含多个相互独立的一级模块（如医学领域模块、其它业务模块、原始资料）。
# 每个模块声明：唯一 id、顶级目录 root、所用 schema、命名空间类别 namespace_kind、
# 以及是否套用医学域的「type 必须位于 PAGE_TYPE_DIRS 对应目录」位置规则。
# namespace_kind:
#   - "wiki"：经过 schema 编译的知识层，执行 Wiki Page schema 校验。
#   - "raw" ：原始资料（source of truth），不执行 Wiki Page schema 校验，
#             仅做文件完整性 + 哈希等 RAW 级检查。
# 新增模块只需在此登记一条，禁止在代码里写 `if path.startswith("21-...")` 特例。
# ─────────────────────────────────────────────────────────────────────────
MODULE_REGISTRY = {
    "medical_knowledge": {
        "root": "02-知识图谱",
        "schema": "medical",
        "namespace_kind": "wiki",
        "medical_position_rule": True,   # 医学域：type ↔ 目录 强耦合
    },
    # 需要记录类型强制的自建模块（如要求 person 页必须声明 record_type）可在
    # 登记时追加 "record_required_types" 与 "record_type_enum"，
    # 校验逻辑见 validate_page（模块级必填字段）。
    "raw": {
        "root": "01-原始资料",
        "schema": "raw",
        "namespace_kind": "raw",         # 原始资料：source of truth，不执行 Wiki Page schema
        "medical_position_rule": False,
    },
}


def module_for_path(wiki_root: Path | str, relative_path: str) -> dict | None:
    """根据 wiki_root + 页面相对路径推断页面所属模块配置。

    无论以整个知识库还是以某个已登记模块的根目录
    （例如 `<kb-root>\02-知识图谱` 或其它模块目录）作为 wiki_root 运行检查器，
    只要路径中（含 root 自身）出现某个已注册模块的 root 目录名，即归该模块。
    未命中任何模块时返回 None，按医学域默认处理（套用位置规则），
    以兼容根目录下的散落页面等历史行为。
    """
    root_parts = Path(wiki_root).resolve().parts
    rel_parts = Path(relative_path).parts
    all_parts = root_parts + rel_parts
    for cfg in MODULE_REGISTRY.values():
        if cfg["root"] in all_parts:
            return cfg
    return None


WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]")
FENCED_CODE_RE = re.compile(r"(?:```|~~~).*?(?:```|~~~)", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
CLAIM_HEAD_RE = re.compile(r"^\s*[-*]\s*\*\*主张\*\*", re.MULTILINE)
QUANT_DOMAINS = {"medicine", "nutrition", "exercise-science", "public-health"}
SLOT_PAGE_TYPES = {"concept", "entity", "method", "framework", "technology", "theory", "principle", "skill", "synthesis"}


class FrontmatterError(ValueError):
    pass


@dataclass(frozen=True)
class KnowledgePaths:
    base: Path
    raw: Path
    wiki: Path
    output: Path
    clippings: Path
    metadata: Path


@dataclass(frozen=True)
class PageRecord:
    path: Path
    relative_path: str
    slug: str
    title: str
    page_type: str
    scope: str
    status: str
    language: str
    confidence: str
    domains: tuple[str, ...]
    tags: tuple[str, ...]
    aliases: tuple[str, ...]
    summary: str
    modified: str
    is_raw: bool = False


def default_paths(base: Path | str) -> KnowledgePaths:
    base_path = Path(base)
    raw = base_path / "01-原始资料"
    wiki = base_path / "02-知识图谱"
    return KnowledgePaths(
        base=base_path,
        raw=raw,
        wiki=wiki,
        output=base_path / "03-输出",
        clippings=raw / "00-收件箱" / "网页剪藏",
        metadata=wiki / ".llm-wiki",
    )


def _split_list(value: str) -> list[str]:
    """按逗号拆分列表，但尊重引号内的逗号（如 slug 含逗号的 wikilink）。"""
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
        end = next(index for index, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration as exc:
        raise FrontmatterError(f"{path}: 缺少前置元数据结束分隔符") from exc

    metadata: dict[str, Any] = {}
    for number, line in enumerate(lines[1:end], 2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in line:
            raise FrontmatterError(f"{path}:{number}: 元数据行缺少冒号")
        key, value = line.split(":", 1)
        key = key.strip()
        if not key:
            raise FrontmatterError(f"{path}:{number}: 元数据字段名为空")
        metadata[key] = _parse_scalar(value)
    return metadata


def parse_frontmatter_safe(path: Path) -> dict[str, Any]:
    """同 parse_frontmatter，但 frontmatter 缺失/损坏时返回空 dict 而非抛错。"""
    try:
        return parse_frontmatter(path)
    except FrontmatterError:
        return {}


def page_body(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for index, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            return "\n".join(lines[index + 1 :])
    return text


def page_links(path: Path) -> set[str]:
    text = FENCED_CODE_RE.sub("", page_body(path))
    text = INLINE_CODE_RE.sub("", text)
    links = {link.strip() for link in WIKILINK_RE.findall(text) if link.strip()}
    metadata = parse_frontmatter_safe(path)
    for field in ("sources", "related"):
        for value in _as_tuple(metadata.get(field)):
            link = value.strip()
            match = WIKILINK_RE.fullmatch(link)
            if match:
                link = match.group(1).strip()
            if link:
                links.add(link)
    return links


def _as_tuple(value: Any) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(str(item) for item in value)
    if value in (None, ""):
        return ()
    return (str(value),)


def collect_pages(wiki_root: Path | str) -> list[PageRecord]:
    root = Path(wiki_root)
    pages: list[PageRecord] = []
    for path in sorted(root.rglob("*.md")):
        relative = path.relative_to(root)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if relative.parts and relative.parts[0] == "91-媒体":
            continue
        module = module_for_path(root, relative.as_posix())
        is_raw = bool(module and module.get("namespace_kind") == "raw")
        if is_raw:
            # RAW 命名空间：source of truth，不执行 Wiki Page schema 解析/校验。
            pages.append(
                PageRecord(
                    path=path,
                    relative_path=relative.as_posix(),
                    slug=path.stem,
                    title="",
                    page_type="",
                    scope="",
                    status="",
                    language="",
                    confidence="",
                    domains=(),
                    tags=(),
                    aliases=(),
                    summary="",
                    modified="",
                    is_raw=True,
                )
            )
            continue
        metadata = parse_frontmatter_safe(path)
        pages.append(
            PageRecord(
                path=path,
                relative_path=relative.as_posix(),
                slug=path.stem,
                title=str(metadata.get("title", "")),
                page_type=str(metadata.get("type", "")),
                scope=str(metadata.get("scope", "")),
                status=str(metadata.get("status", "")),
                language=str(metadata.get("language", "")),
                confidence=str(metadata.get("confidence", "")),
                domains=_as_tuple(metadata.get("domains")),
                tags=_as_tuple(metadata.get("tags")),
                aliases=_as_tuple(metadata.get("aliases")),
                summary=str(metadata.get("summary", "")),
                modified=str(metadata.get("modified", "")),
                is_raw=False,
            )
        )
    return pages


def validate_page(
    page: PageRecord, wiki_root: Path | str | None = None
) -> tuple[list[str], list[str]]:
    """校验单页。返回 (errors, skipped)。

    errors：阻断级错误（缺字段、枚举非法、医学域位置规则违例、模块必填字段缺失）。
    skipped：因命名空间不适用而被跳过的检查（不计入失败，仅作透明呈现）。

    RAW 命名空间由 check_wiki 路由到 validate_raw_page，此处直接放行。
    """
    if page.is_raw:
        return [], []

    errors: list[str] = []
    skipped: list[str] = []
    try:
        metadata = parse_frontmatter(page.path)
    except FrontmatterError as exc:
        return [f"{page.relative_path}: 缺少前置元数据（{exc}）"], []

    module = module_for_path(wiki_root, page.relative_path) if wiki_root is not None else None

    for field in REQUIRED_FIELDS:
        if field not in metadata:
            errors.append(f"{page.relative_path}: 缺少字段 {field}")
    for field, allowed in ENUMS.items():
        value = metadata.get(field)
        if value is not None and value not in allowed:
            errors.append(f"{page.relative_path}: {field} 的值 {value!r} 无效")

    # 模块级必填字段（若模块登记了 record_required_types，对应页面类型必须声明 record_type）
    if module is not None:
        req_types = module.get("record_required_types") or []
        if page.page_type in req_types:
            rt = metadata.get("record_type")
            if rt is None:
                errors.append(
                    f"{page.relative_path}: 缺少字段 record_type"
                    f"（{page.page_type} 页在该模块中必须声明记录类型）"
                )
            elif rt not in module.get("record_type_enum", set()):
                errors.append(f"{page.relative_path}: record_type 的值 {rt!r} 不在模块枚举内")

    expected_dir = PAGE_TYPE_DIRS.get(page.page_type)
    if expected_dir:
        top = Path(page.relative_path).parts[0] if Path(page.relative_path).parts else ""
        if top != expected_dir:
            # 医学域「type ↔ 目录」位置规则：仅在页面属于套用该规则的命名空间时生效。
            applies = module is None or module.get("medical_position_rule", True)
            if applies:
                errors.append(f"{page.relative_path}: type={page.page_type} 应位于 {expected_dir}")
            else:
                schema = module["schema"] if module else "unknown"
                skipped.append(
                    f"{page.relative_path}: type={page.page_type} 位置规则不适用"
                    f"（命名空间 {schema} 不套用医学域位置规则，已跳过）"
                )
    return errors, skipped


def validate_raw_page(page: PageRecord) -> list[str]:
    """RAW 命名空间校验：仅文件完整性 + 哈希，不执行 Wiki Page schema。"""
    try:
        digest = hash_file(page.path)
        size = page.path.stat().st_size
    except OSError as exc:
        return [f"{page.relative_path}: RAW 文件完整性失败：{exc}"]
    return [
        f"{page.relative_path}: RAW 命名空间，跳过 Wiki Page schema 校验"
        f"（仅文件完整性：{size} 字节，sha256:{digest[:12]}…）"
    ]


def find_broken_links(wiki_root: Path | str) -> dict[str, list[str]]:
    pages = collect_pages(wiki_root)
    valid: set[str] = set()
    for page in pages:
        if page.is_raw:
            continue
        valid.add(page.slug)
        valid.update(alias for alias in page.aliases if alias)
    broken: dict[str, list[str]] = {}
    for page in pages:
        if page.is_raw:
            continue
        missing = sorted(link for link in page_links(page.path) if link not in valid)
        if missing:
            broken[page.slug] = missing
    return broken


def find_orphans(wiki_root: Path | str) -> list[str]:
    pages = collect_pages(wiki_root)
    incoming: set[str] = set()
    for page in pages:
        if page.is_raw:
            continue
        incoming.update(page_links(page.path))
    return sorted(
        page.slug
        for page in pages
        if not page.is_raw and page.page_type != "source" and page.slug not in incoming
    )


def hash_file(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_source(source_path: Path | str, metadata_root: Path | str) -> Path:
    source = Path(source_path)
    metadata = Path(metadata_root)
    digest = hash_file(source)
    destination = metadata / "缓存" / "来源快照" / digest / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)

    if destination.exists():
        if hash_file(destination) != digest:
            raise ValueError(f"来源快照损坏: {destination}")
        return destination

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{source.name}.", dir=destination.parent
    )
    try:
        with source.open("rb") as source_handle, os.fdopen(descriptor, "wb") as target_handle:
            shutil.copyfileobj(source_handle, target_handle, length=1024 * 1024)
        if hash_file(temporary_name) != digest or hash_file(source) != digest:
            raise RuntimeError(f"来源在创建快照期间发生变化: {source}")
        os.replace(temporary_name, destination)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    return destination


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def _table_value(items: Iterable[str]) -> str:
    return ", ".join(items) or "-"


def _content_fingerprint(pages: Iterable[PageRecord]) -> str:
    fingerprint = hashlib.sha256()
    for page in sorted(pages, key=lambda item: item.relative_path):
        fingerprint.update(page.relative_path.encode("utf-8"))
        fingerprint.update(b"\0")
        fingerprint.update(hash_file(page.path).encode("ascii"))
        fingerprint.update(b"\n")
    return fingerprint.hexdigest()


def index_is_stale(wiki_root: Path | str) -> bool:
    root = Path(wiki_root)
    index_path = root / ".llm-wiki" / "索引.md"
    if not index_path.exists():
        return True
    match = re.search(
        r"\*\*内容指纹：\*\* `([0-9a-f]{64})`",
        index_path.read_text(encoding="utf-8"),
    )
    if not match:
        return True
    return match.group(1) != _content_fingerprint(collect_pages(root))


def _sync_schema_copy(wiki_root: Path) -> Path:
    """同步 Schema 副本：skill 参考/知识模式.md -> .llm-wiki/模式.md（脚本生成，不人工编辑）。"""
    source = Path(__file__).resolve().parents[1] / "参考" / "知识模式.md"
    target = wiki_root / ".llm-wiki" / "模式.md"
    if source.exists():
        shutil.copy2(source, target)
    return target


def build_index(wiki_root: Path | str) -> Path:
    root = Path(wiki_root)
    pages = [page for page in collect_pages(root) if not page.is_raw]
    duplicates: dict[str, int] = {}
    for page in pages:
        duplicates[page.slug] = duplicates.get(page.slug, 0) + 1
    duplicate_slugs = sorted(slug for slug, count in duplicates.items() if count > 1)
    if duplicate_slugs:
        raise ValueError(f"重复 slug: {', '.join(duplicate_slugs)}")

    pages.sort(key=lambda page: (page.page_type, page.title, page.slug))
    content_fingerprint = _content_fingerprint(pages)

    lines = [
        "# 知识库索引",
        "",
        "<!-- 自动生成，请勿手工编辑 -->",
        f"**生成时间：** {datetime.now(timezone.utc).isoformat()}",
        f"**页面总数：** {len(pages)}",
        f"**内容指纹：** `{content_fingerprint}`",
        "",
        "## 全部页面",
        "",
        "| 页面 | 标题 | 类型 | 范围 | 状态 | 可信度 | 领域 | 摘要 | 修改时间 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for page in pages:
        escaped_summary = page.summary.replace("|", "\\|")
        lines.append(
            f"| [[{page.slug}]] | {page.title} | {page.page_type} | {page.scope} | "
            f"{page.status} | {page.confidence} | {_table_value(page.domains)} | "
            f"{escaped_summary} | {page.modified} |"
        )

    lines.extend(["", "## 按类型", ""])
    for page_type in PAGE_TYPE_DIRS:
        selected = [page for page in pages if page.page_type == page_type]
        if selected:
            lines.append(f"### {PAGE_TYPE_DIRS[page_type]}（{len(selected)}）")
            lines.extend(f"- [[{page.slug}]]：{page.summary}" for page in selected)
            lines.append("")

    domains = sorted({domain for page in pages for domain in page.domains})
    lines.extend(["## 按领域", ""])
    for domain in domains:
        selected = [page for page in pages if domain in page.domains]
        lines.append(f"### {domain}（{len(selected)}）")
        lines.extend(f"- [[{page.slug}]]：{page.summary}" for page in selected)
        lines.append("")

    orphans = find_orphans(root)
    lines.extend(["## 孤立页面", ""])
    if orphans:
        lines.extend(f"- [[{slug}]]" for slug in orphans)
    else:
        lines.append("- 无")

    review_path = root / ".llm-wiki" / "审核队列.json"
    pending: list[dict[str, Any]] = []
    if review_path.exists():
        data = json.loads(review_path.read_text(encoding="utf-8"))
        pending = data.get("pending", [])
    lines.extend(["", "## 待审核", ""])
    if pending:
        for item in pending:
            lines.append(f"- {item.get('type', 'review')}：{item.get('description', '')}")
    else:
        lines.append("- 无")

    index_path = root / ".llm-wiki" / "索引.md"
    atomic_write(index_path, "\n".join(lines).rstrip() + "\n")
    _sync_schema_copy(root)
    return index_path


def detect_compression_issues(wiki_root: Path | str) -> list[str]:
    """检测知识压缩异常（知识粒度契约 v1 的异常信号，仅 warning，不阻断）。

    信号：正文过短（词数<60 且字符数<300）、来源页关键主张多而本页正文薄
    （evidence-rich / page-poor）、量化域页面正文无数字、缺示例小节。
    quick-reference / navigation 页豁免。
    """
    root = Path(wiki_root)
    pages = collect_pages(root)
    by_slug = {page.slug: page for page in pages}
    warnings: list[str] = []
    for page in pages:
        if page.is_raw:
            continue
        if page.page_type not in SLOT_PAGE_TYPES:
            continue
        metadata = parse_frontmatter_safe(page.path)
        if metadata.get("page_type") in ("quick-reference", "navigation"):
            continue
        body = page_body(page.path)
        stripped = FENCED_CODE_RE.sub("", body)
        words = len(stripped.split())
        chars = len(re.sub(r"\s", "", stripped))
        signals: list[str] = []

        if words < 60 and chars < 300:
            signals.append(f"正文仅 {words} 词 / {chars} 字符，疑似压缩过度（若为速查/导航页请标记 page_type: quick-reference）")
        if any(domain in QUANT_DOMAINS for domain in page.domains) and not re.search(r"\d", stripped):
            signals.append("量化域页面正文无任何数字，定量信息可能丢失")
        if (
            page.page_type in ("concept", "framework", "method")
            and words < 150
            and not re.search(r"^##?\s*(示例|实例)", stripped, re.MULTILINE)
        ):
            signals.append("缺「示例/实例」小节且正文较短，示例可能丢失")
        if words < 80:
            source_claims = 0
            for source in _as_tuple(metadata.get("sources")):
                match = WIKILINK_RE.fullmatch(str(source).strip())
                slug = match.group(1).strip() if match else str(source).strip()
                source_page = by_slug.get(slug)
                if source_page and source_page.page_type == "source":
                    source_claims += len(CLAIM_HEAD_RE.findall(page_body(source_page.path)))
            if source_claims >= 5:
                signals.append(f"来源页含 {source_claims} 条关键主张而本页正文仅 {words} 词（evidence-rich / page-poor）")

        for signal in signals:
            warnings.append(f"{page.relative_path}: {signal}")
    return warnings


def check_wiki(wiki_root: Path | str) -> dict[str, Any]:
    root = Path(wiki_root)
    pages = collect_pages(root)
    errors: list[str] = []
    skipped: list[str] = []
    skipped_raw: list[str] = []
    slug_counts: dict[str, int] = {}
    for page in pages:
        if page.is_raw:
            skipped_raw.extend(validate_raw_page(page))
            continue
        page_errors, page_skipped = validate_page(page, wiki_root)
        errors.extend(page_errors)
        skipped.extend(page_skipped)
        slug_counts[page.slug] = slug_counts.get(page.slug, 0) + 1
    for slug, count in slug_counts.items():
        if count > 1:
            errors.append(f"重复 slug: {slug} ({count})")
    return {
        "pages": len(pages),
        "errors": errors,
        "skipped": skipped,                # 命名空间不适用（位置规则被模块豁免）
        "skipped_raw": skipped_raw,        # RAW 命名空间：仅文件完整性校验
        "broken_links": find_broken_links(root),
        "orphans": find_orphans(root),
        "compression_warnings": detect_compression_issues(root),
        "index_stale": index_is_stale(root),
    }
