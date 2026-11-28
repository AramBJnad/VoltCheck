"""Fusion rules in S5 (code side). No Gemini calls."""
from app.checklist.compile import ItemRef
from app.pipeline.fill import _resolve


def _radio():
    return ItemRef(item_id="r1", item_type="Radio", block_index=0, segment_index=0, item_index=0, block_name="B",
                   segment_name="S", title="Distance", description="", required=True,
                   options=[{"id": "a", "text": "5-10 m"}, {"id": "b", "text": "10-20 m"}, {"id": "c", "text": "< 5 m"}])


def _reg(**kinds):
    reg = {}
    for i, (eid, (basis, t)) in enumerate(kinds.items()):
        ev = {"type": "photo", "photoId": eid, "file": f"{eid}.jpg"} if basis == "photo" else \
             {"type": "transcript", "sourceId": "t", "segment": i, "timeSeconds": t, "speaker": "S", "quote": "q"}
        reg[eid] = {"evidence": ev, "basis": basis, "time": t}
    return reg


def test_measurement_beats_estimate():
    reg = _reg(F1=("estimate", 1000.0), F2=("measurement", 1050.0))
    res = _resolve(_radio(), [
        {"partIds": ["a"], "text": "", "evidenceIds": ["F1"], "basis": "estimate"},
        {"partIds": ["c"], "text": "", "evidenceIds": ["F2"], "basis": "measurement"}], reg)
    assert res["status"] == "filled" and res["value"] == {"partId": "c"} and res["alternatives"]


def test_later_statement_wins_when_equal_weight():
    reg = _reg(F1=("statement", 55.0), F2=("statement", 1610.0))
    res = _resolve(_radio(), [
        {"partIds": ["a"], "text": "", "evidenceIds": ["F1"], "basis": "statement"},
        {"partIds": ["b"], "text": "", "evidenceIds": ["F2"], "basis": "statement"}], reg)
    assert res["status"] == "filled" and res["value"] == {"partId": "b"}


def test_photo_vs_conversation_is_a_conflict():
    reg = _reg(P1=("photo", None), F1=("statement", 300.0))
    res = _resolve(_radio(), [
        {"partIds": ["a"], "text": "", "evidenceIds": ["P1"], "basis": "photo"},
        {"partIds": ["b"], "text": "", "evidenceIds": ["F1"], "basis": "statement"}], reg)
    assert res["status"] == "conflict" and res["confidence"] <= 0.5 and len(res["alternatives"]) == 1


def test_later_answer_wins_even_if_called_an_estimate():
    # "As soon as possible" (statement) then "Two, three months from now" (estimate): the later one wins
    reg = _reg(F1=("statement", 1674.0), F2=("estimate", 1687.0))
    res = _resolve(_radio(), [
        {"partIds": ["a"], "text": "", "evidenceIds": ["F1"], "basis": "statement"},
        {"partIds": ["b"], "text": "", "evidenceIds": ["F2"], "basis": "estimate"}], reg)
    assert res["status"] == "filled" and res["value"] == {"partId": "b"}


def test_measurement_beats_estimate_and_photo_guesses():
    reg = _reg(F1=("measurement", 1177.0), F2=("estimate", 1157.0), P1=("photo", None), P2=("photo", None))
    res = _resolve(_radio(), [
        {"partIds": ["a"], "text": "", "evidenceIds": ["F1"], "basis": "measurement"},
        {"partIds": ["b"], "text": "", "evidenceIds": ["F2", "P1"], "basis": "estimate"},
        {"partIds": ["c"], "text": "", "evidenceIds": ["P2"], "basis": "photo"}], reg)
    assert res["status"] == "filled" and res["value"] == {"partId": "a"} and len(res["alternatives"]) == 2


def test_photo_backing_both_sides_is_not_a_conflict():
    # both answers have conversation support -> the later statement decides
    reg = _reg(F1=("statement", 115.0), F2=("statement", 130.0), P1=("photo", None))
    res = _resolve(_radio(), [
        {"partIds": ["a"], "text": "", "evidenceIds": ["F1"], "basis": "statement"},
        {"partIds": ["b"], "text": "", "evidenceIds": ["F2", "P1"], "basis": "statement"}], reg)
    assert res["status"] == "filled" and res["value"] == {"partId": "b"}


def test_photo_quality_checkbox_is_decided_by_code():
    from app.pipeline.fill import _quality_result
    ref = ItemRef(item_id="q", item_type="Checkbox", block_index=0, segment_index=0, item_index=0, block_name="B",
                  segment_name="S", title="Photo quality check", description="", required=None,
                  options=[{"id": "r", "text": "No distracting reflections", "required": False},
                           {"id": "b", "text": "Correct brightness (adjust the brightness settings)", "required": False},
                           {"id": "o", "text": "No fingers, shadows or other objects in the picture", "required": False},
                           {"id": "a", "text": "Important areas photographed from different angles", "required": False}])
    assignment = {"slot1": ["u1", "u2"], "slot2": ["u3"]}
    quality = {"u1": {"reflection": True}, "u2": {}, "u3": {"tooDark": False}}
    ev = {u: {"type": "photo", "photoId": u, "file": u} for u in ("u1", "u2", "u3")}
    res = _quality_result(ref, assignment, quality, ev)
    assert set(res["value"]["partIds"]) == {"b", "o", "a"} and res["status"] == "filled"


def test_photo_absence_claims_are_dropped():
    from app.pipeline.photos import _clean
    res = _clean({"category": "roof", "slotCandidates": [], "quality": {}, "readings": {}, "riskCues": [],
                  "observations": [{"factKey": "solar_thermal", "value": "No", "confidence": 0.9},
                                   {"factKey": "tile_type", "value": "Frankfurt pan tile", "confidence": 0.9},
                                   {"factKey": "tile_type", "value": "Pantile", "confidence": 0.3}]},
                 set(), {"solar_thermal", "tile_type"})
    assert [o["value"] for o in res["observations"]] == ["Frankfurt pan tile"]


def test_checkbox_subset_is_not_a_conflict():
    ref = ItemRef(item_id="c1", item_type="Checkbox", block_index=0, segment_index=0, item_index=0, block_name="B",
                  segment_name="S", title="Hot water", description="", required=None,
                  options=[{"id": "tank", "text": "Tank", "required": False}, {"id": "inst", "text": "Instant", "required": False}])
    reg = _reg(P1=("photo", None), F1=("statement", 560.0))
    res = _resolve(ref, [
        {"partIds": ["tank"], "text": "", "evidenceIds": ["P1"], "basis": "photo"},
        {"partIds": ["tank", "inst"], "text": "", "evidenceIds": ["F1"], "basis": "statement"}], reg)
    assert res["status"] == "filled" and res["value"] == {"partIds": ["inst", "tank"]}
