"""Voice memos: form rules through the API (dry run) and parsing of the transcription response."""
import io
import json
import time
from types import SimpleNamespace as NS

from fastapi.testclient import TestClient
from PIL import Image

from app.config import ROOT
from app.main import app
from app.pipeline import voice

client = TestClient(app)


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), "gray").save(buf, "JPEG")
    return buf.getvalue()


def _create(files):
    data = {"checklistType": "h360Offer", "useExample": "true", "visitRef": "Voice test", "visitDate": "2026-11-29",
            "engineerName": "Eng Tester"}
    return client.post("/api/visits", data=data, files=files + [("photos", ("meter_cabinet.jpg", _jpeg(), "image/jpeg"))])


def test_voice_memo_becomes_a_transcript():
    r = _create([("voiceMemos", ("site visit.m4a", b"fake audio bytes", "audio/m4a"))])
    assert r.status_code == 200, r.text
    v = client.get(f"/api/visits/{r.json()['id']}").json()
    up = next(u for u in v["uploads"] if u["kind"] == "transcript")
    assert up["meta"]["source"] == "voice_memo" and up["meta"]["segments"] == 2
    tr = client.get(f"/api/visits/{v['id']}/transcripts/{up['id']}").json()
    assert tr["meetingName"] == "site visit (voice memo)"
    assert [s["speaker"] for s in tr["segments"]] == ["Speaker 1", "Speaker 2"]
    assert [s["index"] for s in tr["segments"]] == [0, 1]
    # the run uses it like any transcript
    end = time.time() + 30
    while time.time() < end:
        st = client.get(f"/api/visits/{v['id']}/status").json()
        if st["state"] in ("done", "error") and not st.get("running"):
            break
        time.sleep(0.2)
    assert st["state"] == "done", st
    out = client.get(f"/api/visits/{v['id']}").json()["output"]
    assert out["raw"]["transcripts"][0]["meetingName"] == "site visit (voice memo)"


def test_transcript_or_voice_memo_not_both():
    r = _create([("transcripts", ("t.json", (ROOT / "transcript-1.json").read_bytes(), "application/json")),
                 ("voiceMemos", ("memo.mp3", b"x", "audio/mpeg"))])
    assert r.status_code == 422 and "not both" in json.dumps(r.json())


def test_conversation_required_and_format_checked():
    assert "voice memo" in json.dumps(_create([]).json())
    r = _create([("voiceMemos", ("memo.txt", b"x", "text/plain"))])
    assert r.status_code == 422 and "not a supported voice memo" in json.dumps(r.json())


def _part(text, speaker=None, start=None, end=None, words=None):
    return NS(audio_transcription=NS(text=text, speaker_label=speaker, start_offset=start, end_offset=end, words=words))


def test_segments_from_response():
    resp = NS(text="", candidates=[NS(content=NS(parts=[
        _part("Good morning.", "spk:0", "0.500s", "1.400s"),
        _part("We look at the roof.", "spk:0", "1.600s", "3.000s"),   # same speaker, short gap: merged
        _part("It is from 1998.", "spk:1", "3.200s", "4.900s"),
        # real responses carry times only on the words
        _part("", "spk:0", None, None, [NS(word="Okay.", start_offset="6s", end_offset="6.400s")]),
    ]))])
    segs = voice._segments(resp)
    assert [(s["timeSeconds"], s["speaker"], s["text"]) for s in segs] == [
        (0.5, "Speaker 1", "Good morning. We look at the roof."),
        (3.2, "Speaker 2", "It is from 1998."),
        (6.0, "Speaker 1", "Okay."),
    ]


def test_segments_fall_back_to_plain_text():
    segs = voice._segments(NS(text="Just one block of text.", candidates=[NS(content=NS(parts=[NS(audio_transcription=None)]))]))
    assert segs[0]["text"] == "Just one block of text." and segs[0]["speaker"] == "Speaker 1"
