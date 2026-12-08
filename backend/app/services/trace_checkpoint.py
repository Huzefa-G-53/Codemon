"""Deterministic Predict-Before-Step trace checkpoint generator and Redis store."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any
from uuid import uuid4

import redis.asyncio as aioredis

from app.schemas.workspace import TraceCheckpointPublic, TraceStep, TraceVariable

CHECKPOINT_TTL_SECONDS = 1800
_MEMORY_CKPT_STORE: dict[str, tuple[float, dict[str, Any]]] = {}
_MEMORY_CONSUMED_IDS: dict[str, float] = {}


def _ckpt_redis_key(checkpoint_id: str) -> str:
    return f"cm:trace_ckpt:{checkpoint_id}"


def _consumed_redis_key(checkpoint_id: str) -> str:
    return f"cm:trace_ckpt_used:{checkpoint_id}"


def _build_options(
    *,
    checkpoint_id: str,
    post_val: str,
    pre_val: str | None,
    address: str | None,
) -> list[str]:
    """Build 4 unique plausible options deterministically ordered without leaking answer index."""
    candidates: list[str] = [post_val]
    if pre_val and pre_val not in candidates:
        candidates.append(pre_val)
    if address and address not in candidates:
        candidates.append(address)

    # Add realistic numeric or pointer distractors
    try:
        num = int(post_val)
        for alt in (str(num + 1), str(num - 1), "0"):
            if alt not in candidates:
                candidates.append(alt)
    except ValueError:
        for alt in ("NULL", "0", "0x0", "undefined"):
            if alt not in candidates:
                candidates.append(alt)

    for fallback in ("NULL", "0", "1", "-1"):
        if len(candidates) >= 4:
            break
        if fallback not in candidates:
            candidates.append(fallback)

    chosen = candidates[:4]
    chosen.sort(
        key=lambda opt: hashlib.sha256(f"{checkpoint_id}:{opt}".encode("utf-8")).hexdigest()
    )
    return chosen


def _find_var_map(step: TraceStep) -> dict[tuple[str, str], TraceVariable]:
    out: dict[tuple[str, str], TraceVariable] = {}
    for fr in step.frames:
        for v in fr.variables:
            out[(fr.function, v.name)] = v
    return out


def generate_trace_checkpoints(
    steps: list[TraceStep],
    *,
    user_id: str | None,
    concept_slug: str,
    max_checkpoints: int = 3,
) -> tuple[list[TraceCheckpointPublic], list[dict[str, Any]]]:
    """Extract up to `max_checkpoints` high-signal mutation checkpoints from trace steps."""
    if len(steps) < 2:
        return [], []

    scored_candidates: list[tuple[int, int, str, str, str | None, str | None, int]] = []
    for i in range(len(steps) - 1):
        prev_map = _find_var_map(steps[i])
        next_step = steps[i + 1]
        best_for_step: tuple[int, str, str, str | None, str | None] | None = None

        for fr in next_step.frames:
            for v in fr.variables:
                prev_v = prev_map.get((fr.function, v.name))
                if not v.changed:
                    continue

                # Check struct field mutation first
                if prev_v is not None and v.fields and prev_v.fields:
                    prev_fields = {f.name: f for f in prev_v.fields}
                    for fld in v.fields:
                        pf = prev_fields.get(fld.name)
                        if pf is not None and (pf.value != fld.value or pf.points_to != fld.points_to):
                            target = f"{v.name}->{fld.name}" if "*" in v.type_name else f"{v.name}.{fld.name}"
                            cand = (4, target, fld.value, pf.value, v.address)
                            if best_for_step is None or cand[0] > best_for_step[0]:
                                best_for_step = cand
                            break

                # Pointer mutation
                if prev_v is not None and (v.points_to is not None or "*" in v.type_name):
                    cand = (3, v.name, v.value, prev_v.value, v.address)
                    if best_for_step is None or cand[0] > best_for_step[0]:
                        best_for_step = cand
                    continue

                # Scalar / variable mutation across steps
                if prev_v is not None and prev_v.value != v.value:
                    priority = 2 if len(next_step.frames) > 1 else 1
                    cand = (priority, v.name, v.value, prev_v.value, v.address)
                    if best_for_step is None or cand[0] > best_for_step[0]:
                        best_for_step = cand

        if best_for_step is not None:
            prio, target, post_val, pre_val, addr = best_for_step
            scored_candidates.append(
                (prio, i, target, post_val, pre_val, addr, next_step.line)
            )

    if not scored_candidates:
        return [], []

    # Sort by priority desc, then step order asc; pick up to max_checkpoints
    scored_candidates.sort(key=lambda c: (-c[0], c[1]))
    picked = sorted(scored_candidates[:max_checkpoints], key=lambda c: c[1])

    public_list: list[TraceCheckpointPublic] = []
    secret_list: list[dict[str, Any]] = []
    for _, step_idx, target, post_val, pre_val, addr, next_line in picked:
        ckpt_id = f"ckpt_{uuid4().hex[:12]}"
        options = _build_options(
            checkpoint_id=ckpt_id,
            post_val=post_val,
            pre_val=pre_val,
            address=addr,
        )
        prompt = f"What will `{target}` hold after line {next_line} executes?"
        public_list.append(
            TraceCheckpointPublic(
                checkpoint_id=ckpt_id,
                step_index=step_idx,
                next_line=next_line,
                target_variable=target,
                prompt=prompt,
                options=options,
            )
        )
        secret_list.append(
            {
                "checkpoint_id": ckpt_id,
                "user_id": user_id,
                "concept_slug": concept_slug,
                "expected_answer": post_val,
                "pre_value": pre_val,
                "line": next_line,
                "target_variable": target,
            }
        )

    return public_list, secret_list


async def store_trace_checkpoints(
    redis_client: aioredis.Redis,
    secrets: list[dict[str, Any]],
) -> None:
    """Persist checkpoint answer keys in Redis (TTL 1800s) with in-memory fallback."""
    if not secrets:
        return
    expires_at = time.time() + CHECKPOINT_TTL_SECONDS
    try:
        pipe = redis_client.pipeline(transaction=True)
        for item in secrets:
            pipe.set(
                _ckpt_redis_key(item["checkpoint_id"]),
                json.dumps(item),
                ex=CHECKPOINT_TTL_SECONDS,
            )
        await pipe.execute()
        return
    except Exception:
        for item in secrets:
            _MEMORY_CKPT_STORE[item["checkpoint_id"]] = (expires_at, item)


async def consume_trace_checkpoint(
    redis_client: aioredis.Redis,
    checkpoint_id: str,
) -> tuple[dict[str, Any] | None, bool]:
    """Atomically consume a checkpoint. Returns (secret_dict | None, already_consumed)."""
    key = _ckpt_redis_key(checkpoint_id)
    used_key = _consumed_redis_key(checkpoint_id)
    try:
        raw = await redis_client.getdel(key)
        if raw is not None:
            await redis_client.set(used_key, "1", ex=CHECKPOINT_TTL_SECONDS)
            decoded = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
            return json.loads(decoded), False
        was_used = await redis_client.exists(used_key)
        return None, bool(was_used)
    except Exception:
        now = time.time()
        entry = _MEMORY_CKPT_STORE.pop(checkpoint_id, None)
        if entry is not None:
            exp, data = entry
            if exp >= now:
                _MEMORY_CONSUMED_IDS[checkpoint_id] = now + CHECKPOINT_TTL_SECONDS
                return data, False
        used_exp = _MEMORY_CONSUMED_IDS.get(checkpoint_id)
        if used_exp is not None and used_exp >= now:
            return None, True
        return None, False
