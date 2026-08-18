# Knowledge · 个人通用知识操作系统（可运行框架）

一个由人提供原始资料、由 LLM 持续编译和维护、以 Markdown Wiki 页面为核心、通过实体/概念/关系/来源形成互联知识网络，并能不断吸收新资料、修订旧知识的**长期个人知识系统**。

本仓库是**可直接运行的开源框架**：克隆后按本文档即可在本地把一套空白（或示例）知识库跑起来。私人全量内容（个人笔记、医学/财务页、原始 PDF、媒体图片）默认**不入库**，任何人都不会在公开仓库中看到你的隐私数据。

> 想先看懂目录与每个文件的作用？看 [`目录说明.md`](./目录说明.md)。

---

## 一、项目简介

- **核心理念**：Page-oriented, Claim-aware, Source-grounded, Relation-rich, LLM-maintained（以页面为载体、以 Claim 为知识单元、以来源为依据、以关系构成网络、由 LLM 持续维护）。
- **四层模型**：`① Sources 原始资料` → `② Wiki 编译知识` → `③ Relations 关系` → `④ Rules 维护规则`。真正核心是 Sources + Wiki。
- **页面类型**：20 类（概念 / 实体 / 框架 / 方法 / 技能 / 技术 / 理论 / 原则 / 决策 / 经验 / 信念 / 偏好 / 想法 / 问题 / 项目 / 综合 / 主题 / 人物 / 视觉 / 来源），详见 `AGENTS.md`。
- **可移植**：引擎脚本以 `root` / `wiki_root` 参数接收路径，**无硬编码绝对路径**，克隆到任意机器均可运行。

---

## 二、环境准备（依赖清单）

| 依赖 | 版本要求 | 是否必需 | 用途 |
|---|---|---|---|
| Git | 任意较新版本 | ✅ | 克隆仓库、版本管理 |
| Python | **3.10+**（推荐 3.11+） | ✅ | 运行引擎 `脚本/`（纯标准库，无需 `pip install`） |
| Node.js | v22 或 v26 | ⚪ 可选 | 仅当启用 `qmd` 本地向量检索时需要 |
| `qmd` | 最新版 | ⚪ 可选 | 本地语义检索（首次运行自下载 GGUF 模型，需联网） |
| AI 代理客户端 | WorkBuddy / Cursor 等支持 skill 的工具 | ⚪ 可选 | 加载 `引擎/yushu-llm-wiki` 技能以驱动智能工作流 |

**重要**：引擎 `脚本/` 目录下的所有 Python 工具**仅使用 Python 标准库**（`argparse`/`hashlib`/`json`/`pathlib`/`re`/`shutil`/`subprocess` 等），克隆后无需任何 `pip install` 即可直接运行。

---

## 三、安装步骤

```bash
# 1) 克隆仓库
git clone https://github.com/lan99988/Knowledge.git
cd Knowledge

# 2) （可选但推荐）把引擎技能挂到你的 AI 代理
#    WorkBuddy 项目级：
mkdir -p .workbuddy/skills && cp -r 引擎/yushu-llm-wiki .workbuddy/skills/
#    WorkBuddy 用户级：
# cp -r 引擎/yushu-llm-wiki ~/.workbuddy/skills/
#    Cursor：
# cp -r 引擎/yushu-llm-wiki .cursor/skills/

# 3) （可选）启用本地检索：安装 qmd 后生成配置
#    npm i -g qmd        # 或按 qmd 官方文档
cp 配置模板/qmd-index.yml.example .qmd/index.yml
```

完成以上三步后，仓库即可运行。纯命令行用户可跳过第 2 步，直接调用 `脚本/`。

---

## 四、运行命令

所有命令在**仓库根目录**执行。

```bash
# 初始化空白知识库（首次使用：建目录、配置、初始索引）
python 引擎/yushu-llm-wiki/脚本/初始化知识库.py .

# 重建知识库索引（增删页面后必须执行）
python 引擎/yushu-llm-wiki/脚本/重建索引.py 02-知识图谱

# 检查结构与语义质量（目标：errors=0, broken_links=0）
python 引擎/yushu-llm-wiki/脚本/检查知识库.py 02-知识图谱
python 引擎/yushu-llm-wiki/脚本/检查知识库.py 02-知识图谱 --json   # 机器可读输出

# 长文摄取后做章节覆盖校验
python 引擎/yushu-llm-wiki/脚本/检查章节覆盖.py 02-知识图谱

# 旧英文目录结构迁移到中文结构（先演练，确认后再真跑）
python 引擎/yushu-llm-wiki/脚本/迁移目录.py . --dry-run

# 运行引擎自带测试（需本地 pip install pytest）
python -m pytest 引擎/yushu-llm-wiki/测试

# 本地语义检索（需先完成「安装步骤 3」并联网下载模型）
qmd
```

> Windows 用户把 `python` 换成 `py` 或 `python3`，视本机 Python 启动方式而定。

---

## 五、配置说明

- **`AGENTS.md`（宪法）**：定义知识模型、状态枚举、证据状态、标准化关系词汇与维护纪律。修改知识页面必须遵循其中的规则（尤其「禁止静默覆盖」——变更须写 Change Event）。**不要随意改写本文件。**
- **`.qmd/index.yml`（检索配置）**：由 `配置模板/qmd-index.yml.example` 复制而来。路径默认相对仓库根；若你的 qmd 版本要求绝对路径，改成克隆后的绝对路径即可。模型会在首次 `qmd` 运行时自动下载。
- **引擎技能位置**：第 3 步把 `引擎/yushu-llm-wiki` 复制到代理 skills 目录后，代理即可识别并驱动整个工作流（摄取、查询、检查、维护等）。
- **页面文件名**：使用中文标题（slug 由标题清洗得到），英文术语写入 `aliases` 兜底，正文一律用中文 `[[wikilink]]`。详见 `引擎/yushu-llm-wiki/参考/知识模式.md`。

---

## 六、初始化与迁移数据（把你的资料接进来）

框架不含你的私人内容。要变为「你的」知识库，按以下步骤接入数据：

1. **放来源**：把原始资料（PDF / 网页剪藏 / 文档）放入 `01-原始资料/`。可变来源建议先做 SHA-256 快照（见 `AGENTS.md` 的 Source ≠ Truth 管线）。
2. **放知识页**：在 `02-知识图谱/` 下按类型建子目录（如 `02-概念/`、`03-实体/`…），把编译后的中文页面放进去。也可用 `初始化知识库.py` 一键建好全部 20 类目录骨架。
3. **放媒体**：图片与视觉资产放入 `91-媒体/`，并参照 `引擎/yushu-llm-wiki/工作流/图片分级入库.md` 做 L0–L3 分级。
4. **重建索引**：`python 引擎/yushu-llm-wiki/脚本/重建索引.py 02-知识图谱`
5. **质量检查**：`python 引擎/yushu-llm-wiki/脚本/检查知识库.py 02-知识图谱`，目标 `errors=0` / `broken_links=0`。
6. **（可选）建检索**：`qmd` 生成向量索引，之后可用自然语言查询。
7. **迁移旧库**：若你从旧版（英文目录）知识库迁移，用 `python 引擎/yushu-llm-wiki/脚本/迁移目录.py . --dry-run` 先演练，确认无误后去掉 `--dry-run` 正式迁移。

---

## 七、常见问题（FAQ）

**Q：运行时报 `<知识库根>` 之类路径错误？**
A：引擎不含硬编码绝对路径。请确认命令传入了正确的 `root` / `wiki_root` 参数（仓库根或 `02-知识图谱`），并检查是否误用了你本机旧配置。本仓库所有路径都相对克隆根派生。

**Q：我的私人数据会不会被推到公开仓库？**
A：不会。`.gitignore` 已排除 `91-媒体/`、`02-知识图谱/` 的真实页面、`01-原始资料/`、`03-输出/` 以及本地产物（`.qmd/` 索引、编辑器配置）。公开仓库只含结构骨架、引擎、示例页与文档。

**Q：必须安装 AI 代理客户端（WorkBuddy/Cursor）吗？**
A：不是。引擎脚本可直接用 Python 命令行运行，完成初始化、索引、检查、迁移等全部确定性操作。代理客户端只是用来驱动 LLM 智能工作流（摄取、查询、维护建议）。

**Q：qmd 模型下载很慢或失败？**
A：qmd 首次运行会从 HuggingFace 下载约数百 MB 的 GGUF 模型，需要联网。若网络受限，可暂不启用检索——这不影响知识库本身的结构与脚本运行。也可将 `.qmd/index.yml` 中的模型路径换成本地已下载的 GGUF 文件。

**Q：Python 版本有要求吗？**
A：需要 3.10+（脚本使用了 `X | str` 联合类型标注并配合 `from __future__ import annotations`），推荐 3.11+。纯标准库，无需 `pip install`。

**Q：怎样新增一个知识页面？**
A：参照 `引擎/yushu-llm-wiki/模板/各页面类型模板.md` 写 frontmatter（含 `type`/`status`/`aliases` 等），用中文标题命名文件，正文用 `[[wikilink]]` 互联；写完后跑「重建索引」与「检查」。

---

## 八、目录结构速览

```
Knowledge/
├── README.md                  # 本文件
├── 目录说明.md                # 逐文件/目录中文备注
├── AGENTS.md                  # 知识库宪法（规则与模型）
├── LICENSE                    # MIT（引擎 skill 许可见其目录内 上游版本.md）
├── .gitignore                 # 排除私人全量内容与本地产物
├── 配置模板/
│   └── qmd-index.yml.example  # qmd 检索配置模板
├── 01-原始资料/               # 来源层（骨架，真实资料默认排除）
├── 02-知识图谱/               # Wiki 核心
│   └── 示例/                  # 脱敏演示页（已入库，可公开）
├── 03-输出/                   # 输出层（骨架）
├── 91-媒体/                   # 媒体资产（骨架）
└── 引擎/
    └── yushu-llm-wiki/        # 知识库引擎（自包含打包）
        ├── SKILL.md           # 引擎入口与能力路由
        ├── 参考/ 工作流/ 模板/ 脚本/ 测试/
        └── 上游版本.md
```

完整说明见 [`目录说明.md`](./目录说明.md)。

---

## 九、许可

框架部分（组织、README、示例页、配置模板）以 MIT 许可证发布，见 `LICENSE`。
`引擎/yushu-llm-wiki/` 为上游 `yushu-llm-wiki` 技能的打包副本，其原始许可条款以该目录内 `上游版本.md` 为准。
