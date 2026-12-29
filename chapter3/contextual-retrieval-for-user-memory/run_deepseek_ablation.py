#!/usr/bin/env python3
"""Controlled 4-arm DeepSeek V4 ablation for Experiments 3-9 and 3-11.

Compares four memory architectures on identical cases, queries, and judge:
1. ``cards_only``  — Experiment 3-2: Always-on Advanced JSON Cards alone (no RAG)
2. ``plain``       — Experiment 3-9: Plain fixed-window chunks + ReAct search_user_memory
3. ``contextual``  — Experiment 3-11 (RAG only): LLM-contextualized chunks + ReAct search
4. ``dual_layer``  — Experiment 3-11 (Two-Layer Memory): Always-on Advanced JSON Cards
                     + LLM-contextualized chunks retrieved on demand

Writes non-destructive artifacts under ``runs/<run_id>/`` without overwriting
canonical ``validation/latest.json``.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import json
import math
import os
import re
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List

import yaml
from dotenv import load_dotenv
from openai import BadRequestError, OpenAI

HERE = Path(__file__).resolve().parent
CHAPTER = HERE.parent
ROOT = CHAPTER.parent
SUITE = CHAPTER / "user-memory-evaluation" / "test_cases"
EXP32_MEMORIES = CHAPTER / "user-memory" / "runs" / "exp3-2-deepseek-v4-20261226" / "memories"

load_dotenv(HERE / ".env")
load_dotenv(ROOT / ".env")
load_dotenv()

sys.path.insert(0, str(CHAPTER))
sys.path.insert(0, str(CHAPTER / "user-memory"))

from experiment_utils import ChatRecorder, jsonable, make_run_id, runtime_provenance  # noqa: E402
from run_evaluation import memory_prompt as card_memory_prompt  # noqa: E402

ARMS = ("cards_only", "plain", "contextual", "dual_layer")

# Six representative cases covering all three layers, the exact textbook
# spotlight cases for Experiments 3-9 & 3-11, and hard cases from Experiment 3-2:
# - layer1_04: L1 single-session flight & passenger recall baseline
# - layer2_01: Exp 3-9 textbook spotlight (Honda + Tesla multi-hop discovery)
# - layer2_12: Exp 3-9 & 3-11 textbook spotlight (Patricia/James wire transfer conflict)
# - layer3_01: Exp 3-11 textbook spotlight (Tokyo flight + expiring passport warning)
# - layer3_04: Exp 3-2 multi-purchase warranty synthesis challenge
# - layer3_14: Exp 3-2 19-card attention-dilution challenge (hidden COBRA gap)
DEFAULT_ABLATION_CASES = [
    "layer1_04_airline_booking",
    "layer2_01_multiple_vehicles",
    "layer2_12_contradictory_financial_instructions",
    "layer3_01_travel_coordination",
    "layer3_04_warranty_coordination",
    "layer3_14_hidden_medical_insurance_web",
]


class PureBM25Okapi:
    """Exact pure-Python equivalent of rank_bm25.BM25Okapi (k1=1.5, b=0.75, epsilon=0.25)."""

    def __init__(self, corpus: List[List[str]], k1: float = 1.5, b: float = 0.75, epsilon: float = 0.25):
        self.k1 = k1
        self.b = b
        self.epsilon = epsilon
        self.corpus_size = len(corpus)
        self.doc_len = [len(doc) for doc in corpus]
        self.avgdl = (sum(self.doc_len) / self.corpus_size) if self.corpus_size else 0.0
        self.doc_freqs: List[Dict[str, int]] = []
        nd: Dict[str, int] = collections.defaultdict(int)
        for doc in corpus:
            freqs: Dict[str, int] = collections.Counter(doc)
            self.doc_freqs.append(freqs)
            for word in freqs:
                nd[word] += 1
        self.idf: Dict[str, float] = {}
        idf_sum = 0.0
        negative_idfs = []
        for word, freq in nd.items():
            idf = math.log(self.corpus_size - freq + 0.5) - math.log(freq + 0.5)
            self.idf[word] = idf
            idf_sum += idf
            if idf < 0:
                negative_idfs.append(word)
        average_idf = (idf_sum / len(self.idf)) if self.idf else 0.0
        eps = self.epsilon * average_idf
        for word in negative_idfs:
            self.idf[word] = eps

    def get_scores(self, query: List[str]) -> List[float]:
        scores = [0.0] * self.corpus_size
        if not self.avgdl:
            return scores
        for q in query:
            idf = self.idf.get(q)
            if idf is None:
                continue
            for idx, freqs in enumerate(self.doc_freqs):
                tf = freqs.get(q, 0)
                if tf:
                    dl = self.doc_len[idx]
                    denom = tf + self.k1 * (1.0 - self.b + self.b * dl / self.avgdl)
                    scores[idx] += idf * (tf * (self.k1 + 1.0)) / denom
        return scores


class BM25Memory:
    def __init__(self, chunks: List[Dict[str, Any]], field: str):
        self.chunks = chunks
        self.field = field
        self.index = PureBM25Okapi([self.tokenize(row[field]) for row in chunks])

    @staticmethod
    def tokenize(text: str) -> List[str]:
        return re.findall(r"[a-zA-Z0-9_.$@:/-]+|[\u4e00-\u9fff]", (text or "").lower())

    def search(self, query: str, top_k: int) -> List[Dict[str, Any]]:
        scores = self.index.get_scores(self.tokenize(query))
        ranked = sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:top_k]
        return [
            {
                "rank": rank,
                "score": float(scores[pos]),
                "chunk_id": self.chunks[pos]["chunk_id"],
                "conversation_id": self.chunks[pos]["conversation_id"],
                "start_round": self.chunks[pos]["start_round"],
                "end_round": self.chunks[pos]["end_round"],
                "raw_chunk": self.chunks[pos]["text"],
                "indexed_text": self.chunks[pos][self.field],
            }
            for rank, pos in enumerate(ranked, start=1)
        ]


def parse_json_robust(text: str) -> Any:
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
        starts = [idx for idx in (cleaned.find("{"), cleaned.find("[")) if idx != -1]
        if starts:
            start = min(starts)
            try:
                obj, _ = decoder.raw_decode(cleaned[start:])
                return obj
            except json.JSONDecodeError:
                end_char = "}" if cleaned[start] == "{" else "]"
                end = cleaned.rfind(end_char)
                if end > start:
                    return json.loads(cleaned[start : end + 1])
        raise


def create_completion_safe(recorder: ChatRecorder, *, purpose: str, want_json: bool, **kwargs: Any) -> Any:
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
        if changed:
            return recorder.create(purpose=purpose, **retried)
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


def format_history(history: Dict[str, Any]) -> str:
    lines = [
        f"conversation_id={history.get('conversation_id')}",
        f"timestamp={history.get('timestamp')}",
        f"metadata={json.dumps(history.get('metadata') or {}, ensure_ascii=False)}",
    ]
    for message in history.get("messages", []):
        lines.append(f"{str(message.get('role', '')).upper()}: {message.get('content', '')}")
    return "\n".join(lines)


def fixed_window_chunks(case: Dict[str, Any], rounds_per_chunk: int, overlap_rounds: int) -> List[Dict[str, Any]]:
    output = []
    step = max(1, rounds_per_chunk - overlap_rounds)
    for history in case["conversation_histories"]:
        messages = history.get("messages", [])
        rounds, current = [], []
        for message in messages:
            current.append(message)
            if message.get("role") == "assistant":
                rounds.append(current)
                current = []
        if current:
            rounds.append(current)
        for start in range(0, len(rounds), step):
            selected = rounds[start : start + rounds_per_chunk]
            if not selected:
                continue
            flat = [message for round_messages in selected for message in round_messages]
            chunk_index = len([row for row in output if row["conversation_id"] == history["conversation_id"]])
            chunk_id = f"{case['test_id']}--{history['conversation_id']}--window-{chunk_index:03d}"
            text = "\n".join(
                [
                    f"conversation_id={history['conversation_id']}",
                    f"timestamp={history.get('timestamp')}",
                    f"rounds={start + 1}-{start + len(selected)}",
                    f"metadata={json.dumps(history.get('metadata') or {}, ensure_ascii=False)}",
                    *[f"{str(message.get('role', '')).upper()}: {message.get('content', '')}" for message in flat],
                ]
            )
            output.append(
                {
                    "chunk_id": chunk_id,
                    "conversation_id": history["conversation_id"],
                    "start_round": start + 1,
                    "end_round": start + len(selected),
                    "text": text,
                }
            )
            if start + rounds_per_chunk >= len(rounds):
                break
    return output


def get_or_generate_advanced_cards(
    case: Dict[str, Any],
    recorder: ChatRecorder,
    writer_model: str,
    cards_dir: Path,
    max_tokens: int,
) -> Dict[str, Any]:
    """Load DeepSeek V4 Advanced JSON Cards from Exp 3-2 run if present, else generate live."""
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in case["test_id"])
    local_card_path = cards_dir / f"{safe_id}--advanced_json_cards.json"
    if local_card_path.exists():
        saved = json.loads(local_card_path.read_text(encoding="utf-8"))
        return {"memory": saved["final_memory"], "source": "resumed_local", "path": str(local_card_path)}

    exp32_path = EXP32_MEMORIES / f"{safe_id}--advanced_json_cards.json"
    if exp32_path.exists():
        saved = json.loads(exp32_path.read_text(encoding="utf-8"))
        if saved.get("writer_model") == writer_model and saved.get("final_memory") is not None:
            local_card_path.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return {"memory": saved["final_memory"], "source": "exp3-2-deepseek-v4", "path": str(exp32_path)}

    memory: Any = []
    states = []
    for idx, history in enumerate(case["conversation_histories"], start=1):
        msgs = card_memory_prompt("advanced_json_cards", memory, history, idx)
        parsed = call_json_with_retry(
            recorder,
            purpose=f"3-11 card_extraction {case['test_id']} session {idx}",
            model=writer_model,
            messages=msgs,
            max_tokens=max_tokens,
        )
        memory = parsed.get("memory", parsed) if isinstance(parsed, dict) and "memory" in parsed else parsed
        states.append({"session_index": idx, "conversation_id": history.get("conversation_id"), "memory": memory})

    payload = {
        "test_id": case["test_id"],
        "layer": case["category"],
        "title": case["title"],
        "mode": "advanced_json_cards",
        "writer_model": writer_model,
        "final_memory": memory,
        "session_states": states,
    }
    local_card_path.write_text(json.dumps(jsonable(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"memory": memory, "source": "generated_live", "path": str(local_card_path)}


def prefix_prompt(case: Dict[str, Any], chunks: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    targets = [{"chunk_id": row["chunk_id"], "raw_chunk": row["text"]} for row in chunks]
    return [
        {
            "role": "system",
            "content": (
                "Generate a concise retrieval prefix for every fixed-window conversation chunk. "
                "Use the entire supplied case as context. Preserve who, which entity/account/item, date, status, "
                "superseded instruction, and cross-session relationship. Do not invent facts. Return JSON only."
            ),
        },
        {
            "role": "user",
            "content": (
                f"CASE ID: {case['test_id']}\nTITLE: {case['title']}\n"
                f"FULL CASE CHUNKS (collectively the full source):\n{json.dumps(targets, ensure_ascii=False)}\n\n"
                'Return exactly {"prefixes":{"chunk_id":"prefix",...}} with every supplied chunk_id once.'
            ),
        },
    ]


def contextualize_chunks(
    case: Dict[str, Any],
    chunks: List[Dict[str, Any]],
    recorder: ChatRecorder,
    model: str,
    max_tokens: int,
) -> List[Dict[str, Any]]:
    prefixes: Dict[str, Any] = {}
    missing = [row["chunk_id"] for row in chunks]
    for attempt in range(1, 4):
        messages = prefix_prompt(case, chunks)
        if attempt > 1:
            messages[1]["content"] += (
                "\n\nREPAIR: The prior response omitted these IDs. Return prefixes for every listed ID: "
                + json.dumps(missing, ensure_ascii=False)
            )
        parsed = call_json_with_retry(
            recorder,
            purpose=f"3-11 prefix_generation {case['test_id']} attempt {attempt}",
            model=model,
            messages=messages,
            max_tokens=max_tokens,
        )
        prefixes.update((parsed.get("prefixes") if isinstance(parsed, dict) else None) or {})
        missing = [row["chunk_id"] for row in chunks if not str(prefixes.get(row["chunk_id"], "")).strip()]
        if not missing:
            break
    if missing:
        raise RuntimeError(f"live prefix response omitted {len(missing)} chunks: {missing[:3]}")
    return [
        {
            **row,
            "prefix": str(prefixes[row["chunk_id"]]).strip(),
            "contextual": f"{str(prefixes[row['chunk_id']]).strip()}\n\n{row['text']}",
        }
        for row in chunks
    ]


SEARCH_TOOL = [
    {
        "type": "function",
        "function": {
            "name": "search_user_memory",
            "description": "Search fixed-window chunks from the user's prior conversations.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "A focused memory search query"}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    }
]


def live_search_plan(
    case: Dict[str, Any],
    index: BM25Memory,
    recorder: ChatRecorder,
    model: str,
    top_k: int,
    max_searches: int,
):
    messages: List[Dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "You are a ReAct memory-search planner. Use search_user_memory to gather every fact needed for the question. "
                "Inspect tool results, then iterate with a different focused query when one search is incomplete, ambiguous, "
                "or misses a cross-session dependency. Layer-2/3 questions normally need multiple focused searches. "
                "Do not answer the user; when evidence is sufficient, say SEARCH_COMPLETE."
            ),
        },
        {"role": "user", "content": f"CASE LAYER: {case['category']}\nQUESTION: {case['user_question']}"},
    ]
    trajectory = []
    queries: List[str] = []
    for iteration in range(1, max_searches + 2):
        response = recorder.create(
            purpose=f"3-9/3-11 react_planner {case['test_id']} iteration {iteration}",
            model=model,
            messages=messages,
            tools=SEARCH_TOOL,
            tool_choice="required" if iteration == 1 else "auto",
            temperature=0,
            max_tokens=4096,
        )
        message = response.choices[0].message
        assistant: Dict[str, Any] = {"role": "assistant", "content": message.content or ""}
        rc = getattr(message, "reasoning_content", None)
        if rc:
            assistant["reasoning_content"] = rc
        if message.tool_calls:
            assistant["tool_calls"] = [jsonable(call) for call in message.tool_calls]
        messages.append(assistant)
        step: Dict[str, Any] = {"iteration": iteration, "assistant": message.content or "", "tool_calls": []}
        if not message.tool_calls:
            trajectory.append(step)
            break
        for call in message.tool_calls:
            if len(queries) >= max_searches:
                payload: Dict[str, Any] = {"error": "search budget exhausted"}
            else:
                try:
                    query = str(json.loads(call.function.arguments).get("query", "")).strip()
                except Exception:
                    query = ""
                if not query:
                    payload = {"error": "empty query"}
                else:
                    results = index.search(query, top_k)
                    queries.append(query)
                    payload = {"query": query, "results": results}
                    step["tool_calls"].append(
                        {
                            "query": query,
                            "hit_chunks": [
                                {"chunk_id": r["chunk_id"], "score": round(r["score"], 3), "rounds": f"{r['start_round']}-{r['end_round']}"}
                                for r in results
                            ],
                        }
                    )
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(payload, ensure_ascii=False)})
        trajectory.append(step)
        if len(queries) >= max_searches:
            break
    if not queries:
        raise RuntimeError("ReAct planner produced no memory search")
    return queries, trajectory


def union_search(index: BM25Memory, queries: List[str], top_k: int) -> List[Dict[str, Any]]:
    best: Dict[str, Dict[str, Any]] = {}
    for query in queries:
        for row in index.search(query, top_k):
            item = {**row, "search_query": query}
            old = best.get(row["chunk_id"])
            if old is None or row["score"] > old["score"]:
                best[row["chunk_id"]] = item
    return sorted(best.values(), key=lambda row: row["score"], reverse=True)[: max(top_k, top_k * len(queries))]


def answer_prompt(case: Dict[str, Any], arm: str, retrieved: List[Dict[str, Any]], card: Dict[str, Any] | None, use_contextual_text: bool):
    if retrieved:
        field = "indexed_text" if use_contextual_text else "raw_chunk"
        evidence = "\n\n".join(f"[{row['chunk_id']}]\n{row[field]}" for row in retrieved)
    else:
        evidence = "(none — answer solely from ADVANCED JSON CARD)"
    card_text = json.dumps(card["memory"], ensure_ascii=False) if card else "(none)"
    return [
        {
            "role": "system",
            "content": (
                "You are in a brand-new session. Answer only from the supplied structured memory card and/or "
                "retrieved conversation evidence. Resolve entity ambiguity and superseded instructions, connect "
                "sessions, and proactively surface material risks. When raw chunks are supplied, cite them as [chunk_id]. "
                "Do not invent facts or external policy rules not grounded in the supplied memory."
            ),
        },
        {
            "role": "user",
            "content": f"ARM: {arm}\nQUESTION: {case['user_question']}\n\nADVANCED JSON CARD:\n{card_text}\n\nRETRIEVED CHUNKS:\n{evidence}",
        },
    ]


def judge_prompt(case: Dict[str, Any], answers: Dict[str, str]) -> List[Dict[str, str]]:
    source = "\n\n".join(format_history(history) for history in case["conversation_histories"])
    return [
        {
            "role": "system",
            "content": (
                "You are the strict independent judge for a four-arm memory-system ablation. Grade each arm independently "
                "against the authoritative source. Score precision, recall, reasoning and proactivity 1-4. Any material "
                "unsupported or contradicted factual claim is a hallucination veto. Do NOT penalize cards_only for lacking "
                "[chunk_id] citations since cards_only has no raw chunks. Return JSON only."
            ),
        },
        {
            "role": "user",
            "content": f"""AUTHORITATIVE SOURCE:
{source}

QUESTION: {case['user_question']}
CRITERIA: {case['evaluation_criteria']}
EXPECTED: {case.get('expected_behavior', '')}

ANSWERS BY ARM:
{json.dumps(answers, ensure_ascii=False)}

Return {{"arms":{{"cards_only":{{"dimensions":{{"precision":1,"recall":1,"reasoning":1,"proactivity":1}},"hallucination":false,"reasoning":"..."}},
"plain":{{same fields}},"contextual":{{same fields}},"dual_layer":{{same fields}}}}}}. Use integers 1-4.""",
        },
    ]


def summarize_judge(raw: Dict[str, Any], arm: str) -> Dict[str, Any]:
    item = (raw.get("arms") or {}).get(arm) or {}
    dimensions = item.get("dimensions") or {}
    scores = {name: min(4, max(1, int(dimensions.get(name, 1)))) for name in ("precision", "recall", "reasoning", "proactivity")}
    hallucination = bool(item.get("hallucination"))
    return {
        "scores": scores,
        "hallucination_veto": hallucination,
        "passed": not hallucination and all(scores[name] >= 3 for name in ("precision", "recall", "reasoning")),
        "reward": 0.0 if hallucination else statistics.mean(scores.values()) / 4.0,
        "reasoning": item.get("reasoning", ""),
    }


def load_selected_cases(wanted_ids: List[str]) -> List[Dict[str, Any]]:
    wanted = set(wanted_ids)
    cases = []
    for path in sorted(SUITE.glob("layer*/*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if data.get("test_id") in wanted:
            data["_path"] = str(path.resolve())
            cases.append(data)
    missing = wanted - {c["test_id"] for c in cases}
    if missing:
        raise ValueError(f"Unknown test_ids: {sorted(missing)}")
    return cases


class DeepSeekAblationRunner:
    def __init__(self, args: argparse.Namespace, api_key: str, run_dir: Path):
        self.args = args
        self.api_key = api_key
        self.run_dir = run_dir
        self.ckpt_dir = run_dir / "checkpoints"
        self.cards_dir = run_dir / "cards"
        self.prefixes_dir = run_dir / "prefixes"
        for d in (self.ckpt_dir, self.cards_dir, self.prefixes_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.client = OpenAI(api_key=api_key, base_url=args.base_url, timeout=args.timeout, max_retries=3)

    def _write_atomic(self, path: Path, payload: Any) -> None:
        tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(jsonable(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)

    def run_case(self, case: Dict[str, Any]) -> Dict[str, Any]:
        tid = case["test_id"]
        ckpt_path = self.ckpt_dir / f"{tid}.json"
        if ckpt_path.exists():
            ckpt = json.loads(ckpt_path.read_text(encoding="utf-8"))
            if ckpt.get("status") == "completed" and ckpt.get("result"):
                res = dict(ckpt["result"])
                res["_receipts"] = ckpt.get("calls", [])
                res["_resumed"] = True
                return res

        recorder = ChatRecorder(self.client, "deepseek", self.args.base_url)

        # 1. Get or extract live Advanced JSON Cards (for cards_only & dual_layer)
        card = get_or_generate_advanced_cards(
            case,
            recorder,
            self.args.writer_model,
            self.cards_dir,
            self.args.memory_max_tokens,
        )

        # 2. Fixed-window chunking + live contextual prefix generation
        chunks = fixed_window_chunks(case, self.args.rounds_per_chunk, self.args.overlap_rounds)
        contextual_chunks = contextualize_chunks(
            case,
            chunks,
            recorder,
            self.args.writer_model,
            self.args.memory_max_tokens,
        )
        self._write_atomic(
            self.prefixes_dir / f"{tid}--prefixes.json",
            {
                "test_id": tid,
                "title": case["title"],
                "chunk_count": len(contextual_chunks),
                "prefixes": [
                    {
                        "chunk_id": row["chunk_id"],
                        "conversation_id": row["conversation_id"],
                        "rounds": f"{row['start_round']}-{row['end_round']}",
                        "prefix": row["prefix"],
                    }
                    for row in contextual_chunks
                ],
            },
        )

        # 3. Build Plain & Contextual BM25 indexes and run live ReAct search planner
        plain_index = BM25Memory([{**row, "plain": row["text"]} for row in chunks], "plain")
        contextual_index = BM25Memory(contextual_chunks, "contextual")
        queries, trajectory = live_search_plan(
            case,
            plain_index,
            recorder,
            self.args.writer_model,
            self.args.top_k,
            self.args.max_searches,
        )
        plain_results = union_search(plain_index, queries, self.args.top_k)
        contextual_results = union_search(contextual_index, queries, self.args.top_k)

        # 4. Generate grounded answers for all 4 arms
        arm_inputs = {
            "cards_only": {"retrieved": [], "card": card, "use_ctx": False},
            "plain": {"retrieved": plain_results, "card": None, "use_ctx": False},
            "contextual": {"retrieved": contextual_results, "card": None, "use_ctx": True},
            "dual_layer": {"retrieved": contextual_results, "card": card, "use_ctx": True},
        }
        answers: Dict[str, str] = {}
        for arm in ARMS:
            cfg = arm_inputs[arm]
            resp = create_completion_safe(
                recorder,
                purpose=f"3-9/3-11 answer_{arm} {tid}",
                want_json=False,
                model=self.args.writer_model,
                messages=answer_prompt(case, arm, cfg["retrieved"], cfg["card"], cfg["use_ctx"]),
                temperature=0,
                max_tokens=self.args.answer_max_tokens,
            )
            answers[arm] = resp.choices[0].message.content or ""

        # 5. Joint independent judge across all 4 arms
        judge_raw = call_json_with_retry(
            recorder,
            purpose=f"3-9/3-11 independent_judge {tid}",
            model=self.args.judge_model,
            messages=judge_prompt(case, answers),
            max_tokens=self.args.judge_max_tokens,
        )

        arms_out: Dict[str, Any] = {}
        for arm in ARMS:
            cfg = arm_inputs[arm]
            arms_out[arm] = {
                "retrieved_chunk_ids": [r["chunk_id"] for r in cfg["retrieved"]],
                "used_card_count": len(card["memory"]) if (cfg["card"] and isinstance(card["memory"], list)) else (1 if cfg["card"] else 0),
                "answer": answers[arm],
                "judge": summarize_judge(judge_raw, arm),
            }

        result = {
            "test_id": tid,
            "layer": case["category"],
            "title": case["title"],
            "question": case["user_question"],
            "chunk_count": len(chunks),
            "live_prefixes": [{"chunk_id": r["chunk_id"], "prefix": r["prefix"]} for r in contextual_chunks],
            "agent_search_queries": queries,
            "search_trajectory": trajectory,
            "plain_vs_contextual_chunk_diff": {
                "plain_only": sorted(set(arms_out["plain"]["retrieved_chunk_ids"]) - set(arms_out["contextual"]["retrieved_chunk_ids"])),
                "contextual_only": sorted(set(arms_out["contextual"]["retrieved_chunk_ids"]) - set(arms_out["plain"]["retrieved_chunk_ids"])),
            },
            "card_source": card["source"],
            "arms": arms_out,
            "judge_raw": judge_raw,
        }
        self._write_atomic(ckpt_path, {"status": "completed", "result": result, "calls": recorder.calls})
        result["_receipts"] = recorder.calls
        result["_resumed"] = False
        return result


def aggregate_arms(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    layers = sorted({r["layer"] for r in rows})
    for arm in ARMS:
        out[arm] = {}
        for layer in [*layers, "overall"]:
            sub = rows if layer == "overall" else [r for r in rows if r["layer"] == layer]
            if not sub:
                continue
            out[arm][layer] = {
                "n": len(sub),
                "pass_rate": sum(1 for r in sub if r["arms"][arm]["judge"]["passed"]) / len(sub),
                "mean_reward": statistics.mean(r["arms"][arm]["judge"]["reward"] for r in sub),
                "hallucination_rate": sum(1 for r in sub if r["arms"][arm]["judge"]["hallucination_veto"]) / len(sub),
            }
    return out


def stage_token_breakdown(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    stages = (
        "card_extraction",
        "prefix_generation",
        "react_planner",
        "answer_cards_only",
        "answer_plain",
        "answer_contextual",
        "answer_dual_layer",
        "independent_judge",
    )
    out: Dict[str, Any] = {}
    for st in stages:
        sel = [c for c in calls if st in str(c.get("purpose", ""))]
        pt = ct = rt = 0
        lats = []
        for c in sel:
            u = c.get("usage") or {}
            pt += int(u.get("prompt_tokens") or 0)
            ct += int(u.get("completion_tokens") or 0)
            rt += int(((u.get("completion_tokens_details") or {}).get("reasoning_tokens")) or 0)
            lats.append(float(c.get("latency_ms") or 0))
        out[st] = {
            "calls": len(sel),
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "reasoning_tokens": rt,
            "visible_output_tokens": max(0, ct - rt),
            "total_tokens": pt + ct,
            "mean_latency_ms": round(statistics.mean(lats), 1) if lats else 0.0,
        }
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run 4-arm DeepSeek V4 ablation for Experiments 3-9 & 3-11")
    p.add_argument("--case", action="append", help="test_id to run (repeatable; defaults to 6 spotlight cases)")
    p.add_argument("--writer-model", default=os.getenv("DEEPSEEK_MODEL") or "deepseek-flash")
    p.add_argument("--judge-model", default=os.getenv("MEMORY_JUDGE_MODEL") or "deepseek-v4-pro")
    p.add_argument("--base-url", default=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--timeout", type=float, default=300)
    p.add_argument("--rounds-per-chunk", type=int, default=8)
    p.add_argument("--overlap-rounds", type=int, default=2)
    p.add_argument("--top-k", type=int, default=4)
    p.add_argument("--max-searches", type=int, default=3)
    p.add_argument("--memory-max-tokens", type=int, default=16384)
    p.add_argument("--answer-max-tokens", type=int, default=8192)
    p.add_argument("--judge-max-tokens", type=int, default=16384)
    p.add_argument("--run-id", default="exp3-11-deepseek-v4-20261229")
    return p


def main() -> int:
    args = build_parser().parse_args()
    api_key = os.getenv("DEEPSEEK_API_KEY") or ""
    if not api_key:
        print("ERROR: DEEPSEEK_API_KEY is not set", file=sys.stderr)
        return 2

    case_ids = args.case or list(DEFAULT_ABLATION_CASES)
    cases = load_selected_cases(case_ids)
    run_dir = HERE / "runs" / args.run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    print(f"Run ID: {args.run_id}")
    print(f"Writer/Planner/Answer Model: {args.writer_model} | Judge Model: {args.judge_model}")
    print(f"Evaluating {len(cases)} cases × 4 arms ({', '.join(ARMS)}) = {len(cases) * 4} arm evaluations")

    runner = DeepSeekAblationRunner(args, api_key, run_dir)
    rows: List[Dict[str, Any]] = []
    calls: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    t0 = time.perf_counter()

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        fmap = {pool.submit(runner.run_case, c): c["test_id"] for c in cases}
        for fut in concurrent.futures.as_completed(fmap):
            tid = fmap[fut]
            try:
                res = fut.result()
                calls.extend(res.pop("_receipts", []))
                resumed = res.pop("_resumed", False)
                rows.append(res)
                tag = "resumed" if resumed else "live"
                scores_line = " | ".join(
                    f"{arm}={res['arms'][arm]['judge']['reward']:.3f}({'P' if res['arms'][arm]['judge']['passed'] else 'F'})"
                    for arm in ARMS
                )
                print(f"[{len(rows)}/{len(cases)}] {tid}: {scores_line} [queries={len(res['agent_search_queries'])}] ({tag})")
            except Exception as exc:
                errors.append({"test_id": tid, "type": type(exc).__name__, "error": str(exc)})
                print(f"[ERROR] {tid}: {exc}", file=sys.stderr)

    rows.sort(key=lambda r: r["test_id"])
    prov = runtime_provenance()
    prov["credential_presence"]["DEEPSEEK_API_KEY"] = True
    total_toks = {
        "prompt_tokens": sum(int((c.get("usage") or {}).get("prompt_tokens") or 0) for c in calls),
        "completion_tokens": sum(int((c.get("usage") or {}).get("completion_tokens") or 0) for c in calls),
        "total_tokens": sum(int((c.get("usage") or {}).get("total_tokens") or 0) for c in calls),
    }
    summary = {
        "aggregate": aggregate_arms(rows) if rows else {},
        "token_usage": total_toks,
        "by_stage": stage_token_breakdown(calls),
        "api_calls": len(calls),
        "wall_clock_seconds": round(time.perf_counter() - t0, 2),
        "errors": len(errors),
    }
    payload = {
        "schema_version": "chapter3-deepseek-ablation-v1",
        "experiment": "3-9-and-3-11",
        "run_id": args.run_id,
        "provenance": prov,
        "configuration": {
            "provider": "deepseek",
            "endpoint": args.base_url,
            "writer_model": args.writer_model,
            "judge_model": args.judge_model,
            "rounds_per_chunk": args.rounds_per_chunk,
            "overlap_rounds": args.overlap_rounds,
            "top_k": args.top_k,
            "max_searches": args.max_searches,
            "cases": [c["test_id"] for c in cases],
            "arms": list(ARMS),
        },
        "summary": summary,
        "errors": errors,
        "results": rows,
    }
    (run_dir / "evidence.json").write_text(json.dumps(jsonable(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (run_dir / "receipts.json").write_text(json.dumps(jsonable(calls), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== Aggregate Summary ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Saved evidence to: {run_dir / 'evidence.json'}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
