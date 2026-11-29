"""S8: homeowner requests. Drafts only; nothing is sent until the engineer approves.

A target qualifies when it is visible, missing or needs_human, answerable by the homeowner (S1), not
planner-only, not sensitive (bank data) and not a signature. Wording comes from the slot/item's own text,
optionally rephrased by MODEL_REQUESTS.
"""
from __future__ import annotations

from .. import db
from ..config import settings
from ..gemini.client import generate_json

OPEN = ("draft", "approved")
RETAKE = ":retake"
# Only problems that make a photo unreadable. Glare and partial cover (e.g. a roof tile held in the hand) stay flags.
BAD_QUALITY = {"blurry": "blurry", "tooDark": "too dark"}


def bad_slots(photos: list[dict], assignment: dict) -> dict[str, list[str]]:
    """{slotPartId: problems} for slots whose photos ALL fail a quality check that makes them hard to use."""
    quality = {p["id"]: (p.get("triage") or {}).get("quality") or {} for p in photos}
    out = {}
    for pid, uids in assignment.items():
        if not uids:
            continue
        probs = [{k for k in BAD_QUALITY if quality.get(u, {}).get(k)} for u in uids]
        if all(probs):
            out[pid] = sorted({BAD_QUALITY[k] for s in probs for k in s})
    return out


def candidates(compiled, canon: dict, items: dict, retake: dict | None = None) -> list[dict]:
    out = []
    retake = retake or {}
    for ref in compiled.fillable:
        res = items.get(ref.item_id) or {}
        c = canon.get(ref.item_id, {})
        if res.get("status") == "hidden" or c.get("sensitive"):
            continue
        src = c.get("answerableFrom", [])
        if "homeowner" not in src or "planner_only" in src:
            continue
        if ref.item_type == "Image":
            for s in ref.slots:
                st = (res.get("slotStatus") or {}).get(s["id"])
                text = s["title"] + (f". {s['description']}" if s["description"] else "")
                if st == "missing":
                    out.append({"key": f"{ref.item_id}:{s['id']}", "item_id": ref.item_id, "part_id": s["id"],
                                "kind": "photo", "options": [], "base": f"Please upload a photo: {text}",
                                "context": f"{ref.title} > {s['title']}"})
                elif st == "filled" and s["id"] in retake:
                    out.append({"key": f"{ref.item_id}:{s['id']}{RETAKE}", "item_id": ref.item_id, "part_id": s["id"],
                                "kind": "photo", "options": [],
                                "base": f"Please take this photo again, the current one is {' and '.join(retake[s['id']])}: {text}",
                                "context": f"{ref.title} > {s['title']}"})
        elif res.get("status") in ("missing", "needs_human"):
            kind = "choice" if ref.item_type in ("Radio", "Checkbox") else "text"
            opts = [{"id": o["id"], "text": o["text"]} for o in ref.options]
            out.append({"key": ref.item_id, "item_id": ref.item_id, "part_id": None, "kind": kind, "options": opts,
                        "multi": ref.item_type == "Checkbox",
                        "base": c.get("question") or ref.title, "context": ref.title})
    return out


def _word(cands: list[dict]) -> dict:
    if not cands:
        return {}
    keys = [c["key"] for c in cands]
    lines = "\n".join(f"- key={c['key']} | {c['kind']} | {c['base']}" for c in cands)
    prompt = f"""Rewrite each request below as one short, friendly instruction for a homeowner who is not a technician.
Keep the meaning exactly. For photos, say what must be visible. No greetings, no names.

{lines}"""
    schema = {"type": "object", "properties": {"requests": {"type": "array", "items": {"type": "object", "properties": {
        "key": {"type": "string", "enum": keys}, "message": {"type": "string"}}, "required": ["key", "message"]}}},
        "required": ["requests"]}
    try:
        res = generate_json("s8_wording", settings.model_requests, "You write clear, polite requests. Return JSON only.",
                            prompt, schema, mock=lambda: {"requests": [{"key": c["key"], "message": c["base"]} for c in cands]})
        return {r["key"]: r["message"].strip() for r in res.get("requests", []) if r.get("message")}
    except Exception:
        return {}


def sync(visit_id: str, compiled, canon: dict, items: dict, word: bool = True, retake: dict | None = None) -> list[dict]:
    """Create drafts for new gaps, close requests whose target is done, drop drafts that are no longer needed.

    `retake`: {slotPartId: problems} for filled slots whose photos are all unusable (see bad_slots)."""
    existing = db.requests(visit_id)
    by_key = {r["target_key"]: r for r in existing if r["status"] in OPEN + ("answered",)}
    cands = candidates(compiled, canon, items, retake)
    wanted = {c["key"] for c in cands}

    for r in existing:
        if r["status"] not in OPEN + ("answered",):
            continue
        res = items.get(r["item_id"]) or {}
        done = res.get("status") in ("filled", "not_applicable")
        if r["part_id"]:
            done = (res.get("slotStatus") or {}).get(r["part_id"]) in ("filled", "not_applicable")
        if r["target_key"].endswith(RETAKE):  # done once the slot holds a usable photo (or no longer applies)
            done = r["target_key"] not in wanted
        if done:
            db.update_request(r["id"], status="closed")
        elif r["status"] == "draft" and r["target_key"] not in wanted:
            db.update_request(r["id"], status="dismissed")

    new = [c for c in cands if c["key"] not in by_key]
    msgs = _word(new) if (word and new) else {}
    for c in new:
        db.add_request(visit_id, c["key"], c["item_id"], c["part_id"], c["kind"], msgs.get(c["key"], c["base"]),
                       c["options"] + ([{"multi": True}] if c.get("multi") else []))
    return db.requests(visit_id)
