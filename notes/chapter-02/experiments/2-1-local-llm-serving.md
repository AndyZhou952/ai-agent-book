# Experiment 2-1: Local LLM Serving and Tool Calling

**Chapter 2 · Context Engineering**  
Run: 2026-12-22 (Asia/Taipei)

## Question

Can a 0.6B local model complete a tool-calling loop, and which parts of that loop come from the model rather than the serving stack?

This follows the [`local_llm_serving`](../../../chapter2/local_llm_serving/README.md) project and its frozen [`experiment_protocol.json`](../../../chapter2/local_llm_serving/experiment_protocol.json). The book setup is in [Chapter 2](../../../book/chapter2.md).

## Setup

| Item | Value |
|---|---|
| Host | Apple M5 Pro, macOS 26.4.1, arm64 |
| Python | 3.12.3 |
| Server | Ollama 0.40.25 |
| Model | `qwen3:0.6b`, 751.63M parameters as reported by Ollama, Q4_K_M, 522,653,767 bytes |
| Digest | `7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435` |
| Tokenizer | `Qwen/Qwen3-0.6B` |
| External call | Open-Meteo weather lookup |
| Credentials | None |

## What was run

1. **Tool-calling campaign.** `run_experiment.py` rendered the Qwen3 chat template, sent it to Ollama's native `/api/generate` with `raw=true`, parsed the raw `<tool_call>` blocks, executed the two tools in parallel, appended both results, and checked the second turn. It also ran five matched prefix-cache pairs.
2. **Serving benchmark.** `benchmark.py` used the OpenAI-compatible `/v1/chat/completions` endpoint for throughput (5 × 256 tokens), kv-cache (1024-token prefix, 5 pairs), and batching (1/2/4/8 concurrent requests, 256 tokens each).
3. **Agent demo.** `main.py --backend ollama --mode single` ran with the project's full tool registry and streaming output enabled.
4. **Batching rerun.** Ollama was restarted with `OLLAMA_NUM_PARALLEL=4` and only the batching scenario was repeated. The first run after restart included model load and was discarded; the warm rerun is reported.

Representative commands, run from `chapter2/local_llm_serving`:

```bash
python run_experiment.py --output runs/exp2-1-qwen3-0.6b-20261222-m5pro
python benchmark.py --scenario all --backend ollama --concurrency 1,2,4,8
python main.py --backend ollama --mode single --task "What's the current time and weather in Vancouver?"
```

## Results

### Tool-calling loop

| Turn | Output tokens | Decode | TTFT | Wall time | Tool calls |
|---|---:|---:|---:|---:|---:|
| 1 | 151 | 277.5 tok/s | 14.34 s (13.58 s model load) | 14.49 s | 2 |
| 2 | 169 | 249.6 tok/s | 0.383 s | 0.728 s | 0 |

Both calls appeared in one raw response:

```text
<tool_call>
{"name": "get_current_time", "arguments": {"timezone": "America/Vancouver"}}
</tool_call>
<tool_call>
{"name": "get_current_temperature", "arguments": {"location": "Vancouver"}}
</tool_call>
```

The protocol's normalization added `unit: celsius` to the weather arguments. All six acceptance gates passed: special chat-template tokens and tool schemas were visible, raw tool tags were visible, exactly the two required tools were called, both arguments matched Vancouver, both results were valid, and the second turn terminated without another call.

The two tools ran through `ThreadPoolExecutor` in 2.869 s wall time. The time tool took 0.014 s; the weather request took 2.869 s. The second response consumed both results and produced a final answer with no further tool call. Mean decode throughput across the two turns was 263.6 tok/s.

With the project's full four-tool registry, the combined Vancouver question produced only a `get_current_time` call. The model's thinking stated that no weather tool was available, although `get_current_temperature` was in the request. A separate prompt asking for the temperature called the weather tool correctly.

### Prefix cache

| Run | Prefix | Cache-hit TTFT | Cache-miss TTFT | Miss / hit |
|---|---|---:|---:|---:|
| Acceptance campaign | 16,499 characters (about 4k tokens) | 0.068 s | 0.369 s | 5.43× |
| Serving benchmark | About 1024 tokens | 0.025 s | 0.079 s | 3.15× |

The two prompts in each pair had the same length. The miss case changed only the first bytes of the system prompt. All five campaign pairs had the hit arm faster.

### Throughput and batching

The warm single-stream benchmark averaged 295.9 tok/s (five runs, 292.3–297.5 tok/s) with 256 output tokens per run and a mean TTFT of 0.076 s.

Default Ollama configuration:

| Concurrency | Aggregate tok/s | Per-request tok/s | Mean TTFT |
|---:|---:|---:|---:|
| 1 | 273.6 | 273.6 | 0.075 s |
| 2 | 291.5 | 145.8 | 0.453 s |
| 4 | 288.4 | 72.1 | 1.304 s |
| 8 | 289.5 | 36.2 | 3.107 s |

`OLLAMA_NUM_PARALLEL=4` (warm rerun):

| Concurrency | Aggregate tok/s | Per-request tok/s | Mean TTFT |
|---:|---:|---:|---:|
| 1 | 279.8 | 279.8 | 0.052 s |
| 2 | 485.5 | 242.7 | 0.021 s |
| 4 | 812.0 | 203.0 | 0.027 s |
| 8 | 808.4 | 101.1 | 0.663 s |

## Takeaways

1. **The server's prompt rendering is part of the tool protocol.** The acceptance run kept `<|im_start|>`, `<tools>`, and `<tool_call>` visible in the raw prompt and output; the client then parsed those blocks and closed the loop. A different chat template or parser can change tool behavior even when the HTTP API looks compatible.  
   *中文：服务端的 prompt 渲染属于工具协议的一部分。验收运行在原始 prompt 和输出中保留了 `<|im_start|>`、`<tools>` 和 `<tool_call>`；客户端再解析这些块完成循环。即使 HTTP 接口看起来兼容，不同的模板或解析器也会改变工具行为。*

2. **A 0.6B model can complete a narrow tool loop, but its tool selection is fragile.** With two tools and the protocol's timezone hint, it made both required calls and stopped after the results. With four tools it missed the weather tool on the combined question. The result depends on prompt and tool schema, not only parameter count.  
   *中文：0.6B 小模型可以完成收窄后的工具循环，但工具选择并不稳定。只给两个工具并加上协议里的时区提示时，它准确生成了两个调用，并在收到结果后停止；开放四个工具后，它在组合问题里漏掉了天气工具。结果取决于提示词和工具 schema，而不只由参数量决定。*

3. **Parallel tool calls are easy to implement; tool latency dominates the total.** Both calls started together, but the 2.869 s wall time was the weather request; the time tool took 0.014 s.  
   *中文：并行工具调用的实现成本很低，端到端延迟主要由最慢的工具决定。两个调用同时发起，但总耗时 2.869 s 几乎全部来自天气请求；时间工具只要 0.014 s。*

4. **Prefix cache is matched on the byte prefix.** Changing the first bytes of a same-length system prompt invalidated the cache: 0.068 s hit versus 0.369 s miss over a roughly 4k-token prefix. Keep the stable prefix unchanged and put changing content later.  
   *中文：前缀缓存按字节前缀匹配。把等长系统提示词的开头改掉几个字节就会让缓存失效：约 4k token 前缀下，命中 TTFT 0.068 s，未命中 0.369 s。稳定前缀要保持不变，变化内容放到后面。*

5. **TTFT needs context.** The 14.34 s first-turn TTFT included 13.58 s of model load; the next turn was 0.383 s. The warm single-stream benchmark measured 0.076 s TTFT and 295.9 tok/s. The book's >100 tok/s observation reproduced on this M5 Pro; that is a local result, not a hardware-independent claim.  
   *中文：TTFT 必须结合上下文看。首轮 14.34 s 包含 13.58 s 模型加载；第二轮降到 0.383 s。预热后的单流基准 TTFT 0.076 s、解码 295.9 tok/s。书中 >100 tok/s 的观察在这台 M5 Pro 上复现了，但这是单机结果，不能当成跨硬件的普遍结论。*

6. **Batching trades per-request speed for system throughput, and it needs server configuration.** Default Ollama stayed around 273–291 aggregate tok/s at 1–8 concurrent requests. With four parallel slots, aggregate throughput reached 812 tok/s, while per-request throughput at concurrency 8 fell to 101.1 tok/s.  
   *中文：批处理是用单请求速度换系统吞吐，而且需要服务端配置支持。默认 Ollama 在 1–8 并发下聚合吞吐基本停在 273–291 tok/s；显式开 4 个并行槽后达到 812 tok/s，但并发 8 时单请求只剩 101.1 tok/s。*

7. **Wrong-looking results need layered debugging.** This machine's timezone data reported `America/Vancouver` as −0700 (the shell's `TZ=America/Vancouver date` also showed MST), so the time tool returned −0700. The tool-calling path itself was correct. Check server, prompt, parser, tool, and environment separately before blaming the model.  
   *中文：结果看起来不对时要分层排查。本机时区数据把 `America/Vancouver` 解析成 −0700（shell 中 `TZ=America/Vancouver date` 也显示 MST），所以时间工具返回了 −0700；工具调用链路本身没有问题。先分别检查服务、提示词、解析、工具和环境，再判断是不是模型的问题。*

## Evidence and limits

- Run receipt: [manifest.json](../../../chapter2/local_llm_serving/runs/exp2-1-qwen3-0.6b-20261222-m5pro/manifest.json)
- Raw requests, chunks, token counts, server timings, and hashes: [evidence.json](../../../chapter2/local_llm_serving/runs/exp2-1-qwen3-0.6b-20261222-m5pro/evidence.json)
- Serving benchmarks: [benchmark.json](../../../chapter2/local_llm_serving/runs/exp2-1-qwen3-0.6b-20261222-m5pro/benchmark.json), [4-slot warm rerun](../../../chapter2/local_llm_serving/runs/exp2-1-qwen3-0.6b-20261222-m5pro/benchmark_parallel4_warm.json)
- Agent logs: [combined request](../../../chapter2/local_llm_serving/runs/exp2-1-qwen3-0.6b-20261222-m5pro/main_demo.txt), [temperature request](../../../chapter2/local_llm_serving/runs/exp2-1-qwen3-0.6b-20261222-m5pro/main_weather.txt)
- Frozen protocol: [experiment_protocol.json](../../../chapter2/local_llm_serving/experiment_protocol.json)

These are single-host, single-model results. Throughput, TTFT, and tool-selection behavior depend on the model, server version, prompt, tool set, and hardware. The acceptance campaign used the protocol's two-tool prompt; the full-tool demo used a different setup.

The temporary Ollama binary, Python environment, tokenizer cache, and pulled `qwen3:0.6b` model were removed after the run. The pre-existing `qwen3.5:27b` under `~/.ollama` was not touched. The run evidence above remains under the chapter2 project.
