"""S1 (model part): canonical facts and "who can answer", once per template (cached by the client).

Groups items that ask the same thing (e.g. the date of birth and meter number asked in both
grid-operator blocks of the example) under one factKey, so one fact fills all of them.
"""
from __future__ import annotations

import re

from ..checklist.compile import Compiled
from ..config import settings
from ..gemini.client import generate_json

SOURCES = ["photo", "conversation", "homeowner", "planner_only"]
PRODUCTS = ["pv", "heat_pump", "battery", "wallbox", "general"]
SENSITIVE = re.compile(r"\b(iban|bic|bank|account holder)\b", re.I)

SYSTEM = (
    "You prepare a site-visit checklist used by installers of solar (PV), battery and heat pump systems. "
    "Return JSON only. Be precise and conservative."
)


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s[:48] or "item"


def _is_sensitive(ref) -> bool:
    texts = [ref.title, ref.description] + [s["title"] + " " + s["description"] for s in ref.slots]
    return any(SENSITIVE.search(t or "") for t in texts)


def _products(raw) -> list[str]:
    """Product tags; anything unclear or mixed with 'general' counts as general (never hidden by scope)."""
    tags = [p for p in (raw or []) if p in PRODUCTS]
    return ["general"] if not tags or "general" in tags else sorted(set(tags))


def _heuristic(compiled: Compiled) -> dict:
    out = {}
    for ref in compiled.fillable:
        src = ["photo", "homeowner"] if ref.item_type == "Image" else ["conversation", "homeowner"]
        out[ref.item_id] = {"factKey": _slug(ref.title), "question": ref.title, "answerableFrom": src,
                            "sensitive": _is_sensitive(ref), "products": ["general"]}
    return out


def build(compiled: Compiled) -> dict:
    """Return {itemId: {factKey, question, answerableFrom[], sensitive}} for every fillable item."""
    ids = [r.item_id for r in compiled.fillable]
    lines = []
    for r in compiled.fillable:
        opts = ""
        if r.options:
            opts = " | options: " + "; ".join(o["text"] for o in r.options)
        if r.slots:
            opts = " | photo slots: " + "; ".join(f"{s['title']} ({s['description']})" if s["description"] else s["title"] for s in r.slots)
        lines.append(f"- itemId={r.item_id} | {r.item_type} | block '{r.block_name}' > segment '{r.segment_name}' | "
                     f"title: {r.title} | description: {r.description or '-'}{opts}")
    notes = "\n".join(f"- {n['segment']}: {n['title']}: {n['text']}" for n in compiled.context_notes)
    prompt = f"""Below are the fillable items of an installer's site-visit checklist.

For EVERY item return:
- factKey: a short snake_case name for the underlying fact. Items that ask for the same fact (for example
  the same question repeated in two blocks) MUST share the same factKey. Image items get a key naming what the photo shows.
- question: the item restated as one plain question.
- answerableFrom: which sources can answer it, any of:
  photo (visible in a site photo), conversation (said during the visit), homeowner (the homeowner could answer
  or photograph it later), planner_only (only the installer's planner/electrician decides, e.g. grid-fee module choice).
- sensitive: true if answering needs bank details or similar financial data.
- products: the products this item is only needed for, any of pv, heat_pump, battery, wallbox. Use general when
  it matters whatever is installed (meter cabinet, meter, service connection box, main fuse, house, homeowner and
  grid-operator data). Example: scaffolding area or roof surfaces -> pv; outdoor unit location -> heat_pump.

Instructions given to the consultant in the checklist:
{notes or '- none'}

Items:
{chr(10).join(lines)}
"""
    schema = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "itemId": {"type": "string", "enum": ids},
                "factKey": {"type": "string"},
                "question": {"type": "string"},
                "answerableFrom": {"type": "array", "items": {"type": "string", "enum": SOURCES}},
                "sensitive": {"type": "boolean"},
                "products": {"type": "array", "items": {"type": "string", "enum": PRODUCTS}},
            },
            "required": ["itemId", "factKey", "question", "answerableFrom", "sensitive", "products"],
        }}},
        "required": ["items"],
    }
    fallback = _heuristic(compiled)

    def mock():
        return {"items": [{"itemId": k, **v} for k, v in fallback.items()]}

    res = generate_json("s1_canonical", settings.model_compiler, SYSTEM, prompt, schema, mock=mock)
    out = dict(fallback)
    for row in res.get("items", []):
        iid = row.get("itemId")
        if iid not in out:
            continue
        src = [s for s in row.get("answerableFrom", []) if s in SOURCES] or out[iid]["answerableFrom"]
        out[iid] = {
            "factKey": _slug(row.get("factKey") or out[iid]["factKey"]),
            "question": row.get("question") or out[iid]["question"],
            "answerableFrom": src,
            # code rule wins: bank data is always sensitive, never asked or sent to a model
            "sensitive": bool(row.get("sensitive")) or fallback[iid]["sensitive"],
            "products": _products(row.get("products")),
        }
    return out
