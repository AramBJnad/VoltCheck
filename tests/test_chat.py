"""Chat panel: search index, chat endpoint (dry run), citation checking, Gradium speech-to-text."""
import dataclasses
import io
import json
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import db
from app.config import ROOT
from app.main import app
from app.pipeline import chat, gradium, index

client = TestClient(app)


def _jpeg(color="gray") -> bytes:  # different colours: identical photos are skipped as duplicates
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def visit_id():
    data = {"checklistType": "h360Offer", "useExample": "true", "visitRef": "Chat test", "visitDate": "2026-11-29",
            "engineerName": "Eng Tester"}
    files = [("transcripts", ("transcript-1.json", (ROOT / "transcript-1.json").read_bytes(), "application/json")),
             ("photos", ("13_meter_cabinet_old.jpg", _jpeg(), "image/jpeg")),
             ("photos", ("roof_corrugated_fibre_cement.jpg", _jpeg("white"), "image/jpeg"))]
    vid = client.post("/api/visits", data=data, files=files).json()["id"]
    end = time.time() + 30
    while time.time() < end:
        st = client.get(f"/api/visits/{vid}/status").json()
        if st["state"] in ("done", "error") and not st.get("running"):
            break
        time.sleep(0.2)
    assert st["state"] == "done"
    return vid


def test_run_writes_the_search_index(visit_id):
    assert visit_id in db.index_visit_runs()
    for kind in ("visit", "segment", "item", "flag", "photo", "transcript"):
        assert db.index_search([], visit_id=visit_id, kinds=[kind], limit=1), kind
    # transcript lines are searchable by their words
    hits = db.index_search(["Frankfurter"], visit_id=visit_id, kinds=["transcript"], limit=5) or \
        db.index_search(["roof"], visit_id=visit_id, kinds=["transcript"], limit=5)
    assert hits and hits[0]["extra"]["sourceId"]
    flags = db.index_search(["asbestos"], visit_id=visit_id, kinds=["flag"])
    assert flags and flags[0]["ref_id"] == "asbestos"


def test_reindex_replaces_the_previous_generation(visit_id):
    before = len(db.index_search([], visit_id=visit_id, kinds=["item"], limit=100))
    assert index.index_visit(visit_id)
    assert len(db.index_search([], visit_id=visit_id, kinds=["item"], limit=100)) == before  # no duplicates


def test_chat_answers_with_checked_sources_and_keeps_history(visit_id):
    r = client.post(f"/api/visits/{visit_id}/chat", json={"question": "asbestos"})
    events = [json.loads(line) for line in r.text.splitlines() if line.strip()]
    ans = events[-1]
    assert ans["type"] == "answer" and ans["sources"]
    assert all(f"[{s['marker']}]" in ans["text"] for s in ans["sources"])
    h = client.get(f"/api/visits/{visit_id}/chat").json()
    assert [m["role"] for m in h["messages"]][-2:] == ["user", "assistant"]
    assert client.delete(f"/api/visits/{visit_id}/chat").json()["cleared"]
    assert client.get(f"/api/visits/{visit_id}/chat").json()["messages"] == []


def test_unknown_citations_are_removed():
    ctx = chat._Ctx("v1")
    ctx.see({"visit_id": "v1", "kind": "item", "ref_id": "i1", "title": "Seg > Tile type", "status": "filled", "text": "", "extra": {}})
    ctx.see({"visit_id": "v2", "kind": "flag", "ref_id": "asbestos", "title": "Possible asbestos", "status": "high", "text": "", "extra": {}})
    text, sources = chat._clean_answer("Tile is set [item:i1] and made up [item:nope]. Other visit [flag:v2/asbestos] [visit:v2].", ctx)
    assert "[item:nope]" not in text and [s["marker"] for s in sources] == ["item:i1", "flag:v2/asbestos", "visit:v2"]


def test_gradium_parse_and_errors(monkeypatch):
    nd = "\n".join(json.dumps(m) for m in [{"type": "ready"}, {"type": "text", "text": "which", "start_s": 0.0},
                                            {"type": "end_text", "stop_s": 0.3}, {"type": "text", "text": "photos?", "start_s": 0.4}])
    assert gradium.parse(nd) == "Which photos?"
    with pytest.raises(gradium.SpeechError):
        gradium.parse(json.dumps({"type": "error", "message": "bad audio"}))

    class Resp:
        status_code, text = 200, nd
    sent = {}

    def fake_post(url, content, timeout, params, headers):
        sent.update(url=url, params=params, headers=headers)
        return Resp()
    monkeypatch.setattr(gradium.httpx, "post", fake_post)
    monkeypatch.setattr(gradium, "settings", dataclasses.replace(gradium.settings, gradium_api_key="test-key"))
    r = client.post("/api/chat/transcribe", files={"audio": ("q.wav", b"RIFF....WAVEfmt ", "audio/wav")}, data={"language": "de"})
    assert r.status_code == 200 and r.json()["text"] == "Which photos?"
    assert json.loads(sent["params"]["json_config"]) == {"language": "de"} and sent["headers"]["x-api-key"] == "test-key"
    bad = client.post("/api/chat/transcribe", files={"audio": ("q.webm", b"\x1aE\xdf\xa3", "audio/webm")})
    assert bad.status_code == 422 and "WAV" in bad.text


def test_speech_text_drops_markers_markdown_and_emojis():
    t = gradium.speech_text("### Answer\nThe cabinet is a **conflict** [item:574ca985] 🏠:\n* *\"No, that one stays\"* [t:src:9]\n---\nSee `meter_cabinet`.")
    assert t == 'Answer\nThe cabinet is a conflict:\n"No, that one stays"\nSee meter cabinet.'


def test_long_answers_are_split_at_sentences():
    text = " ".join(f"Sentence number {i} is about the roof." for i in range(60))
    parts = gradium.chunks(text, 300)
    assert len(parts) > 1 and all(len(p) <= 300 for p in parts)
    assert " ".join(parts) == text and all(p.endswith(".") for p in parts)
    assert all(len(p) <= 50 for p in gradium.chunks("word " * 40, 50))  # one huge sentence: split at spaces
    sp = gradium.speech_parts(text)
    assert len(sp[0]) <= gradium.FIRST_PART_CHARS and " ".join(sp) == text  # short first part, nothing lost


def test_answer_is_read_aloud_part_by_part(visit_id, monkeypatch, tmp_path):
    calls = []

    class Resp:
        status_code, headers = 200, {"content-type": "audio/pcm"}
        content, text = b"\x01\x00" * 2400, ""

    def fake_post(url, timeout, json, headers):
        calls.append(json)
        return Resp()
    monkeypatch.setattr(gradium.httpx, "post", fake_post)
    monkeypatch.setattr(gradium, "settings", dataclasses.replace(gradium.settings, gradium_api_key="k", data_dir=tmp_path))
    long_answer = "The meter cabinet is fine [item:x]. " + " ".join(f"Point {i} about the visit." for i in range(30))
    msg = db.chat_add(visit_id, "assistant", long_answer)
    n = client.get(f"/api/visits/{visit_id}/chat/{msg['id']}/speech").json()["parts"]
    assert n >= 2
    r = client.get(f"/api/visits/{visit_id}/chat/{msg['id']}/speech/0?lang=de")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
    assert calls[0]["voice_id"] == gradium.VOICES["de"] and "[item:" not in calls[0]["text"] and calls[0]["only_audio"]
    client.get(f"/api/visits/{visit_id}/chat/{msg['id']}/speech/0?lang=de")
    assert len(calls) == 1                                    # replay comes from the cache
    assert client.get(f"/api/visits/{visit_id}/chat/{msg['id']}/speech/{n}").status_code == 404
    user_msg = db.chat_add(visit_id, "user", "a question")
    assert client.get(f"/api/visits/{visit_id}/chat/{user_msg['id']}/speech").status_code == 404  # only answers
