# -*- coding: utf-8 -*-
"""B 级页面补写素材提取：从各来源摄取分析文档提取每个页面的候选素材。

对每个 B 级页面，用 title 核心词在来源分析物中匹配相关 Claim（含原文摘录+行号），
输出补写素材包，供逐页回源补写。
注意：一次性维护脚本。路径相对当前工作目录派生——请在知识库根目录运行
（02-知识图谱 与 03-输出 均位于知识库根下）。
"""
import re
from pathlib import Path

ROOT = Path.cwd()
WIKI = ROOT / "02-知识图谱"
ANALYSIS = WIKI / ".llm-wiki" / "摄取分析"
AUDIT = ROOT / "03-输出" / "知识粒度审计-2026-08-16.md"
OUT = ROOT / "03-输出" / "B级补写素材包.md"

SUFFIXES = ["（全科评估）", "（莫塔全科医学）", "（诊断与治疗）", "（治疗）", "（管理）", "（筛查）", "（定义与诊断）", "（儿童）", "（原发性_继发性）", "诊断策略", "鉴别诊断", "红旗征", "评估", "处理", "管理", "诊断", "治疗", "筛查"]


def strip_title(title: str) -> str:
    for s in SUFFIXES:
        title = title.replace(s, "")
    # 去掉括号内容中的修饰
    title = re.sub(r"（[^）]*）", "", title)
    return title.strip()


def load_analysis_texts() -> dict[str, str]:
    """返回 {来源名: 全部分析文本}。覆盖摄取分析目录下所有分析物。"""
    results = {}
    # 根目录哈希-分析.md 与具名分析物
    for f in ANALYSIS.glob("*.md"):
        text = f.read_text(encoding="utf-8")
        name = f.stem.replace("-分析", "")
        results.setdefault(name, []).append(text)
    # 子目录
    for folder in ANALYSIS.iterdir():
        if folder.is_dir():
            for f in folder.glob("**/*.md"):
                if "分章分析" in str(f) or "分片素材" in str(f):
                    results.setdefault(folder.name, []).append(f.read_text(encoding="utf-8"))
    return {k: "\n".join(v) for k, v in results.items()}


def match_claims(text: str, keywords: list[str], max_hits: int = 6) -> list[str]:
    """在分析文本中找同时包含关键词的表格行（Claim）。"""
    hits = []
    for line in text.splitlines():
        if "|" not in line:
            continue
        if "原文摘录" in line or "拟写入" in line:
            continue
        score = sum(1 for kw in keywords if kw and kw in line)
        if score >= 1 and len(line) > 40:
            hits.append((score, line.strip()))
    hits.sort(key=lambda x: -x[0])
    seen, out = set(), []
    for _, line in hits:
        if line[:60] not in seen:
            seen.add(line[:60])
            out.append(line)
        if len(out) >= max_hits:
            break
    return out


def main() -> None:
    audit = AUDIT.read_text(encoding="utf-8")
    sec_b = re.search(r"## B 级.*?(?=## C 级)", audit, re.S)
    rows = []
    for line in sec_b.group(0).splitlines():
        m = re.match(r"\| (\d\d-[^|]+\.md) \|", line)
        if m:
            rows.append(m.group(1))

    texts = load_analysis_texts()
    lines = ["# B 级补写素材包", "", f"- 页面数：{len(rows)}", "- 素材来源：.llm-wiki/摄取分析/ 各来源分析物（原文摘录+行号）", "- 纪律：补写只使用素材包内原文摘录；素材缺失的槽位标注 source does not specify，不得自行补充", ""]

    done = 0
    for rel in rows:
        page_path = WIKI / rel
        text = page_path.read_text(encoding="utf-8")
        fm = text.split("---")[1]
        title = re.search(r'^title: "?(.+?)"?$', fm, re.M)
        title = title.group(1).strip('"') if title else Path(rel).stem
        keywords = [k for k in (strip_title(Path(rel).stem), strip_title(title)) if k] 
        # 拆出核心词（取 title 与文件名中较长者 + 关键名词）
        core = max(keywords, key=len) if keywords else Path(rel).stem
        # 在所有分析物文本中搜索（多来源合并，取匹配最多的）
        all_text = "\n".join(texts.values())
        claims = match_claims(all_text, [core])
        if not claims and len(core) > 4:
            # 降级：用标题去掉常见词后的短词再试
            short = re.sub(r"(综合征|病|症|治疗|管理|评估|筛查|处理|预防|诊断|鉴别|检查)", "", core)
            if short and len(short) >= 2:
                claims = match_claims(all_text, [short])
        lines.append(f"## {rel}")
        lines.append(f"- 页面标题：{title}")
        lines.append(f"- 匹配关键词：{core}")
        if claims:
            for c in claims:
                lines.append(f"  - {c}")
        else:
            lines.append("  - （分析物未匹配到相关 Claim，需人工核对或按 accepted-reason 处置）")
        lines.append("")
        done += 1

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"素材包输出：{OUT}（{done} 页）")


if __name__ == "__main__":
    main()
