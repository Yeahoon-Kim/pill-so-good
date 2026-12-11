"""Photo input (extractor mocked: no network), item confirmation (confirm_item), 다른 제품이에요 (wrong_item)."""
import base64
import json
from pathlib import Path

import pytest

from agent import photo
from agent.match import compare_photo, find_product, match_drug, product_row
from agent.run import run_once
from agent.stub_model import RuleBasedChatModel
from agent.tools import open_kb

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "fixtures" / "images"
HONGSAM, ROYAL, WARF, WARF2, LEVO = "2015000215265", "2015000215226", "200502107", "200600456", "197400278"


@pytest.fixture(scope="module")
def kb():
    return open_kb()


@pytest.fixture
def fake_model(monkeypatch):
    calls = []

    def call(image_b64, mime, prompt):
        calls.append((len(image_b64), mime, prompt))
        if "약 봉투" in prompt:
            out = {"drugs": [{"drug_name": "쿠파린정5밀리그램(와파린나트륨)", "per_dose": "1정", "times_per_day": "1일 1회",
                              "timing": "저녁 식후", "days": "7일분"}], "date": "2026-12-09", "guidance": "복약지도: 정해진 시간에"}
        else:
            out = {"name": "홍삼정 에브리타임 마일드", "manufacturer": "(주)한국인삼공사", "report_no": None,
                   "ingredients": [{"name": "진세노사이드 Rg1, Rb1 및 Rg3의 합", "amount": 7.7, "unit": "mg"}]}
        return "```json\n" + json.dumps(out, ensure_ascii=False) + "\n```", {"input_tokens": 800, "output_tokens": 300}

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-key")
    monkeypatch.setattr(photo, "available", lambda: (True, ""))
    monkeypatch.setattr(photo, "call_model", call)
    return calls


def test_mock_images_exist_and_are_small():
    for name in ("mock_rx_bag_coumadin.png", "mock_label_hongsam_mild.png"):
        p = IMG / name
        assert p.exists() and p.stat().st_size < 200_000 and photo.media_type(p.read_bytes()) == "image/png"


def test_extract_medicine_and_supplement_keep_only_hash(fake_model):
    data = (IMG / "mock_rx_bag_coumadin.png").read_bytes()
    r = photo.extract(data, "C:/x/mock_rx_bag_coumadin.png", "medicine")
    assert r["text"].splitlines()[0] == "쿠파린정5밀리그램(와파린나트륨) 1정 1일 1회 저녁 식후 7일분"
    assert "복약지도: 복약지도" not in r["text"] and r["fields"]["drug_name"].startswith("쿠파린정5")
    assert r["image"]["filename"] == "mock_rx_bag_coumadin.png" and len(r["image"]["sha256"]) == 64
    assert "data" not in r["image"] and r["cost"] == pytest.approx(800 * 0.1e-6 + 300 * 0.5e-6)
    s = photo.extract((IMG / "mock_label_hongsam_mild.png").read_bytes(), "l.png", "supplement")
    assert s["text"].startswith("제품명: 홍삼정 에브리타임 마일드") and "성분: 진세노사이드 Rg1, Rb1 및 Rg3의 합 7.7 mg" in s["text"]
    back = photo.parse_supplement_text(s["text"])
    assert back["name"] == "홍삼정 에브리타임 마일드" and back["ingredients"][0]["amount"] == 7.7
    assert len(fake_model) == 2


def test_extract_refuses_bad_input_without_calling(fake_model):
    for data, kind in [(b"", "medicine"), (b"not an image", "medicine"), ((IMG / "mock_rx_bag_coumadin.png").read_bytes(), "x")]:
        with pytest.raises(photo.PhotoError):
            photo.extract(data, "a", kind)
    assert fake_model == []


def test_no_key_means_no_photo(monkeypatch):
    monkeypatch.setattr(photo, "available", lambda: (False, "사진 입력은 API 키가 있을 때만 됩니다"))
    monkeypatch.setattr(photo, "call_model", lambda *a: pytest.fail("no model call without a key"))
    with pytest.raises(photo.PhotoError, match="API 키"):
        photo.extract((IMG / "mock_rx_bag_coumadin.png").read_bytes(), "a.png", "medicine")


def test_compare_photo_flags_amounts_and_maker(kb):
    rec = product_row(kb, ROYAL)
    same = compare_photo("supplement", {"name": "에브리타임로얄", "manufacturer": "(주)한국인삼공사"}, rec)
    assert same == []
    diff = compare_photo("supplement", {"name": "에브리타임로얄", "manufacturer": "다른회사",
                                        "ingredients": [{"name": "진세노사이드 Rg1, Rb1 및 Rg3의 합", "amount": 7.7, "unit": "mg"}]}, rec)
    assert any("제조사" in m for m in diff) and any("7.7" in m for m in diff)


def test_match_drug_spelling_strength_and_exclude(kb):
    assert match_drug(kb, "쿠파린정5mg", "쿠파린정5mg 1정")["match"] == "exact"
    m = match_drug(kb, "쿠파린정3mg", "쿠파린정3mg 1정")
    assert m["match"] == "confirm" and {WARF, WARF2} <= {c["item_seq"] for c in m["candidates"]}
    f = match_drug(kb, "신지로이드정0.1mg", "신지로이드정0.1mg 1정")
    assert f["match"] == "confirm" and f["candidates"][0]["item_seq"] == LEVO
    w = match_drug(kb, "쿠파린정5밀리그램", "쿠파린정5밀리그램(와파린나트륨) 1정", (WARF,))
    assert w["match"] == "confirm" and WARF not in [c["item_seq"] for c in w["candidates"]] and WARF2 in [c["item_seq"] for c in w["candidates"]]


def test_not_in_list_message(kb):
    r = find_product(kb, "Zyntrax Velmora")
    assert r["match"] == "none" and "상자 뒷면" in r["why"][0]


def test_confirm_fixture_stub_replay(tmp_path):
    fx = json.loads((ROOT / "fixtures" / "scenario_confirm.json").read_text(encoding="utf-8"))
    rows = run_once(fx, RuleBasedChatModel(), tmp_path)
    assert len(rows) == 24
    bad = [r for r in rows if not r.get("pass")]
    assert not bad, [(r["event"], r.get("why")) for r in bad]


def _post(app, path, body):
    return app.post(path, body)


def test_web_photo_flow_and_confirm(tmp_path, fake_model):
    from agent.web.server import App
    app = App("stub", out_root=tmp_path)
    assert app.meta()["photo"]["available"]
    v = app.post("/api/live/start", {"track": "demo"})
    data = base64.b64encode((IMG / "mock_label_hongsam_mild.png").read_bytes()).decode()
    read = app.post("/api/live/photo", {"kind": "supplement", "filename": "mock_label_hongsam_mild.png",
                                        "data": "data:image/png;base64," + data})
    assert read["text"].startswith("제품명:") and "data" not in json.dumps(read["image"])
    v = app.post("/api/live/add_supplement", {"text": read["text"], "at": "2026-12-12T15:00",
                                               "photo": {"fields": read["fields"], "image": read["image"]}})
    st = v["steps"][-1]
    assert st["event"]["source"] == "photo" and st["event"]["image"]["sha256"] == read["image"]["sha256"]
    assert st["event"]["text"] == "홍삼정 에브리타임 마일드" and st["item"]["id"] == HONGSAM and st["item"]["how"] == "exact"
    assert "base64" not in json.dumps(v, ensure_ascii=False)
    assert not any(p.suffix in (".png", ".jpg") for p in tmp_path.rglob("*"))
    # ambiguous name: a confirm card with candidates, nothing recorded; the person picks
    if v.get("pending"):
        v = app.post("/api/live/decide", {"decisions": {"*": "reject"}})
    v = app.post("/api/live/add_supplement", {"text": "에브리타임", "at": "2026-12-12T16:00"})
    p = v["pending"]
    assert p and p["actions"][0]["tool"] == "confirm_item" and len(p["actions"][0]["candidates"]) == 5
    v = app.post("/api/live/decide", {"decisions": {"confirm_item": "approve"}, "choice": ROYAL})
    assert v["pending"] and {a["tool"] for a in v["pending"]["actions"]} >= {"add_supplement"}
    v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
    st = v["steps"][-1] if v["steps"][-1]["type"] != "user_decision" else next(
        s for s in reversed(v["steps"]) if s["type"] == "supplement_added")
    assert st["item"]["id"] == ROYAL and st["item"]["how"] == "user"
    assert ROYAL in [x["report_no"] for x in v["current_state"]["supplements"]]
    # 다른 제품이에요: reverts the add and asks again without the wrong product
    v = app.post("/api/live/wrong_item", {"target": st["id"]})
    assert v["pending"] and v["pending"]["actions"][0]["tool"] == "confirm_item"
    assert ROYAL not in [c["report_no"] for c in v["pending"]["actions"][0]["candidates"]]
    v = app.post("/api/live/decide", {"decisions": {"confirm_item": "reject"}, "choice": "none"})
    assert not v.get("pending") and next(s for s in v["steps"] if s["type"] == "wrong_item")["mark"] == "침묵"
    assert ROYAL not in json.dumps(v["current_state"], ensure_ascii=False)     # the wrong product's add was reverted


def test_wrong_item_refused_without_a_settled_item(tmp_path):
    from agent.web.server import ApiError, App
    app = App("stub", out_root=tmp_path)
    app.post("/api/live/start", {"track": "demo"})
    with pytest.raises(ApiError):
        app.post("/api/live/wrong_item", {"target": "nope"})


def test_vision_call_is_never_traced(monkeypatch):
    """LangSmith tracing on in .env must not upload the image: the call runs with tracing disabled."""
    import sys
    import types

    from langsmith.run_helpers import get_tracing_context
    seen = {}

    class FakeModel:
        def invoke(self, msgs):
            seen["enabled"] = get_tracing_context().get("enabled")
            return types.SimpleNamespace(text='{"drugs": []}', usage_metadata={})

    fake = types.ModuleType("langchain.chat_models")
    fake.init_chat_model = lambda *a, **k: FakeModel()
    monkeypatch.setitem(sys.modules, "langchain.chat_models", fake)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    photo.call_model("AAAA", "image/png", "x")
    assert seen["enabled"] is False


def test_web_medicine_photo_records_hash_and_drops_edited_name(tmp_path, fake_model):
    from agent.web.server import App
    app = App("stub", out_root=tmp_path)
    app.post("/api/live/start", {"track": "demo"})
    data = base64.b64encode((IMG / "mock_rx_bag_coumadin.png").read_bytes()).decode()
    read = app.post("/api/live/photo", {"kind": "medicine", "filename": "bag.png", "data": data})
    v = app.post("/api/live/prescription", {"text": read["text"], "at": "2026-12-09T18:40",
                                             "photo": {"fields": read["fields"], "image": read["image"]}})
    ev = v["steps"][-1]["event"]
    assert ev["source"] == "photo" and ev["photo_read"]["drug_name"].startswith("쿠파린정5") and len(ev["image"]["sha256"]) == 64
    assert "base64" not in json.dumps(v, ensure_ascii=False)
    if v.get("pending"):
        app.post("/api/live/decide", {"decisions": {"*": "reject"}})
    edited = read["text"].replace("쿠파린정5밀리그램", "쿠파린정2밀리그램")      # the person corrected the name
    v = app.post("/api/live/prescription", {"text": edited, "at": "2026-12-09T19:00",
                                             "photo": {"fields": read["fields"], "image": read["image"]}})
    assert "drug_name" not in v["steps"][-1]["event"]["photo_read"]
