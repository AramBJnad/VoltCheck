"""Code-side fixes from the sample-case run: scope, buildings, one slot per photo, retake requests, flag evidence."""
from app.checklist.compile import ItemRef
from app.pipeline import fill, flags, photos, requests
from app.pipeline.run import products_out_of_scope


def _scope(product, status, t):
    return {"product": product, "status": status, "evidence": {"timeSeconds": t}}


def test_deferred_stays_in_scope_and_latest_statement_counts():
    analyses = [{"scope": [_scope("pv", "deferred", 6.0), _scope("battery", "wanted", 10.0),
                           _scope("battery", "not_wanted", 90.0), _scope("wallbox", "not_wanted", 5.0),
                           _scope("wallbox", "wanted", 50.0)]}]
    assert products_out_of_scope([], analyses) == {"battery"}
    # the engineer's scope in the form wins over the conversation
    assert products_out_of_scope(["PV"], analyses) == {"heat_pump", "battery", "wallbox"}


def _image_item(item_id, title, slots):
    return ItemRef(item_id=item_id, item_type="Image", block_index=0, segment_index=0, item_index=0, block_name="B",
                   segment_name="S", title=title, description="", required=True,
                   slots=[{"id": s, "title": s, "description": "", "required": True, "max": 5, "allowed": "Image",
                           "item_id": item_id, "item_title": title} for s in slots])


def _fill_images(refs, canon, assignment, out_of_scope):
    # no model call: every item is an Image item and the mock path is on in tests
    return fill.fill_segment(refs, canon, {}, assignment, {"u1": "P1"}, {"u1": {"type": "photo", "photoId": "u1"}},
                             "", out_of_scope=frozenset(out_of_scope))


def test_photo_slots_of_a_not_wanted_product_are_not_applicable():
    scaff = _image_item("i1", "Scaffolding area", ["s1"])
    meter = _image_item("i2", "Meter 1.8.0", ["s2"])
    canon = {"i1": {"products": ["pv"]}, "i2": {"products": ["general"]}}
    out = _fill_images([scaff, meter], canon, {"s1": ["u1"], "s2": ["u1"]}, {"pv"})
    assert out["i1"]["status"] == "not_applicable" and out["i1"]["value"] == {"slots": {"s1": []}}
    assert "P1" in out["i1"]["note"]
    assert out["i2"]["status"] == "filled"           # shared photos stay
    out = _fill_images([scaff], canon, {"s1": ["u1"]}, set())   # deferred / wanted: filled as before
    assert out["i1"]["status"] == "filled"


def test_photo_goes_only_into_its_best_slot_of_one_item():
    slots = [{"id": "cover", "item_id": "roof", "allowed": "Image", "max": 5},
             {"id": "nocover", "item_id": "roof", "allowed": "Image", "max": 5},
             {"id": "asbestos", "item_id": "other", "allowed": "Image", "max": 5}]
    triage = {"u1": {"slotCandidates": [{"partId": "cover", "confidence": 0.7}, {"partId": "nocover", "confidence": 0.85},
                                        {"partId": "asbestos", "confidence": 0.8}]}}
    out = photos.assign_slots([{"id": "u1"}], triage, slots)
    assert out == {"cover": [], "nocover": ["u1"], "asbestos": ["u1"]}


def test_near_tie_goes_to_the_announced_slot():
    # case 01: the garage roof scored 0.75 for both 'to cover' and 'not to cover'; the consultant said "not to cover"
    slots = [{"id": "cover", "item_id": "roof", "allowed": "Image", "max": 5},
             {"id": "nocover", "item_id": "roof", "allowed": "Image", "max": 5}]
    triage = {"u1": {"slotCandidates": [{"partId": "cover", "confidence": 0.75}, {"partId": "nocover", "confidence": 0.75}]}}
    assert photos.assign_slots([{"id": "u1"}], triage, slots, frozenset({"nocover"}))["nocover"] == ["u1"]
    # a clearly better slot still wins over an announced one
    triage["u1"]["slotCandidates"][0]["confidence"] = 0.95
    assert photos.assign_slots([{"id": "u1"}], triage, slots, frozenset({"nocover"}))["cover"] == ["u1"]


def test_roof_question_ignores_outbuilding_evidence(monkeypatch):
    ref = ItemRef(item_id="t", item_type="Radio", block_index=0, segment_index=0, item_index=0, block_name="B",
                  segment_name="S", title="Tile type", description="", required=True,
                  options=[{"id": "frankfurt", "text": "Frankfurt pan tile"}, {"id": "other", "text": "Other"}])
    reg = {"F1": {"evidence": {"type": "transcript", "sourceId": "t", "segment": 1, "timeSeconds": 120.0, "quote": "q"},
                  "basis": "observation", "time": 120.0, "line": ""},
           "F2": {"evidence": {"type": "transcript", "sourceId": "t", "segment": 2, "timeSeconds": 139.0, "quote": "q"},
                  "basis": "observation", "time": 139.0, "line": "", "outbuilding": True}}
    model = {"items": [{"itemId": "t", "verdict": "answer", "reason": "", "evidenceIds": [], "candidates": [
        {"partIds": ["frankfurt"], "text": "", "evidenceIds": ["F1"], "basis": "observation"},
        {"partIds": ["other"], "text": "", "evidenceIds": ["F2"], "basis": "observation"}]}]}
    monkeypatch.setattr(fill, "generate_json", lambda *a, **k: model)
    out = fill.fill_segment([ref], {}, reg, {}, {}, {}, "")
    assert out["t"]["status"] == "filled" and out["t"]["value"] == {"partId": "frankfurt"} and not out["t"]["alternatives"]


def test_retake_only_when_every_photo_in_the_slot_is_unusable():
    ph = [{"id": "a", "triage": {"quality": {"blurry": True}}}, {"id": "b", "triage": {"quality": {"reflection": True}}},
          {"id": "c", "triage": {"quality": {"tooDark": True, "obstruction": True}}}, {"id": "d", "triage": {"quality": {}}},
          {"id": "e", "triage": {"quality": {"obstruction": True}}}]
    bad = requests.bad_slots(ph, {"display": ["a"], "cabinet": ["b"], "box": ["c"], "front": ["a", "d"], "tile": ["e"], "empty": []})
    assert bad == {"display": ["blurry"], "box": ["too dark"]}


def test_flag_evidence_is_not_repeated():
    up = [{"id": "p1", "filename": "cab.jpg"}]
    triage = {"p1": {"riskCues": ["screw_fuses", "wooden_board", "old_meter_cabinet"], "caption": "old cabinet"}}
    out = flags.build(up, triage, [], {}, type("C", (), {"slots": []})(), [], {})
    cab = next(f for f in out if f["id"] == "meter_cabinet")
    assert len(cab["evidence"]) == 1 and cab["cues"] == ["old_meter_cabinet", "screw_fuses", "wooden_board"]
