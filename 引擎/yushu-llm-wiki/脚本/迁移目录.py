from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


TOP_LEVEL_RENAMES = {
    "01-原始资料 Raw": "01-原始资料",
    "02-知识图谱 Wiki": "02-知识图谱",
    "03-输出 Outputs": "03-输出",
}

RAW_RENAMES = {
    "00-收件箱 Inbox": "00-收件箱",
    "01-形式科学 Formal Sciences": "01-形式科学",
    "02-自然科学 Natural Sciences": "02-自然科学",
    "03-计算与信息科学 Computing and Information Sciences": "03-计算与信息科学",
    "04-工程与技术 Engineering and Technology": "04-工程与技术",
    "05-医学与健康 Medical and Health Sciences": "05-医学与健康",
    "06-农业与食品科学 Agricultural and Food Sciences": "06-农业与食品科学",
    "07-社会科学 Social Sciences": "07-社会科学",
    "08-商业与管理 Business and Management": "08-商业与管理",
    "10-法律与公共事务 Law and Public Affairs": "10-法律与公共事务",
    "11-教育 Education": "11-教育",
    "12-艺术与设计 Arts and Design": "12-艺术与设计",
    "13-传播与媒体 Communication and Media": "13-传播与媒体",
    "14-体育与运动科学 Sport and Exercise Sciences": "14-体育与运动科学",
    "15-职业与应用知识 Professional and Applied Knowledge": "15-职业与应用知识",
    "98-跨领域 Interdisciplinary": "98-跨领域",
    "99-个人资料 Personal": "99-个人资料",
}

WIKI_RENAMES = {
    "01-来源 Sources": "01-来源",
    "02-概念 Concepts": "02-概念",
    "03-实体 Entities": "03-实体",
    "91-媒体 Media": "91-媒体",
    "sources": "01-来源",
}

INBOX_RENAMES = {
    "articles": "文章",
    "assets": "附件",
    "clippings": "剪藏",
    "images": "图片",
    "notes": "笔记",
    "pdfs": "文档",
    "sources": "来源",
}

NESTED_RAW_RENAMES = {
    "03-计算与信息科学/01-计算机组成 Computer Architecture": "03-计算与信息科学/01-计算机组成",
    "03-计算与信息科学/02-操作系统 Operating Systems": "03-计算与信息科学/02-操作系统",
    "03-计算与信息科学/03-计算机网络 Computer Networks": "03-计算与信息科学/03-计算机网络",
    "03-计算与信息科学/04-数据结构与算法 Data Structures and Algorithms": "03-计算与信息科学/04-数据结构与算法",
    "07-社会科学/09-人文学科 Humanities": "07-社会科学/09-人文学科",
    "99-个人资料/personal": "99-个人资料/个人",
}


class MigrationConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class Move:
    source: Path
    target: Path


@dataclass(frozen=True)
class MigrationPlan:
    root: Path
    moves: tuple[Move, ...]
    clippings_source: Path
    clippings_target: Path


def _add_moves(root: Path, mapping: dict[str, str], moves: list[Move]) -> None:
    for old, new in mapping.items():
        source = root / old
        target = root / new
        if source.exists() and target.exists() and source.resolve() != target.resolve():
            raise MigrationConflict(f"目标已存在：{target}")
        if source.exists() and not target.exists():
            moves.append(Move(source, target))


def plan_migration(root: Path | str) -> MigrationPlan:
    base = Path(root)
    moves: list[Move] = []
    _add_moves(base, TOP_LEVEL_RENAMES, moves)

    future_raw = base / "01-原始资料"
    current_raw = future_raw if future_raw.exists() else base / "01-原始资料 Raw"
    if current_raw.exists():
        _add_moves(current_raw, RAW_RENAMES, moves)
        current_inbox = current_raw / ("00-收件箱" if (current_raw / "00-收件箱").exists() else "00-收件箱 Inbox")
        if current_inbox.exists():
            _add_moves(current_inbox, INBOX_RENAMES, moves)
        _add_moves(current_raw, NESTED_RAW_RENAMES, moves)

    future_wiki = base / "02-知识图谱"
    current_wiki = future_wiki if future_wiki.exists() else base / "02-知识图谱 Wiki"
    if current_wiki.exists():
        for old, new in WIKI_RENAMES.items():
            source = current_wiki / old
            target = current_wiki / new
            if source.exists() and target.exists() and source.resolve() != target.resolve():
                if any(source.iterdir()) or any(target.iterdir()):
                    raise MigrationConflict(f"Wiki 目录合并冲突：{source} -> {target}")
            elif source.exists():
                moves.append(Move(source, target))

    clippings_source = base / "Clippings"
    clippings_target = future_raw / "00-收件箱" / "网页剪藏"
    linked_to_target = _points_to(clippings_source, clippings_target)
    if clippings_target.exists() and clippings_source.exists() and not linked_to_target:
        if any(clippings_source.iterdir()):
            raise MigrationConflict(f"剪藏目标已存在且来源非空：{clippings_target}")

    return MigrationPlan(base, tuple(moves), clippings_source, clippings_target)


def _replace_strings(value, replacements: dict[str, str]):
    if isinstance(value, str):
        for old, new in replacements.items():
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [_replace_strings(item, replacements) for item in value]
    if isinstance(value, dict):
        return {key: _replace_strings(item, replacements) for key, item in value.items()}
    return value


def _points_to(link: Path, target: Path) -> bool:
    return link.exists() and target.exists() and link.resolve() == target.resolve()


def _update_integrations(root: Path) -> None:
    replacements = {
        "01-原始资料 Raw": "01-原始资料",
        "02-知识图谱 Wiki": "02-知识图谱",
        "03-输出 Outputs": "03-输出",
        "00-收件箱 Inbox": "00-收件箱",
    }
    workspace = root / ".obsidian" / "workspace.json"
    if workspace.exists():
        data = json.loads(workspace.read_text(encoding="utf-8"))
        updated = _replace_strings(data, replacements)
        workspace.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    qmd = root / ".qmd" / "index.yml"
    if qmd.exists():
        text = qmd.read_text(encoding="utf-8")
        text = _replace_qmd_path(text, root)
        qmd.write_text(text, encoding="utf-8", newline="\n")


def _replace_qmd_path(text: str, root: Path) -> str:
    target = f"{root}\\02-知识图谱"
    return re.sub(
        r"(?m)^(\s*path:\s*).*$",
        lambda match: f"{match.group(1)}{target}",
        text,
        count=1,
    )


def _create_junction(link: Path, target: Path) -> None:
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    else:
        link.symlink_to(target, target_is_directory=True)


def execute_migration(plan: MigrationPlan) -> None:
    # Parent moves must happen before nested moves; nested paths are recalculated after each top-level rename.
    for old, new in TOP_LEVEL_RENAMES.items():
        source = plan.root / old
        target = plan.root / new
        if source.exists() and not target.exists():
            source.rename(target)

    raw = plan.root / "01-原始资料"
    _execute_mapping(raw, RAW_RENAMES)
    _execute_mapping(raw / "00-收件箱", INBOX_RENAMES)
    _execute_mapping(raw, NESTED_RAW_RENAMES)
    wiki = plan.root / "02-知识图谱"
    _execute_mapping(wiki, WIKI_RENAMES)

    source = plan.clippings_source
    target = plan.clippings_target
    target.mkdir(parents=True, exist_ok=True)
    if source.exists() and not _points_to(source, target):
        for item in source.iterdir():
            destination = target / item.name
            if destination.exists():
                raise MigrationConflict(f"剪藏文件冲突：{destination}")
            shutil.move(str(item), str(destination))
        source.rmdir()
    if not source.exists():
        _create_junction(source, target)
    _update_integrations(plan.root)


def _execute_mapping(parent: Path, mapping: dict[str, str]) -> None:
    if not parent.exists():
        return
    for old, new in mapping.items():
        source = parent / old
        target = parent / new
        if source.exists() and not target.exists():
            source.rename(target)
        elif source.exists() and target.exists() and not any(source.iterdir()):
            source.rmdir()


def main() -> int:
    parser = argparse.ArgumentParser(description="把知识库迁移为中文业务目录")
    parser.add_argument("root", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        plan = plan_migration(args.root)
    except MigrationConflict as exc:
        print(f"冲突：{exc}")
        return 2
    print("迁移计划：")
    for move in plan.moves:
        print(f"- {move.source} -> {move.target}")
    print(f"- {plan.clippings_source} -> {plan.clippings_target}（保留兼容联接）")
    if not args.dry_run:
        execute_migration(plan)
        print("迁移完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
