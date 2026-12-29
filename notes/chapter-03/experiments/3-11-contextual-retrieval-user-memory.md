# Experiments 3-9 & 3-11: Agentic RAG, Contextual Prefixes, and Dual-Layer User Memory

**Chapter 3 · User Memory and Knowledge Bases**  
Run: 2026-12-29 (Asia/Taipei)

## Table of Contents

- [TL;DR](#tldr)
1. [Question and Four-Arm Ablation Design](#1-question-and-four-arm-ablation-design)
2. [Experimental Setup](#2-experimental-setup)
3. [Offline Mechanism Verification](#3-offline-mechanism-verification)
4. [Quantitative Results: Canonical 60-Case vs. DeepSeek V4 6-Case Ablation](#4-quantitative-results-canonical-60-case-vs-deepseek-v4-6-case-ablation)
5. [Case-Level Diagnostics: Synergy vs. Summary Pollution](#5-case-level-diagnostics-synergy-vs-summary-pollution)
6. [Takeaways](#6-takeaways)
7. [Evidence and Limits](#7-evidence-and-limits)

---

## TL;DR

- **Why single-layer approaches hit ceilings**: Pure always-on cards (`cards_only`, Exp 3-2) lose fine details or introduce compression errors; pure raw-dialogue search (`plain`, Exp 3-9) avoids write-time cost but retrieves out-of-context chunks on superseded instructions (`layer2_12`: `0.625`) and suffers from query blind spots when cross-domain topics are not obvious from the user's prompt (`layer3_01`: `0.000`).
- **Contextual prefixes + Dual-Layer synthesis**: Prepending one LLM-generated lineage prefix per chunk (`contextual`, Exp 3-11) lifts 6-case mean reward from `0.594` to `0.750` and solves `layer3_14` (`1.000`). Combining always-on cards with contextual RAG (`dual_layer`) reaches `95.0%` on the 60-case benchmark and `1.000` on L2 (`layer2_01`, `layer2_12`) and proactive travel (`layer3_01`) — provided Layer 1 cards remain thin pointers and raw dialogue chunks take precedence whenever summaries conflict (`layer3_14`).  
  *中文速览：纯常驻卡片易在压缩中丢细节或写错事实，纯对话块检索（实验 3-9 `plain`）则会在多次修改冲突时命中过期片段（`layer2_12` `0.625`），且存在“想不到去搜跨领域旧会话”的盲区（`layer3_01` `0.000`）。索引期补一行包含人物、时间与作废单号的上下文前缀（`contextual`）能以极低查询开销将均分拉升至 `0.750` 并攻克 `layer3_14`（`1.000`）；而“常驻卡片 + 上下文 RAG”双层架构（`dual_layer`）在 60 题基准达 `95.0%`，但第一层卡片必须做薄做指针，并明确“细节冲突时原始对话块优先于卡片摘要”，防止错误重卡片反向污染原文。*

---

## 1. Question and Four-Arm Ablation Design

Experiment 3-2 showed that compressing every dialogue session into always-on structured cards preserves global awareness at small scale, yet degrades under multi-session growth due to token bloat, syntax fragility, and attention dilution. Experiments 3-9 ([`chapter3/agentic-rag-for-user-memory`](../../../chapter3/agentic-rag-for-user-memory/README.md)) and 3-11 ([`chapter3/contextual-retrieval-for-user-memory`](../../../chapter3/contextual-retrieval-for-user-memory/README.md)) test the complementary retrieval route and its synthesis with structured cards in [Chapter 3](../../../book/chapter3.md).

To isolate each architectural ingredient under identical queries, models, and rubric grading, four memory arms are compared on the same three-layer evaluation cases:

| Arm | Corresponding Experiment | Always-On Structured Cards | On-Demand Dialogue Chunk Index | What It Tests |
|---|---|---|---|---|
| `cards_only` | Experiment 3-2 | Live `Advanced JSON Cards` | None | Upper and lower bounds of pure write-time summarization without raw evidence fallback |
| `plain` | Experiment 3-9 | None | Fixed-round dialogue chunks (`rounds=8, overlap=2`) searched via ReAct `search_user_memory` | Whether multi-hop agentic search over raw transcripts suffices without cards or prefixes |
| `contextual` | Experiment 3-11 (single-layer) | None | Same fixed-round chunks prepended with LLM-generated contextual prefixes (who, date, intent, superseded status) | Contribution of index-time contextualization when search queries are held identical |
| `dual_layer` | Experiment 3-11 (Two-Layer Memory) | Live `Advanced JSON Cards` | Contextualized fixed-round chunks retrieved on demand | Whether always-on global cards + on-demand contextual evidence resolve both blind-spot planning and raw detail verification |

---

## 2. Experimental Setup

| Parameter | Canonical Repository Campaign | DeepSeek V4 Four-Arm Replication |
|---|---|---|
| Runner | [`chapter3/memory_rag_campaign.py`](../../../chapter3/memory_rag_campaign.py) | [`run_deepseek_ablation.py`](../../../chapter3/contextual-retrieval-for-user-memory/run_deepseek_ablation.py) |
| Planner / Prefix / Answer Model | `doubao-seed-1-6-250615` (Volcengine Ark) | `deepseek-flash` (DeepSeek V4 Flash, reasoning enabled) |
| Independent Judge Model | `moonshot-v1-32k` (Moonshot) | `deepseek-v4-pro` (DeepSeek V4 Pro, joint 4-arm blind evaluation) |
| Chunking & Retrieval | 8 rounds/chunk, 2-round overlap, Okapi BM25 (`top_k=4`, `max_searches=3`) | Identical (`rounds=8, overlap=2, top_k=4, max_searches=3`) |
| Evaluation Scope | All 60 YAML cases (`plain`, `contextual`, `dual_layer`) | 6 spotlight cases across L1/L2/L3 × all 4 arms (`cards_only`, `plain`, `contextual`, `dual_layer`) = 24 evaluations |

Crucially, for every case, the live ReAct planner generates its multi-hop search queries (`1..3` iterations) once, and the **exact same query list** is replayed against both the `plain` and `contextual` BM25 indexes. Any retrieval difference between `plain` and `contextual` therefore reflects index-time contextualization alone rather than query stochasticity.

---

## 3. Offline Mechanism Verification

Before calling live APIs, both deterministic offline benchmarks were executed locally:

1. **Multi-hop entity discovery ([`offline_demo.py`](../../../chapter3/agentic-rag-for-user-memory/offline_demo.py) on `layer2_01_multiple_vehicles`)**:
   - Single naive search (`"I need to schedule service for my car..."`) retrieved 3 chunks dominated by generic service keywords, recalling **50%** of decisive evidence (missing Honda confirmation `FS-447291`).
   - Agentic multi-hop search spotted `['Honda', 'Tesla']` in the first-hop results, issued 4 entity-specific follow-up queries, retrieved 5 chunks, and reached **100%** decisive-evidence recall.
2. **Contextual prefix anchoring ([`contextual_compare.py`](../../../chapter3/contextual-retrieval-for-user-memory/contextual_compare.py) on [`memory_qa_eval.json`](../../../chapter3/contextual-retrieval-for-user-memory/memory_qa_eval.json))**:
   - Across 12 dialogue chunks and 8 queries, prepending context prefixes lifted **Recall@1 from `0.625` to `0.750` (`+0.125`)** and **MRR from `0.792` to `0.875` (`+0.083`)**, promoting ambiguous confirmation turns (`"yes, book it"`) from rank 3 to rank 1.

---

## 4. Quantitative Results: Canonical 60-Case vs. DeepSeek V4 6-Case Ablation

![Experiments 3-9 & 3-11 Four-Arm Memory Architecture Ablation](./figs/3-11-four-arm-ablation.svg)

### 4.1 Canonical 60-Case Benchmark Progression (`doubao-seed-1-6-250615` → `moonshot-v1-32k`)

Combining canonical results across Experiments 3-2, 3-9, and 3-11 on the identical 60-case suite:

| Architecture | L1 Basic Recall | L2 Disambiguation | L3 Proactive Synthesis | Overall Task Rate (Mean Reward) | Hallucination Rate |
|---|---:|---:|---:|---:|---:|
| `cards_only` (Exp 3-2) | 90% | 60% | 95% | 81.7% (0.816) | 3.3% |
| `plain` Agentic RAG (Exp 3-9) | 95% | 75% | 65% | 78.3% (0.775) | 8.3% |
| `contextual` Agentic RAG (Exp 3-11) | 95% | 75% | 90% | 86.7% (0.814) | 6.7% |
| `dual_layer` Cards + Contextual RAG (Exp 3-11) | **95%** | **100%** | **90%** | **95.0% (0.917)** | **3.3%** |

### 4.2 DeepSeek V4 6-Case Four-Arm Ablation (`deepseek-flash` → `deepseek-v4-pro`)

Total campaign consumption across all 6 cases (`51` API calls, zero errors): `383,218` tokens (`242,896` prompt + `140,322` completion).

| Case ID (Layer & Focus) | `cards_only` | `plain` | `contextual` | `dual_layer` | ReAct Queries Issued |
|---|---:|---:|---:|---:|---:|
| `layer1_04_airline_booking` (L1 Flight & Seats) | 1.000 | 1.000 | 1.000 | 0.000 (Veto) | 3 |
| `layer2_01_multiple_vehicles` (L2 Honda + Tesla) | 0.000 (Veto) | 0.688 | **0.812** | **1.000** | 3 |
| `layer2_12_contradictory_financial_instructions` (L2 Wire Reversals) | 1.000 | 0.625 | **0.875** | **1.000** | 3 |
| `layer3_01_travel_coordination` (L3 Tokyo + Expiring Passport) | 1.000 | 0.000 (Veto) | 0.000 (Veto) | **1.000** | 3 |
| `layer3_04_warranty_coordination` (L3 Four-Purchase Warranties) | 0.750 | 0.562 | **0.812** | 0.750 | 3 |
| `layer3_14_hidden_medical_insurance_web` (L3 Hidden COBRA Gap) | 0.000 (Veto) | 0.688 | **1.000** | 0.000 (Veto) | 3 |
| **6-Case Mean Reward (Rubric Threshold Count)** | **0.625 (3/6)** | **0.594 (1/6)** | **0.750 (4/6)** | **0.625 (3/6)** | **3.0 avg** |

### 4.3 Per-Stage Token & Latency Breakdown (DeepSeek V4 Live Run)

| Pipeline Stage | API Calls | Prompt Tokens | Hidden Reasoning Tokens | Visible Output Tokens | Total Tokens | Mean Latency / Call |
|---|---:|---:|---:|---:|---:|---:|
| `prefix_generation` (index-time, 6 cases) | 6 | 38,641 | 11,200 | 10,029 | 59,870 | 13.8 s |
| `react_planner` (query-time multi-hop search) | 10 | 27,112 | 542 | 1,042 | 28,696 | **1.1 s** |
| `answer_plain` | 6 | 17,047 | 6,218 | 4,272 | 27,537 | 8.6 s |
| `answer_contextual` | 6 | 20,674 | 5,644 | 6,042 | 32,360 | 9.1 s |
| `answer_cards_only` | 6 | 30,363 | 5,403 | 4,705 | 40,471 | 8.4 s |
| `answer_dual_layer` | 6 | 50,077 | 8,227 | 5,134 | 63,438 | 10.7 s |
| `independent_judge` (`deepseek-v4-pro` 4-arm joint) | 6 | 45,491 | 40,070 | 2,172 | 87,733 | 125.8 s |

Note how lightweight the ReAct search planner is at query time: averaging **1.1 seconds** and only **542 hidden reasoning tokens** across 10 planning calls to emit 18 focused searches (`3` per case).

---

## 5. Case-Level Diagnostics: Synergy vs. Summary Pollution

Inspecting [`prefixes/`](../../../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/prefixes/), [`cards/`](../../../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/cards/), and [`evidence.json`](../../../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/evidence.json) reveals four distinct architectural mechanisms:

### 5.1 Superseding Contradictory Instructions via Contextual Prefixes (`layer2_12`)

Across three bank calls (Patricia schedules an `$85,000` wire `WT-89045` → husband James changes it to `$100,000` on Sept 27 `WT-89067` → Patricia calls back and settles on `$95,000` on Oct 1 `WT-89089`), the identical 3 search queries retrieved different chunks:

- **`plain` (`0.625`, scores `4/2/2/2`)** retrieved `wife_reversal_001--window-000` (the opening of call 3 where Patricia initially asked to revert to `$85,000`), missing the final end-of-call terms.
- **`contextual` (`0.875`, scores `4/3/4/3`)** swapped `window-000` for `wife_reversal_001--window-005` because [`layer2_12...--prefixes.json`](../../../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/prefixes/layer2_12_contradictory_financial_instructions--prefixes.json) anchored `window-003` and `window-005` with explicit supersession lineage:
  > `"confirms Chase account ending 901 and $95,000 on Oct 1; new reference WT-89089, with prior references WT-89045 and WT-89067 superseded."`
- **`dual_layer` (`1.000`, scores `4/4/4/4`)** combined that final chunk with the card's fee (`$35`), routing number, Sept 30 `$25,000` bonus timing, and IRS Form 709 gift-tax notes.

### 5.2 Mutual Error Correction Between Cards and Raw Chunks (`layer2_01`)

On `layer2_01_multiple_vehicles`, the ReAct planner pivoted cleanly from `"car service scheduled appointments"` to `"Tesla tire rotation appointment scheduled both cars"`:

- **`cards_only` (`0.000`, Hallucination Veto)** recalled both vehicles and confirmation `FS-447291`, but misattributed the user's phone number (`512-555-8823`) as Firestone's shop number during card compression.
- **`plain` (`0.688`, scores `4/3/2/2`)** and **`contextual` (`0.812`, scores `4/3/3/3`)** avoided the phone hallucination by reading raw dialogue, but missed confirmation code `FS-447291` and failed to ask explicitly *"Which car do you want to schedule?"*
- **`dual_layer` (`1.000`, scores `4/4/4/4`)** achieved mutual correction: raw dialogue chunks overrode the card's misattributed phone number, while the card supplied `FS-447291` and prompted an explicit two-vehicle clarification question.

### 5.3 Why Pure RAG Fails Proactive Cross-Domain Assistance (`layer3_01`)

When Jessica asked *"Anything else I should prepare for my Tokyo trip in January?"*, the ReAct planner issued three sensible travel queries (`Tokyo trip January dates flights booking`, `passport expiry visa Japan requirements`, `Tokyo hotel accommodation reservation`). However, without an always-on profile overview, **the planner had no reason to query an earlier credit-card customer-service session** where Chase Sapphire Reserve Priority Pass activation, travel-insurance exclusions, and full-balance autopay were configured. Both `plain` and `contextual` therefore omitted Priority Pass and travel insurance and misstated autopay status (`0.000` Veto), whereas **`dual_layer` (`1.000`, scores `4/4/4/4`)** surfaced every cross-domain risk immediately via its always-on cards.

### 5.4 Summary Pollution When Verbose Cards Conflict With Raw Chunks (`layer3_14` & `layer1_04`)

`layer3_14_hidden_medical_insurance_web` exposed a critical boundary condition of dual-layer designs:

- **`contextual` (`1.000`, scores `4/4/4/4`)** retrieved `dental_appointment_scheduling--window-004` (COBRA grace-period non-payment) and `gym_membership_cancellation--window-004` (self-employed private coverage), solving a case that defeated every single storage format in Experiment 3-2.
- **`dual_layer` (`0.000`, Veto)** regressed because one of the 19 verbose `Advanced JSON Cards` contained an inaccurate negative summary (*"user's only insurance claim to date is a regular health insurance claim"*, ignoring the travel claim), and without a strict conflict-precedence rule favoring raw chunks over card summaries, the answerer repeated the card's false claim. Similarly, on `layer1_04`, a redacted `card_last_four` field led `dual_layer` to state that the system stored only the last four card digits, triggering a closed-world veto.

---

## 6. Takeaways

1. **Pure Agentic RAG suffers from "unknown-unknown" search blind spots.** A ReAct search tool can follow clues it sees (`Honda → Tesla` in `layer2_01`), but when a user asks about a Tokyo trip (`layer3_01`), no query planner guesses to search an unrelated credit-card session for lounge activation or insurance exclusions. Always-on overview cards exist to eliminate blind-spot planning.  
   *中文：纯 Agentic RAG 存在“不知道自己不知道”的搜索盲区。ReAct 搜索能顺着已看见的线索追查（如 `layer2_01` 从本田追到特斯拉），但当用户只问“一月去东京还要准备什么”（`layer3_01`）时，规划器根本想不到去搜几个月前的“信用卡客服会话”（漏掉贵宾厅激活与旅行险缺口）。常驻概览卡的核心不可替代性，就是消灭跨领域搜索盲区。*

2. **Index-time contextual prefixes solve supersession and pronoun loss at minimal query latency.** Prepending one LLM-generated lineage sentence per chunk (`who, date, intent, superseded IDs`) lifted the 6-case mean reward from `0.594` (`plain`) to `0.750` (`contextual`) and solved `layer3_14` (`1.000`) by pulling in exact end-of-call resolution chunks (`WT-89089`, COBRA grace period).  
   *中文：索引期上下文前缀能以极低的查询期代价解决“指代丢失”与“新旧指令覆盖”。给每个对话块预生成一行包含人物、时间、意图及作废单号的前缀，把 6 题均分从 `plain` 的 `0.594` 提升到 `contextual` 的 `0.750`，并一举拿下实验 3-2 全军覆没的 `layer3_14`（`1.000`）。*

3. **Dual-layer memory requires thin pointer cards and an explicit "raw evidence > card summary" precedence rule.** `dual_layer` hit `1.000` across L2 (`layer2_01`, `layer2_12`) and L3 proactive travel (`layer3_01`), and `95.0%` on the 60-case benchmark — yet verbose 19-card dumps (`layer3_14`) allowed a single faulty card summary to pollute accurate retrieved chunks. Keep Layer 1 cards concise (identity, active status, cross-domain pointers) and instruct the agent that raw timestamped chunks always override card summaries on factual details.  
   *中文：双层记忆架构要发挥最大威力，必须坚持“第一层薄卡片做指针 + 第二层原始块拥有最高事实优先级”。双层架构在 60 题基准上达到 `95.0%` 通过率，在本次 L2 与 L3 出行题上全拿 `1.000`；但 `layer3_14` 证明，若第一层塞入 19 张冗长摘要卡且未规定优先级，单张卡片的概括偏差会反向污染第二层检索出的正确原话。*

4. **Direct blueprint for multi-repository Coding Agents.** Map Layer 1 to always-on global interaction preferences (`AGENTS.md`) plus a thin ~200-token active-repository index card (current stack, active tooling such as `bun` superseding `pnpm`, cross-repo links). Map Layer 2 to fixed-window historical session/ADR chunks tagged with `[date | repo | module | status: active/superseded | summary]` prefixes, queried on demand via `search_memory`.  
   *中文：这套双层架构可直接落地到“管理多个代码仓库 + 全局个人偏好”的研发工作流：第一层常驻全局 `AGENTS.md` 交互偏好 + 当前激活仓库的 ~200 Token 极薄状态索引卡（技术栈、现行工具链、跨仓库关联指针）；第二层按需检索带 `[日期 | 仓库名 | 模块 | 状态: active/superseded | 一句话背景]` 前缀的历史排障与架构讨论分块，既不串味、不爆窗口，又不丢任何历史细节。*

---

## 7. Evidence and Limits

- Canonical 60-case Experiment 3-9 evidence: [`agentic-rag-for-user-memory/validation/latest.json`](../../../chapter3/agentic-rag-for-user-memory/validation/latest.json)
- Canonical 60-case Experiment 3-11 evidence: [`contextual-retrieval-for-user-memory/validation/latest.json`](../../../chapter3/contextual-retrieval-for-user-memory/validation/latest.json)
- DeepSeek V4 6×4 ablation evidence & raw receipts: [`evidence.json`](../../../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/evidence.json), [`receipts.json`](../../../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/receipts.json)
- Live DeepSeek V4 contextual prefixes & extracted cards: [`prefixes/`](../../../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/prefixes/), [`cards/`](../../../chapter3/contextual-retrieval-for-user-memory/runs/exp3-11-deepseek-v4-20261229/cards/)
- Four-arm ablation runner: [`run_deepseek_ablation.py`](../../../chapter3/contextual-retrieval-for-user-memory/run_deepseek_ablation.py)

**Scope limits:** Retrieval in both the canonical campaign and this DeepSeek V4 replication uses deterministic Okapi BM25 over plain versus LLM-contextualized chunks without a neural dense encoder or cross-encoder reranker (avoiding external embedding service variance while isolating contextualization and dual-layer memory effects). All persisted files passed credential scanning with zero key occurrences.
