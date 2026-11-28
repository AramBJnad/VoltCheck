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


def test_checkbox_subset_is_not_a_conflict():
    ref = ItemRef(item_id="c1", item_type="Checkbox", block_index=0, segment_index=0, item_index=0, block_name="B",
                  segment_name="S", title="Hot water", description="", required=None,
                  options=[{"id": "tank", "text": "Tank", "required": False}, {"id": "inst", "text": "Instant", "required": False}])
    reg = _reg(P1=("photo", None), F1=("statement", 560.0))
    res = _resolve(ref, [
        {"partIds": ["tank"], "text": "", "evidenceIds": ["P1"], "basis": "photo"},
        {"partIds": ["tank", "inst"], "text": "", "evidenceIds": ["F1"], "basis": "statement"}], reg)
    assert res["status"] == "filled" and res["value"] == {"partIds": ["inst", "tank"]}
