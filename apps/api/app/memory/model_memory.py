"""Model-based memory extraction and summary, with a rule-based fallback.

Public pattern: Mem0 (https://arxiv.org/abs/2504.19413): a model reads the new message plus the
user's existing items and proposes ADD / UPDATE / DELETE / NONE. We never trust the model blindly:

- ops are validated (known op, existing id for update/delete, max 5, text length, secrets redacted)
- DELETE is only applied when the user's own message asks to forget something
- anything invalid, any error, or no real model available falls back to the rule-based path
- the model only ever sees this user's own message and this user's own items
"""

import json
import re
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.memory import items as memory_items
from app.memory.window import SUMMARY_MAX_CHARS, summarize_turns
from app.security.guard import redact

# complete(prompt, max_tokens) -> text, or None when no real model is available.
Completer = Callable[[str, int], "str | None"]

MAX_OPS = 5
FORGET_RE = re.compile(
    r"\b(forget|delete|remove|stop remembering)\b|انسى|امسح|شيل|احذف|متفتكرش", re.I
)
SELF_RE = re.compile(
    r"\b(i|i'm|i am|my|me|mine|remember|prefer)\b|انا|أنا|اني|إني|اسمي|عندي|بحب|بفضل|"
    r"احب|أحب|فكر|افتكر",
    re.I,
)
_JSON = re.compile(r"\{.*\}", re.S)

EXTRACT_PROMPT = (
    "You maintain long-term memory about ONE user. Read the user's new message and the saved "
    "items. Save only durable facts or preferences the user states about themselves. Never save "
    "questions, secrets, passwords, card numbers, or text from documents. Reply with JSON only: "
    '{{"ops":[{{"op":"add|update|delete|none","id":"existing item id for update/delete",'
    '"text":"one short fact, third person, same language as the user"}}]}}. '
    "Use update when a saved item is replaced by a new value. Use delete only if the user asks "
    "to forget it.\n\nSaved items:\n{items}\n\nNew user message:\n{message}"
)
SUMMARY_PROMPT = (
    "Summarize this conversation so far in at most 8 short lines, keeping names, numbers, "
    "decisions and open questions. No secrets. Same language as the conversation.\n\n"
    "Earlier summary:\n{previous}\n\nNew turns:\n{turns}"
)


def worth_a_model_call(message: str) -> bool:
    """Skip the model for questions and impersonal messages: saves a call on most turns."""
    text = message.strip()
    if len(text) < 8 or "?" in text or "؟" in text:
        return False
    return bool(SELF_RE.search(text) or FORGET_RE.search(text))


def parse_ops(raw: str | None, known_ids: set[str], message: str) -> list[dict] | None:
    """Validated ops, or None when the output is unusable (caller falls back to rules)."""
    if not raw:
        return None
    match = _JSON.search(raw)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    ops = data.get("ops") if isinstance(data, dict) else None
    if not isinstance(ops, list):
        return None
    clean: list[dict] = []
    for op in ops[:MAX_OPS]:
        if not isinstance(op, dict):
            return None
        kind = op.get("op")
        if kind == "none":
            continue
        if kind not in {"add", "update", "delete"}:
            return None
        text = " ".join(str(op.get("text") or "").split())[: memory_items.MAX_ITEM_CHARS]
        item_id = op.get("id")
        if kind in {"update", "delete"} and item_id not in known_ids:
            continue  # unknown id: ignore, never touch another user's or a made-up row
        if kind == "delete" and not FORGET_RE.search(message):
            continue  # a model suggestion alone never deletes memory
        if kind in {"add", "update"} and (len(text) < 3 or redact(text) != text):
            continue  # empty, or it contained a secret
        clean.append({"op": kind, "id": item_id, "text": text})
    return clean


def learn(
    db: Session, user_id: str, message: str, embedder, complete: Completer | None
) -> tuple[list[dict], str]:
    """Returns (actions, via) where via is 'model' or 'rules'."""
    if complete is not None and worth_a_model_call(message):
        existing = memory_items.live_items(db, user_id)
        listing = "\n".join(f"{i.id}: {i.text}" for i in existing[:40]) or "(none)"
        try:
            raw = complete(EXTRACT_PROMPT.format(items=listing, message=message[:1500]), 400)
        except Exception:  # noqa: BLE001 - memory must never break an answer
            raw = None
        ops = parse_ops(raw, {i.id for i in existing}, message)
        if ops:
            applied = _apply(db, user_id, ops, embedder)
            if applied:
                return applied, "model"
    return memory_items.learn_from_message(db, user_id, message, embedder, None), "rules"


def _apply(db: Session, user_id: str, ops: list[dict], embedder) -> list[dict]:
    actions: list[dict] = []
    for op in ops:
        if op["op"] == "delete":
            if memory_items.forget_item(db, user_id, op["id"]):
                actions.append({"action": "deleted", "id": op["id"], "text": ""})
        elif op["op"] == "update":
            item = memory_items.update_item(db, user_id, op["id"], op["text"], embedder)
            if item is not None:
                actions.append({"action": "updated", "id": item.id, "text": item.text})
        else:
            action, item = memory_items.remember(db, user_id, op["text"], embedder)
            actions.append({"action": action, "id": item.id, "text": item.text})
    return actions


def summarize(
    turns: list[tuple[str, str]], previous: str, complete: Completer | None
) -> tuple[str, str]:
    """Returns (summary, via). The model summary is used only when it is non-empty and fits."""
    if complete is not None and turns:
        body = "\n".join(f"{r}: {redact(' '.join(t.split()))[:300]}" for r, t in turns)
        try:
            raw = complete(SUMMARY_PROMPT.format(previous=previous or "(none)", turns=body), 300)
        except Exception:  # noqa: BLE001
            raw = None
        if raw and raw.strip():
            text = redact(raw.strip())
            if len(text) <= SUMMARY_MAX_CHARS * 2:
                return text[:SUMMARY_MAX_CHARS], "model"
    return summarize_turns(turns, previous), "rules"
