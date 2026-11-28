"""Checklist contract, compiler and status engine. No Gemini calls."""
import copy
import json
import re

from app.checklist.compile import compile_checklist, task_count
from app.checklist.engine import evaluate
from app.checklist.model import CHECKLIST_PARENT_TYPES, Checklist, parse_checklist
from app.config import EXAMPLE_TEMPLATE, TYPES_FILE

RAW = json.loads(EXAMPLE_TEMPLATE.read_text(encoding="utf-8-sig"))


def _ts_union(name: str) -> list[str]:
    text = TYPES_FILE.read_text(encoding="utf-8")
    block = re.search(rf"export type {name} =([^;]+);", text).group(1)
    return re.findall(r'"([^"]+)"', block)


def test_enums_match_types_file():
    assert list(CHECKLIST_PARENT_TYPES) == _ts_union("ChecklistParentType")


def test_example_is_valid_and_counts():
    cl, errors = parse_checklist(RAW)
    assert errors == [] and cl is not None
    comp = compile_checklist(cl, RAW)
    assert len(cl.blocks) == 4
    assert sum(len(b.segments) for b in cl.blocks) == 9
    assert len(comp.items) == 76
    assert len(comp.fillable) == 55
    assert len(comp.slots) == 18
    # 20 radio + 10 checkbox parts + 18 image slots + 16 freetext + 7 signatures
    assert task_count(comp) == 71


def test_rejects_unknown_field_and_bad_values():
    bad = copy.deepcopy(RAW)
    bad["blocks"][0]["segments"][0]["items"][1]["colour"] = "red"
    assert parse_checklist(bad)[1]
    bad = copy.deepcopy(RAW)
    bad["blocks"][0]["segments"][1]["items"][4]["parts"][0]["maxAttachments"] = 0  # 1 to 50
    assert parse_checklist(bad)[1]
    bad = copy.deepcopy(RAW)
    bad["type"] = "h360Visit"
    assert parse_checklist(bad)[1]


def test_display_only_items_only_in_h360_installation():
    raw = copy.deepcopy(RAW)
    raw["blocks"][0]["segments"][0]["items"].append({"id": "pl-1", "type": "CircuitPlan", "title": "Plan"})
    _, errors = parse_checklist(raw)
    assert any("h360Installation" in e for e in errors)
    raw["type"] = "h360Installation"
    assert parse_checklist(raw)[1] == []


def _with_condition(action="show", filled=True, forward=False):
    raw = copy.deepcopy(RAW)
    seg = raw["blocks"][1]["segments"][0]  # HP: Basic planning information
    radio = seg["items"][1]                # "Is there a solar thermal system?"
    yes = radio["parts"][0]["id"]
    target = seg["items"][2]               # solar thermal photos
    target["conditionalAction"] = {"action": action, "condition": {
        "type": "partFilled", "filled": filled, "itemId": radio["id"], "partId": yes}}
    if forward:  # condition pointing at a later item is not allowed
        seg["items"][0]["conditionalAction"] = {"action": "show", "condition": {
            "type": "partFilled", "filled": True, "itemId": radio["id"], "partId": yes}}
    return raw, radio["id"], yes, target["id"]


def test_condition_must_point_backwards():
    raw, *_ = _with_condition(forward=True)
    assert any("earlier" in e for e in parse_checklist(raw)[1])


def test_visibility_and_completion():
    raw, radio_id, yes, photo_item = _with_condition()
    cl, errors = parse_checklist(raw)
    assert not errors
    comp = compile_checklist(cl, raw)
    no = [p.id for it in cl.blocks[1].segments[0].items if it.id == radio_id for p in it.parts][1]

    out = evaluate(cl, comp, {radio_id: {"itemId": radio_id, "itemType": "Radio", "value": {"partId": no}, "status": "filled"}}, {}, {})
    assert out["items"][photo_item]["status"] == "hidden"        # show-if-yes, answered no

    out = evaluate(cl, comp, {radio_id: {"itemId": radio_id, "itemType": "Radio", "value": {"partId": yes}, "status": "filled"}}, {}, {})
    assert out["items"][photo_item]["status"] == "missing"       # now visible and empty
    seg = next(s for s in out["segments"] if s["segmentName"] == "HP: Basic planning information")
    assert photo_item in seg["blockers"] and not seg["readyToSign"]


def test_checkbox_parts_and_not_applicable():
    cl, _ = parse_checklist(RAW)
    comp = compile_checklist(cl, RAW)
    cb = next(r for r in comp.fillable if r.item_type == "Checkbox")
    tank = cb.options[0]["id"]
    out = evaluate(cl, comp, {cb.item_id: {"itemId": cb.item_id, "itemType": "Checkbox", "value": {"partIds": [tank]}, "status": "filled"}}, {}, {})
    ps = out["items"][cb.item_id]["partStatus"]
    assert ps[tank] == "filled" and ps[cb.options[1]["id"]] == "not_applicable"


def test_empty_image_slot_keeps_needs_human():
    # power of attorney: the fill step says "needs you"; the status step must not turn it into "missing"
    cl, _ = parse_checklist(RAW)
    comp = compile_checklist(cl, RAW)
    poa = next(r for r in comp.fillable if r.title == "Photo or file of the power of attorney")
    pipeline = {poa.item_id: {"itemId": poa.item_id, "itemType": "Image", "status": "needs_human",
                              "value": {"slots": {s["id"]: [] for s in poa.slots}}, "note": "attach it yourself"}}
    out = evaluate(cl, comp, pipeline, {}, {})
    res = out["items"][poa.item_id]
    assert res["status"] == "needs_human"
    assert set(res["slotStatus"].values()) == {"needs_human"}
    assert res["note"] == "attach it yourself"


def test_engineer_edit_is_pinned_and_signature_counts():
    cl, _ = parse_checklist(RAW)
    comp = compile_checklist(cl, RAW)
    meter = next(r for r in comp.fillable if r.title == "Meter cabinet replacement")
    yes = meter.options[0]["id"]
    pipeline = {meter.item_id: {"itemId": meter.item_id, "itemType": "Radio", "value": {"partId": meter.options[1]["id"]},
                                "status": "filled", "evidence": [{"type": "photo", "photoId": "x", "file": "a.jpg"}]}}
    edits = {meter.item_id: {"value": {"partId": yes}, "status": "filled", "by": "Eng", "at": "now", "note": ""}}
    out = evaluate(cl, comp, pipeline, edits, {})
    res = out["items"][meter.item_id]
    assert res["value"] == {"partId": yes} and res["source"] == "engineer" and "notice" in res
    seg = next(s for s in out["segments"] if s["segmentName"] == "PV: Meter cabinet")
    assert seg["awaitingSignatures"] and not seg["complete"]
