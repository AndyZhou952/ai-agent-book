#!/usr/bin/env python3
"""DeepSeek V4 live experiment runner for Chapter 4 Experiment 4-1 (Active Tool Discovery).

Evaluates three tool-exposure strategies across all 8 cross-domain tasks (126 tools):
1. ``full``      — All 126 tool schemas injected into system prompt (~11,630 schema tokens)
2. ``prefilter`` — One-shot top-10 retrieval from initial user prompt
3. ``discovery`` — 3 base tools + ``discover_tools(need)`` meta-tool; discovered schemas
                   appended as ``user`` messages to preserve static system-prefix KV cache

Additionally runs two supplementary experiments:
- **Catalog-size scaling** (20, 60, 126 tools) comparing schema tokens across strategies.
- **KV-Cache prefix invariance check** comparing ``discovery`` (append schemas as user messages)
  versus ``discovery_mutate_system`` (rewrite system prompt on each discovery) using real
  server-side ``prompt_cache_hit_tokens`` / ``prompt_cache_miss_tokens`` from DeepSeek V4 API.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv
from openai import OpenAI

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

load_dotenv(HERE / ".env")
load_dotenv(ROOT / ".env")
load_dotenv()

import agent as agent_mod  # noqa: E402
from discovery import ToolIndex  # noqa: E402
from offline_backend import LocalEmbedder  # noqa: E402
from tools_library import (  # noqa: E402
    ALL_TOOLS,
    BASE_TOOL_NAMES,
    TASKS,
    TOOL_IMPLS,
    grade,
    select_tools,
)


class RecordingOpenAIWrapper:
    """Wraps OpenAI client to record per-call token usage, reasoning tokens, and KV cache hits."""

    def __init__(self, real_client: OpenAI):
        self._real = real_client
        self.calls: List[Dict[str, Any]] = []
        self.chat = self
        self.completions = self

    def create(self, **kwargs: Any) -> Any:
        req = dict(kwargs)
        req.setdefault("max_tokens", 4096)
        t0 = time.perf_counter()
        resp = self._real.chat.completions.create(**req)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        u = getattr(resp, "usage", None)
        prompt_t = int(getattr(u, "prompt_tokens", 0) or 0)
        comp_t = int(getattr(u, "completion_tokens", 0) or 0)
        details = getattr(u, "completion_tokens_details", None)
        reason_t = int(getattr(details, "reasoning_tokens", 0) or 0) if details else 0
        p_details = getattr(u, "prompt_tokens_details", None)
        cached_t = int(
            getattr(u, "prompt_cache_hit_tokens", None)
            or (getattr(p_details, "cached_tokens", 0) if p_details else 0)
            or 0
        )
        miss_t = int(getattr(u, "prompt_cache_miss_tokens", max(0, prompt_t - cached_t)) or 0)
        msg = resp.choices[0].message
        self.calls.append(
            {
                "step": len(self.calls) + 1,
                "latency_ms": elapsed_ms,
                "prompt_tokens": prompt_t,
                "completion_tokens": comp_t,
                "reasoning_tokens": reason_t,
                "visible_output_tokens": max(0, comp_t - reason_t),
                "prompt_cache_hit_tokens": cached_t,
                "prompt_cache_miss_tokens": miss_t,
                "finish_reason": resp.choices[0].finish_reason,
                "assistant_content": msg.content or "",
            }
        )
        return resp


def summarize_calls(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    pt = sum(c["prompt_tokens"] for c in calls)
    ct = sum(c["completion_tokens"] for c in calls)
    rt = sum(c["reasoning_tokens"] for c in calls)
    vt = sum(c["visible_output_tokens"] for c in calls)
    hit = sum(c["prompt_cache_hit_tokens"] for c in calls)
    miss = sum(c["prompt_cache_miss_tokens"] for c in calls)
    return {
        "llm_steps": len(calls),
        "prompt_tokens_billed": pt,
        "completion_tokens": ct,
        "reasoning_tokens": rt,
        "visible_output_tokens": vt,
        "total_tokens": pt + ct,
        "prompt_cache_hit_tokens": hit,
        "prompt_cache_miss_tokens": miss,
        "cache_hit_ratio": round(hit / pt, 4) if pt else 0.0,
    }


def run_active_discovery_mutate_system(
    client: Any,
    model: str,
    task_prompt: str,
    index: ToolIndex,
    top_k: int = 4,
    tools: List[Dict] | None = None,
    max_steps: int = 10,
) -> Dict[str, Any]:
    """Anti-pattern contrast arm: inserts discovered schemas into messages[0] (system prompt)
    instead of appending as a user message, demonstrating prefix mutation vs append-only."""
    tools = tools if tools is not None else ALL_TOOLS
    tbn = {t["function"]["name"]: t for t in tools}
    base_tools = [tbn[n] for n in BASE_TOOL_NAMES]
    discovered_names = set()
    discovered_list: List[str] = []
    available = set(BASE_TOOL_NAMES)

    def build_system() -> str:
        cur_tools = base_tools + [tbn[n] for n in discovered_list]
        tools_text = (
            agent_mod.render_tools(cur_tools)
            + "\n"
            + agent_mod.render_tool(agent_mod.DISCOVER_TOOL)
            + "\n"
            + agent_mod.FINISH_TOOL_DESC
        )
        # Put dynamic discovered tools at the VERY TOP of system prompt so any discovery mutates byte 0+
        header = f"【当前已加载工具数: {len(cur_tools)} | 动态清单: {discovered_list}】\n"
        return (
            header
            + "你是一个智能助手。当任务需要你没有的能力时，先调用 discover_tools。\n\n"
            + "【可用工具】\n"
            + tools_text
            + "\n\n"
            + agent_mod._PROTOCOL
        )

    messages = [{"role": "system", "content": build_system()}, {"role": "user", "content": task_prompt}]
    called: List[str] = []
    trace: List[str] = []
    finished = False

    for _ in range(max_steps):
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        content = resp.choices[0].message.content or ""
        messages.append({"role": "assistant", "content": content})
        action = agent_mod._extract_json(content)
        if action is None or "tool" not in action:
            messages.append({"role": "user", "content": "请只输出规定格式的 JSON 对象。"})
            continue
        name = action.get("tool")
        args = action.get("arguments") or {}
        if name == "finish":
            finished = True
            break
        if name == "discover_tools":
            need = args.get("need", "")
            hits = index.search(need, top_k=top_k)
            new_names = []
            for hname, _score in hits:
                if hname in BASE_TOOL_NAMES:
                    continue
                new_names.append(hname)
                if hname not in discovered_names:
                    discovered_names.add(hname)
                    discovered_list.append(hname)
            available.update(new_names)
            # Mutate system prompt in-place!
            messages[0]["content"] = build_system()
            called.append(name)
            trace.append(f"[discover_tools:mutate_system] need='{need}' -> {new_names}")
            messages.append({"role": "user", "content": f"已将 {new_names} 更新至系统提示词顶部，请继续。"})
            continue
        if name not in available:
            messages.append({"role": "user", "content": "该工具不可用，请先调用 discover_tools。"})
            continue
        called.append(name)
        impl = TOOL_IMPLS.get(name)
        res_str = impl(args) if impl else json.dumps({"error": f"unknown {name}"})
        trace.append(f"[call] {name}")
        messages.append({"role": "user", "content": f"工具 {name} 返回：{res_str}"})

    return {
        "mode": "active_discovery_mutate_system",
        "called": called,
        "discovered": sorted(discovered_names),
        "trace": trace,
        "finished": finished,
    }


def run_single_cell(
    api_key: str,
    base_url: str,
    model: str,
    strategy: str,
    task: Dict[str, Any],
    index: ToolIndex,
    top_k: int,
    prefilter_n: int,
    max_steps: int,
) -> Dict[str, Any]:
    real_client = OpenAI(api_key=api_key, base_url=base_url, timeout=180, max_retries=3)
    wrapper = RecordingOpenAIWrapper(real_client)
    t0 = time.perf_counter()
    if strategy == "full":
        res = agent_mod.run_full_injection(wrapper, model, task["prompt"], tools=ALL_TOOLS, max_steps=max_steps)
    elif strategy == "prefilter":
        res = agent_mod.run_retrieval_prefilter(
            wrapper, model, task["prompt"], index, top_n=prefilter_n, tools=ALL_TOOLS, max_steps=max_steps
        )
    elif strategy == "discovery":
        res = agent_mod.run_active_discovery(
            wrapper, model, task["prompt"], index, top_k=top_k, tools=ALL_TOOLS, max_steps=max_steps
        )
    else:
        raise ValueError(f"Unknown strategy {strategy}")
    latency_s = round(time.perf_counter() - t0, 3)
    g = grade(task, res["called"])
    return {
        "task_id": task["id"],
        "prompt": task["prompt"],
        "strategy": strategy,
        "latency_s": latency_s,
        "result": res,
        "grade": g,
        "usage_summary": summarize_calls(wrapper.calls),
        "calls": wrapper.calls,
    }


def compute_scaling_curve(index_factory) -> List[Dict[str, Any]]:
    """Measure offline schema token scaling across 20, 60, and 126 tools."""
    from offline_backend import MockChatClient

    curve = []
    mock = MockChatClient()
    for size in (20, 60, 126):
        sub_tools = select_tools(None if size == 126 else size, TASKS)
        idx = index_factory(sub_tools)
        full_toks, pre_toks, disc_toks = [], [], []
        for t in TASKS:
            r_full = agent_mod.run_full_injection(mock, "mock", t["prompt"], tools=sub_tools)
            r_pre = agent_mod.run_retrieval_prefilter(mock, "mock", t["prompt"], idx, top_n=10, tools=sub_tools)
            r_disc = agent_mod.run_active_discovery(mock, "mock", t["prompt"], idx, top_k=4, tools=sub_tools)
            full_toks.append(r_full["injected_tokens"])
            pre_toks.append(r_pre["injected_tokens"])
            disc_toks.append(r_disc["injected_tokens"])
        avg_f = round(sum(full_toks) / len(full_toks), 1)
        avg_p = round(sum(pre_toks) / len(pre_toks), 1)
        avg_d = round(sum(disc_toks) / len(disc_toks), 1)
        curve.append(
            {
                "catalog_size": len(sub_tools),
                "full_avg_schema_tokens": avg_f,
                "prefilter_avg_schema_tokens": avg_p,
                "discovery_avg_schema_tokens": avg_d,
                "full_vs_discovery_ratio": round(avg_f / avg_d, 2) if avg_d else 0.0,
            }
        )
    return curve


def main() -> int:
    ap = argparse.ArgumentParser(description="Run Experiment 4-1 DeepSeek V4 live study")
    ap.add_argument("--model", default=os.getenv("DEEPSEEK_MODEL") or "deepseek-flash")
    ap.add_argument("--base-url", default=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--top-k", type=int, default=4)
    ap.add_argument("--prefilter-n", type=int, default=10)
    ap.add_argument("--max-steps", type=int, default=10)
    ap.add_argument("--run-id", default="exp4-1-deepseek-v4-20261229")
    args = ap.parse_args()

    api_key = os.getenv("DEEPSEEK_API_KEY") or ""
    if not api_key:
        raise SystemExit("ERROR: DEEPSEEK_API_KEY not set")

    run_dir = HERE / "runs" / args.run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    embedder = LocalEmbedder()
    index = ToolIndex(embedder, tools=ALL_TOOLS)
    strategies = ("full", "prefilter", "discovery")

    print(f"Run ID: {args.run_id} | Model: {args.model} | Catalog: {len(ALL_TOOLS)} tools | Tasks: {len(TASKS)}")
    jobs = [(s, t) for t in TASKS for s in strategies]
    records: List[Dict[str, Any]] = []
    t0 = time.perf_counter()

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        fmap = {
            pool.submit(
                run_single_cell,
                api_key,
                args.base_url,
                args.model,
                s,
                t,
                index,
                args.top_k,
                args.prefilter_n,
                args.max_steps,
            ): (t["id"], s)
            for s, t in jobs
        }
        for fut in concurrent.futures.as_completed(fmap):
            tid, strat = fmap[fut]
            rec = fut.result()
            records.append(rec)
            g = rec["grade"]
            u = rec["usage_summary"]
            tag = "PRECISE" if g["precise"] else ("GENERIC_MISUSE" if g["correct"] else "FAIL")
            print(
                f"[{len(records)}/{len(jobs)}] {tid:<16} | {strat:<9} | {tag:<14} | "
                f"schema_tok={rec['result']['injected_tokens']:>5} | billed_in={u['prompt_tokens_billed']:>5} "
                f"(cache_hit={u['prompt_cache_hit_tokens']:>5}) | think={u['reasoning_tokens']:>4} | called={rec['result']['called']}"
            )

    records.sort(key=lambda r: ([t["id"] for t in TASKS].index(r["task_id"]), strategies.index(r["strategy"])))

    # Supplementary 1: Offline catalog-size scaling curve (20, 60, 126 tools)
    scaling_curve = compute_scaling_curve(lambda sub: ToolIndex(embedder, tools=sub))

    # Supplementary 2: KV-Cache append-as-user-message vs mutate-system-prompt micro-experiment
    kv_tasks = [t for t in TASKS if t["id"] in ("finance+news", "arxiv+download")]
    kv_comparison = []
    real_client = OpenAI(api_key=api_key, base_url=args.base_url, timeout=180, max_retries=3)
    for t in kv_tasks:
        w_append = RecordingOpenAIWrapper(real_client)
        agent_mod.run_active_discovery(w_append, args.model, t["prompt"], index, top_k=args.top_k, tools=ALL_TOOLS)
        w_mutate = RecordingOpenAIWrapper(real_client)
        run_active_discovery_mutate_system(w_mutate, args.model, t["prompt"], index, top_k=args.top_k, tools=ALL_TOOLS)
        kv_comparison.append(
            {
                "task_id": t["id"],
                "append_user_message": summarize_calls(w_append.calls),
                "mutate_system_prefix": summarize_calls(w_mutate.calls),
                "append_steps": [
                    {k: c[k] for k in ("step", "prompt_tokens", "prompt_cache_hit_tokens", "prompt_cache_miss_tokens")}
                    for c in w_append.calls
                ],
                "mutate_steps": [
                    {k: c[k] for k in ("step", "prompt_tokens", "prompt_cache_hit_tokens", "prompt_cache_miss_tokens")}
                    for c in w_mutate.calls
                ],
            }
        )

    # Aggregate summary by strategy
    by_strategy: Dict[str, Any] = {}
    for s in strategies:
        rs = [r for r in records if r["strategy"] == s]
        n = len(rs)
        tot_in = sum(r["usage_summary"]["prompt_tokens_billed"] for r in rs)
        tot_hit = sum(r["usage_summary"]["prompt_cache_hit_tokens"] for r in rs)
        by_strategy[s] = {
            "tasks": n,
            "precise_count": sum(1 for r in rs if r["grade"]["precise"]),
            "complete_count": sum(1 for r in rs if r["grade"]["correct"]),
            "generic_misuse_tasks": [r["task_id"] for r in rs if r["grade"]["used_generic_substitute"]],
            "missed_slot_tasks": [r["task_id"] for r in rs if not r["grade"]["correct"]],
            "avg_injected_schema_tokens": round(sum(r["result"]["injected_tokens"] for r in rs) / n, 1),
            "total_injected_schema_tokens": sum(r["result"]["injected_tokens"] for r in rs),
            "total_prompt_tokens_billed": tot_in,
            "total_prompt_cache_hit_tokens": tot_hit,
            "prompt_cache_hit_ratio": round(tot_hit / tot_in, 4) if tot_in else 0.0,
            "total_reasoning_tokens": sum(r["usage_summary"]["reasoning_tokens"] for r in rs),
            "total_visible_output_tokens": sum(r["usage_summary"]["visible_output_tokens"] for r in rs),
            "avg_latency_s": round(sum(r["latency_s"] for r in rs) / n, 3),
            "avg_llm_steps": round(sum(r["usage_summary"]["llm_steps"] for r in rs) / n, 2),
        }

    payload = {
        "experiment": "4-1",
        "run_id": args.run_id,
        "model": args.model,
        "endpoint": args.base_url,
        "embedder": embedder.name,
        "catalog_size": len(ALL_TOOLS),
        "wall_clock_seconds": round(time.perf_counter() - t0, 2),
        "summary_by_strategy": by_strategy,
        "scaling_curve": scaling_curve,
        "kv_cache_prefix_comparison": kv_comparison,
        "records": records,
    }
    out_path = run_dir / "evidence.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== Summary by Strategy ===")
    print(json.dumps(by_strategy, ensure_ascii=False, indent=2))
    print("\n=== Scaling Curve ===")
    print(json.dumps(scaling_curve, ensure_ascii=False, indent=2))
    print("\n=== KV Cache Append vs Mutate ===")
    print(json.dumps(kv_comparison, ensure_ascii=False, indent=2))
    print(f"\nSaved full evidence to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
