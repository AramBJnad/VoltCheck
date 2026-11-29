"""S4 + S5: fuse evidence and fill items, one Gemini call per segment.

The model maps evidence onto each item's own options (part ids are an enum, so it cannot invent one) and
lists every candidate answer with its evidence ids and basis. Code then decides:
- candidates without valid evidence are dropped (no value without evidence)
- one candidate value -> filled
- several -> fusion rules (ARCHITECTURE.md S4): document/measurement beat estimates, a later statement of
  the same weight beats an earlier one, a photo vs a spoken claim stays a conflict for the engineer.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from ..checklist.compile import Compiled, ItemRef
from ..checklist.engine import blank_result
from ..config import settings
from ..gemini.client import generate_json

VERDICTS = ["answer", "no_info", "not_applicable", "needs_human"]
BASIS = ["engineer_note", "document", "measurement", "photo", "homeowner_answer", "observation",
         "statement", "self_correction", "estimate"]
RANK = {"engineer_note": 6, "document": 5, "measurement": 4, "photo": 4, "homeowner_answer": 3, "observation": 3,
        "statement": 2, "self_correction": 2, "estimate": 1}
CONF = {6: 0.97, 5: 0.93, 4: 0.88, 3: 0.8, 2: 0.7, 1: 0.55}

SYSTEM = (
    "You fill an installer's site-visit checklist from evidence collected during the visit. "
    "Use only the evidence given. Never guess. Return JSON only."
)

RULES = """Rules:
- For each item give a verdict: answer (evidence answers it), no_info (nothing in the evidence),
  not_applicable (evidence shows the item does not apply, e.g. no solar thermal system so no photo of it, or the
  product is not wanted: scope not_wanted), needs_human (discussed but undecided, or no option fits the facts).
- Scope: a product that is only deferred ("maybe later") is still in scope; answer its items from the evidence.
  If the evidence directly answers an item, answer it even when its product is not wanted (e.g. the meter cabinet
  matters for a heat pump too). Use not_applicable for a not-wanted product only when nothing answers the item.
- Buildings: evidence marked (outbuilding) is about a garage, shed or carport, not the main building. Never use it
  for questions about the main building (its roof, roof covering, tiles, ...) unless the item asks about outbuildings.
- answer: list candidates. Each candidate is one possible answer with the evidence ids that support it and its basis.
  If sources disagree, give one candidate per distinct answer; do not pick a winner yourself.
  Radio: exactly one partId per candidate. Checkbox: all partIds that apply.
  Freetext: a short plain answer that summarises every relevant piece of evidence, including facts filed under
  [other/<topic>] (e.g. work that is unfinished or postponed answers questions about deviations or open points).
  Image items: only decide not_applicable / no_info / answer; photos are assigned separately.
- Choose options only by their partId. If the facts fit no option, use needs_human and say why in reason.
- basis: document (read from a document or plate), measurement, photo, homeowner_answer (typed into the portal),
  observation (consultant describes what they see), statement, self_correction, estimate, engineer_note.
- not_applicable and needs_human must cite evidenceIds and give a short reason.
- Never use bank details. Never fill signatures."""


def _fmt(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


def build_evidence(analyses: list[dict], photo_uploads: list[dict], triage: dict, assignment: dict,
                   compiled: Compiled, notes: str) -> dict:
    """Registry {evidenceId: {evidence, basis, factKey, value, time, line}}. `line` is what the model sees."""
    reg: dict = {}
    slot_title = {s["id"]: f"{s['item_title']} > {s['title']}" for s in compiled.slots}
    assigned_to: dict[str, list[str]] = {}
    for pid, uids in assignment.items():
        for u in uids:
            assigned_to.setdefault(u, []).append(pid)
    n = 0
    for a in analyses:
        for f in a["facts"]:
            n += 1
            e = f["evidence"]
            basis = "homeowner_answer" if f["kind"] == "homeowner_answer" else f["kind"]
            outb = f.get("building") == "outbuilding"
            reg[f"F{n}"] = {"evidence": e, "basis": basis, "factKey": f["factKey"], "value": f["value"],
                            "time": e["timeSeconds"], "source": a["uploadId"], "outbuilding": outb,
                            "line": f"{_fmt(e['timeSeconds'])} {e['role']} ({f['kind']}){' (outbuilding)' if outb else ''} "
                                    f"[{f['factKey']}{'/' + f['topic'] if f['factKey'] == 'other' and f['topic'] else ''}] "
                                    f"value: {f['value']} | quote: \"{e['quote']}\""}
        for k, sc in enumerate(a["scope"], 1):
            e = sc["evidence"]
            reg[f"S{len(reg) + 1}"] = {"evidence": e, "basis": "statement", "factKey": f"scope_{sc['product']}",
                                       "value": sc["status"], "time": e["timeSeconds"], "source": a["uploadId"],
                                       "line": f"scope: {sc['product']} is {sc['status']} | quote: \"{e['quote']}\""}
    for i, u in enumerate(photo_uploads, 1):
        t = triage.get(u["id"]) or {}
        if t.get("error"):
            continue
        q = t.get("quality", {})
        qbad = [k for k in ("blurry", "reflection", "tooDark", "obstruction") if q.get(k)]
        ev = {"type": "photo", "photoId": u["id"], "file": u["filename"], "observation": t.get("caption", "")}
        outb = t.get("building") == "outbuilding"
        tag = " (outbuilding)" if outb else ""
        reg[f"P{i}"] = {
            "evidence": ev, "basis": "photo", "factKey": f"photo_{t.get('category', 'other')}", "value": t.get("caption", ""),
            "time": None, "source": u["id"], "outbuilding": outb,
            "line": f"photo '{u['filename']}'{tag} ({u['kind'].replace('_', ' ')}): {t.get('category')} - {t.get('caption', '')}"
                    f" | readings: {t.get('readings') or '-'} | quality issues: {', '.join(qbad) or 'none'}"
                    f" | risks: {', '.join(t.get('riskCues', [])) or 'none'}"
                    + (" | read from an AI-enhanced copy of a blurry photo: treat readings as unverified"
                       if (t.get("enhanced") or {}).get("ai") else
                       (" | read from a sharpened copy of a blurry photo" if t.get("enhanced") else ""))
                    + f" | in slots: {', '.join(slot_title.get(p, p) for p in assigned_to.get(u['id'], [])) or 'none'}"}
        for j, o in enumerate(t.get("observations", []), 1):
            reg[f"P{i}.{j}"] = {"evidence": {**ev, "observation": f"{o['factKey']}: {o['value']}"}, "basis": "photo",
                                "factKey": o["factKey"], "value": o["value"], "time": None, "source": u["id"],
                                "outbuilding": outb,
                                "line": f"photo '{u['filename']}'{tag} shows [{o['factKey']}] {o['value']} (confidence {o['confidence']:.2f})"}
    if notes.strip():
        reg["N1"] = {"evidence": {"type": "engineer", "userName": "", "at": "", "note": notes.strip()},
                     "basis": "engineer_note", "factKey": "other", "value": notes.strip(), "time": None, "source": "form",
                     "line": f"engineer note: {notes.strip()}"}
    return reg


def _item_line(ref: ItemRef, canon: dict, assignment: dict, photo_index: dict) -> str:
    c = canon.get(ref.item_id, {})
    req = "required" if ref.required else ("optional" if ref.required is False else "")
    base = f"- itemId={ref.item_id} | {ref.item_type} {req} | factKey={c.get('factKey', '')} | {ref.title}"
    if ref.description:
        base += f" | note: {ref.description}"
    if ref.item_type in ("Radio", "Checkbox"):
        base += " | options: " + "; ".join(f"[{o['id']}] {o['text']}" for o in ref.options)
    if ref.item_type == "Freetext" and ref.is_single_line:
        base += " | single line answer"
    if ref.item_type == "Image":
        parts = []
        for s in ref.slots:
            got = [photo_index.get(u, u) for u in assignment.get(s["id"], [])]
            parts.append(f"{s['title']} (assigned: {', '.join(got) or 'none'})")
        base += " | slots: " + "; ".join(parts)
    return base


def _resolve(ref: ItemRef, cands: list[dict], reg: dict) -> dict:
    """Code decision over the model's candidates.

    Each distinct answer is a group. trank = strongest conversation evidence (statement, measurement, ...),
    photo = backed by a photo. Rules, in order:
    1. exactly one answer is measured/documented on site -> it wins (measurement beats guesses and photos)
    2. an answer backed only by photos against one backed only by the conversation -> conflict
    3. every answer comes from the conversation -> the latest wins, unless it is clearly weaker (2+ steps)
    4. otherwise the strongest wins if it is 2+ steps stronger, else conflict
    """
    groups: dict[str, dict] = {}
    for c in cands:
        if ref.item_type == "Freetext":
            key = "text"
            val = {"text": c["text"].strip()}
        elif ref.item_type == "Radio":
            key = c["partIds"][0]
            val = {"partId": c["partIds"][0]}
        else:
            key = ",".join(sorted(c["partIds"]))
            val = {"partIds": sorted(c["partIds"])}
        g = groups.setdefault(key, {"value": val, "evidenceIds": [], "trank": 0, "time": -1.0, "photo": False,
                                    "basis": set()})
        for e in c["evidenceIds"]:
            if e not in g["evidenceIds"]:
                g["evidenceIds"].append(e)
            r = reg[e]
            g["basis"].add(r["basis"])
            if r["evidence"]["type"] == "photo":
                g["photo"] = True
            else:  # the evidence's own kind decides the weight, not the model's label
                g["trank"] = max(g["trank"], RANK.get(r["basis"], 2))
                if r["time"] is not None:
                    g["time"] = max(g["time"], r["time"])
        if ref.item_type == "Freetext" and len(c["text"]) > len(g["value"]["text"]):
            g["value"] = val
    for g in groups.values():
        g["spoken"] = g["trank"] > 0
        g["rank"] = max(g["trank"], RANK["photo"] if g["photo"] else 0)

    ordered = sorted(groups.values(), key=lambda g: (g["rank"], g["time"], len(g["evidenceIds"])), reverse=True)
    top = ordered[0]
    status, note = "filled", ""
    everyone = ordered
    if ref.item_type == "Checkbox" and len(ordered) > 1:
        # A subset is not a contradiction: keep the most complete answer.
        sets = [set(g["value"]["partIds"]) for g in ordered]
        union = set().union(*sets)
        if any(s == union for s in sets):
            top = next(g for g in ordered if set(g["value"]["partIds"]) == union)
            everyone = [top] + [g for g in ordered if g is not top and not set(g["value"]["partIds"]) <= union]
    if len(everyone) > 1:
        measured = [g for g in everyone if g["trank"] >= RANK["measurement"]]
        photo_only = [g for g in everyone if g["photo"] and not g["spoken"]]
        spoken_only = [g for g in everyone if g["spoken"] and not g["photo"]]
        if len(measured) == 1:
            top, note = measured[0], "Resolved: measured or documented on site."
        elif photo_only and spoken_only:
            status, note = "conflict", "Photo and conversation disagree."  # shown value: the strongest answer
        elif all(g["spoken"] for g in everyone):
            latest = max(everyone, key=lambda g: g["time"])
            if latest["trank"] >= max(g["trank"] for g in everyone) - 1:
                top, note = latest, "Resolved: the later statement replaces the earlier one."
            else:
                status, note = "conflict", "Sources disagree."
        elif top["rank"] - max(g["rank"] for g in everyone if g is not top) >= 2:
            second = max((g for g in everyone if g is not top), key=lambda g: g["rank"])
            note = f"Resolved: {'/'.join(sorted(top['basis']))} outweighs {'/'.join(sorted(second['basis']))}."
        else:
            status, note = "conflict", "Sources disagree."
    alternatives = [g for g in everyone if g is not top]
    agree = len(top["evidenceIds"])
    conf = min(0.98, CONF.get(top["rank"], 0.6) + 0.03 * (agree - 1))
    if status == "conflict":
        conf = min(conf, 0.5)
    res = blank_result(ref)
    res.update({
        "value": top["value"], "status": status, "confidence": round(conf, 2),
        "evidence": [reg[e]["evidence"] for e in top["evidenceIds"]],
        "alternatives": [{"value": g["value"], "evidence": [reg[e]["evidence"] for e in g["evidenceIds"]]} for g in alternatives],
        "note": note,
    })
    return res


ROOF_ITEM = re.compile(r"roof|tile|dach|ziegel|eindeckung", re.I)
OUTBUILDING_ITEM = re.compile(r"garage|carport|shed|outbuilding|nebengeb|schuppen|scheune", re.I)
QUALITY_TITLE = re.compile(r"photo quality", re.I)
QUALITY_RULES = [  # checkbox wording -> the S2 quality flag that must be false on every assigned photo
    (re.compile(r"reflection|glare", re.I), "reflection"),
    (re.compile(r"bright|dark", re.I), "tooDark"),
    (re.compile(r"finger|shadow|object", re.I), "obstruction"),
    (re.compile(r"blur|sharp|focus", re.I), "blurry"),
]
ANGLES = re.compile(r"angle", re.I)


def _quality_result(ref: ItemRef, assignment: dict, quality: dict, photo_ev: dict) -> dict:
    """Photo-quality checkboxes are decided by code from the S2 checks of the photos placed in slots."""
    res = blank_result(ref)
    placed = sorted({u for uids in assignment.values() for u in uids})
    if not placed:
        res["note"] = "No photos placed in the checklist yet."
        return res
    ticked, failed_notes, evidence = [], [], []
    for o in ref.options:
        rule = next((flag for rx, flag in QUALITY_RULES if rx.search(o["text"])), None)
        if rule:
            bad = [u for u in placed if (quality.get(u) or {}).get(rule)]
            if bad:
                failed_notes.append(f"{o['text']}: {len(bad)} photo(s) fail")
                evidence += [photo_ev[u] for u in bad if u in photo_ev]
            else:
                ticked.append(o["id"])
        elif ANGLES.search(o["text"]):
            if any(len(uids) >= 2 for uids in assignment.values()):
                ticked.append(o["id"])
            else:
                failed_notes.append(f"{o['text']}: no slot has more than one photo")
        else:
            failed_notes.append(f"{o['text']}: needs a person to check")
    res["value"] = {"partIds": ticked}
    res["evidence"] = evidence[:8] or [photo_ev[u] for u in placed[:4] if u in photo_ev]
    res["confidence"] = 0.9
    res["status"] = "filled" if ticked else "needs_human"
    res["note"] = "Checked from the photo analysis. " + ("; ".join(failed_notes) if failed_notes else "All checks pass.")
    return res


def fill_segment(refs: list[ItemRef], canon: dict, reg: dict, assignment: dict, photo_index: dict,
                 photo_ev: dict, context: str, quality: Optional[dict] = None,
                 out_of_scope: frozenset = frozenset()) -> dict:
    fill_refs = [r for r in refs if r.item_type in ("Radio", "Checkbox", "Freetext", "Image")]
    if not fill_refs:
        return {}
    ids = [r.item_id for r in fill_refs]
    part_ids = sorted({o["id"] for r in fill_refs for o in r.options}) or ["none"]
    lines = "\n".join(_item_line(r, canon, assignment, photo_index) for r in fill_refs)
    evidence = "\n".join(f"[{k}] {v['line']}" for k, v in reg.items())
    prompt = f"""{context}
Segment: {fill_refs[0].block_name} > {fill_refs[0].segment_name}

Items:
{lines}

Evidence:
{evidence or '(none)'}

{RULES}"""
    schema = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
        "itemId": {"type": "string", "enum": ids},
        "verdict": {"type": "string", "enum": VERDICTS},
        "reason": {"type": "string"},
        "evidenceIds": {"type": "array", "items": {"type": "string"}},
        "candidates": {"type": "array", "items": {"type": "object", "properties": {
            "partIds": {"type": "array", "items": {"type": "string", "enum": part_ids}},
            "text": {"type": "string"},
            "evidenceIds": {"type": "array", "items": {"type": "string"}},
            "basis": {"type": "string", "enum": BASIS}}, "required": ["partIds", "text", "evidenceIds", "basis"]}},
    }, "required": ["itemId", "verdict", "reason", "evidenceIds", "candidates"]}}}, "required": ["items"]}

    def mock():
        return {"items": [{"itemId": i, "verdict": "no_info", "reason": "dry run", "evidenceIds": [], "candidates": []} for i in ids]}

    res = generate_json("s5_fill", settings.model_fill, SYSTEM, prompt, schema, mock=mock)
    by_id = {row.get("itemId"): row for row in res.get("items", []) if row.get("itemId") in ids}
    out = {}
    for ref in fill_refs:
        row = by_id.get(ref.item_id) or {"verdict": "no_info", "candidates": [], "evidenceIds": [], "reason": ""}
        opt_ids = {o["id"] for o in ref.options}
        valid_ev = lambda lst: [e for e in (lst or []) if e in reg]  # noqa: E731
        verdict = row.get("verdict") if row.get("verdict") in VERDICTS else "no_info"
        reason = (row.get("reason") or "").strip()
        res_item = blank_result(ref)

        if ref.item_type == "Checkbox" and QUALITY_TITLE.search(ref.title):
            out[ref.item_id] = _quality_result(ref, assignment, quality or {}, photo_ev)
            continue

        if ref.item_type == "Image":
            slots = {s["id"]: list(assignment.get(s["id"], [])) for s in ref.slots}
            prods = canon.get(ref.item_id, {}).get("products") or ["general"]
            if out_of_scope and "general" not in prods and set(prods) <= out_of_scope:
                # only needed for products the homeowner does not want: matching photos are not used here
                unused = sorted({photo_index.get(u, u) for uids in slots.values() for u in uids})
                res_item.update(status="not_applicable", confidence=0.8, value={"slots": {k: [] for k in slots}},
                                slotStatus={k: "not_applicable" for k in slots},
                                note=f"Only needed for {', '.join(p.replace('_', ' ') for p in prods)}, which is not wanted."
                                     + (f" Matching photos not used here: {', '.join(unused)}." if unused else ""))
                out[ref.item_id] = res_item
                continue
            res_item["value"] = {"slots": slots}
            res_item["evidence"] = [photo_ev[u] for uids in slots.values() for u in uids if u in photo_ev]
            if any(slots.values()):
                res_item["status"] = "filled"
                res_item["confidence"] = 0.85
            elif canon.get(ref.item_id, {}).get("sensitive"):
                res_item["status"] = "needs_human"
                res_item["note"] = ("Contains bank or similar personal data: attach the signed document yourself. "
                                    "The app never requests or reads it.")
            elif verdict == "not_applicable" and valid_ev(row.get("evidenceIds")):
                res_item["status"] = "not_applicable"
                res_item["evidence"] = [reg[e]["evidence"] for e in valid_ev(row.get("evidenceIds"))]
                res_item["note"] = reason
                res_item["slotStatus"] = {s["id"]: "not_applicable" for s in ref.slots}
            else:
                res_item["status"] = "missing"
                res_item["note"] = "No matching photo yet."
            out[ref.item_id] = res_item
            continue

        # Roof questions are about the main building: a garage or shed roof never answers them.
        roof_item = ROOF_ITEM.search(f"{ref.title} {ref.description}") and not OUTBUILDING_ITEM.search(f"{ref.title} {ref.description}")
        cands = []
        for c in row.get("candidates", []):
            evs = valid_ev(c.get("evidenceIds"))
            if roof_item:
                evs = [e for e in evs if not reg[e].get("outbuilding")]
            if not evs:
                continue
            pids = [p for p in (c.get("partIds") or []) if p in opt_ids]
            if ref.item_type == "Radio":
                if len(pids) != 1:
                    continue
            elif ref.item_type == "Checkbox":
                if not pids and not (c.get("text") or "").strip():
                    continue
            elif ref.item_type == "Freetext":
                if not (c.get("text") or "").strip():
                    continue
            cands.append({"partIds": pids, "text": (c.get("text") or "").strip(), "evidenceIds": evs,
                          "basis": c.get("basis") if c.get("basis") in BASIS else "statement"})

        if verdict == "answer" and cands:
            out[ref.item_id] = _resolve(ref, cands, reg)
            continue
        ev_ids = valid_ev(row.get("evidenceIds")) or [e for c in cands for e in c["evidenceIds"]]
        if verdict == "not_applicable" and ev_ids:
            res_item.update(status="not_applicable", note=reason, confidence=0.8,
                            evidence=[reg[e]["evidence"] for e in ev_ids])
        elif verdict == "needs_human" or (verdict == "not_applicable" and not ev_ids) or (verdict == "answer" and row.get("candidates")):
            res_item.update(status="needs_human", confidence=0.3,
                            note=reason or "The model's answer could not be checked against the evidence.",
                            evidence=[reg[e]["evidence"] for e in ev_ids])
        else:
            res_item.update(status="missing", note=reason if reason and reason != "dry run" else "")
        out[ref.item_id] = res_item
    return out


def fill_all(compiled: Compiled, canon: dict, reg: dict, assignment: dict, photo_uploads: list[dict],
             context: str, on_progress=None, triage: Optional[dict] = None,
             out_of_scope: Optional[set] = None) -> tuple[dict, list[str]]:
    photo_index = {u["id"]: f"P{i}" for i, u in enumerate(photo_uploads, 1)}
    photo_ev = {u["id"]: {"type": "photo", "photoId": u["id"], "file": u["filename"], "observation": "assigned to this slot"}
                for u in photo_uploads}
    quality = {uid: (t or {}).get("quality") or {} for uid, t in (triage or {}).items()}
    seg_keys = sorted({(r.block_index, r.segment_index) for r in compiled.fillable})
    results: dict = {}
    errors: list[str] = []

    def work(key):
        refs = compiled.segment_items(*key)
        try:
            return key, fill_segment(refs, canon, reg, assignment, photo_index, photo_ev, context, quality,
                                     frozenset(out_of_scope or ())), None
        except Exception as exc:
            return key, {}, f"{refs[0].segment_name if refs else key}: {exc}"

    with ThreadPoolExecutor(max_workers=settings.max_parallel) as pool:
        for n, (key, res, err) in enumerate(pool.map(work, seg_keys), 1):
            results.update(res)
            if err:
                errors.append(err)
            if on_progress:
                on_progress(n, len(seg_keys))
    for ref in compiled.fillable:
        if ref.item_id not in results:
            r = blank_result(ref)
            r["status"] = "needs_human"
            r["note"] = "This segment could not be processed; see run errors."
            results[ref.item_id] = r
    return results, errors


def manifest_gaps(analyses: list[dict], assignment: dict) -> list[dict]:
    """Photos the consultant announced for a slot that has no photo."""
    gaps = []
    for a in analyses:
        for m in a["manifest"]:
            pid = m.get("slotPartId")
            if pid and pid != "none" and not assignment.get(pid):
                gaps.append(m)
    return gaps


def first(lst: list, default: Optional[dict] = None):
    return lst[0] if lst else default
