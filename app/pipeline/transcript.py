"""S3: transcript understanding. One long-context call per transcript.

Outputs speaker roles, scope, facts (with kind and segment index), the photo manifest and risk cues.
Code then grounds every fact: the segment index must exist and the quote must appear in that segment
or its neighbours; ungrounded facts are dropped. Time and speaker always come from the transcript, not the model.
"""
from __future__ import annotations

import re

from ..config import settings
from ..gemini.client import generate_json
from .photos import BUILDINGS, RISK_CUES

ROLES = ["consultant", "homeowner", "other_person", "media", "unknown"]
PRODUCTS = ["pv", "heat_pump", "battery", "wallbox"]
SCOPE = ["wanted", "deferred", "not_wanted", "unclear"]
KINDS = ["statement", "estimate", "measurement", "document", "observation", "self_correction", "homeowner_answer"]
TRANSCRIPT_RISKS = RISK_CUES + ["outdoor_unit_close_to_neighbour", "wrong_house_suspected", "groundwater"]

SYSTEM = (
    "You analyse transcripts of site visits by an installer's consultant at a homeowner's house in Germany "
    "(solar PV, battery, heat pump, wallbox). Extract only what was actually said. Return JSON only."
)


def _fmt(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


def schema(fact_keys: list[str], slot_ids: list[str], n_segments: int) -> dict:
    seg = {"type": "integer", "minimum": 0, "maximum": max(0, n_segments - 1)}
    return {
        "type": "object",
        "properties": {
            "speakers": {"type": "array", "items": {"type": "object", "properties": {
                "speaker": {"type": "string"}, "role": {"type": "string", "enum": ROLES}}, "required": ["speaker", "role"]}},
            "scope": {"type": "array", "items": {"type": "object", "properties": {
                "product": {"type": "string", "enum": PRODUCTS}, "status": {"type": "string", "enum": SCOPE},
                "segment": seg, "quote": {"type": "string"}}, "required": ["product", "status", "segment", "quote"]}},
            "facts": {"type": "array", "items": {"type": "object", "properties": {
                "factKey": {"type": "string", "enum": fact_keys + ["other"]},
                "topic": {"type": "string"},
                "value": {"type": "string"},
                "kind": {"type": "string", "enum": KINDS},
                "building": {"type": "string", "enum": BUILDINGS},
                "segment": seg, "quote": {"type": "string"}, "confidence": {"type": "number"}},
                "required": ["factKey", "topic", "value", "kind", "building", "segment", "quote", "confidence"]}},
            "photoManifest": {"type": "array", "items": {"type": "object", "properties": {
                "what": {"type": "string"}, "segment": seg,
                "slotPartId": {"type": "string", "enum": slot_ids + ["none"]}}, "required": ["what", "segment", "slotPartId"]}},
            "risks": {"type": "array", "items": {"type": "object", "properties": {
                "cue": {"type": "string", "enum": TRANSCRIPT_RISKS}, "segment": seg, "quote": {"type": "string"}},
                "required": ["cue", "segment", "quote"]}},
        },
        "required": ["speakers", "scope", "facts", "photoManifest", "risks"],
    }


def prompt(tr: dict, facts: list[dict], slots: list[dict], kind: str) -> str:
    lines = "\n".join(f"[{s['index']}] {_fmt(s['timeSeconds'])} {s['speaker']}: {s['text']}" for s in tr["segments"])
    fact_lines = "\n".join(f"- {f['factKey']}: {f['question']}" + (f" (options: {f['options']})" if f.get("options") else "")
                           for f in facts)
    slot_lines = "\n".join(f"- {s['id']}: {s['item_title']} > {s['title']}" for s in slots)
    extra = ("This is not a meeting: it holds answers the homeowner typed into the portal. "
             "Use kind=homeowner_answer for them.\n") if kind == "homeowner_answer" else ""
    return f"""{extra}Transcript "{tr['meetingName']}". Each line: [segment index] m:ss speaker: text.

{lines}

Tasks:
1. speakers: the role of every speaker label. The consultant asks the questions, measures and takes photos.
   Use "media" for audio that is played back (a video or recording), and ignore what media says everywhere else.
2. scope: whether the homeowner wants PV, heat pump, battery, wallbox (wanted / deferred / not_wanted / unclear),
   with the segment and an exact quote.
3. facts: every fact relevant to the checklist questions below. factKey = the matching question key, or "other"
   (then name it in topic). value: use the option wording where options exist; include units for numbers.
   kind: statement (said as fact), estimate (a guess: "about", "I think"), measurement (measured on site),
   document (read from an invoice, bill, plate), observation (consultant describes what they see),
   self_correction (speaker corrects themselves; give the corrected value). If a fact changes during the
   conversation, return every version with its own segment. quote: copy words exactly from that segment.
   building: outbuilding when the fact is about a garage, shed, carport or other secondary building,
   main_building when it is about the house, else unclear. A fact about an outbuilding never gets the key of a
   question about the house (use "other" and name it in topic).
   Unfinished, postponed or changed work ("not mounted yet", "we do that tomorrow") goes to a question about
   deviations or open points when there is one.
4. photoManifest: every moment the consultant says they take a photo ("let me take a picture of ..."):
   what is photographed, the segment, and the matching upload slot partId (or "none").
5. risks: risk cues that are said, e.g. outdoor_unit_close_to_neighbour when a measured distance to a
   neighbouring building is under 5 m, old_meter_cabinet, narrow_access, wrong_house_suspected.

Checklist questions:
{fact_lines}

Upload slots:
{slot_lines or '- none'}
"""


_PHOTO = re.compile(r"\b(photo|picture|photograph|close-up|stills?)\b", re.I)


def _mock(tr: dict) -> dict:
    """Dry run: speaker roles by order, photo manifest by keyword, no facts."""
    speakers = []
    for i, sp in enumerate(dict.fromkeys(s["speaker"] for s in tr["segments"])):
        speakers.append({"speaker": sp, "role": "consultant" if i == 0 else "homeowner"})
    manifest = [{"what": s["text"][:80], "segment": s["index"], "slotPartId": "none"}
                for s in tr["segments"] if _PHOTO.search(s["text"])]
    return {"speakers": speakers, "scope": [], "facts": [], "photoManifest": manifest, "risks": []}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _grounded(tr: dict, seg: int, quote: str) -> bool:
    q = _norm(quote)
    if not q:
        return False
    segs = tr["segments"]
    window = " ".join(_norm(segs[i]["text"]) for i in range(max(0, seg - 1), min(len(segs), seg + 2)))
    if q in window:
        return True
    words = q.split()
    return len(words) >= 3 and sum(w in window.split() for w in words) / len(words) >= 0.8


def analyse(upload: dict, tr: dict, facts: list[dict], slots: list[dict]) -> dict:
    keys = sorted({f["factKey"] for f in facts})
    slot_ids = [s["id"] for s in slots]
    n = len(tr["segments"])
    res = generate_json("s3_transcript", settings.model_transcript, SYSTEM,
                        prompt(tr, facts, slots, upload["kind"]), schema(keys, slot_ids, n), mock=lambda: _mock(tr))
    roles = {s["speaker"]: s["role"] for s in res.get("speakers", []) if s.get("role") in ROLES}
    segs = tr["segments"]

    def ev(seg: int, quote: str) -> dict:
        s = segs[seg]
        return {"type": "transcript", "sourceId": upload["id"], "source": tr["meetingName"], "segment": seg,
                "timeSeconds": s["timeSeconds"], "speaker": s["speaker"], "role": roles.get(s["speaker"], "unknown"),
                "quote": quote.strip() or s["text"]}

    out = {"uploadId": upload["id"], "kind": upload["kind"], "meetingName": tr["meetingName"], "roles": roles,
           "scope": [], "facts": [], "manifest": [], "risks": [], "dropped": 0}
    for sc in res.get("scope", []):
        seg = sc.get("segment", -1)
        if 0 <= seg < n and _grounded(tr, seg, sc.get("quote", "")):
            out["scope"].append({"product": sc["product"], "status": sc["status"], "evidence": ev(seg, sc["quote"])})
    for f in res.get("facts", []):
        seg = f.get("segment", -1)
        if not (0 <= seg < n) or f.get("factKey") not in set(keys) | {"other"} or f.get("kind") not in KINDS:
            out["dropped"] += 1
            continue
        if roles.get(segs[seg]["speaker"]) == "media" or not _grounded(tr, seg, f.get("quote", "")):
            out["dropped"] += 1
            continue
        out["facts"].append({"factKey": f["factKey"], "topic": f.get("topic", ""), "value": f.get("value", ""),
                             "kind": f["kind"],
                             "building": f.get("building") if f.get("building") in BUILDINGS else "unclear", "confidence": max(0.0, min(1.0, float(f.get("confidence") or 0.7))),
                             "evidence": ev(seg, f["quote"])})
    for m in res.get("photoManifest", []):
        seg = m.get("segment", -1)
        if 0 <= seg < n:
            out["manifest"].append({"what": m.get("what", ""), "slotPartId": m.get("slotPartId", "none"),
                                    "evidence": ev(seg, segs[seg]["text"])})
    for r in res.get("risks", []):
        seg = r.get("segment", -1)
        if 0 <= seg < n and r.get("cue") in TRANSCRIPT_RISKS and _grounded(tr, seg, r.get("quote", "")):
            out["risks"].append({"cue": r["cue"], "evidence": ev(seg, r["quote"])})
    return out
