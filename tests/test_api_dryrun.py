"""End to end through the HTTP API in dry-run mode (GEMINI_MOCK=true): upload, run, edit, sign, portal."""
import io
import json
import time

from fastapi.testclient import TestClient
from PIL import Image

from app.config import EXAMPLE_TEMPLATE, ROOT
from app.main import app

client = TestClient(app)


def _jpeg(color) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, "JPEG")
    return buf.getvalue()


def _wait(vid: str, timeout: float = 30) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        st = client.get(f"/api/visits/{vid}/status").json()
        if st["state"] in ("done", "error") and not st.get("running"):
            return st
        time.sleep(0.2)
    raise AssertionError("run did not finish")


def _create(**overrides):
    data = {"checklistType": "h360Offer", "useExample": "true", "visitRef": "Test visit", "visitDate": "2026-11-28",
            "engineerName": "Eng Tester", "homeownerName": "Peter Becker", "notes": ""}
    data.update(overrides)
    files = [
        ("transcripts", ("transcript-1.json", (ROOT / "transcript-1.json").read_bytes(), "application/json")),
        ("photos", ("13_meter_cabinet_old.jpg", _jpeg("gray"), "image/jpeg")),
        ("photos", ("roof_corrugated_fibre_cement.jpg", _jpeg("white"), "image/jpeg")),
        ("photos", ("roof_tile_closeup.jpg", _jpeg("red"), "image/jpeg")),
    ]
    return client.post("/api/visits", data=data, files=files)


def test_meta_lists_nine_types():
    m = client.get("/api/meta").json()
    assert len(m["checklistTypes"]) == 9 and m["exampleType"] == "h360Offer" and m["mock"] is True


def test_type_must_match_template():
    r = _create(checklistType="b360Offer")
    assert r.status_code == 422 and "b360Offer" in json.dumps(r.json())


def test_full_flow():
    r = _create()
    assert r.status_code == 200, r.text
    vid = r.json()["id"]
    assert _wait(vid)["state"] == "done"

    v = client.get(f"/api/visits/{vid}").json()
    final = v["output"]["final"]
    assert len(final["items"]) == 55
    assert {f["id"] for f in final["flags"]} >= {"asbestos", "meter_cabinet"}
    photos = {p["filename"]: p for p in v["output"]["raw"]["photos"]}
    assert photos["13_meter_cabinet_old.jpg"]["assignedTo"]  # sorted into the meter cabinet slot by name
    assert any(req["status"] == "draft" for req in v["requests"])

    tpl = json.loads(EXAMPLE_TEMPLATE.read_text(encoding="utf-8"))
    seg = tpl["blocks"][0]["segments"][3]  # PV: Meter cabinet
    radio, number, signature = seg["items"][1], seg["items"][2], seg["items"][3]

    # engineer edit: invalid option rejected, valid one pinned
    assert client.put(f"/api/visits/{vid}/items/{radio['id']}", json={"value": {"partId": "nope"}}).status_code == 422
    out = client.put(f"/api/visits/{vid}/items/{radio['id']}", json={"value": {"partId": radio["parts"][0]["id"]}}).json()["output"]
    assert out["final"]["items"][radio["id"]]["source"] == "engineer"
    client.put(f"/api/visits/{vid}/items/{number['id']}", json={"value": {"text": "Z-0815"}})

    # signing locks the segment
    client.post(f"/api/visits/{vid}/signatures/{signature['id']}", json={"name": "Eng Tester"})
    assert client.put(f"/api/visits/{vid}/items/{radio['id']}", json={"value": {"partId": None}}).status_code == 409
    v = client.get(f"/api/visits/{vid}").json()
    s = next(x for x in v["output"]["final"]["segments"] if x["segmentName"] == "PV: Meter cabinet")
    assert s["locked"]
    client.delete(f"/api/visits/{vid}/signatures/{signature['id']}")

    # homeowner loop: approve, answer through the portal, re-run
    assert client.post(f"/api/visits/{vid}/requests/approve-all").json()["approved"] > 0
    token = v["portalUrl"].rsplit("/", 1)[1]
    portal = client.get(f"/api/portal/{token}").json()
    assert portal["greetingName"] == "Peter"
    choice = next(r for r in portal["requests"] if r["kind"] == "choice")
    r = client.post(f"/api/portal/{token}/requests/{choice['id']}", data={"partIds": json.dumps([choice["options"][0]["id"]])})
    assert r.status_code == 200
    photo_req = next(r for r in portal["requests"] if r["kind"] == "photo")
    r = client.post(f"/api/portal/{token}/requests/{photo_req['id']}",
                    files={"photo": ("from_homeowner.jpg", _jpeg("blue"), "image/jpeg")})
    assert r.status_code == 200
    assert _wait(vid)["state"] == "done"
    v = client.get(f"/api/visits/{vid}").json()
    kinds = {u["kind"] for u in v["uploads"]}
    assert {"homeowner_answer", "homeowner_photo"} <= kinds
    # the homeowner photo is placed in the slot it was requested for
    hp = next(p for p in v["output"]["raw"]["photos"] if p["kind"] == "homeowner_photo")
    assert hp["assignedTo"] == [next(r for r in v["requests"] if r["id"] == photo_req["id"])["part_id"]]

    exp = client.get(f"/api/visits/{vid}/export")
    assert exp.status_code == 200 and exp.json()["checklistType"] == "h360Offer"

    # list_visits, unpin edit, request update, and ClickHouse cache read-after-write
    listed = client.get("/api/visits").json()
    assert any(item["id"] == vid and item["run"]["state"] == "done" for item in listed)
    # engineer edit established before signing must still be pinned after unsign
    assert v["edits"][radio["id"]]["locked"] is False
    assert client.delete(f"/api/visits/{vid}/items/{radio['id']}").status_code == 200
    assert radio["id"] not in client.get(f"/api/visits/{vid}").json()["edits"]

    from app import db
    db.cache_put("ch-test-key", {"v": 1}, stage="test", model="mock")
    assert db.cache_get("ch-test-key") == {"v": 1}
    db.cache_put("ch-test-key", {"v": 2}, stage="test", model="mock")
    assert db.cache_get("ch-test-key") == {"v": 2}
