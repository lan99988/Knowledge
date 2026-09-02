---
name: yushu-llm-wiki
description: Use when the user asks factual questions that may be covered by the personal knowledge base, adds source documents or browser clippings, initializes or migrates the wiki, processes and grades book/paper/guideline images (L0-L3 media assets / visual entities), builds or updates a knowledge network (including medicine domain), saves an experience or decision, reviews knowledge quality, regenerates the index, inspects the graph, records page changes (Change Events), refreshes QMD, or maintains the Personal Knowledge OS in the wiki root. Page filenames use Chinese titles; supports topic/person/visual page types, evidence_status, and standardized relations per the repo's AGENTS.md.
---

# 个人通用知识操作系统

维护知识库根目录（wiki root，即本仓库克隆后的根路径）中可追溯、互联且持续复利的个人知识网络。来源证据以哈希快照保持不可变，正式知识位于中文分类目录，确定性操作使用 `脚本` 中的 Python 工具。

> **路径占位符约定**：`<知识库根>` = 知识库根目录（本仓库克隆后的根路径）；`<引擎路径>` = 含 `脚本/` 的 yushu-llm-wiki 引擎目录——克隆本仓库时为 `<知识库根>\引擎\yushu-llm-wiki`，作为 skill 安装时为其 skill 目录。

## 主动查询

回答事实性问题或用户提到一个主题时：

1. 读取 `<知识库根>\02-知识图谱\.llm-wiki\索引.md`。
2. 按标题、摘要、领域和标签选择 3 至 5 个相关页面。
3. 以库内页面为主要依据，用 `[[wikilink]]` 引用并给出证据与可信度。
4. 没有覆盖时明确说“知识库尚未覆盖该主题”，指出缺口和适合补充的来源。

不要把模型训练知识伪装成库内知识。主动读取不等于主动写入；个人信念、偏好、记忆和决策需要用户明确保存或确认摄取分析。

## 路由

**使用路径总览**：首次使用 → 初始化 → 导入资料 → 摄取分析 → 人工审核 → 生成知识 → 图片处理 → 维护 / QMD。

| 用户意图 | 必读工作流 |
|---|---|
| 首次使用：初始化空知识库（建目录/配置/索引） | `脚本/初始化知识库.py`（见快速命令） |
| 旧库升级、目录结构迁移 | `脚本/迁移目录.py`（辅助脚本说明） |
| 摄取文件、目录、网址或网页剪藏 | `工作流/摄取.md` |
| 超长来源（≥1 万词）需分章并行摄取，保证覆盖全文 | `工作流/长文摄取.md` |
| 文件夹同时含文字与图片，需按上下文命名图片 | `工作流/图片上下文命名.md` |
| 决定图片是否入库、按 L0-L3 分级处理（人工审核优先） | `工作流/图片分级入库.md` |
| 从知识库回答问题 | `工作流/查询.md` |
| 检查结构或语义质量 | `工作流/检查.md` |
| 保存当前综合答案 | `工作流/保存综合.md` |
| 生成知识图谱 | `工作流/图谱.md` |
| 处理审核队列 | `工作流/审核.md` |
| 修改、更新或归档既有页面（记录变更事件） | `工作流/变更记录.md` |
| 保存经验、决策、技能、想法或问题 | `工作流/捕获.md` |
| 重建索引、刷新 QMD、例行维护 | `工作流/维护.md` |

执行写入工作流前先读 `参考/路径约定.md` 和 `参考/知识模式.md`。创建页面时再读 `模板/各页面类型模板.md`。

### 辅助脚本

- `脚本/初始化知识库.py`：初始化空知识库——创建全部中文类型目录、`.llm-wiki` 元数据目录、`配置.md`、初始索引。**新库第一入口**。
- `脚本/迁移目录.py`：将旧英文目录结构迁移到当前中文目录结构（旧库升级、目录结构变更、LLM-Wiki 版本迁移时使用）。
- `脚本/检查章节覆盖.py`：长文摄取（`工作流/长文摄取.md`）的覆盖度校验——章级产物 `read_ranges` 并集必须无空洞覆盖全文。三态：PASS（exit 0）/ FAIL（exit 1：缺章/空产物/空洞/起点越界/逆序/声明与清单不符/谎报 complete）/ **BOUNDARY_REVIEW（exit 2：终点延伸读取，Manifest 边界可能偏窄，待人工裁决后扩展 line_end 并记录 coverage_revision）**。页码跳号仅警告；`--report` 输出批次报告（含边界修正记录）。

## 不可违反的规则

- 不修改、移动或删除 `01-原始资料` 中的文件。浏览器剪藏可能被外部程序续写，摄取前必须创建哈希快照，并以快照作为可追溯来源。
- 正式页面只写入 `02-知识图谱` 下对应中文类型目录。
- 更新页面采用增量合并，不静默覆盖冲突主张。
- **禁止静默覆盖**：修改、更新或归档既有页面（内容或状态）前，必须按 `工作流/变更记录.md` 写入 Change Event（`.llm-wiki/变更记录/{slug}/CHANGE_xxxxx.md`），记录 Old/New/Reason/Source/Agent/Reviewer；无法提供 Reason 与 Source 的修改视为无效。
- 页面变化后必须运行 `脚本/重建索引.py`，再运行 `脚本/检查知识库.py`。
- 只有全部页面与来源记录成功后才写摄取哨兵。
- QMD 失败不回滚 Wiki，但必须报告“检索层待刷新”。
- `.llm-wiki/索引.md` 由脚本生成，绝不手工编辑。
- 页面类型、状态、evidence_status、关系词汇与医学域字段以 `参考/知识模式.md` 和 `<知识库根>\AGENTS.md` 为准；医学实体使用 `domains: [medicine]` 并填写 population/severity/treatments/red_flags 等领域字段。
- 文件夹同时含文字与图片时，图片必须先按 `工作流/图片上下文命名.md` 处理：有文本依据（章节/页码/Caption/前后文）才重命名，无法确定的不命名并移入 `图片待判定/`，由用户决定是否调用视觉模型；绝不臆造图片含义。
- **图片入库目标固定为 `<知识库根>\91-媒体/`**（知识库根目录，与 `02-知识图谱` 平级）：图片本体 → `91-媒体/images/`（semantic_name 命名），元数据卡 → `91-媒体/metadata/`。入库后必须核查：目标图片与卡存在、知识页/visual 页引用路径可解析（visual 页用 `../../91-媒体/images/…`，`02-知识图谱` 其它页面用 `../91-媒体/images/…`），路径错误未修复前不得视为入库完成。
- **视觉模型（VLM）默认关闭**，不是知识库运行的前置条件；图片分级以人工审核优先（`工作流/图片分级入库.md`），`vision_model.enabled` 保持 false 直至用户决定接入。

## 快速命令

```powershell
# 初始化空知识库（新库第一入口）
py "<引擎路径>\脚本\初始化知识库.py" "<知识库根>"

# 图片上下文命名（只读分析 / 执行重命名）
py "<引擎路径>\脚本\图片上下文命名.py" "<文件夹>" --analyze
py "<引擎路径>\脚本\图片上下文命名.py" "<文件夹>" --apply

# 长文摄取：章节覆盖校验（read_ranges 并集无空洞；--report 写批次报告）
py "<引擎路径>\脚本\检查章节覆盖.py" --manifest "<覆盖清单.json>" --outdir "<分章分析目录>" --report "<批次报告.md>"

# 重建索引 + 完整检查
py "<引擎路径>\脚本\重建索引.py" "<知识库根>\02-知识图谱"
py "<引擎路径>\脚本\检查知识库.py" "<知识库根>\02-知识图谱" --json

# QMD 检索层（环境诊断 + 刷新）
qmd doctor
qmd update
qmd embed
```
