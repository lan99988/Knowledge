# -*- coding: utf-8 -*-
"""B 级剩余页面预筛：素材覆盖度分析。

对每个 B 级页面，比较「素材包中的数值/术语」与「页面正文」的覆盖情况，
输出三档结论：需补 / 部分补 / 已完整（或 accepted-reason）。
缺失数值清单可直接作为补写素材。
注意：一次性维护脚本。路径相对当前工作目录派生——请在知识库根目录运行
（02-知识图谱 与 03-输出 均位于知识库根下）。
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wiki_core import page_body  # noqa: E402

ROOT = Path.cwd()
MATERIAL = ROOT / "03-输出" / "B级补写素材包.md"
WIKI = ROOT / "02-知识图谱"
OUT = ROOT / "03-输出" / "B级预筛-2026-08-16.md"

# 已补写/已处理的页面（批次1+2 + 速查标记），预筛排除
DONE = {
    "白塞综合征", "营养素密度", "全谷物", "食物多样", "合理搭配", "肛周血肿",
    "妊娠糖尿病筛查", "口腔念珠菌病（鹅口疮）", "咖啡因", "青光眼（诊断与筛查）",
    "疥疮治疗", "耳硬化症", "玫瑰痤疮", "贲门失弛症", "眩晕",
    "紧急避孕", "肾病综合征", "疱疹样皮炎", "倦怠", "外阴瘙痒",
    "宏量营养素供能比", "食物标准份量", "带状疱疹后神经痛",
}


def parse_material() -> dict[str, list[str]]:
    """解析素材包 → {相对路径: [Claim 行列表]}"""
    text = MATERIAL.read_text(encoding="utf-8")
    result: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^## (\S+\.md)$", line)
        if m:
            current = m.group(1)
            result.setdefault(current, [])
            continue
        if current and line.startswith("  - | "):
            result[current].append(line[6:].strip())
    return result


def extract_numbers(text: str) -> set[str]:
    """提取有意义的数值 token（数字+单位 / 带小数/百分比），过滤纯整数编号与行号。"""
    tokens = set()
    for m in re.finditer(
        r"(\d+(?:\.\d+)?)\s*(ml|mg|g|kg|mmHg|mmol/L|U/ml|mm|μm|µg|%|日|周|年|次|h|小时|天|岁|倍|kg/m²)?",
        text,
    ):
        num, unit = m.group(1), m.group(2) or ""
        if unit:
            tokens.add(num + unit)
        elif "." in num:  # 带小数点的纯数字（如 5.1、0.75）
            tokens.add(num)
        # 纯整数无单位：可能是编号/行号，丢弃
    return tokens


def extract_quotes(text: str) -> str:
    """只保留引号内（原文摘录）文本，排除表格编号/章节/行号列。"""
    parts = re.findall(r"[\"“]([^\"”]{4,})[\"”]", text)
    return "\n".join(parts)


def extract_keywords(text: str) -> set[str]:
    """提取 2+ 字符的中文术语与英文词（粗略）。"""
    kws = set(re.findall(r"[\u4e00-\u9fff]{2,6}", text))
    kws |= set(re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text))
    return kws


def main() -> int:
    material = parse_material()
    rows = []
    for rel, claims in material.items():
        stem = Path(rel).stem
        if stem in DONE:
            continue
        page_path = WIKI / rel
        if not page_path.exists():
            rows.append((rel, "?页面缺失", 0, [], "页面文件不存在"))
            continue
        body = page_body(page_path)
        body_text = re.sub(r"\[行\s*[\d\-、，\s]+\]", "", body)  # 去掉行号引用
        body_nums = extract_numbers(body_text)

        claim_quotes = extract_quotes("\n".join(claims))
        mat_nums = extract_numbers(claim_quotes)
        missing_nums = sorted(mat_nums - body_nums, key=lambda x: (len(x), x))

        if not claims or "未匹配到相关 Claim" in "\n".join(claims):
            grade, note = "C-无素材", "素材包未匹配，需人工核对或 accepted-reason"
        elif len(missing_nums) == 0:
            grade, note = "C-已完整", f"素材 {len(claims)} 条数值均已覆盖"
        elif len(missing_nums) <= 2:
            grade, note = "B-部分补", f"缺失数值 {len(missing_nums)} 个"
        else:
            grade, note = "A-需补", f"缺失数值 {len(missing_nums)} 个"
        rows.append((rel, grade, len(claims), missing_nums, note))

    rows.sort(key=lambda r: (r[1][0], -r[2]))
    lines = [
        "# B 级剩余页面预筛（素材覆盖度）",
        "",
        "- 生成：2026-08-16",
        "- 方法：素材包 Claim 数值 vs 页面正文数值覆盖",
        "- 档位：A=需补（素材有多处未覆盖数值）B=部分补 C=已完整/无素材",
        "",
        "| 页面 | 档位 | 素材Claim数 | 缺失数值（补写素材） | 备注 |",
        "|---|---|---|---|---|",
    ]
    stats = {"A-需补": 0, "B-部分补": 0, "C-已完整": 0, "C-无素材": 0, "?页面缺失": 0}
    for rel, grade, n, missing, note in rows:
        if grade not in stats:
            stats[grade] = 0
        stats[grade] += 1
        lines.append(f"| {rel} | {grade} | {n} | {'、'.join(missing[:12])} | {note} |")

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("预筛结果:", stats)
    print(f"输出：{OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
