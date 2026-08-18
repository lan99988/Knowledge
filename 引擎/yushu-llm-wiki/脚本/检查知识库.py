import argparse
import json
from pathlib import Path

from wiki_core import check_wiki


def main() -> int:
    parser = argparse.ArgumentParser(description="检查个人知识库结构")
    parser.add_argument("wiki_root", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    result = check_wiki(args.wiki_root)
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"页面：{result['pages']}")
        print(f"错误：{len(result['errors'])}")
        print(f"断链页面：{len(result['broken_links'])}")
        print(f"孤立页面：{len(result['orphans'])}")
        print(f"压缩警告：{len(result['compression_warnings'])}")
        for error in result["errors"]:
            print(f"错误：{error}")
        for warning in result["compression_warnings"]:
            print(f"警告：{warning}")
    return 1 if result["errors"] or result["broken_links"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
