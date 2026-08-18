# -*- coding: utf-8 -*-
"""图片引用完整性检查（可复用）。

扫描指定知识库目录下所有 Markdown 的图片引用（`![...](path)`），
逐个解析引用目标是否存在；发现 broken reference 则输出并 exit 1。

默认排除 `.llm-wiki`（元数据/来源快照/变更记录/日志为历史档案，不参与当前完整性判定）
与 `.workbuddy`（个人记忆）。可用 --include-meta 纳入元数据目录。

用法：
    py 检查图片引用.py "D:\\Knowledge" [--include-meta] [--json]

退出码：
    0  覆盖完整（或经 --include-meta 全扫无 broken）
    1  存在 broken reference

长期架构注记：图片引用正从“物理文件名”迁移为稳定 image_id；
本检查当前校验物理路径，未来可在映射层叠加 image_id -> 物理路径 解析。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

IMG_REF_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
DEFAULT_SKIP_PARTS = (os.sep + ".llm-wiki" + os.sep, os.sep + ".workbuddy" + os.sep)
SKIP_DIRS = {".git", ".qmd", "node_modules"}


def scan(root: Path, skip_meta: bool = True) -> tuple[list[dict], list[dict]]:
    """返回 (引用列表, broken 列表)。"""
    refs: list[dict] = []
    broken: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        if skip_meta and any(sp in dirpath for sp in DEFAULT_SKIP_PARTS):
            continue
        for fname in filenames:
            if not fname.endswith(".md"):
                continue
            p = Path(dirpath) / fname
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for m in IMG_REF_RE.finditer(text):
                raw = m.group(1)
                rp = raw.split("#")[0]
                if not rp or rp.startswith(("http://", "https://")):
                    continue
                refs.append({"file": str(p), "ref": raw})
                target = (p.parent / rp).resolve()
                if not target.exists():
                    broken.append({"file": str(p), "ref": raw})
    return refs, broken


def main() -> int:
    parser = argparse.ArgumentParser(description="图片引用完整性检查")
    parser.add_argument("root", type=Path, help="知识库根目录")
    parser.add_argument("--include-meta", action="store_true", help="纳入 .llm-wiki/.workbuddy 元数据目录")
    parser.add_argument("--json", action="store_true", help="输出 JSON 结果")
    args = parser.parse_args()

    refs, broken = scan(args.root, skip_meta=not args.include_meta)

    if args.json:
        print(json.dumps({"refs": len(refs), "broken": broken, "exit": 1 if broken else 0},
                          ensure_ascii=False, indent=2))
    else:
        print(f"引用总数: {len(refs)}")
        print(f"broken: {len(broken)}")
        for b in broken[:30]:
            print(f"  {b['file']} -> {b['ref'][:80]}")
        if broken:
            print(f"  ... 共 {len(broken)} 处 broken（前 30 已显示）")
        print("结论:", "存在 broken reference" if broken else "覆盖完整：全部图片引用目标存在")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
