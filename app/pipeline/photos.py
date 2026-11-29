"""S2: photo triage. One Gemini call per photo, run in parallel; second look on critical photos.

Slot assignment is code: a photo goes into every slot it fits with confidence >= ASSIGN_MIN, best first,
at most maxAttachments per slot (types.ts:124), and only into slots whose allowedAttachmentType accepts
images (types.ts:206-207).
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from ..config import settings
from ..gemini.client import generate_json
from . import enhance
from .ingest import full_image, model_image

ASSIGN_MIN = 0.6     # a photo goes into a slot only with at least this confidence ...
ASSIGN_DELTA = 0.2   # ... and only if it is within this distance of the photo's best slot
OBS_MIN = 0.5
NEGATIVE = re.compile(r"^(no|none|nothing|absent|unknown|n/?a|not|without|0)\b", re.I)
CATEGORIES = [
    "roof", "roof_tile", "meter_cabinet", "meter", "service_connection_box", "heating_system", "nameplate",
    "hot_water_tank", "indoor_location", "wall_penetration_inside", "wall_penetration_outside", "outdoor_location",
    "scaffolding_area", "solar_thermal", "existing_pv", "document", "other",
]
CRITICAL = {"meter_cabinet", "meter", "roof", "roof_tile", "nameplate", "service_connection_box"}
RISK_CUES = [
    "corrugated_fibre_cement", "screw_fuses", "wooden_board", "no_free_meter_space", "old_meter_cabinet",
    "main_fuse_not_visible", "chimney", "skylight", "dormer", "satellite_dish", "existing_pv",
    "existing_solar_thermal", "existing_wallbox", "no_hot_water_tank", "narrow_access", "water_damage",
]
IMAGE_OK = {"Image", "Both", "All"}
BUILDINGS = ["main_building", "outbuilding", "unclear"]

SYSTEM = (
    "You inspect photos taken during a site visit for solar (PV), battery and heat pump installations in Germany. "
    "Describe only what is visible. Never guess hidden details; say so in notes instead. Return JSON only."
)


def schema(slot_ids: list[str], fact_keys: list[str]) -> dict:
    nullable_str = {"type": "string"}  # empty string when not visible
    return {
        "type": "object",
        "properties": {
            "category": {"type": "string", "enum": CATEGORIES},
            "caption": {"type": "string"},
            "building": {"type": "string", "enum": BUILDINGS},
            "slotCandidates": {"type": "array", "items": {"type": "object", "properties": {
                "partId": {"type": "string", "enum": slot_ids + ["none"]},
                "confidence": {"type": "number"}}, "required": ["partId", "confidence"]}},
            "quality": {"type": "object", "properties": {
                "blurry": {"type": "boolean"}, "reflection": {"type": "boolean"}, "tooDark": {"type": "boolean"},
                "obstruction": {"type": "boolean"}, "notes": {"type": "string"}},
                "required": ["blurry", "reflection", "tooDark", "obstruction", "notes"]},
            "readings": {"type": "object", "properties": {
                "meterNumber": nullable_str, "reading_1_8_0": nullable_str, "reading_2_8_0": nullable_str,
                "nameplateMake": nullable_str, "nameplateYear": nullable_str, "nameplatePowerKw": nullable_str}},
            "observations": {"type": "array", "items": {"type": "object", "properties": {
                "factKey": {"type": "string", "enum": fact_keys + ["other"]},
                "value": {"type": "string"}, "confidence": {"type": "number"}},
                "required": ["factKey", "value", "confidence"]}},
            "riskCues": {"type": "array", "items": {"type": "string", "enum": RISK_CUES}},
        },
        "required": ["category", "caption", "building", "slotCandidates", "quality", "readings", "observations", "riskCues"],
    }


def prompt(slots: list[dict], facts: list[dict], hint: str = "") -> str:
    slot_lines = "\n".join(
        f"- partId={s['id']} | {s['item_title']} > {s['title']}" + (f" ({s['description']})" if s["description"] else "")
        + (f" | item note: {s['item_description']}" if s.get("item_description") else "")
        for s in slots)
    fact_lines = "\n".join(f"- {f['factKey']}: {f['question']}" + (f" (options: {f['options']})" if f.get("options") else "")
                           for f in facts)
    return f"""Classify this site-visit photo.

1. category and a one-sentence caption of what is visible. building: outbuilding when the photo shows a garage,
   shed, carport or other secondary building (or its roof), main_building for the house itself, else unclear.
2. slotCandidates: every upload slot below this photo fits, with confidence 0-1. Use "none" if it fits no slot.
   A photo may fit several slots.
{slot_lines}
3. quality: blurry, reflection/glare, too dark, obstruction (finger, shadow, object in front). Short notes.
4. readings: copy text exactly as printed (meter number, 1.8.0 / 2.8.0 readings, heating nameplate make,
   year, power). Empty string if not visible or not readable.
5. observations: facts this photo shows for the questions below. Use the option wording when options exist.
   Only what is clearly visible; give a confidence. Never report that something is absent ("No", "none"): a
   photo shows only part of the site. Never estimate distances, property type, ownership, timing or wishes.
{fact_lines or '- none'}
6. riskCues: risks visible in the photo. corrugated_fibre_cement = corrugated fibre cement roof sheets (may contain
   asbestos). screw_fuses, wooden_board, no_free_meter_space, old_meter_cabinet = outdated meter cabinet.
   main_fuse_not_visible = service connection box closed so the main fuse rating cannot be read.
{('Context: ' + hint) if hint else ''}"""


_WORD = re.compile(r"[a-z]+")


def _mock(filename: str, slots: list[dict], hint_part: str = "") -> dict:
    """Dry run: guess from the file name (e.g. 13_meter_cabinet_old.jpg)."""
    words = set(_WORD.findall(filename.lower().replace("_", " ")))
    cands = []
    for s in slots:
        sw = set(_WORD.findall((s["title"] + " " + s["item_title"]).lower())) - {"of", "the", "a", "photo", "photos", "to", "on", "and"}
        overlap = len(words & sw)
        if overlap:
            cands.append({"partId": s["id"], "confidence": min(0.95, 0.45 + 0.2 * overlap)})
    if hint_part:
        cands.append({"partId": hint_part, "confidence": 0.95})
    cands.sort(key=lambda c: -c["confidence"])
    cat = next((c for c in CATEGORIES if set(c.split("_")) <= words), "other")
    cues = [c for c in RISK_CUES if set(c.split("_")) <= words]
    if {"asbestos"} & words or {"fibre", "cement"} <= words:
        cues.append("corrugated_fibre_cement")
    if "old" in words and "cabinet" in words:
        cues.append("old_meter_cabinet")
    return {
        "category": cat, "caption": f"(dry run) guessed from file name '{filename}'",
        "building": "outbuilding" if words & {"garage", "shed", "carport"} else "unclear",
        "slotCandidates": cands[:3] or [{"partId": "none", "confidence": 0.5}],
        "quality": {"blurry": "blurry" in words or "blur" in words, "reflection": "reflection" in words or "glare" in words,
                    "tooDark": "dark" in words, "obstruction": "finger" in words or "fingers" in words, "notes": "dry run"},
        "readings": {}, "observations": [], "riskCues": sorted(set(cues)),
    }


def _clean(res: dict, slot_ids: set[str], fact_keys: set[str]) -> dict:
    res["category"] = res.get("category") if res.get("category") in CATEGORIES else "other"
    res["building"] = res.get("building") if res.get("building") in BUILDINGS else "unclear"
    res["slotCandidates"] = [c for c in res.get("slotCandidates", []) if c.get("partId") in slot_ids or c.get("partId") == "none"]
    for c in res["slotCandidates"]:
        c["confidence"] = max(0.0, min(1.0, float(c.get("confidence") or 0)))
    # A photo shows only part of the site: drop absence claims ("No", "none", "not visible") and weak guesses.
    res["observations"] = [o for o in res.get("observations", [])
                           if o.get("factKey") in fact_keys | {"other"}
                           and not NEGATIVE.match(str(o.get("value", "")).strip())
                           and float(o.get("confidence") or 0) >= OBS_MIN]
    res["riskCues"] = [c for c in res.get("riskCues", []) if c in RISK_CUES]
    q = res.get("quality") or {}
    res["quality"] = {k: bool(q.get(k)) for k in ("blurry", "reflection", "tooDark", "obstruction")} | {"notes": q.get("notes", "")}
    res["readings"] = {k: v for k, v in (res.get("readings") or {}).items() if v not in (None, "", "null")}
    return res


def triage_one(upload: dict, slots: list[dict], facts: list[dict]) -> dict:
    slot_ids = [s["id"] for s in slots]
    keys = sorted({f["factKey"] for f in facts})
    hint_part = (upload.get("meta") or {}).get("targetPartId", "")
    hint = ""
    if hint_part:
        s = next((x for x in slots if x["id"] == hint_part), None)
        if s:
            hint = f"The homeowner uploaded this photo when asked for: {s['item_title']} > {s['title']}."
    image = [(model_image(upload), "image/jpeg")]
    sch, pr = schema(slot_ids, keys), prompt(slots, facts, hint)
    validate = lambda r: _clean(r, set(slot_ids), set(keys))  # noqa: E731
    res = generate_json("s2_triage", settings.model_triage, SYSTEM, pr, sch, images=image,
                        mock=lambda: _mock(upload["filename"], slots, hint_part), validate=validate)
    best = max([c["confidence"] for c in res["slotCandidates"] if c["partId"] != "none"] or [0])
    if settings.second_look and not settings.mock and (res["category"] in CRITICAL or best < 0.7):
        try:  # full resolution, so small print (meter numbers, nameplates, fuse labels) stays readable
            res2 = generate_json("s2_second_look", settings.model_second_look, SYSTEM, pr, sch,
                                 images=[(full_image(upload), "image/jpeg")], validate=validate)
            res2["secondLook"] = True
            res = res2
        except Exception:
            res["secondLookFailed"] = True
    if res["quality"].get("blurry") and settings.photo_enhancer != "off" and not settings.mock:
        res = _read_enhanced(upload, res, sch, pr, validate)
    if hint_part and not any(c["partId"] == hint_part for c in res["slotCandidates"]):
        res["slotCandidates"].append({"partId": hint_part, "confidence": 0.6, "fromRequest": True})
    return res


def _read_enhanced(upload: dict, res: dict, sch: dict, pr: str, validate) -> dict:
    """Blurry photo: enhance a copy and read it again. The original stays flagged as blurry."""
    try:
        data, method = enhance.enhance(upload)
        note = ("\n\nThis is a digitally enhanced copy of a blurry photo" +
                (" made by an AI image model: only report text and numbers you can read with certainty." if method.startswith("gemini") else "."))
        res2 = generate_json("s2_enhanced", settings.model_second_look, SYSTEM, pr + note, sch,
                             images=[(data, "image/jpeg")], validate=validate)
    except Exception as exc:
        res["enhanceFailed"] = str(exc)[:200]
        return res
    res2["quality"] = res["quality"]                      # the original photo is what was taken: still blurry
    res2["enhanced"] = {"method": method, "ai": method.startswith("gemini")}
    res2["secondLook"] = res.get("secondLook", False)
    res2["originalCaption"] = res.get("caption", "")
    return res2


def triage_all(photo_uploads: list[dict], slots: list[dict], facts: list[dict], on_progress=None) -> dict:
    """Return {uploadId: triage result or {'error': msg}}."""
    out: dict = {}

    def work(u):
        try:
            return u["id"], triage_one(u, slots, facts)
        except Exception as exc:
            return u["id"], {"error": str(exc)}

    with ThreadPoolExecutor(max_workers=settings.max_parallel) as pool:
        for n, (uid, res) in enumerate(pool.map(work, photo_uploads), 1):
            out[uid] = res
            if on_progress:
                on_progress(n, len(photo_uploads))
    return out


ANNOUNCED_TIE = 0.1  # within an item, a slot the consultant announced wins if it is this close to the best


def assign_slots(photo_uploads: list[dict], triage: dict, slots: list[dict], announced: frozenset = frozenset()) -> dict:
    """Return {partId: [uploadId, ...]} following maxAttachments and allowedAttachmentType.

    Within one item a photo goes only into its best slot, so it can't land in opposite slots of the same
    question (e.g. 'roof to cover' and 'roof not to cover'). Near-ties go to the slot the consultant announced
    in the transcript ("garage roof, not to cover"). A photo may still fill slots of different items."""
    by_slot: dict[str, list[tuple[float, str]]] = {s["id"]: [] for s in slots}
    allowed = {s["id"]: s["allowed"] in IMAGE_OK for s in slots}
    item_of = {s["id"]: s["item_id"] for s in slots}
    for u in photo_uploads:
        res = triage.get(u["id"]) or {}
        cands = [c for c in res.get("slotCandidates", []) if c.get("partId") in by_slot and allowed[c["partId"]]]
        best = max([c.get("confidence", 0) for c in cands] or [0])
        per_item: dict[str, list[dict]] = {}
        for c in cands:
            conf = c.get("confidence", 0)
            if c.get("fromRequest") or (conf >= ASSIGN_MIN and conf >= best - ASSIGN_DELTA):
                per_item.setdefault(item_of[c["partId"]], []).append(c)
        for group in per_item.values():
            asked = [c for c in group if c.get("fromRequest")]  # the slot the homeowner was asked for always wins
            if asked:
                pick = asked[0]
            else:
                top = max(c.get("confidence", 0) for c in group)
                close = [c for c in group if c.get("confidence", 0) >= top - ANNOUNCED_TIE]
                pick = max(close, key=lambda c: (c["partId"] in announced, c.get("confidence", 0)))
            by_slot[pick["partId"]].append((pick.get("confidence", 0), u["id"]))
    out = {}
    for s in slots:
        ranked = sorted(by_slot[s["id"]], key=lambda x: -x[0])[: s["max"]]
        out[s["id"]] = [uid for _, uid in ranked]
    return out
