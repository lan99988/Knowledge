# AGENTS.md — LLM-Wiki 宪法

本文件是知识库（`<知识库根>`，即本仓库克隆后的根路径）的“宪法”，由用户拥有并可随 Wiki 演化而修订。引擎规则在 skill `yushu-llm-wiki` 内，本文件定义**本项目的知识模型与维护纪律**。

## 一句话定义

> 一个由人提供原始资料、由 LLM 持续编译和维护、以 Markdown Wiki 页面为核心、通过实体/概念/关系/来源形成互联知识网络，并能不断吸收新资料、修订旧知识的长期知识系统。

核心不是“把资料存起来”，而是“把资料逐渐编译成一个越来越好的知识世界”。

## 设计原则（不可违反）

> **Page-oriented, Claim-aware, Source-grounded, Relation-rich, LLM-maintained.**
> 以页面为载体、以 Claim 为知识单元、以来源为依据、以关系构成网络、由 LLM 持续维护。

- 不 Vector-first，不 Database-first。优先 Markdown + Git 把 v1.0 跑起来。
- Wiki 为核心，QMD/RAG 作为研究/补充检索机制，不消灭 RAG。

## 四层模型

```text
LLM-Wiki
│
├── ① Sources        原始资料（不可被 LLM 随意修改）
├── ② Wiki           编译后的知识（核心）
├── ③ Relations      页面之间的关系（双向链接 + 标准化关系）
└── ④ Rules          Wiki 如何被维护（本文件 + 知识模式.md）
```

真正的核心是 **Sources + Wiki**；Relations 与 Rules 是长期运行的基础设施。

## v1.0 知识模型

| 类型 | 中文目录 | 用途 | 是否独立页面 |
|---|---|---|---|
| `source` | 01-来源 | 原始资料 | ✅ |
| `concept` | 02-概念 | 抽象知识概念 | ✅ |
| `entity` | 03-实体 | 人/药物/疾病/组织/食物等 | ✅ |
| `framework` | 04-框架 | 分析框架与思考模型 | ✅ |
| `method` | 05-方法 | 可执行方法与流程 | ✅ |
| `skill` | 06-技能 | 可练习、可评估的能力 | ✅ |
| `technology` | 07-技术 | 技术体系、工具与实现 | ✅ |
| `theory` | 08-理论 | 解释性理论和学术模型 | ✅ |
| `principle` | 09-原则 | 原理、约束和经验法则 | ✅ |
| `decision` | 10-决策 | 选择、替代项、理由和结果 | ✅ |
| `experience` | 11-经验 | 个人实践、调试和复盘 | ✅ |
| `belief` | 12-信念 | 当前持有且允许修订的观点 | ✅ |
| `preference` | 13-偏好 | 稳定或情境化的偏好 | ✅ |
| `idea` | 14-想法 | 未验证创意与假设 | ✅ |
| `question` | 15-问题 | 未解决问题和知识缺口 | ✅ |
| `project` | 16-项目 | 项目目标、上下文与状态 | ✅ |
| `synthesis` | 17-综合 | 从多个页面形成的综合判断 | ✅ |
| `topic` | 18-主题 | 一组相关知识的导航页 / Map of Content | ✅ |
| `person` | 19-人物 | 人物/患者/个人的结构化档案（独立 Personal Domain） | ✅ |
| `visual` | 20-视觉 | L3 级图片构成的视觉知识实体（分级见 skill `工作流/图片分级入库.md`） | ✅ |

> `claim`、`relation`、`evidence` 不是独立页面，而是嵌入页面的知识单元。

## 状态枚举（status）

`draft | active | needs_review | outdated | disputed | archived`

- `draft`：新建未审，不能直接当作答案。
- `active`：当前有效、可作为答案。
- `needs_review`：出现新来源、冲突或不确定，需人工复核后才可信。
- `outdated`：已有更新证据，内容可能过期。
- `disputed`：存在争议或相互矛盾的主张，需裁决。
- `archived`：不再维护但保留历史，不参与常规查询。

## 证据状态（evidence_status，可选）

`established | supported | limited | conflicting | unknown`

医学与高 stakes 主张必须如实标注，避免把“某篇小样本研究”说成“医学已证明”。

## 关系词汇（标准化）

通用链接用 `[[wikilink]]` + `related`；语义化关系在“关系”小节用 `动词:: [[目标]]`：

```text
related_to  part_of  causes  associated_with  treated_with  prevents
measured_by  recommended_for  contraindicated_in  derived_from
supported_by  supersedes  follows  has_goal  applies
```

## 医学域约定

医学使用同一套基础模型，仅在 `entity` 页附加领域字段（`domains: [medicine]`）：

```yaml
domain: medicine
population:
severity:
diagnostic_criteria:
risk_factors:
treatments:
contraindications:
red_flags:
last_reviewed:
```

每个重要 Claim 至少能回溯：**Claim → Source（章节/页码/URL）→ 发布时间 → 版本**。
知识页面建议含三小节：**当前综合 / 历史与已淘汰信息 / 开放问题**。

## Source ≠ Truth 管线

```text
Source → Claim → Evidence → Current Synthesis
```

- `01-原始资料` 不可被修改；可变来源先做 SHA-256 快照。
- 同路径不同哈希 = 新版本，旧快照保留不覆盖。
- 编译流程：Extract → Synthesize → Verify → Integrate；LLM 写出来 ≠ 知识已进入 Wiki。

## 个人域隔离

世界事实（`scope: world`）与个人事实（`scope: personal`，如 `person` / `belief` / `experience`）必须分开，不相互污染。关系如 `User ─follows→ Resistance Training` 只在个人页表达。

## 维护纪律

- **页面文件名使用中文标题**（slug = 清洗后的 `title`，规则见 skill `参考/知识模式.md`「文件名」）；英文术语与旧 slug 写入 `aliases` 兜底，正文链接一律写中文 `[[wikilink]]`。
- **禁止静默覆盖**：修改、更新或归档既有页面（内容或状态）必须写入 Change Event（`.llm-wiki/变更记录/{slug}/CHANGE_xxxxx.md`），记录 Old/New/Reason/Source/Agent/Reviewer；无 Reason 与 Source 的修改视为无效。变更事件只记录编译层页面变化，`01-原始资料` 依然只读。
- 更新页面采用增量合并，不静默覆盖冲突主张；冲突双方都记录并进入审核队列。
- `review_after` 到期且仍为 `active` 的页面，维护时降级为 `needs_review` 或 `outdated`。
- 页面变化后必须运行 `重建索引.py` 与 `检查知识库.py`，索引由脚本生成，不手工编辑。
- 个人信念、偏好、记忆、决策需用户确认后才写入。
- 不自动删除孤立页、`archived` 页面或原始资料。
