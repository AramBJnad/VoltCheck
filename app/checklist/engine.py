"""S6: visibility, task status and segment completion. Code only, no model calls.

Rules come from checklist.types.ts:
- conditions (types.ts:59-76): show = hidden unless the condition holds, hide = hidden while it holds;
  a Checkbox/Radio part is filled when checked, an Image part when it has an upload; parts of a hidden
  item count as not filled; a hidden block hides its segments and items; hidden elements are not filled.
- a segment completes once all its required tasks are done or marked not applicable (types.ts:24, 90, 98, 122, 134).
- signing a Signature with locksSegment completes and locks the segment (types.ts:147).
"""
from __future__ import annotations

import copy
from typing import Optional

from .compile import Compiled
from .model import Checklist, ConditionalAction

DONE = {"filled", "not_applicable"}


def empty_value(item_type: str, slots: Optional[list] = None) -> dict:
    if item_type == "Radio":
        return {"partId": None}
    if item_type == "Checkbox":
        return {"partIds": []}
    if item_type == "Freetext":
        return {"text": ""}
    if item_type == "Image":
        return {"slots": {s["id"]: [] for s in (slots or [])}}
    return {}


def blank_result(ref) -> dict:
    return {
        "itemId": ref.item_id, "itemType": ref.item_type, "value": empty_value(ref.item_type, ref.slots),
        "status": "missing", "confidence": 0.0, "evidence": [], "alternatives": [], "note": "", "source": "pipeline",
    }


def _same_value(a: dict, b: dict) -> bool:
    def norm(v):
        v = copy.deepcopy(v or {})
        if "partIds" in v:
            v["partIds"] = sorted(v["partIds"])
        if "slots" in v:
            v["slots"] = {k: sorted(x) for k, x in v["slots"].items()}
        if "text" in v:
            v["text"] = " ".join((v["text"] or "").split()).lower()
        return v
    return norm(a) == norm(b)


def apply_edits(results: dict, edits: dict, compiled: Compiled) -> dict:
    """Engineer edits are pinned: they replace the pipeline value; reruns never overwrite them."""
    out = {}
    for ref in compiled.fillable:
        res = copy.deepcopy(results.get(ref.item_id) or blank_result(ref))
        edit = edits.get(ref.item_id)
        if edit:
            pipeline = res
            res = {
                "itemId": ref.item_id, "itemType": ref.item_type,
                "value": edit.get("value") or empty_value(ref.item_type, ref.slots),
                "status": edit.get("status", "filled"), "confidence": 1.0,
                "evidence": [{"type": "engineer", "userName": edit.get("by", ""), "at": edit.get("at", ""),
                              "note": edit.get("note", "")}] + [e for e in pipeline.get("evidence", []) if e.get("type") != "engineer"],
                "alternatives": [], "note": edit.get("note", ""),
                "source": "locked" if edit.get("locked") else "engineer",
            }
            if pipeline.get("status") not in ("missing",) and not _same_value(pipeline.get("value"), res["value"]) \
                    and pipeline.get("evidence"):
                res["notice"] = "New evidence disagrees with this edited value."
                res["pipelineValue"] = pipeline.get("value")
                res["pipelineEvidence"] = pipeline.get("evidence")
        out[ref.item_id] = res
    return out


def _part_filled(item_res: Optional[dict], part_id: str) -> bool:
    if not item_res or item_res.get("status") == "hidden":
        return False
    v = item_res.get("value") or {}
    if "partId" in v:
        return v.get("partId") == part_id
    if "partIds" in v:
        return part_id in (v.get("partIds") or [])
    if "slots" in v:
        return bool((v.get("slots") or {}).get(part_id))
    return False


def _visible(ca: Optional[ConditionalAction], results: dict) -> bool:
    if ca is None:
        return True
    holds = _part_filled(results.get(ca.condition.itemId), ca.condition.partId) == ca.condition.filled
    return holds if ca.action == "show" else not holds


def _task_statuses(ref, res: dict) -> list[tuple[str, Optional[bool], str]]:
    """(task key, required, status) for every task of an item."""
    st = res.get("status", "missing")
    if ref.item_type in ("Radio", "Freetext"):
        return [(ref.item_id, bool(ref.required), st)]
    if ref.item_type == "Checkbox":
        ps = res.get("partStatus") or {}
        return [(f"{ref.item_id}:{o['id']}", bool(o.get("required")), ps.get(o["id"], st)) for o in ref.options]
    if ref.item_type == "Image":
        ss = res.get("slotStatus") or {}
        return [(f"{ref.item_id}:{s['id']}", bool(s.get("required")), ss.get(s["id"], st)) for s in ref.slots]
    return []


def derive_part_status(ref, res: dict) -> None:
    """Fill partStatus (Checkbox) / slotStatus (Image) and the item roll-up status."""
    st = res.get("status", "missing")
    if ref.item_type == "Checkbox":
        ticked = set((res.get("value") or {}).get("partIds") or [])
        ps = {}
        for o in ref.options:
            if st == "filled":
                ps[o["id"]] = "filled" if o["id"] in ticked else "not_applicable"
            else:
                ps[o["id"]] = st
        res["partStatus"] = ps
    elif ref.item_type == "Image":
        slots = (res.get("value") or {}).get("slots") or {}
        prev = res.get("slotStatus") or {}
        ss = {}
        for s in ref.slots:
            if slots.get(s["id"]):
                ss[s["id"]] = "filled"
            elif st == "not_applicable" or prev.get(s["id"]) == "not_applicable":
                ss[s["id"]] = "not_applicable"
            elif st == "needs_human" or prev.get(s["id"]) == "needs_human":
                ss[s["id"]] = "needs_human"   # e.g. power of attorney: a person must attach it
            else:
                ss[s["id"]] = "missing"
        res["slotStatus"] = ss
        vals = list(ss.values())
        if vals and all(v == "not_applicable" for v in vals):
            res["status"] = "not_applicable"
        elif "needs_human" in vals and "filled" not in vals:
            res["status"] = "needs_human"
        elif any(v == "missing" for s, v in zip(ref.slots, vals) if s.get("required")):
            res["status"] = "missing" if not any(v == "filled" for v in vals) else "filled"
            if res["status"] == "filled":
                res["note"] = (res.get("note") or "") + (" " if res.get("note") else "") + "Some required slots are still empty."
        elif any(v == "filled" for v in vals):
            res["status"] = "filled"
        else:
            res["status"] = "missing"


def evaluate(cl: Checklist, compiled: Compiled, results: dict, edits: dict, signatures: dict) -> dict:
    """Return {items, segments, signatures} with visibility, statuses and completion applied."""
    items = apply_edits(results, edits, compiled)
    for ref in compiled.fillable:
        derive_part_status(ref, items[ref.item_id])

    refs_by_id = {r.item_id: r for r in compiled.items}
    segments_out = []
    sig_out = {}
    for bi, block in enumerate(cl.blocks):
        block_visible = _visible(block.conditionalAction, items)
        for si, seg in enumerate(block.segments):
            seg_visible = block_visible and _visible(seg.conditionalAction, items)
            required_total = required_done = 0
            blockers: list[str] = []
            optional_open: list[str] = []
            awaiting_sig: list[str] = []
            locked = False
            for it in seg.items:
                ref = refs_by_id[it.id]
                visible = seg_visible and _visible(it.conditionalAction, items)
                if ref.item_type == "Signature":
                    sig = signatures.get(it.id)
                    sig_out[it.id] = {"signed": bool(sig), "visible": visible, **(sig or {})}
                    if visible and ref.required:
                        required_total += 1
                        if sig:
                            required_done += 1
                        else:
                            awaiting_sig.append(it.id)
                    if sig and ref.locks_segment:
                        locked = True
                    continue
                if ref.item_type not in ("Radio", "Checkbox", "Freetext", "Image"):
                    continue
                res = items[it.id]
                if not visible:
                    res["status"] = "hidden"
                    res.pop("partStatus", None)
                    res.pop("slotStatus", None)
                    continue
                item_blocked = item_open = False
                for _, required, st in _task_statuses(ref, res):
                    if required:
                        required_total += 1
                        if st in DONE:
                            required_done += 1
                        else:
                            item_blocked = True
                    elif st not in DONE:
                        item_open = True
                if item_blocked:
                    blockers.append(it.id)
                elif item_open:
                    optional_open.append(it.id)
            segments_out.append({
                "blockIndex": bi, "segmentIndex": si, "blockName": block.name, "segmentName": seg.name,
                "visible": seg_visible, "requiredTasks": required_total, "doneTasks": required_done,
                "readyToSign": seg_visible and not blockers, "complete": seg_visible and not blockers and not awaiting_sig,
                "locked": locked, "blockers": blockers, "optionalOpen": optional_open, "awaitingSignatures": awaiting_sig,
            })
    return {"items": items, "segments": segments_out, "signatures": sig_out}
