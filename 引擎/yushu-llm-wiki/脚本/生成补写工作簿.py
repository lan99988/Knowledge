# -*- coding: utf-8 -*-
"""统计 B 级页面来源分布，生成补写工作簿（每页 + 来源 + 素材定位）。

注意：一次性维护脚本。路径相对当前工作目录派生——请在知识库根目录运行
（02-知识图谱 与 03-输出 均位于知识库根下）。
"""
import re
from collections import Counter
from pathlib import Path

ROOT = Path.cwd()
wiki = ROOT / "02-知识图谱"
audit = (ROOT / "03-输出" / "知识粒度审计-2026-08-16.md").read_text(encoding="utf-8")

sec_b = re.search(r"## B 级.*?(?=## C 级)", audit, re.S)
rows = []
for line in sec_b.group(0).splitlines():
    m = re.match(r"\| (\d\d-[^|]+\.md) \|", line)
    if m:
        rows.append(m.group(1))
print("B级页面:", len(rows))

src_counter = Counter()
no_source = []
mapping = {}
for rel in rows:
    p = wiki / rel
    t = p.read_text(encoding="utf-8")
    fm = t.split("---")[1]
    ms = re.search(r"^sources: (\[.*\])$", fm, re.M)
    if ms and ms.group(1).strip() not in ("[]",):
        names = re.findall(r"\[\[([^\]]+)\]\]|\"([^\"]+)\"", ms.group(1))
        found = [(n[0] or n[1]).strip() for n in names]
        for n in found:
            src_counter[n] += 1
        mapping[rel] = found
    else:
        no_source.append(rel)

print("来源分布:")
for s, n in src_counter.most_common(10):
    print(f"  {n}  {s}")
print("无sources页:", len(no_source))
for r in no_source[:10]:
    print("  ", r)

# 写工作簿
lines = ["# B 级补写工作簿", "", f"- B 级页面：{len(rows)}", "", "| 页面 | 来源 | 素材定位 |", "|---|---|---|"]
for rel in rows:
    srcs = mapping.get(rel, ["(无)"])
    lines.append(f"| {rel} | {'; '.join(srcs)} | 见对应摄取分析文档 |")
out = ROOT / "03-输出" / "B级补写工作簿.md"
out.write_text("\n".join(lines), encoding="utf-8")
print("工作簿输出:", out)
