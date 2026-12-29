#!/usr/bin/env python3
"""Run Experiment 3-2 four-mode memory comparison with a single DeepSeek API key.

Reuses the exact prompts, session-by-session memory isolation, and four-dimension
rubric from ``run_evaluation.py`` while writing non-destructive artifacts under
``runs/<run_id>/`` (preserving the canonical ``validation/latest.json``).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv
from openai import BadRequestError, OpenAI

HERE = Path(__file__).resolve().parent
CHAPTER = HERE.parent
ROOT = CHAPTER.parent

load_dotenv(HERE / ".env")
load_dotenv(ROOT / ".env")
load_dotenv()

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(CHAPTER))

from experiment_utils import ChatRecorder, jsonable, make_run_id, runtime_provenance  # noqa: E402
from run_evaluation import (  # noqa: E402
    MODES,
    aggregate,
    answer_prompt,
    initial_memory,
    judge_prompt,
    judge_summary,
    load_cases,
    memory_prompt,
    mode_call_stats,
    token_totals,
)

# Six diagnostic cases across L1, L2, and L3 where the four memory formats
# diverge sharply in the canonical Doubao 1.6 campaign:
# - layer1_04 (L1): Flight/passenger recall (notes & enhanced_notes missed details in baseline)
# - layer2_02 (L2): Primary vs rental property disambiguation (advanced_json_cards dropped cards in baseline)
# - layer2_06 (L2): Multi-policy coverage disambiguation (notes & advanced_json_cards failed in baseline)
# - layer3_03 (L3): Home purchase timeline dependencies (notes & enhanced_notes failed in baseline)
# - layer3_04 (L3): Multi-purchase warranty synthesis (json_cards key-overwrite hallucination veto in baseline)
# - layer3_14 (L3): Hidden COBRA medical insurance web (notes fragmented causal chain in baseline)
DEFAULT_DIAGNOSTIC_CASES = [
    "layer1_04_airline_booking",
    "layer2_02_multiple_properties",
    "layer2_06_multiple_insurance_policies",
    "layer3_03_home_purchase_coordination",
    "layer3_04_warranty_coordination",
    "layer3_14_hidden_medical_insurance_web",
]


def parse_json_robust(text: str) -> Any:
    """Parse JSON output, stripping optional <think> blocks, code fences, or trailing text."""
    cleaned = (text or "").strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL).strip()
    if "```" in cleaned:
        fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL)
        if fence_match:
            cleaned = fence_match.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        start_candidates = [idx for idx in (cleaned.find("{"), cleaned.find("[")) if idx != -1]
        if start_candidates:
            start = min(start_candidates)
            try:
                obj, _ = decoder.raw_decode(cleaned[start:])
                return obj
            except json.JSONDecodeError:
                end_char = "}" if cleaned[start] == "{" else "]"
                end = cleaned.rfind(end_char)
                if end > start:
                    return json.loads(cleaned[start : end + 1])
        raise


def call_json_with_retry(
    recorder: ChatRecorder,
    *,
    purpose: str,
    model: str,
    messages: List[Dict[str, str]],
    max_tokens: int,
    max_attempts: int = 3,
) -> Any:
    """Call LLM expecting JSON, retrying with temperature jitter or compact hint if malformed."""
    last_exc: Exception | None = None
    cur_messages = list(messages)
    for attempt in range(max_attempts):
        temp = 0 if attempt == 0 else 0.2
        resp = create_completion_safe(
            recorder,
            purpose=purpose if attempt == 0 else f"{purpose} (retry {attempt})",
            want_json=True,
            model=model,
            messages=cur_messages,
            temperature=temp,
            max_tokens=max_tokens,
        )
        choice = resp.choices[0]
        content = choice.message.content or ""
        try:
            return parse_json_robust(content)
        except Exception as exc:
            last_exc = exc
            hint = (
                "Your previous output was invalid or truncated JSON "
                f"(finish_reason={choice.finish_reason}, error={exc}). "
                "Output strictly valid, concise JSON only with properly escaped quotes and commas."
            )
            cur_messages = list(messages) + [{"role": "user", "content": hint}]
    assert last_exc is not None
    raise last_exc


def create_completion_safe(
    recorder: ChatRecorder,
    *,
    purpose: str,
    want_json: bool,
    **kwargs: Any,
) -> Any:
    """Call chat completions with automatic fallback if json_object or seed is rejected."""
    req = dict(kwargs)
    if want_json:
        req["response_format"] = {"type": "json_object"}
    try:
        return recorder.create(purpose=purpose, **req)
    except BadRequestError as exc:
        msg = str(exc).lower()
        retried = dict(req)
        changed = False
        if "response_format" in msg or "json" in msg:
            retried.pop("response_format", None)
            changed = True
        if "temperature" in msg and retried.get("temperature") != 1:
            retried["temperature"] = 1
            changed = True
        if "seed" in msg and "seed" in retried:
            retried.pop("seed", None)
            changed = True
        if changed:
            return recorder.create(purpose=purpose, **retried)
        raise


def resolve_deepseek_model(client: OpenAI, requested: str | None) -> str:
    """Verify or auto-select a DeepSeek V4 model from /models when possible."""
    try:
        models_resp = client.models.list()
        available = [m.id for m in getattr(models_resp, "data", []) if getattr(m, "id", None)]
    except Exception:
        available = []

    if requested:
        if not available or requested in available:
            return requested
        # Try case-insensitive or substring match (e.g. '1214' or 'v4')
        req_lower = requested.lower()
        exact_ci = [m for m in available if m.lower() == req_lower]
        if exact_ci:
            return exact_ci[0]
        partial = [m for m in available if req_lower in m.lower()]
        if len(partial) == 1:
            print(f"Resolved model '{requested}' -> '{partial[0]}' from server model list")
            return partial[0]
        print(f"Note: requested model '{requested}' not in /models list {available}; trying as-is.")
        return requested

    if available:
        for preferred in (
            "deepseek-flash",
            "deepseek-v4-pro",
            "deepseek-v4-261214",
            "deepseek-v4-1214",
            "deepseek-v4",
            "deepseek-v4-flash",
            "deepseek-chat",
        ):
            for m in available:
                if m.lower() == preferred or preferred in m.lower():
                    return m
        return available[0]

    return "deepseek-flash"


class DeepSeekCampaign:
    def __init__(self, args: argparse.Namespace, api_key: str, base_url: str, model_id: str, run_dir: Path):
        self.args = args
        self.base_url = base_url
        self.writer_model = model_id
        self.judge_model = args.judge_model or model_id
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=args.timeout, max_retries=3)
        self.run_dir = run_dir
        self.checkpoint_dir = run_dir / "checkpoints"
        self.memories_dir = run_dir / "memories"
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.memories_dir.mkdir(parents=True, exist_ok=True)

    def _write_json_atomic(self, path: Path, payload: Any) -> None:
        tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(jsonable(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)

    def run_one(self, case: Dict[str, Any], mode: str) -> Dict[str, Any]:
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in case["test_id"])
        ckpt_path = self.checkpoint_dir / f"{safe_id}--{mode}.json"
        if ckpt_path.exists():
            ckpt = json.loads(ckpt_path.read_text(encoding="utf-8"))
            if ckpt.get("status") == "completed" and ckpt.get("result"):
                res = dict(ckpt["result"])
                res["_receipts"] = ckpt.get("calls", [])
                res["_resumed"] = True
                return res

        recorder = ChatRecorder(self.client, "deepseek", self.base_url)
        states: List[Dict[str, Any]] = []
        memory: Any = initial_memory(mode)

        for idx, history in enumerate(case["conversation_histories"], start=1):
            messages = memory_prompt(mode, memory, history, idx)
            purpose = f"3-1/3-2 memory update {case['test_id']} {mode} session {idx}"
            parsed = call_json_with_retry(
                recorder,
                purpose=purpose,
                model=self.writer_model,
                messages=messages,
                max_tokens=self.args.memory_max_tokens,
            )
            memory = parsed.get("memory", parsed) if isinstance(parsed, dict) and "memory" in parsed else parsed
            states.append(
                {
                    "session_index": idx,
                    "conversation_id": history.get("conversation_id"),
                    "memory": memory,
                    "isolation": {
                        "prior_raw_histories_supplied": 0,
                        "current_memory_supplied": True,
                        "new_history_supplied": history.get("conversation_id"),
                    },
                }
            )

        # Save final extracted memory artifact for easy human inspection
        self._write_json_atomic(
            self.memories_dir / f"{safe_id}--{mode}.json",
            {
                "test_id": case["test_id"],
                "layer": case["category"],
                "title": case["title"],
                "mode": mode,
                "writer_model": self.writer_model,
                "final_memory": memory,
                "session_states": states,
            },
        )

        answer_purpose = f"3-1/3-2 answer {case['test_id']} {mode}"
        ans_resp = create_completion_safe(
            recorder,
            purpose=answer_purpose,
            want_json=False,
            model=self.writer_model,
            messages=answer_prompt(mode, memory, case["user_question"]),
            temperature=0,
            max_tokens=self.args.answer_max_tokens,
        )
        answer = ans_resp.choices[0].message.content or ""

        judge_purpose = f"3-1/3-2 independent judge {case['test_id']} {mode}"
        judge_raw = call_json_with_retry(
            recorder,
            purpose=judge_purpose,
            model=self.judge_model,
            messages=judge_prompt(case, answer),
            max_tokens=self.args.judge_max_tokens,
        )
        result = {
            "test_id": case["test_id"],
            "layer": case["category"],
            "title": case["title"],
            "mode": mode,
            "session_count": len(case["conversation_histories"]),
            "memory_states": states,
            "answer": answer,
            "judge": judge_summary(judge_raw),
            "judge_raw": judge_raw,
        }
        self._write_json_atomic(
            ckpt_path,
            {"status": "completed", "result": result, "calls": recorder.calls},
        )
        result["_receipts"] = recorder.calls
        result["_resumed"] = False
        return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Experiment 3-2 memory comparison with DeepSeek")
    parser.add_argument("--list-models", action="store_true", help="list models available on DEEPSEEK_BASE_URL and exit")
    parser.add_argument("--all", action="store_true", help="run all 60 cases across selected modes")
    parser.add_argument("--case", action="append", help="specific test_id to run (repeatable)")
    parser.add_argument("--per-layer", type=int, default=0, help="run first N cases per layer (if > 0)")
    parser.add_argument("--mode", action="append", choices=MODES, help="memory mode (default: all four)")
    parser.add_argument("--model", default=os.getenv("DEEPSEEK_MODEL") or os.getenv("MODEL_NAME") or "")
    parser.add_argument("--judge-model", default=os.getenv("MEMORY_JUDGE_MODEL") or "")
    parser.add_argument("--base-url", default=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--memory-max-tokens", type=int, default=16384)
    parser.add_argument("--answer-max-tokens", type=int, default=8192)
    parser.add_argument("--judge-max-tokens", type=int, default=8192)
    parser.add_argument("--run-id", default="", help="reuse an existing run directory under runs/<run-id> to resume")
    parser.add_argument(
        "--test-cases-dir",
        type=Path,
        default=CHAPTER / "user-memory-evaluation" / "test_cases",
    )
    return parser


def reasoning_token_totals(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_mode: Dict[str, Dict[str, int]] = {}
    for mode in MODES:
        selected = [c for c in calls if f" {mode}" in str(c.get("purpose", "")) and "independent judge" not in str(c.get("purpose", ""))]
        prompt_t = 0
        comp_t = 0
        reason_t = 0
        for c in selected:
            u = c.get("usage") or {}
            prompt_t += int(u.get("prompt_tokens") or 0)
            comp_t += int(u.get("completion_tokens") or 0)
            details = u.get("completion_tokens_details") or {}
            reason_t += int(details.get("reasoning_tokens") or 0)
        by_mode[mode] = {
            "writer_and_answer_calls": len(selected),
            "prompt_tokens": prompt_t,
            "completion_tokens": comp_t,
            "reasoning_tokens": reason_t,
            "visible_output_tokens": max(0, comp_t - reason_t),
        }
    return by_mode


def main() -> int:
    args = build_parser().parse_args()
    api_key = os.getenv("DEEPSEEK_API_KEY") or ""
    if not api_key or api_key.startswith("your"):
        print("ERROR: DEEPSEEK_API_KEY is not set. Add it to .env at the repository root or export it.", file=sys.stderr)
        return 2

    probe_client = OpenAI(api_key=api_key, base_url=args.base_url, timeout=30)
    if args.list_models:
        models_resp = probe_client.models.list()
        for m in getattr(models_resp, "data", []):
            print(m.id)
        return 0

    resolved_model = resolve_deepseek_model(probe_client, args.model or None)
    if not args.all and not args.case and args.per_layer <= 0:
        args.case = list(DEFAULT_DIAGNOSTIC_CASES)
    elif args.per_layer <= 0:
        args.per_layer = 2

    cases = load_cases(args.test_cases_dir.resolve(), args)
    modes = tuple(args.mode or MODES)
    run_id = args.run_id or make_run_id("exp3_2_deepseek")
    run_dir = HERE / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    expected_total = len(cases) * len(modes)
    print(f"Run ID: {run_id}")
    print(f"Endpoint: {args.base_url} | Writer/Answer Model: {resolved_model} | Judge Model: {args.judge_model or resolved_model}")
    print(f"Running {len(cases)} cases × {len(modes)} modes = {expected_total} evaluations")

    campaign = DeepSeekCampaign(args, api_key, args.base_url, resolved_model, run_dir)
    results: List[Dict[str, Any]] = []
    calls: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    jobs = [(case, mode) for case in cases for mode in modes]
    start_t = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        fmap = {pool.submit(campaign.run_one, case, mode): (case["test_id"], mode) for case, mode in jobs}
        for fut in concurrent.futures.as_completed(fmap):
            tid, mode = fmap[fut]
            try:
                res = fut.result()
                calls.extend(res.pop("_receipts", []))
                resumed = res.pop("_resumed", False)
                results.append(res)
                tag = "resumed" if resumed else "live"
                j = res["judge"]
                print(
                    f"[{len(results)}/{expected_total}] {tid} | {mode:<20} "
                    f"passed={str(j['passed']):<5} reward={j['reward']:.3f} scores={j['scores']} ({tag})"
                )
            except Exception as exc:
                errors.append({"test_id": tid, "mode": mode, "type": type(exc).__name__, "error": str(exc)})
                print(f"[ERROR] {tid} | {mode}: {exc}", file=sys.stderr)

    results.sort(key=lambda r: (r["test_id"], r["mode"]))
    prov = runtime_provenance()
    prov["credential_presence"]["DEEPSEEK_API_KEY"] = True
    summary = {
        "aggregate": aggregate(results) if results else {},
        "token_usage": token_totals(calls),
        "by_mode": mode_call_stats(calls),
        "writer_token_breakdown_by_mode": reasoning_token_totals(calls),
        "api_calls": len(calls),
        "wall_clock_seconds": round(time.perf_counter() - start_t, 2),
        "errors": len(errors),
    }
    payload = {
        "schema_version": "chapter3-deepseek-study-v1",
        "experiment": "3-2",
        "run_id": run_id,
        "provenance": prov,
        "configuration": {
            "provider": "deepseek",
            "endpoint": args.base_url,
            "writer_model": resolved_model,
            "judge_model": args.judge_model or resolved_model,
            "same_family_judge": (args.judge_model or resolved_model) == resolved_model,
            "workers": args.workers,
            "cases": [c["test_id"] for c in cases],
            "modes": list(modes),
        },
        "summary": summary,
        "errors": errors,
        "results": results,
    }
    (run_dir / "evidence.json").write_text(json.dumps(jsonable(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (run_dir / "receipts.json").write_text(json.dumps(jsonable(calls), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("\n=== Summary by Mode ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\nSaved extracted memory files to: {run_dir / 'memories'}")
    print(f"Saved full evidence to:          {run_dir / 'evidence.json'}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
