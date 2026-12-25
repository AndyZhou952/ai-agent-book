# Experiment 2-4: Prompt Engineering Ablation on τ-bench / 实验 2-4：τ-bench 上的提示工程消融

**Chapter 2 · Context Engineering / 第二章 · 上下文工程**  
Analyzed: 2026-12-25 (Asia/Taipei)

## 1. The question / 要回答的问题

**EN.** This experiment asks a simple but testable question: when an agent's policy text, its instruction organization, or its tool documentation changes, does the final task success change? It uses τ-bench tasks and objective environment scoring. The ablation code changes only the prompt side.

**中文。** 这个实验要问的是一个简单但可测试的问题：改变 Agent 的策略文本、规则组织方式或工具文档，最终任务成功率会不会变？它使用 τ-bench 的任务和环境客观评分，消融代码只修改提示词这一侧。

## 2. What τ-bench is / τ-bench 是什么

**EN.** τ-bench is an evaluation benchmark, not a prompt-engineering method. It provides the testbed: tasks, a mock database, domain tools, a policy wiki, a simulated user, and a final-state evaluator. The model sees the policy and tool schemas as part of its context. The benchmark measures whether the agent's actions leave the database in the goal state. It does not try to isolate which prompt component caused the outcome.

**中文。** τ-bench 是一个评测基准，不是提示工程方法。它提供测试环境：任务、模拟数据库、领域工具、策略 wiki、模拟用户和最终状态评分器。模型会把策略和工具 schema 当作上下文的一部分。基准衡量的是 Agent 的操作是否让数据库达到目标状态；它不负责隔离出是哪个提示词部件导致了结果。

| Component / 组件 | What it provides / 提供什么 | In this experiment / 本实验中的设置 |
|---|---|---|
| Tasks / 任务 | A user instruction plus annotated goal actions or outputs | 50 airline test tasks; the protocol uses task IDs 0–9 |
| Environment / 环境 | Mock database and state changes for an airline or retail domain | Airline users, flights, and reservations |
| Tools / 工具 | Function schemas exposed to the agent | 14 airline tools; complete descriptions in the baseline |
| Policy / 策略 | Domain rules placed in the agent's system prompt | `wiki.md`, about 6,155 characters |
| User simulator / 用户模拟器 | An LLM that plays the customer from the task instruction | `llm` strategy; the same model role as the agent in the canonical run |
| Agent / Agent | A tool-calling loop | `tool-calling` strategy |
| Evaluator / 评估器 | Compares the final database state with the annotated goal | Reward 0/1 per task |
| Metrics / 指标 | Success, steps, tool calls, tokens, cost | Used to compare arms |

**EN.** Two points are easy to miss. First, the policy and tool descriptions are already prompts: τ-bench ships them as part of the testbed, and the benchmark does not claim they are optimal. Second, the benchmark does not contain the tone, organization, or tool-description ablations. Those are added by `run_ablation.py`, `ablation_utils.py`, and `ablation_agent.py`.

**中文。** 有两点容易混淆。第一，策略和工具描述本身就是提示词：τ-bench 把它们作为测试环境的一部分提供，而基准并不认为它们已经是最优写法。第二，τ-bench 本身没有语气、规则组织或工具描述这些消融条件；这些是 `run_ablation.py`、`ablation_utils.py` 和 `ablation_agent.py` 加上去的。

### Example task / 任务样例

Task 0 from the airline test set:

```text
User id: mia_li_3668
Goal: one-way JFK -> SEA on May 20, economy, depart after 11am EST.
      Three bags, no insurance. Use two certificates; if only one fits,
      use the larger one and pay the rest with the 7447 card.
```

The expected database action is a `book_reservation` with `HAT136` and `HAT039` on 2024-05-20, three bags, no insurance, and a payment split between a certificate and a credit card. The evaluator checks the resulting database state, not whether the agent's final sentence sounds helpful.

任务 0 的目标是把 5 月 20 日纽约到西雅图的单程经济舱订好，并要求 11 点后出发、三件行李、不使用保险、使用两张 certificate 付款。评分器检查的是最终数据库状态和实际动作，而不是 Agent 最后一句回答是否礼貌。

A tool definition from the same environment:

```json
{
  "name": "get_reservation_details",
  "description": "Get the details of a reservation.",
  "parameters": {
    "reservation_id": {
      "type": "string",
      "description": "The reservation id, such as '8JX2WO'."
    }
  }
}
```

The baseline policy contains rules such as: "Before taking any actions that update the booking database ... you must list the action details and obtain explicit user confirmation (yes) to proceed." The randomized wiki keeps this rule but flattens it into one bullet among many and reorders the rules.

## 3. The ablation dimensions / 消融维度

| Arm / 组 | Change / 修改 |
|---|---|
| `baseline` | Structured policy, complete tool descriptions, professional neutral tone |
| `tone_trump` | Prepend a long Trump-style instruction block to the policy |
| `tone_casual` | Prepend a long casual/emoji instruction block to the policy |
| `wiki_random` | Replace the policy with the pre-generated flattened, shuffled version |
| `no_tool_desc` | Blank every `description` field in the tool schemas; keep names, parameters, enums, and required fields |
| `all_ablations` | Casual tone + randomized wiki + no tool descriptions |

**EN.** The tone arms do not merely change the final reply style. They prepend a block of explicit style instructions to the system prompt, so they change both wording and context length. The tool-description arm preserves the callable schema and removes only the descriptive text. The wiki arm preserves the rule content and removes its headings and ordering.

**中文。** 语气组不只是改变最终回复风格，而是在系统提示词开头插入一大段明确的风格指令，所以它同时改变了措辞和上下文长度。工具描述组保留可调用的 schema，只去掉描述性文字。规则组织组保留规则内容，只去掉标题层次和原有顺序。

## 4. What you need to run it / 跑这个实验需要什么

- **Code / 代码：** `run_ablation.py`, `ablation_agent.py`, `ablation_utils.py`, the vendored `tau_bench` package, and `analyze_results.py`. The upstream entry point `run.py` is for plain τ-bench, not the ablation.
- **Runtime / 运行环境：** Python 3.12, `litellm`, `openai`, `pydantic`, `requests`, `numpy`, and the other small dependencies in `requirements.txt`.
- **Models / 模型：** two model roles, the agent and the simulated user. They can be the same model. The canonical protocol uses Kimi K3 for both; a local run needs a model that supports tool calling.
- **Provider / 接入方式：** an OpenAI-compatible API, OpenRouter, Moonshot, or a local Ollama server. The provider determines the API key and endpoint.
- **Frozen protocol / 冻结协议：** `experiment_protocol.json` fixes six arms, airline task IDs 0–9, one trial per task, temperature 1, seed 20260730, and 30 agent steps. The `--all` runner rejects a different task list or model.
- **Scoring / 评分：** the environment reward; no human rating is used.
- **Budget / 预算：** the canonical run made 1,207 model calls and used 8.88M tokens, with an estimated 222.21 CNY under the protocol's Kimi K3 pricing. Local inference has no API fee but still costs wall-clock time and hardware.

**中文。** 需要两套模型角色：Agent 和模拟用户，可以是同一个模型。正式协议两个角色都用 Kimi K3；本地运行时，模型必须支持工具调用。还要选定 API 或本地 Ollama 服务、安装依赖、准备 `experiment_protocol.json` 中固定的任务和参数。评分只看环境 reward，不看人工评价。参考代价是 1,207 次调用、约 888 万 token、按协议价格约 222.21 元人民币；本地推理不付 API 费，但要付出时间和硬件成本。

### Runtime pitfall / 运行陷阱

**EN.** The user simulator is a model call too, and it has its own output budget. In this repository's code, a non-Kimi user model gets `max_tokens=1024`. A reasoning model can spend all of that on hidden thinking and return an empty visible message; the simulator then retries and finally aborts before the agent makes a single task action.

**中文。** 模拟用户也是一次模型调用，也有自己的输出预算。这个仓库的代码对非 Kimi 用户模型使用 `max_tokens=1024`。推理模型可能把这些 token 全部用在隐藏思考上，最终返回空的可见内容；模拟器重试几次后就会在 Agent 还没有执行任何任务动作之前中止。

## 5. Intuition / 直觉

**EN.** Treat the agent as a smart new employee. The policy wiki is the employee handbook. Tool schemas are the operating manual for each system. Prompt engineering is onboarding. A clear handbook sets priorities, exceptions, and order; a good tool manual says what a tool is for, what its arguments mean, and when not to use it. Tone is how a manager speaks: it changes the experience and sometimes behavior, but it cannot supply a missing rule.

**中文。** 把 Agent 看成一个聪明的新员工。策略 wiki 是员工手册，工具 schema 是每套系统的操作手册，提示工程就是入职培训。好的手册要说明优先级、例外和顺序；好的工具手册要说明工具用途、参数含义以及什么时候不该用。语气更像管理者说话的方式：它会影响体验，有时也影响行为，但不能补上缺失的规则。

**EN.** Two implications follow. Organization changes which rule the model notices at the moment of a decision. Tool descriptions can be redundant when names and parameters are self-explanatory, and they matter more when the arguments are ambiguous or risky. A controlled ablation is how you find out which of these is true for the model in front of you.

**中文。** 这会带来两点推论。规则组织会影响模型在决策时注意到哪一条规则。工具描述在名称和参数已经足够清楚时可能是冗余的，在参数有歧义或风险较高时则更重要。控制变量的消融实验，就是用来判断这些说法在当前模型上到底成不成立。

## 6. Results / 结果

### Canonical campaign / 仓库中的正式运行

The repository contains a complete campaign in `runs/exp2-4-kimi-k3-20260730-v7/`: six arms, ten airline test tasks, one trial per task, Kimi K3 for both agent and user simulator, temperature 1, seed 20260730.

仓库中已有一轮完整运行 `runs/exp2-4-kimi-k3-20260730-v7/`：六个组、十个 airline 测试任务、每个任务一次 trial，Agent 和模拟用户都用 Kimi K3，温度 1，种子 20260730。

| Arm / 组 | Success / 成功 | Agent steps / 步数 | Tool calls / 工具调用 | Tokens / token 数 |
|---|---:|---:|---:|---:|
| `baseline` | 7/10 (70%) | 166 | 123 | 1,687,471 |
| `tone_trump` | 6/10 (60%) | 144 | 104 | 1,520,053 |
| `tone_casual` | 9/10 (90%) | 146 | 102 | 1,529,227 |
| `wiki_random` | 8/10 (80%) | 157 | 116 | 1,536,470 |
| `no_tool_desc` | 9/10 (90%) | 137 | 97 | 1,265,460 |
| `all_ablations` | 8/10 (80%) | 139 | 93 | 1,344,768 |

**EN.** The pattern does not match a simple story. The arm that removed all tool descriptions did not lose tool fidelity; it had the highest success rate and the lowest token use. Flattening the wiki did not cause the predicted large drop. The tone arms moved in both directions. Across all six arms, five tasks (1, 3, 5, 6, 7) always succeeded, one task (9) always failed, and only tasks 0, 2, 4, and 8 changed between arms. Baseline task 0 failed after a tool error (`payment amount does not add up, total price is 287, but paid 297`); baseline task 2 hit the 30-step limit.

**中文。** 结果不符合一个简单的故事。删掉全部工具描述的那组没有出现工具使用能力下降，反而成功率最高、token 用量最低。把 wiki 规则打散也没有造成预期的大幅下滑。语气组的变化方向并不一致。六个组中，任务 1、3、5、6、7 始终成功，任务 9 始终失败，只有任务 0、2、4、8 在不同组之间有差异。baseline 的任务 0 因工具错误失败（付款金额不匹配：总价 287，却付了 297）；任务 2 用满了 30 步上限。

**EN.** This run contradicts the book's expected ordering, and the repository records that explicitly with `historical_percentages_reproduced: false`. There are at least two readings: the model could infer tool use from names and parameter names, so long descriptions were partly redundant and distracted it; or ten tasks per arm are too few to support small differences. Both are reasons to report the direction and the uncertainty, not just the winner.

**中文。** 这轮运行没有复现书中的预期排序，仓库也明确记录了 `historical_percentages_reproduced: false`。至少有两种解释：模型的工具使用可以从工具名和参数名推断出来，较长的描述部分是冗余信息，甚至分散注意力；另一方面，每组十个任务样本太少，不足以支撑小差异。两种解释都说明应该同时报告差异方向和不确定性，而不是只报“哪组赢了”。

**EN.** The canonical run is one trial per task, so it reports a single success rate, not τ-bench's pass^k reliability over repeated trials. With ten tasks, one task costs ten percentage points. A two-task difference between baseline and `tone_casual` is not enough to claim that casual tone is better.

**中文。** 正式运行每个任务只有一次 trial，所以报告的是单次成功率，不是 τ-bench 在多次 trial 下的 pass^k 稳定性。每组十个任务时，一个任务就是十个百分点的差异。baseline 和 `tone_casual` 相差两个任务，不足以证明“休闲语气更好”。

### Local feasibility check / 本地可行性检查

**EN.** This session had no API key for Kimi K3. A local Ollama attempt with `qwen3.5:27b` hit the simulator issue above: with thinking enabled, the user simulator spent all 1,024 output tokens on hidden reasoning and returned empty content three times, so the run aborted before the agent's first task action. With thinking disabled, a single tool call was fast, but a full six-arm, ten-task campaign was not practical on this hardware. The comparison above therefore comes from the repository's complete Kimi K3 campaign, not from a new local campaign.

**中文。** 本次环境没有 Kimi K3 的 API key。用本地 Ollama `qwen3.5:27b` 尝试时，遇到了上面的模拟器问题：打开 thinking 后，模拟用户把 1,024 个输出 token 全部花在隐藏思考上，连续三次返回空内容，运行在 Agent 第一次执行任务动作之前就中止了。关闭 thinking 后，单次工具调用很快，但在这台机器上跑完整的六组十个任务不现实。因此上面的对比来自仓库中完整的 Kimi K3 运行，不是新的本地运行。

## 7. What to take away / 应该学到的

1. **τ-bench is the testbed; the ablation is the experiment.** The benchmark supplies tasks, tools, user simulator, and objective scoring. It does not contain the prompt variants, and the ablation's outcome should not be attributed to the benchmark itself.  
   *中文：τ-bench 是测试环境，消融才是实验。基准提供任务、工具、模拟用户和客观评分；它不包含这些提示词变体，也不能把消融结果算到基准头上。*

2. **The same rule can become a different instruction after its organization changes.** Flattening the 6,155-character airline policy into a shuffled list keeps the content but removes headings, priority cues, and order. That changes what the model sees at decision time.  
   *中文：同一条规则在组织方式改变后，可能变成一条不同的指令。把 6,155 字符的 airline 策略压平并打乱，内容还在，但标题、优先级线索和顺序没了，模型在决策时看到的东西就变了。*

3. **Tool descriptions are context, not documentation for humans.** In the canonical run, deleting descriptions did not lower success because tool names and parameters were still informative. Keep descriptions where they resolve ambiguity; shorten them where they repeat what the schema already says.  
   *中文：工具描述也是上下文，不只是给人看的文档。正式运行里删掉描述没有降低成功率，因为工具名和参数本身仍提供了信息。能在参数和名称里说清的，不必重复；有歧义的地方才需要描述。*

4. **Tone is a weak and unstable lever in this run.** Trump style scored 60%, casual style 90%, baseline 70%. With ten tasks per arm, that is one or two tasks in either direction. Do not infer “casual is better” or “tone never matters.”  
   *中文：在这轮运行里，语气是一个弱且不稳定的变量。Trump 风格 60%，休闲风格 90%，baseline 70%；每组只有十个任务，也就是一两个任务的差别。不能据此说“休闲风格更好”，也不能说“语气完全没用”。*

5. **Score the final state, not the prose.** The benchmark checks the end state of the database and the actual actions. A polite answer with a wrong booking, wrong payment, or skipped confirmation is still a failure.  
   *中文：评的是最终状态，不是回复文笔。基准检查数据库最终状态和实际动作。回答再礼貌，只要订错、付款金额不对或跳过了确认，仍然是失败。*

6. **Small n and one trial limit the claim.** Ten tasks per arm means one task is ten percentage points; five tasks always pass and one always fails, so only four tasks separate the arms. Report uncertainty and run more tasks, seeds, and trials before assigning a winner.  
   *中文：样本量和 trial 数限制了结论。每组十个任务时，一个任务就是十个百分点；五个任务始终成功，一个始终失败，真正区分六组的是四个任务。在宣布哪组更好之前，要报告不确定性，并扩大任务数、种子数和 trial 数。*

7. **Cost and behavior move together.** The canonical campaign used 1,207 calls and 8.88M tokens. The `no_tool_desc` arm used 1.27M tokens versus 1.69M for baseline, but the arm also changed its trajectory, not just its prompt length. Prompt changes trade tokens and latency for behavior.  
   *中文：成本和行为会一起变化。正式运行用了 1,207 次调用、约 888 万 token。`no_tool_desc` 组用了 127 万 token，baseline 是 169 万，但这组的变化不只是提示词变短，轨迹也随之不同。提示词改动会同时影响 token、延迟和行为。*

8. **A transport error is not a prompt result.** The local simulator returned empty content because reasoning consumed its token budget. That is a configuration and budget problem, not evidence that a prompt variant failed. Check the simulator and the output budget before interpreting success rates.  
   *中文：传输或配置错误不是提示词结论。本地模拟用户返回空内容，是因为推理用光了输出预算；这是配置和预算问题，不能拿来说明某个提示词变体失败了。看成功率之前，先检查模拟器和输出预算。*

## 8. Evidence and limits / 证据与边界

- Canonical campaign: [comparison.json](../../../chapter2/prompt-engineering/runs/exp2-4-kimi-k3-20260730-v7/comparison.json), [manifest.json](../../../chapter2/prompt-engineering/runs/exp2-4-kimi-k3-20260730-v7/manifest.json)
- Frozen protocol: [experiment_protocol.json](../../../chapter2/prompt-engineering/experiment_protocol.json)
- Experiment README: [prompt-engineering/README.md](../../../chapter2/prompt-engineering/README.md)
- τ-bench paper: [arXiv:2406.12045](https://arxiv.org/abs/2406.12045)

**EN.** These are results for one fixed campaign: one model pair, ten airline tasks, one trial per task, and the repository's frozen protocol. They do not establish a general ranking of prompt styles, and they do not reproduce the book's historical percentages. The upstream benchmark defines pass^k for reliability; this run only reports pass@1. A fresh campaign with multiple seeds and trials is needed for a stronger claim.

**中文。** 这是一轮固定条件下的结果：一对模型、十个 airline 任务、每个任务一次 trial，以及仓库冻结的协议。它不能给出提示风格的普适排名，也没有复现书中的历史百分比。上游基准用 pass^k 衡量多次 trial 的稳定性；这轮运行只报告了 pass@1。要得到更强的结论，需要用多个种子和多次 trial 重跑。

**Cleanup / 清理。** The temporary Ollama binary, Python environment, model clone, and KV cache under `/tmp/prompt-ablation-lab` were removed after the local feasibility check. The existing `~/.ollama` model store was not modified.

**清理。** 本地可行性检查使用的临时 Ollama、Python 环境、模型副本和 KV cache 位于 `/tmp/prompt-ablation-lab`，已经删除。现有的 `~/.ollama` 模型存储没有被修改。
