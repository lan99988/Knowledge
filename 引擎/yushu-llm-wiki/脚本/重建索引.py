import argparse
from pathlib import Path

from wiki_core import build_index


def main() -> int:
    parser = argparse.ArgumentParser(description="重建个人知识库索引")
    parser.add_argument("wiki_root", type=Path)
    args = parser.parse_args()
    path = build_index(args.wiki_root)
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
