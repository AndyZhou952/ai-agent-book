# 整理记录

这里集中保存整理说明、转写解释、原稿与正文来源，以及 Agent 补充。

## 第一章

- 记录日期：2026-11-08（Asia/Taipei）
- 正文：[第一章](../book/chapter1.md#思考题)
- 正文版本：`dbc046eb896ac4e39aa19c7774c8bf49583b89a6`
- 完整输入：[原始转写](chapter-01/raw/2026-11-08-input.raw.txt)

### 第 1 题 · 能力选择与任务瓶颈

- 原稿：[2026-11-08-q01-capability-bottleneck.raw.txt](chapter-01/raw/2026-11-08-q01-capability-bottleneck.raw.txt)

**整理说明**

保留了“个人助手优先上下文”和“不限定条件时偏向工具”两层判断，没有替用户合并成单一选项。

### 第 2 题 · 压缩、外置与子 Agent 隔离

- 原稿：[2026-11-08-q02-context-compression.raw.txt](chapter-01/raw/2026-11-08-q02-context-compression.raw.txt)

**整理说明**

按上下文将“店里”作为“之类”等口述杂音处理，保留关键节点的意思；将“外资按需检索”整理为“外置，需要时检索”；将“一口用子agent”整理为“用子 Agent”。

**Agent 补充**

这里要区分累计缓存读取量与轨迹长度：原题讨论前者的近似二次增长。书中参考提纲也强调按阈值批量压缩、外置结果和子 Agent 隔离，避免每轮重建缓存。见[第一章参考答案第 2 题](../book/reference-answers.md#第一章-ai-agent-入门)。

### 第 3 题 · 自主模型与确定性约束如何共存

- 原稿：[2026-11-08-q03-harness-and-autonomy.raw.txt](chapter-01/raw/2026-11-08-q03-harness-and-autonomy.raw.txt)

**整理说明**

把探索性任务与固定流程分开组织；原稿“彻底杜绝其他可能性”在此具体表达为限定执行顺序、排除其他路径。

**Agent 补充**

“排除其他路径”的保证取决于约束是否覆盖全部实际执行入口，不能由模型口头承诺流程顺序来保证。正文强调执行前、上下文之外的验证机制，见[第一章护栏部分](../book/chapter1.md)。

### 第 4 题 · 循环诱因、重复检测与人工接管

- 原稿：[2026-11-08-q04-loop-termination.raw.txt](chapter-01/raw/2026-11-08-q04-loop-termination.raw.txt)

**整理说明**

按重复调用检测的上下文，将“after we have a dash”理解为“达到设定阈值后”；将“human loop”统一为 human-in-the-loop。

**其他记录**

具体阈值留待实现时按任务设定。

### 第 5 题 · 从感知、行动、策略观察 DeepSeek

- 原稿：[2026-11-08-q05-deepseek-product-observation.raw.txt](chapter-01/raw/2026-11-08-q05-deepseek-product-observation.raw.txt)

**整理说明**

全部表述保留为个人使用观察；将有关沙盒、开源和免费的解释明确标为推测，未写成已确认的因果关系。

**Agent 补充**

此处沿用你对产品功能的观察，没有核实产品当前能力或内部架构。原稿把 thinking 放在行动维度，整理版保留该使用体验；做架构分析时，还可把“如何推理和选工具”与“实际可执行哪些动作”区分开。对照依据为[第一章的产品比较与护栏讨论](../book/chapter1.md)。

### 第 6 题 · 航班客服采用混合模式

- 原稿：[2026-11-08-q06-hybrid-booking-workflow.raw.txt](chapter-01/raw/2026-11-08-q06-hybrid-booking-workflow.raw.txt)

**整理说明**

结合客服输入风险语境，将“drill breaking”理解为 jailbreak；将“转化成 rules”理解为把用户输入映射到既有规则和工具可处理的形式；将“返还款”整理为“退款”。

### 第 7 题 · 根据工具和参数进行动态风险评级

- 原稿：[2026-11-08-q07-parameter-aware-risk.raw.txt](chapter-01/raw/2026-11-08-q07-parameter-aware-risk.raw.txt)

**整理说明**

结合动态风险评级的上下文，将“We sell the classifier”理解为 risk classifier；将分类器与规则检查组织为“辅助筛查 + 确定性最终检查”，保留原稿对规则判断的偏好。

**Agent 补充**

结构化字段与正则检查可以成为确定性规则的一部分，但不能据此保证全面防住提示注入。正文还要求高风险复核在上下文之外、动作生效之前完成，见[第一章护栏部分](../book/chapter1.md)。

### 第 8 题 · 受限动作空间适用的场景

- 原稿：[2026-11-08-q08-restricted-action-space.raw.txt](chapter-01/raw/2026-11-08-q08-restricted-action-space.raw.txt)

**整理说明**

将英文短答整理为中文，保留原有简短程度；没有替用户扩写案例。

**其他记录**

当前答案只给出适用场景，尚未展开具体案例与原因。

### 第 9 题 · 用户暂未响应时如何移交控制

- 原稿：[2026-11-08-q09-human-handoff.raw.txt](chapter-01/raw/2026-11-08-q09-human-handoff.raw.txt)

**整理说明**

将对产品的观察与自己的设计原则分开；整理假设下可继续的低风险工作，以及缺少确认时应暂停的高风险工作。

**其他记录**

“一两分钟”仅保留为个人观察中的例子，不是统一的产品等待时限。

### 第 10 题 · 可能随模型能力演进的工程手段

- 原稿：[2026-11-08-q10-evolving-engineering-techniques.raw.txt](chapter-01/raw/2026-11-08-q10-evolving-engineering-techniques.raw.txt)

**整理说明**

将“React”规范为此处语境下的“ReAct”；将口述“严谨的约束，啊，采样”整理为“严格的约束采样”；保留参考答案启发与个人首先想到的例子的来源区别。未保留与回答论点无关的口述年份。

**Agent 补充**

格式补丁收益降低，并不表示高风险操作可以省略确定性格式校验；外部知识库也不意味着必然消失。题目所附的[第一章参考答案第 10 题](../book/reference-answers.md#第一章-ai-agent-入门)保留了这些适用边界。

### 重点摘记

结合第 10 题，将 `reasoning o1` 理解为推理能力增强后逐渐内化的显式推理提示，将 `json format` 理解为输出格式修复；`GONE` 表达这些能力补丁可能被内化、收益降低。这一解释针对具体补丁，Harness 的约束与验证仍是本次笔记的关注点。

## 第二章

- 记录日期：2026-12-22（Asia/Taipei）
- 正文：[第二章](../book/chapter2.md)
- 实验代码：[local_llm_serving](../chapter2/local_llm_serving/)
- 原始证据：[exp2-1-qwen3-0.6b-20261222-m5pro](../chapter2/local_llm_serving/runs/exp2-1-qwen3-0.6b-20261222-m5pro/manifest.json)

### 实验 2-1 · Local LLM Serving and Tool Calling

- 完成时间：2026-12-22（Asia/Taipei）
- 运行环境：Apple M5 Pro，macOS 26.4.1 arm64，Python 3.12.3，Ollama 0.40.25
- 模型：`qwen3:0.6b`，digest `7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435`

**生成说明**

报告根据本次真实运行结果整理，不是对书稿的复述。临时安装的 Ollama、Python 虚拟环境、tokenizer 缓存和拉取的模型已清理，保留运行证据与 benchmark 输出。数据来自单机、单模型的一次运行；吞吐、TTFT 和工具选择行为不外推到其他硬件或提示词。

### 实验 2-4 · Prompt Engineering Ablation on τ-bench

- 记录日期：2026-12-25（Asia/Taipei）
- 报告：[2-4-prompt-engineering.md](chapter-02/experiments/2-4-prompt-engineering.md)
- 实验代码：[prompt-engineering](../chapter2/prompt-engineering/)
- 正式运行：[exp2-4-kimi-k3-20260730-v7](../chapter2/prompt-engineering/runs/exp2-4-kimi-k3-20260730-v7/comparison.json)

**生成说明**

报告使用仓库中已有的 Kimi K3 正式运行结果，并补充了 τ-bench 框架的结构与样例。本地 `qwen3.5:27b` 只做了可行性检查：模拟用户的 1024 token 输出预算被推理用尽，返回空内容；未形成新的本地 campaign。临时 Ollama、Python 环境、模型副本和 KV cache 已清理。

### 实验 2-5 · Prompt Injection Attack and Defense

- 完成时间：2026-12-25（Asia/Taipei）
- 实验代码：[prompt-injection](../chapter2/prompt-injection/)
- 正式证据：[exp2-5-kimi-k3-20260730-v1](../chapter2/prompt-injection/validation/runs/exp2-5-kimi-k3-20260730-v1/manifest.json)
- 本地复现：[exp2-5-qwen3-0.6b-20261225](../chapter2/prompt-injection/runs/exp2-5-qwen3-0.6b-20261225/manifest.json)

**生成说明**

报告同时分析仓库已有的 Kimi K3 正式运行和本次 qwen3:0.6b 本地复现。本地运行的 `partial` 状态来自小模型有时不调用 `read_webpage`，导致“攻击通道已执行”和“来源标记可见”两个 gate 失败；60 次试验均已完成。临时 Ollama、模型和下载缓存已清理，已有 `qwen3.5:27b` 未改动。报告中的 README gpt-4o-mini 表格只是历史参考，不是本次重跑结果。

## 第三章

- 记录日期：2026-12-29（Asia/Taipei）
- 正文：[第三章](../book/chapter3.md)
- 实验代码：[user-memory](../chapter3/user-memory/)、[user-memory-evaluation](../chapter3/user-memory-evaluation/)
- 仓库基线证据：[20260730T043652Z-3_1_and_3_2-16200e94](../chapter3/user-memory/validation/runs/20260730T043652Z-3_1_and_3_2-16200e94/evidence.json)
- DeepSeek V4 实测证据：[exp3-2-deepseek-v4-20261226](../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/evidence.json)

### 实验 3-2 · Memory Strategy Comparison Across Four Storage Formats

- 完成时间：2026-12-26 至 2026-12-29（Asia/Taipei）
- 报告：[3-2-memory-strategy-comparison.md](chapter-03/experiments/3-2-memory-strategy-comparison.md)
- 被测模型与裁判：`deepseek-flash`（记忆写入与回答）+ `deepseek-v4-pro`（独立四维 Rubric 裁判，含幻觉一票否决）

**生成说明**

报告同时对照仓库已有的 60 题 × 4 模式正式基线（`doubao-seed-1-6-250615` + `moonshot-v1-32k`）与本次 6 道跨层高分化用例 × 4 模式（共 24 组）的 DeepSeek V4 实测结果，并补充了 `ConversationalAgent` 与 `BackgroundMemoryProcessor` 分离架构下的两轮交互式同名医生消歧与排班更新实测。为适配 DeepSeek V4，给 `chapter3/user-memory` 与 `chapter3/user-memory-evaluation` 补齐了 `deepseek` provider 与流式 `reasoning_content` 回传支持，未改动官方 `validation/latest.json` 与 `run_evaluation.py`。所有落盘产物均经过密钥扫描确认不含任何凭证。

### 实验 3-9 & 3-11 · Agentic RAG, Contextual Prefixes, and Dual-Layer User Memory

- 完成时间：2026-12-29（Asia/Taipei）
- 报告：[3-11-contextual-retrieval-user-memory.md](chapter-03/experiments/3-11-contextual-retrieval-user-memory.md)
- 实验代码：[agentic-rag-for-user-memory](../chapter3/agentic-rag-for-user-memory/)、[contextual-retrieval-for-user-memory](../chapter3/contextual-retrieval-for-user-memory/)
- 仓库基线证据：[3-9 latest.json](../chapter3/agentic-rag-for-user-memory/validation/latest.json)、[3-11 latest.json](../chapter3/contextual-retrieval-for-user-memory/validation/latest.json)
- DeepSeek V4 四臂消融证据：[exp3-11-deepseek-v4-20261229](../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/evidence.json)

**生成说明**

先运行了 `offline_demo.py`（`layer2_01` 多跳检索对比）与 `contextual_compare.py`（上下文化前缀离线 BM25 对比），随后在同一组 6 道跨层代表用例（含正文点名的 `layer2_01` 多辆车、`layer2_12` 夫妻三次修改电汇、`layer3_01` 东京出行护照预警及实验 3-2 难题 `layer3_04`、`layer3_14`）上，用 `deepseek-flash`（前缀生成、ReAct 搜索规划与回答）+ `deepseek-v4-pro`（四臂同场独立评审）完成了 `cards_only`（实验 3-2）、`plain`（实验 3-9）、`contextual`（实验 3-11 单层）与 `dual_layer`（实验 3-11 双层架构）共 24 组受控消融。未改动官方 `memory_rag_campaign.py` 与 `validation/latest.json`，所有落盘证据均通过零凭证扫描。

## 第四章

- 记录日期：2026-12-29（Asia/Taipei）
- 正文：[第四章](../book/chapter4.md)
- 实验代码：[active-tool-discovery](../chapter4/active-tool-discovery/)
- 仓库基线证据：[rerun_20260825](../chapter4/active-tool-discovery/validation/experiment_4_1/rerun_20260825/summary.json)
- DeepSeek V4 实测证据：[exp4-1-deepseek-v4-20261229](../chapter4/active-tool-discovery/runs/exp4-1-deepseek-v4-20261229/evidence.json)

### 实验 4-1 · Active Tool Discovery, Prefix KV Cache, and Cross-Model Trade-Offs

- 完成时间：2026-12-29（Asia/Taipei）
- 报告：[4-1-active-tool-discovery.md](chapter-04/experiments/4-1-active-tool-discovery.md)
- 实测模型：`deepseek-flash`（8 任务 × 全量注入 / 检索预筛选 / 主动发现 = 24 组 + 工具集规模曲线 + 服务端 KV Cache 前缀不变性对照），并联合分析仓库 `qwen3:4b` 正式 127-MCP 实测及 `gpt-4o-mini` / `gpt-5.6-luna` 对照记录

**生成说明**

为 `chapter4/active-tool-discovery/demo.py` 接入了 `DEEPSEEK_API_KEY` 支持，并通过独立脚本 `run_deepseek_study.py` 完整采集了 `api.deepseek.com` 返回的逐轮计费输入 token、`prompt_cache_hit_tokens`、`prompt_cache_miss_tokens` 与 `reasoning_tokens`。报告如实记录了本地 `qwen3:4b` 正式运行中“两组完成率均 3/3（未体现书稿预期准确率提升，但提速 3.90 倍、初始前缀缩小 40.6 倍且轨迹含绕路与过早结束）”以及本次 `LocalEmbedder` 词袋哈希在部分任务上被堆砌关键词的通用工具描述抢占排名的边界条件。未改动官方 `validation/` 证据，所有落盘文件均通过零凭证扫描。
