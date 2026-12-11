"""Core decisions #238/#239 (core 7498067) on the demo DB: what may happen above an upper limit (overdose_effects) and
functional ingredients at an amount a foreign body assessed (functional_limits). Info only: the agent's warning policy
does not change. Runs on data/demo.sqlite, so a missing table fails here instead of passing silently."""
from agent.engine.checker import check
from agent.engine.profile import Profile
from agent.tools import review_supp

from tests.test_supplement_added import CALMAG, ctx, kb  # noqa: F401  (pytest fixtures)

PERSONA = ["200700170351428", "200600200081475", "200400200061000", "20172880193513"]
IRON_LIQUID = "200700170351271"      # 더팜 액상 철분, iron 15 mg: persona 35 + 15 = 50 mg > 45 mg upper limit
RED_YEAST = "200400150831016"        # 보령 당헬프, monacolin K 4 mg/day (threshold 3 mg)
FISH_OIL = "200400200061175"         # Fish Oil 1000MG Soft Gel, EPA+DHA 2,250 mg/day


def test_tables_and_sources(kb):
    assert kb.execute("select count(*) from overdose_effects").fetchone()[0] == 15
    assert {r[0] for r in kb.execute("select ingredient from functional_limits")} == {"monacolin_k", "epa_dha"}
    ids = {r[0] for r in kb.execute("select id from sources")}
    used = {r[0] for r in kb.execute("select source from overdose_effects union select source from functional_limits")}
    for (detail,) in kb.execute("select detail_source from functional_limits"):
        used |= set(detail.split("|"))
    assert used <= ids


def test_engine_over_effect_only_when_over(kb):
    p = Profile(age=55, sex="F")
    over = check(kb, p, [(n, 1.0) for n in PERSONA[:3]] + [("20172880193513", 2.0)])
    iron = next(e for e in over["ingredients"] if e["ingredient"] == "iron")
    assert iron["limit"]["status"] == "over"
    assert iron["over_effect"]["source"] == "EFSA_FE2024" and iron["over_effect"]["text"]
    within = check(kb, p, [(n, 1.0) for n in PERSONA])
    assert not any(e.get("over_effect") for e in within["ingredients"])


def test_engine_functional_limit_notes(kb):
    p = Profile(age=55, sex="F")
    for extra, servings, ing in ((RED_YEAST, 1.0, "monacolin_k"), (FISH_OIL, 2.0, "epa_dha")):
        out = check(kb, p, [(n, 1.0) for n in PERSONA] + [(extra, servings)])
        notes = [w for w in out["warnings"] if w["kind"] == "functional_limit"]
        assert [w["ingredient"] for w in notes] == [ing]
        assert notes[0]["level"] == "note" and notes[0]["details"]
    base = check(kb, p, [(n, 1.0) for n in PERSONA])
    assert not any(w["kind"] == "functional_limit" for w in base["warnings"])


def test_review_supplement_carries_info_not_warning(ctx):  # noqa: F811
    out = review_supp(ctx, "", IRON_LIQUID)
    iron = next(t for t in out["totals"] if t["ingredient"] == "iron")
    assert iron["limit"]["status"] == "over" and iron["over_effect"]["source"] == "EFSA_FE2024"
    assert "functional_notes" not in out
    assert out["conflicts"]["consult_warning"] is False      # policy unchanged: info, not a consult warning


def test_review_supplement_functional_notes(ctx):  # noqa: F811
    out = review_supp(ctx, "", RED_YEAST)
    notes = out["functional_notes"]
    assert [n["ingredient"] for n in notes] == ["monacolin_k"]
    assert notes[0]["source"] == "EFSA_MONACOLIN2018" and {d["source"] for d in notes[0]["details"]} == {"NCCIH_RYR", "MFDS_I2710"}


def test_review_supplement_shape_unchanged_without_info(ctx):  # noqa: F811
    out = review_supp(ctx, "", CALMAG)
    assert "functional_notes" not in out and not any("over_effect" in t for t in out["totals"])
