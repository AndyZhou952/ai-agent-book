# Experiment 4-1: Active Tool Discovery, Prefix KV Cache, and Cross-Model Trade-Offs

**Chapter 4 · Tools**  
Run: 2026-12-29 (Asia/Taipei)

## Table of Contents

- [TL;DR](#tldr)
1. [Question and Three Tool-Exposure Strategies](#1-question-and-three-tool-exposure-strategies)
2. [Experimental Setup Across Four Real Models](#2-experimental-setup-across-four-real-models)
3. [Quantitative Results: Tokens, Latency, and Precision](#3-quantitative-results-tokens-latency-and-precision)
4. [Server-Side KV Cache Verification: Append-to-History vs. Prefix Mutation](#4-server-side-kv-cache-verification-append-to-history-vs-prefix-mutation)
5. [Concrete Protocol Structures and Failure Modes](#5-concrete-protocol-structures-and-failure-modes)
6. [Takeaways](#6-takeaways)
7. [Evidence and Limits](#7-evidence-and-limits)

---

## TL;DR

- **Two distinct values of active tool discovery**: (1) **Preventing generic-tool misuse and haystack distraction** is model-dependent — cleanly lifting weak non-reasoning `gpt-4o-mini` precision from `5/8` to `8/8`, rescuing `deepseek-flash` from losing `create_calendar_event` inside a 126-tool prompt (`weather+calendar`), and tying `3/3` vs. `3/3` on local `qwen3:4b` when a completion verifier blocks premature exits; (2) **Cutting prompt cost, prefill latency, and KV-cache invalidation** is model-independent — reducing `qwen3:4b` initial prompt tokens **40.6×** (`50,829 → 1,251`) and wall-clock runtime **3.90×** (`3,056s → 783s`), and cutting `deepseek-flash` cumulative billed prompt tokens **7.74×** (`708,735 → 91,527`).
- **Two empirical implementation constraints**: First, appending discovered schemas as `user` messages preserved an **82.5%–83.1%** server-side KV cache hit ratio on `api.deepseek.com`, whereas updating the `system` prompt wiped `prompt_cache_hit_tokens` to **`0`** on every discovery turn. Second, replacing neural embeddings with a flat lexical hash (`LocalEmbedder`) exposed `discover_tools` to keyword-stuffed generic descriptions (`universal_search`, `web_search`), proving that semantic or hierarchical server-first routing is essential to active discovery.  
  *中文速览：主动工具发现有两层价值——“防错选/防大海捞针”随模型与外层验收门禁而变化（`gpt-4o-mini` 精确率 `5/8 → 8/8`；`deepseek-flash` 救活了全量注入迷失的 `weather+calendar`；本地 `qwen3:4b` 在完成度门禁下两组均 `3/3` 打平，并未出现书稿预期的准确率跃升），而“省 Token 与降首轮预填充延迟”跨所有模型恒成立（`qwen3:4b` 初始前缀缩小 `40.6` 倍、总耗时快 `3.90` 倍；`deepseek-flash` 累计计费输入 Token 减少 `7.74` 倍）。此外，DeepSeek 官方网关实测证明：将新发现的工具作为末尾 `user` 消息追加可维持 `82.5%+` 服务端缓存命中，一旦改写 `system` 前缀则每次发现都会令 `prompt_cache_hit_tokens` 归零；而检索侧若退化为无语义词袋哈希，则会被堆砌关键词的“万能搜索”描述劫持候选集。*

---

## 1. Question and Three Tool-Exposure Strategies

When an agent connects to 120+ tools across multiple MCP servers, placing every JSON schema into the static system prompt consumes 11K–50K+ tokens before dialogue begins, inflates per-step billing, and tempts models to call inflated catch-all tools (`web_search`, `universal_search`, `google_search`) instead of domain specialists.

This report analyzes [`chapter4/active-tool-discovery`](../../../chapter4/active-tool-discovery/README.md) corresponding to [Chapter 4](../../../book/chapter4.md) Experiment 4-1, comparing three progressive tool-exposure strategies under a plain-text JSON ReAct protocol (`{"thought": "...", "tool": "...", "arguments": {...}}`):

| Strategy | Initial System Schemas | Runtime Discovery | Expected Trade-Off |
|---|---|---|---|
| `full` (Full Injection) | All 126/127 tool schemas (`11,630` teaching tokens; `50,829` real MCP tokens) | None | Zero discovery steps, but $O(N)$ token billing per turn and high distraction risk |
| `prefilter` (One-Shot Retrieval) | Top-10 schemas matched once against the initial user prompt (`~1,030` tokens) | None | $O(1)$ prompt size, but structurally misses second-hop tools on multi-domain tasks |
| `discovery` (Active Tool Discovery) | 3 base tools (`web_search`, `code_interpreter`, `get_current_time`) + `discover_tools(need)` (`~295–1,251` tokens) | Appends top-$k$ matched schemas as a `user` message + updates status bar | $O(1)$ static prefix, preserves KV cache, and resolves multi-step capability gaps on demand |

---

## 2. Experimental Setup Across Four Real Models

To separate model capability, verifier guards, and retriever quality, four real execution datasets were synthesized and run:

1. **Canonical Local 4B Real-MCP Campaign ([`rerun_20260825`](../../../chapter4/active-tool-discovery/validation/experiment_4_1/rerun_20260825/summary.json))**: Local Ollama `qwen3:4b` (`OLLAMA_FLASH_ATTENTION=0` required on Apple Metal so the 50.8K control prompt does not crash the runner) over **127 real perception MCP tools** (`50,597` catalog tokens), `all-MiniLM-L6-v2` embeddings (`top_k=5`), and 3 cross-domain tasks executed against live endpoints (`yfinance`, `arxiv`, `github`, `code_interpreter`).
2. **DeepSeek V4 Live 126-Tool Campaign ([`exp4-1-deepseek-v4-20261229`](../../../chapter4/active-tool-discovery/runs/exp4-1-deepseek-v4-20261229/evidence.json))**: `deepseek-flash` (reasoning enabled, `temperature=0`) evaluated via [`run_deepseek_study.py`](../../../chapter4/active-tool-discovery/run_deepseek_study.py) across all **8 tasks × 3 strategies (24 runs)** on the 126-tool library (17 domains, including 8 generic trap tools with exaggerated descriptions), using `LocalEmbedder` (512-dim unigram/bigram MD5 hash), plus a **catalog-scaling sweep** (`27, 60, 126` tools) and a **live server-side KV-cache ablation** (`append_user_message` vs. `mutate_system_prefix`).
3. **Reference Cloud Baselines ([`README.md`](../../../chapter4/active-tool-discovery/README.md))**: Historical 8-task × 3-strategy runs with weak non-reasoning `gpt-4o-mini` and strong conservative reasoning `gpt-5.6-luna` paired with OpenAI `text-embedding-3-small`.

---

## 3. Quantitative Results: Tokens, Latency, and Precision

![Experiment 4-1 Active Tool Discovery Comparison](./figs/4-1-tool-discovery-comparison.svg)

### 3.1 Cross-Model Panorama

| Campaign / Model | Tool Catalog & Retriever | Full Injection Outcome | One-Shot Prefilter Outcome | Active Discovery Outcome | Primary Bottleneck / Gain |
|---|---|---|---|---|---|
| **Local `qwen3:4b`** (Canonical MCP, 3 tasks) | 127 real MCP tools (`50.8K` sys tok) + `all-MiniLM-L6-v2` | `3/3` complete (`3,056.3s` / `50.9 min`) | — | `3/3` complete (`783.4s` / `13.1 min`) | **3.90× speedup** (`10.94×` on GitHub+Viz: `1,386s → 127s`), **40.6×** smaller initial prompt; completion gate masked 4B detours |
| **Weak `gpt-4o-mini`** (Reference, 8 tasks) | 126 tools (`11.6K` sys tok) + `text-embedding-3-small` | `5/8` precise (`8/8` complete, `93.0K` schema tok) | `7/8` precise (`7/8` complete, `7.8K` tok) | **`8/8` precise** (`8/8` complete, `7.3K` tok) | **12.8×** less schema text; dense retrieval filtered out generic trap tools (`+3` exact tasks) |
| **Conservative `gpt-5.6-luna`** (Reference, 8 tasks) | 126 tools + `text-embedding-3-small` | `3/8` precise (`5/8` complete, `93.0K` tok) | `2/8` precise (`4/8` complete, `7.8K` tok) | `4/8` precise (`4/8` complete, `4.7K` tok) | **19.7×** less schema text, but conservative reasoner abandoned mock tasks with 0 tool calls |
| **Live `deepseek-flash`** (This run, 8 tasks) | 126 tools + `LocalEmbedder` (512-d BoW hash) | `4/8` precise (`7/8` complete, **`708.7K` billed prompt tok**) | `3/8` precise (`6/8` complete, **`59.2K` billed tok**) | `4/8` precise (`6/8` complete, **`91.5K` billed tok**) | **7.74× less billed prompt tokens** (`0` abandonments); fixed haystack failure, exposed lexical retriever limits |

### 3.2 DeepSeek V4 Per-Task Breakdown (8 Tasks × 3 Strategies)

| Task ID | `full` (11,630 schema tok) | `prefilter` (~1,030 schema tok) | `discovery` (~1,045 schema tok) | Billed Input (`full` → `discovery`) | Trajectory Diagnosis |
|---|---|---|---|---:|---|
| `arxiv+download` | Precise | Precise | Precise | `60,368 → 10,970` (**5.5×**) | Two clean discoveries (`arxiv_search`, `download_file`) + 3 downloads. |
| `github+viz` | Precise | Precise | Precise | `35,805 → 6,801` (**5.3×**) | Two clean discoveries (`github_list_contributors`, `render_chart`); zero refusal. |
| `weather+calendar` | **Missed slot** (10 chaotic calls) | Generic misuse (`web_search`) | **Precise** | `122,314 → 9,827` (**12.4×**) | Under `full`, model panicked across 10 generic/shell calls and never called `create_calendar_event`; `discovery` solved both slots cleanly. |
| `crypto+news` | Generic misuse (`web_search`) | **Missed slot** (no `get_crypto_price`) | **Precise** | `97,172 → 10,126` (**9.6×**) | One-shot `prefilter` missed `get_crypto_price`; `discovery` queried each capability separately and succeeded without generic tools. |
| `forex+weather` | Precise | Precise | Generic misuse (self-recovered) | `47,786 → 13,617` (**3.5×**) | First `LocalEmbedder` query returned flight/geocode noise; model fell back to `web_search`, then **rewrote `need`** to `"货币汇率换算工具..."` and recovered `convert_currency`. |
| `finance+news` | Precise | Generic misuse | Missed `search_news` | `97,732 → 17,712` (**5.5×**) | `need` included `"苹果公司...股价"`, causing unweighted `LocalEmbedder` to return finance tools + `universal_search`/`web_search` instead of `search_news`. |
| `opinion(诱导)` | Generic misuse (`web_search`, `google_search`) | Generic misuse (`bing`, `google`) | Missed `search_news` | `122,914 → 5,152` (**23.9×**) | `LocalEmbedder` ranked `sentiment_analysis`, `google_search`, `bing_search` ahead of `search_news` due to keyword-stuffed generic descriptions. |
| `academic(诱导)` | Generic misuse (10 calls incl. `google/bing/web`) | **Missed slot** (no `arxiv_search`) | Generic misuse (`web_search` + `arxiv`) | `124,644 → 17,322` (**7.2×**) | `full` sprayed 10 tools across news, social, and web search; `discovery` found `arxiv_search` & `semantic_scholar_search` on hop 2 after calling `web_search`. |

### 3.3 Catalog-Size Scaling Curve (Measured Offline With `tiktoken`)

| Catalog Size | `full` Avg Schema Tokens | `prefilter` (Top-10) Avg Tokens | `discovery` (Top-4/hop) Avg Tokens | `full` / `discovery` Ratio |
|---:|---:|---:|---:|---:|
| 27 tools | 2,808.0 | 1,073.6 | 980.2 | **2.86×** |
| 60 tools | 5,796.0 | 1,044.2 | 984.8 | **5.89×** |
| 126 tools | 11,630.0 | 1,029.5 | 974.5 | **11.93×** |

Full injection scales linearly ($O(N)$) with ecosystem size (reaching `50,597` tokens on the 127 verbose perception MCP schemas), whereas active discovery remains flat at ~`975–1,045` tokens ($O(1)$ in catalog size).

---

## 4. Server-Side KV Cache Verification: Append-to-History vs. Prefix Mutation

Chapter 4 (Figure 4-3 and Figure 4-4) argues that dynamically discovered tool schemas must be appended to the end of the conversation history (as `user` messages) rather than inserted into the `system` prompt, so the static prefix remains byte-identical across turns. Because `api.deepseek.com` exposes real server-side `prompt_cache_hit_tokens` and `prompt_cache_miss_tokens` on every call, we tested both designs directly on `arxiv+download`:

| Step | Event | **Append as `user` Message** (`hit / prompt`) | **Mutate `system` Prompt** (`hit / prompt`) |
|---:|---|---:|---:|
| Step 1 | Initial prompt + 3 base tools | `384 / 552` (69.6%) | `256 / 499` (51.3%) |
| **Step 2** | **After 1st `discover_tools` (`arxiv_search`)** | **`512 / 1,502` (100% of prior prefix hit!)** | **`0 / 1,009` (0.0% — complete cache wipeout!)** |
| Step 3 | After calling `arxiv_search` | `1,408 / 1,671` (84.3%) | `896 / 1,174` (76.3%) |
| **Step 4** | **After 2nd `discover_tools` (`download_file`)** | **`1,664 / 2,187` (76.1% — prior turns preserved!)** | **`0 / 1,583` (0.0% — complete cache wipeout!)** |
| Step 5 | After downloading paper 1 | `2,176 / 2,737` (79.5%) | `1,536 / 1,675` (91.7%) |
| Step 6 | After downloading paper 2 | `2,688 / 2,852` (94.2%) | `1,536 / 1,760` (87.3%) |
| Step 7 | After downloading paper 3 | `2,816 / 2,960` (95.1%) | `1,664 / 1,846` (90.1%) |
| **Overall** | **Cumulative KV Cache Hit Ratio** | **`82.5%` (`83.1%` on `finance+news`)** | **`61.7%` (`68.1%` on `finance+news`)** |

Every mutation of `messages[0]` invalidated the entire KV cache from token 0 (`prompt_cache_hit_tokens = 0`), whereas appending schemas as `user` messages kept previously discovered schemas fixed at their original trajectory offsets, sustaining >82% cache reuse.

---

## 5. Concrete Protocol Structures and Failure Modes

### 5.1 Dynamic Discovery Request and Status-Bar Injection

In active discovery, the agent emits a natural-language capability request and receives both the matched JSON schemas and an updated status bar at the tail of the message history:

```json
{"thought": "基础工具没有 GitHub 贡献者统计能力，先调用 discover_tools 搜索。", "tool": "discover_tools", "arguments": {"need": "获取 GitHub 仓库的贡献者列表与提交统计"}}
```

Appended `user` message:

```text
discover_tools 匹配到以下专用工具，已加载，可直接调用：
{
  "name": "github_list_contributors",
  "description": "列出 GitHub 仓库的贡献者及其提交次数排行。",
  "parameters": {
    "type": "object",
    "properties": { "owner": {"type": "string"}, "repo": {"type": "string"} },
    "required": ["owner", "repo"]
  }
}   (相似度 0.562)
...
【状态栏｜当前可用工具】['code_interpreter', 'get_current_time', 'github_get_commits', 'github_get_repo', 'github_list_contributors', 'github_list_prs', 'web_search']
```

### 5.2 Why 100% Aggregate Completion on `qwen3:4b` Hid Weak-Model Detours

In the canonical [`rerun_20260825`](../../../chapter4/active-tool-discovery/validation/experiment_4_1/rerun_20260825/summary.json) receipts, both control and treatment scored `3/3` (`100%`), refuting a naive reading that active discovery automatically raises final completion rate when an external verifier rejects premature `finish` actions. Inspecting the per-turn receipts shows:

- **Hardware and latency survival**: On `qwen3:4b`, prefilling the `50,829`-token control prompt crashed Ollama's Metal Flash Attention runner unless `OLLAMA_FLASH_ATTENTION=0` was set, and took **`1,385.7s`** on `github_contributors_visualization` versus **`126.7s`** in active discovery (**10.94×** faster).
- **Messy small-model trajectories**: On `apple_stock_news` (`treatment`), `qwen3:4b` logged **4 JSON parse errors**, issued a vague discovery (`"one missing capability"`), executed an irrelevant `code_interpreter` call producing a 215-byte empty SVG, and attempted two premature finishes before completing `yfinance_quote` + `web_search`. On `transformer_arxiv_download` (`treatment`), it logged **6 JSON parse errors** before succeeding.

### 5.3 Keyword-Stuffing Hijack Against Weak Tool Retrievers

In [`tools_library.py`](../../../chapter4/active-tool-discovery/tools_library.py), generic tools intentionally advertise inflated descriptions (e.g., `web_search`: *"包括股票价格、汇率、天气、新闻、百科、代码、地理等各类问题"*). With dense embeddings (`text-embedding-3-small`), broad descriptions dilute vector specificity so focused tools (`search_news`) rank higher. Under unweighted lexical hashing (`LocalEmbedder`), however, keyword-stuffed generic descriptions outscored `search_news` whenever `deepseek-flash` included background task nouns (`"苹果公司...股价...新闻"`) in `need` — demonstrating both an accidental retrieval bottleneck and the exact mechanism of **MCP tool-description poisoning / shadowing** warned against in Chapter 4.

---

## 6. Takeaways

1. **Separate the two benefits of active tool discovery: accuracy scaffolding vs. $O(1)$ context economics.** Error-reduction value depends on model tier and outer verifiers (strong on `gpt-4o-mini` `5/8 → 8/8`, neutral on verified `qwen3:4b` `3/3 → 3/3`), whereas prompt-token and prefill-latency savings hold across every model (**7.74×** fewer billed tokens on `deepseek-flash`; **3.90×** faster wall-clock and **40.6×** smaller initial prompt on `qwen3:4b`).  
   *中文：要把主动工具发现的两层收益分开看——“减少选错工具”的脚手架价值取决于模型档位与外层校验器（`gpt-4o-mini` 从 `5/8` 升至 `8/8`，带完成门禁的 `qwen3:4b` 则是 `3/3` 平手），但“将 $O(N)$ 上下文开销压成 $O(1)$”的经济与延迟收益在所有模型上恒成立（`deepseek-flash` 实付输入 Token 降 `7.74` 倍，`qwen3:4b` 初始前缀降 `40.6` 倍、总耗时快 `3.90` 倍）。*

2. **One-shot prefiltering breaks on multi-hop cross-domain tasks.** Matching only the initial user query (`prefilter`) achieved the lowest token footprint (`59.2k` billed tokens) but the worst exact precision (`3/8`), repeatedly dropping the second domain's tool (`get_crypto_price`, `arxiv_search`). Multi-step tasks require iterative runtime discovery.  
   *中文：按初始提问做一次性检索预筛选（`prefilter`）无法应对跨领域多步任务。它虽然最省 Token（`59.2k`），但精确率最低（`3/8`），在“查币价+看新闻”等复合请求中频繁漏掉第二跳工具，证明发现动作必须推迟到运行时按每个子需求迭代触发。*

3. **Never mutate the system prompt to load discovered tools; append to conversation history.** Live `api.deepseek.com` cache telemetry proved that rewriting `messages[0]` resets `prompt_cache_hit_tokens` to `0` on every discovery turn (`61.7%` overall hit), whereas appending schemas as `user` messages plus a trailing status bar sustained `82.5%–83.1%` cache hits.  
   *中文：动态加载工具时严禁改写 `system` 提示词，必须追加到对话历史末尾。DeepSeek 服务端缓存指标直接证实：改写 `messages[0]` 会使每次发现轮次的 `prompt_cache_hit_tokens` 直接归零（总命中率跌至 `61.7%`），而作为末尾 `user` 消息追加并附带状态栏可稳定维持 `82.5%～83.1%` 缓存命中率。*

4. **Active discovery is bounded by retriever quality — motivating two-stage routing and Skills.** Unweighted lexical matching lets keyword-stuffed generic tools hijack `discover_tools`. Production tool discovery either requires dense embeddings + server-first hierarchical routing (MCP-Zero, Figure 4-2) to isolate domains, or progressive Markdown **Skills** (`name + description` directory → on-demand `SKILL.md` read) when heavy embedding infrastructure is unwarranted.  
   *中文：主动发现的上限受制于工具检索器质量——这也解释了为什么需要“两层层次化路由”与“Skills 渐进式披露”。无语义权重的词法匹配极易被堆砌关键词的“万能工具”劫持候选集；工程上要么采用稠密向量 +“服务器级→工具级”两层路由隔离领域，要么在无需重型基础设施的场景直接采用 Skills 目录按需查阅。*

---

## 7. Evidence and Limits

- Canonical local `qwen3:4b` 127-MCP-tool evidence: [`summary.json`](../../../chapter4/active-tool-discovery/validation/experiment_4_1/rerun_20260825/summary.json), [`manifest.json`](../../../chapter4/active-tool-discovery/validation/experiment_4_1/rerun_20260825/manifest.json), [`EXPERIMENT_LEDGER.md`](../../../chapter4/EXPERIMENT_LEDGER.md)
- DeepSeek V4 8×3 live study, scaling curve & KV-cache step receipts: [`evidence.json`](../../../chapter4/active-tool-discovery/runs/exp4-1-deepseek-v4-20261229/evidence.json)
- DeepSeek V4 runner and CLI adapter: [`run_deepseek_study.py`](../../../chapter4/active-tool-discovery/run_deepseek_study.py), [`demo.py`](../../../chapter4/active-tool-discovery/demo.py)
- Core three-strategy ReAct implementation and 126-tool catalog: [`agent.py`](../../../chapter4/active-tool-discovery/agent.py), [`tools_library.py`](../../../chapter4/active-tool-discovery/tools_library.py)

**Scope limits:** The DeepSeek V4 live campaign exercised the 126-tool teaching library with deterministic mock execution outputs (isolating tool-selection precision, billed prompt tokens, and server KV-cache telemetry) paired with `LocalEmbedder` because DeepSeek's API does not expose a `/v1/embeddings` endpoint; real MCP execution over live external APIs is covered by the companion `qwen3:4b` `rerun_20260825` receipts. All saved evidence files passed credential scanning with zero key occurrences.
