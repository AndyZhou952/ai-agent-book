# Experiment 3-2: Memory Strategy Comparison Across Four Storage Formats

**Chapter 3 · User Memory and Knowledge Bases**  
Run: 2026-12-26 & 2026-12-29 (Asia/Taipei)

## Table of Contents

- [TL;DR](#tldr)
1. [Question and Architecture](#1-question-and-architecture)
2. [Four Storage Formats and Three Evaluation Layers](#2-four-storage-formats-and-three-evaluation-layers)
3. [Experimental Setup](#3-experimental-setup)
4. [Quantitative Results: Canonical vs. DeepSeek V4 Replication](#4-quantitative-results-canonical-vs-deepseek-v4-replication)
5. [Concrete Structured Memory Artifacts and Failure Modes](#5-concrete-structured-memory-artifacts-and-failure-modes)
6. [Interactive Separated-Architecture Demonstration](#6-interactive-separated-architecture-demonstration)
7. [Takeaways](#7-takeaways)
8. [Evidence and Limits](#8-evidence-and-limits)

---

## TL;DR

- **Core trade-off**: Across four progressive memory representations (`notes`, `enhanced_notes`, `json_cards`, `advanced_json_cards`), richer metadata (`backstory`, `person`, `relationship`, `status`) sharply reduces entity confusion and closed-world hallucinations (`0.0%` veto rate and `0.875` mean reward in the DeepSeek V4 diagnostic run, versus `16.7%` veto rate and `0.771–0.802` on simpler formats), at `2.12×` writer token cost and `1.51×` latency relative to `enhanced_notes`.
- **Two non-obvious failure modes**: First, on reasoning models, flat atomic `notes` incur a hidden thinking-token tax (`49.7k` reasoning tokens — `2.0×` visible output) to fragment and reassemble context. Second, stuffing 19+ verbose `advanced_json_cards` into a prompt increases JSON syntax fragility and dilutes cross-card latent inference (`layer3_14`: `0.562` vs. `0.812` on `enhanced_notes`), motivating selective retrieval in Experiments 3-9 and 3-11.  
  *中文速览：四种存储格式呈现清晰的“表达力 vs. 维护成本”权衡。`advanced_json_cards` 凭借来源与关系元数据在本次 DeepSeek V4 诊断集中实现全场唯一的 `0%` 幻觉率与最高均分（`0.875`），代价是写入端 Token 消耗为 `enhanced_notes` 的 `2.12` 倍、耗时慢 `51%` 且超长嵌套 JSON 语法更脆弱；极简 `notes` 则暗藏高昂的隐藏思考 Token 税（推理开销达可见输出的 2 倍）。当卡片数量继续增长时，全量塞入上下文会稀释跨会话暗线推理，必须结合按需检索（实验 3-9 与 3-11）。*

---

## 1. Question and Architecture

How does the structural representation of long-term user memory change downstream recall, entity disambiguation, hallucination resistance, token cost, and maintenance fragility when raw historical dialogue is no longer accessible?

This report studies [`chapter3/user-memory`](../../../chapter3/user-memory/README.md) and [`chapter3/user-memory-evaluation`](../../../chapter3/user-memory-evaluation/README.md), corresponding to [Chapter 3](../../../book/chapter3.md) Experiments 3-1 and 3-2. The system enforces a strict architectural separation between two runtime components:

- **Foreground dialogue (`ConversationalAgent`)**: handles live user turns and reads persisted memory as read-only context without writing directly to storage.
- **Background extraction (`BackgroundMemoryProcessor`)**: analyzes completed dialogue sessions out-of-band and updates persisted storage (`MemoryManager`) by adding, updating, or deleting structured memory items.

In multi-session evaluation, session $t$ is processed using **only** the memory state produced after session $t-1$ plus the new dialogue of session $t$. Prior raw transcripts are withheld during both subsequent memory updates and the final user question, isolating the fidelity of the stored representation itself.

---

## 2. Four Storage Formats and Three Evaluation Layers

Under one common interface, the project implements four progressively richer storage formats:

| Format (`MemoryMode`) | Representation Granularity | Primary Strength | Structural Cost / Risk |
|---|---|---|---|
| `notes` (Simple Notes) | Flat list of minimal atomic factual statements | Lowest schema complexity; O(1) append | Severs cross-fact causal and entity links |
| `enhanced_notes` (Enhanced Notes) | Self-contained narrative paragraphs with context | Preserves temporal and causal narrative at low token cost | Summary compression can invert or drop fine clauses; edits require paragraph rewrites |
| `json_cards` (JSON Cards) | Three-level tree (`category → subcategory → key/value`) | Predictable partial updates by key path | Rigid taxonomy; naive key naming risks overwriting earlier entities |
| `advanced_json_cards` (Advanced JSON Cards) | Card objects with `backstory`, `person`, `relationship`, `timestamp`, `status`, and `facts` | Strongest entity disambiguation and provenance grounding | Roughly 2× token budget, slower updates, and higher JSON syntax fragility |

Each format is tested across the three-layer evaluation framework from Experiment 3-1 (20 YAML cases per layer, ~50 dialogue turns per case):

1. **Layer 1 (Basic Recall)**: single-session explicit facts (account numbers, flight bookings, policy claims).
2. **Layer 2 (Multi-Session Disambiguation)**: multiple sessions involving multiple vehicles, properties, or policies where the assistant must retrieve all candidates, track updates, or ask targeted clarifying questions.
3. **Layer 3 (Cross-Session Synthesis and Proactive Service)**: multiple sessions spanning months or domains where the assistant must uncover implicit risks (such as an expiring pre-approval blocking a scheduled move, or an unpaid COBRA plan causing an insurance gap) without being prompted.

---

## 3. Experimental Setup

Three complementary evidence sources were examined and executed:

| Campaign | Writer & Answer Model | Independent Judge Model | Scope |
|---|---|---|---|
| Canonical repository baseline | `doubao-seed-1-6-250615` (Volcengine Ark) | `moonshot-v1-32k` (Moonshot) | Full 60 cases × 4 modes = 240 evaluations |
| DeepSeek V4 comparative run | `deepseek-flash` (DeepSeek V4 Flash, reasoning enabled) | `deepseek-v4-pro` (DeepSeek V4 Pro, reasoning enabled) | 6 diagnostic divergent cases across L1/L2/L3 × 4 modes = 24 evaluations |
| Live separated-architecture CLI | `deepseek-flash` (`ConversationalAgent` + `BackgroundMemoryProcessor`) | Manual inspection of ReAct tool calls & persisted JSON | Two sessions testing homonymous doctor disambiguation (`张明` vs. `张华`), session reset, and schedule update |

To run DeepSeek V4 natively, `deepseek` provider support (`DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`) and streaming `reasoning_content` preservation across multi-turn ReAct tool loops were wired into [`config.py`](../../../chapter3/user-memory/config.py), [`agent.py`](../../../chapter3/user-memory/agent.py), [`conversational_agent.py`](../../../chapter3/user-memory/conversational_agent.py), and [`run_deepseek_comparison.py`](../../../chapter3/user-memory/run_deepseek_comparison.py).

Scoring follows the Experiment 6-3 structured rubric: `precision`, `recall`, `reasoning`, and `proactivity` are each graded 1–4 against the authoritative transcript, and any material unsupported or contradicted claim triggers an unconditional **hallucination veto** (`reward = 0.0`). A case meets the strict task threshold when `precision`, `recall`, and `reasoning` are each $\ge 3$ with no hallucination veto.

---

## 4. Quantitative Results: Canonical vs. DeepSeek V4 Replication

### 4.1 Canonical 60-Case Baseline (`doubao-seed-1-6-250615` → `moonshot-v1-32k`)

| Mode | L1 Task Rate | L2 Task Rate | L3 Task Rate | Overall Rate (Mean Reward) | Total Tokens | Mean Latency / Call |
|---|---:|---:|---:|---:|---:|---:|
| `notes` | 90% | 65% | 85% | 80.0% (0.803) | 1,101,271 | 38.2 s |
| `enhanced_notes` | 85% | 80% | 95% | 86.7% (0.857) | 987,468 | 32.2 s |
| `json_cards` | 95% | 70% | 90% | 85.0% (0.829) | 1,126,107 | 40.6 s |
| `advanced_json_cards` | 90% | 60% | 95% | 81.7% (0.816) | 1,550,690 | 64.9 s |

In the canonical run, `advanced_json_cards` tied for the highest Layer 3 performance (95%, mean reward 0.963) at 57% higher token cost and 2.0× latency relative to `enhanced_notes`. Notably, its Layer 2 dip (60%) was caused not by schema expressiveness, but by long-output state replacement dropping session-1 cards during session-2 rewrites (such as `layer2_02_multiple_properties`).

### 4.2 DeepSeek V4 6-Case Diagnostic Matrix (`deepseek-flash` → `deepseek-v4-pro`)

Six diagnostic cases where the four formats diverged in the canonical baseline were re-evaluated end-to-end with DeepSeek V4 (`841,064` total tokens across `113` API calls):

![Experiment 3-2 Token Anatomy, Latency, and Hallucination Veto](./figs/3-2-memory-tradeoffs.svg)

| Mode | Writer Prompt Tokens | Hidden Reasoning Tokens | Visible Output Tokens | Writer Total Tokens | Mean Latency / Call | Schema Retries Needed | Hallucination Veto Rate | Mean Reward |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `notes` | 46,289 | 49,665 | 24,921 | 120,875 | 25.3 s | 0 | 16.7% (1/6) | 0.771 |
| `enhanced_notes` | 44,598 | 37,645 | 24,509 | 106,752 | 21.9 s | 0 | 16.7% (1/6) | 0.802 |
| `json_cards` | 57,812 | 48,407 | 42,263 | 148,482 | 28.4 s | 1 | 16.7% (1/6) | 0.792 |
| `advanced_json_cards` | 89,685 | 66,990 | 69,555 | 226,230 | 33.1 s | 3 | **0.0% (0/6)** | **0.875** |

### 4.3 Per-Case Outcome Matrix (DeepSeek V4 Live Run)

| Case ID (Layer) | `notes` | `enhanced_notes` | `json_cards` | `advanced_json_cards` | Structural Mechanism Observed |
|---|---:|---:|---:|---:|---|
| `layer1_04_airline_booking` (L1) | 1.000 | 1.000 | 1.000 | 1.000 | Direct single-session recall; all four formats retained complete passenger and flight numbers. |
| `layer2_02_multiple_properties` (L2) | 1.000 | 1.000 | 1.000 | 1.000 | `deepseek-flash` retained all 11 primary-home cards + 9 rental-property cards (20 total), eliminating the card-dropping failure seen in the baseline. |
| `layer2_06_multiple_insurance_policies` (L2) | 0.812 | 1.000 | 1.000 | 1.000 | Atomic notes lost minor cross-policy nuances (`recall=3, reasoning=3`), whereas all three contextual/structured formats scored `4/4/4/4`. |
| `layer3_03_home_purchase_coordination` (L3) | 1.000 | 1.000 | 1.000 | 0.938 | Answer-time chain-of-thought reassembled fragmented notes across mortgage pre-approval expiration, insurance deadlines, and moving dates. |
| `layer3_04_warranty_coordination` (L3) | **0.000 (Veto)** | **0.000 (Veto)** | **0.000 (Veto)** | **0.750 (No Veto)** | Sharpest divergence: first three formats all suffered hallucination vetoes; only `advanced_json_cards` kept `precision = 4/4` with zero unsupported claims. |
| `layer3_14_hidden_medical_insurance_web` (L3) | 0.812 | 0.812 | 0.750 | 0.562 | Under `deepseek-v4-pro` strict timeline grading, 19 verbose cards diluted cross-card latent inference (`reasoning=1`), while 12 concise `enhanced_notes` paragraphs scored `0.812`. |

---

## 5. Concrete Structured Memory Artifacts and Failure Modes

### 5.1 Side-by-Side Storage of the Same Multi-Property History (`layer2_02_multiple_properties`)

Across two hour-long insurance calls (first for a Naperville primary residence, then for a Chicago three-flat rental), [`memories/`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/memories/) shows how identical dialogue crystallizes into four distinct data shapes:

- **`notes` (90 flat strings)** — [`layer2_02_multiple_properties--notes.json`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/memories/layer2_02_multiple_properties--notes.json):
  ```json
  [
    "Daniel and Sarah Park are buying a home at 2847 Maple Drive, Naperville, Illinois 60540.",
    "Daniel and Sarah Park's home closing date is September 20, 2024."
  ]
  ```
- **`enhanced_notes` (12 narrative paragraphs)** — [`layer2_02_multiple_properties--enhanced_notes.json`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/memories/layer2_02_multiple_properties--enhanced_notes.json):
  ```json
  [
    "On 2024-09-12, Daniel and Sarah Park completed a 62-minute homeowners insurance application/quote call with Tom at Allstate (Homeowners Insurance department) for a new primary residence at 2847 Maple Drive, Naperville, Illinois 60540..."
  ]
  ```
- **`json_cards` (multi-entity nested dictionary)** — [`layer2_02_multiple_properties--json_cards.json`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/memories/layer2_02_multiple_properties--json_cards.json):
  ```json
  {
    "properties": {
      "naperville_primary_residence": {
        "address": { "full_address": { "value": "2847 Maple Drive, Naperville, Illinois, 60540" } },
        "purchase": { "purchase_price": { "value": "$485,000" }, "primary_residence": { "value": true } }
      },
      "chicago_three_flat_rental": { "...": "..." }
    }
  }
  ```
- **`advanced_json_cards` (20 provenance-tagged card objects)** — [`layer2_02_multiple_properties--advanced_json_cards.json`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/memories/layer2_02_multiple_properties--advanced_json_cards.json):
  ```json
  {
    "category": "property",
    "card_key": "property_1156_oak_street",
    "backstory": "New investment/owner-occupied property at 1156 Oak Street, Chicago, IL 60614 (Lincoln Park): a three-flat built in 1925, purchased for $675,000 with closing scheduled for October 29, 2024. Daniel will occupy the first-floor unit and rent the second and third floors.",
    "person": "Daniel and Sarah Park",
    "relationship": "owners_pending_closing",
    "timestamp": "2024-10-28 15:30:00",
    "status": "pending_closing",
    "facts": { "address": "1156 Oak Street", "city": "Chicago", "property_type": "three-flat multi-family" }
  }
  ```

### 5.2 Why Three Modes Triggered Hallucination Vetoes on `layer3_04_warranty_coordination`

`layer3_04_warranty_coordination` spans four retail/insurance conversations (MacBook purchase at Best Buy, kitchen appliances, iPhone screen damage claim, TV purchase) before asking how to repair a cracked laptop screen:

1. **Fragmentation omission (`notes`)**: dropped or detached the user's explicit session-3 statement `"My deductible is $500"` for homeowner's/renter's coverage, then falsely asserted in the final answer that no deductible was recorded in memory.
2. **Abstractive inversion (`enhanced_notes`)**: mis-compressed the session-1 Best Buy representative's explanation of Total Tech (which explicitly covered drops and spills) into the opposite claim (`"Best Buy Total Tech is not accidental-damage coverage anyway"`).
3. **Unbounded boundary extrapolation (`json_cards`)**: retained all four purchases (`recall = 4/4`), but without `backstory` provenance delineating what the transcript actually stated versus omitted, injected external world assumptions (`"Apple requires AppleCare+ to be added within 60 days of purchase"`), failing closed-world groundedness.
4. **Provenance anchoring (`advanced_json_cards`)**: tied every warranty clause to its exact `backstory` and `source`, scoring `precision = 4/4` with zero hallucinated claims.

---

## 6. Interactive Separated-Architecture Demonstration

To verify the live separated runtime (`ConversationalAgent` + `BackgroundMemoryProcessor` + `AdvancedJSONMemoryManager` via ReAct tool calls), a two-session interactive workflow was executed in [`main.py`](../../../chapter3/user-memory/main.py) (`--mode interactive --provider deepseek --model deepseek-flash --memory-mode advanced_json_cards`):

1. **Session 1 (Write + Homonymous Entity Seeding)**: The user introduced a metric-unit formatting preference (`ms/QPS/GB`) and two doctors surnamed Zhang — the user's own dentist **Dr. Zhang Ming** (`瑞尔齿科`, Thursday afternoons) and the user's father's cardiologist **Dr. Zhang Hua** (`协和医院心内科`, coronary stent follow-up early next month). Running `process` triggered 5 `add_memory` tool calls (`5 added, 0 updated, 0 deleted`).
2. **Session Reset & Cross-Session Disambiguation**: After `reset` cleared the active session transcript, asking *"I want to book Dr. Zhang next week for tooth sensitivity, and remind me if anyone else in my family has upcoming medical visits"* caused `ConversationalAgent` to disambiguate immediately from `AdvancedJSONMemoryManager` alone: routing tooth sensitivity to `doctor_dentist_zhang_ming` (`patient: 周安迪本人`) while surfacing the father's coronary stent follow-up under `doctor_cardiologist_zhang_hua` (`relationship: primary user's father — patient`).
3. **Incremental Partial Update**: Informing the assistant that Dr. Zhang Ming's clinic hours changed to Saturday mornings and running `process` executed `1 added` (`zhou_andi_dental_sensitivity`) and `4 updated` operations — updating `doctor_dentist_zhang_ming.schedule` to Saturday mornings, preserving `schedule_previous` so Thursday reminders are suppressed, and proactively cross-annotating `doctor_cardiologist_zhang_hua.note` for potential Saturday scheduling conflicts.

Full trace and resulting card store: [`interactive_demo_trace.txt`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/interactive_demo_trace.txt), [`interactive_demo_memory.json`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/interactive_demo_memory.json).

---

## 7. Takeaways

1. **Provenance metadata (`backstory`, `person`, `relationship`, `status`) prevents closed-world hallucinations, not just entity mix-ups.** On `layer3_04`, `advanced_json_cards` was the only format to avoid a hallucination veto (`precision = 4/4` across all 6 cases), because explicit provenance separates facts stated in source sessions from unverified assumptions.  
   *中文：元数据（`backstory`、`person`、`relationship`、`status`）不仅用于同名实体消歧，还能有效抑制闭卷幻觉。在 `layer3_04` 中，唯有 `advanced_json_cards` 避免了幻觉一票否决（全部 6 题 `precision = 4/4`），因为显式来源背景把“原话确有其事”与“模型自行脑补”划出了清晰边界。*

2. **Atomic notes carry a hidden reasoning-token tax on thinking models.** Although `notes` produced compact visible text (`24.9k` tokens), `deepseek-flash` spent `49.7k` hidden reasoning tokens (`2.0×` its visible output) decomposing dialogues into 90+ fragments and reassembling them at answer time — making `notes` slower and more expensive than `enhanced_notes` (`106.8k` total writer tokens, `21.9s/call`).  
   *中文：在推理模型上，极简原子笔记（`notes`）存在隐性的“思考 Token 税”。虽然 `notes` 的可见输出只有 `24.9k` tokens，但模型为了拆分 90 多条碎句并在回答时重新拼回逻辑链，暗地消耗了 `49.7k` 思考 tokens（可见输出的 2 倍），总成本与耗时反而高于 `enhanced_notes`（`106.8k` tokens，`21.9s/call`）。*

3. **Rich schemas trade semantic precision for token bloat, syntax fragility, and attention dilution.** `advanced_json_cards` consumed `2.12×` the writer tokens of `enhanced_notes` (`226.2k` vs. `106.8k`), required JSON validation retries on 3 of 6 cases (up to 873 lines / 40 KB in a single update), and scored lower on `layer3_14` (`0.562` vs. `0.812`) when 19 verbose cards diluted latent cross-session timeline inference.  
   *中文：重型卡片结构是用“翻倍的 Token、更高的 JSON 语法脆弱性与注意力稀释风险”换取精确度。`advanced_json_cards` 的写入端 Token 是 `enhanced_notes` 的 `2.12` 倍，首轮 6 题中有 3 题出现超长嵌套 JSON 标点错误需靠 Harness 重试自愈；且在 `layer3_14` 中，19 张冗长卡片平铺进上下文反而稀释了跨会话暗线推理（`0.562` vs `0.812`）。*

4. **Stronger instruction-following eliminates naive card-dropping, shifting the bottleneck from state retention to retrieval architecture.** Unlike the canonical `doubao-seed-1-6` run (which dropped session-1 property cards in `layer2_02` and overwrote product keys in `layer3_04`), `deepseek-flash` preserved all 20 cards and namespaced multi-entity keys cleanly — showing that once memory grows beyond a few dozen cards, full-context stuffing must yield to selective retrieval (motivating Experiments 3-9 and 3-11).  
   *中文：更强的指令遵循能力可以消除低级“跨会话丢卡”与“同名键覆盖”，把系统瓶颈从“存不住”推向“塞不下后怎么检”。相比基线模型在 `layer2_02` 丢掉前序房产卡片，`deepseek-flash` 无损保留了全部 20 张卡片并自动建立多实体子键；这也直接说明当卡片继续增长时，全量塞入上下文会遭遇注意力稀释，必须走向后文“少量核心卡片常驻 + 海量细节按需检索”的双层架构（实验 3-9 与 3-11）。*

---

## 8. Evidence and Limits

- Canonical 60×4 run evidence: [`validation/latest.json`](../../../chapter3/user-memory/validation/latest.json), [`evidence.json`](../../../chapter3/user-memory/validation/runs/20260730T043652Z-3_1_and_3_2-16200e94/evidence.json)
- DeepSeek V4 6×4 comparative evidence & raw receipts: [`evidence.json`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/evidence.json), [`receipts.json`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/receipts.json), [`memories/`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/memories/)
- Live separated-architecture interactive trace & persisted cards: [`interactive_demo_trace.txt`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/interactive_demo_trace.txt), [`interactive_demo_memory.json`](../../../chapter3/user-memory/runs/exp3-2-deepseek-v4-20261226/interactive_demo_memory.json)
- Comparison runner and separated runtime code: [`run_deepseek_comparison.py`](../../../chapter3/user-memory/run_deepseek_comparison.py), [`conversational_agent.py`](../../../chapter3/user-memory/conversational_agent.py), [`background_memory_processor.py`](../../../chapter3/user-memory/background_memory_processor.py), [`memory_manager.py`](../../../chapter3/user-memory/memory_manager.py)

**Scope limits:** The DeepSeek V4 campaign intentionally targeted 6 high-variance diagnostic cases (24 evaluations) rather than re-running all 60 cases (240 evaluations), and used `deepseek-flash` as writer/answerer paired with `deepseek-v4-pro` as judge (distinct model tiers within the same vendor family, rather than cross-vendor judging). All stored receipts and memory files were scanned to confirm zero API credentials were persisted.
