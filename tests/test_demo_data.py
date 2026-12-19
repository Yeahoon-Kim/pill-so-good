"""Demo DB + check engine: the design scenarios (docs/design.md section 8) get the expected judgements.

Uses only data/demo.sqlite and agent/engine. Build the DB first if it is missing:
    uv run python scripts/build_demo_db.py <development repo>/data/kb.sqlite
"""
import pytest

from agent.engine.checker import check
from agent.engine.drugs import DEFAULT_DB, connect, find_drug
from agent.engine.profile import Profile
from agent.engine.routine import routine

# The persona's 4 supplements: 종합비타민, 오메가3, 칼슘+비타민 D, 철분 (report_no, servings per day)
PERSONA = [("200700170351428", 1.0), ("200600200081475", 1.0), ("200400200061000", 1.0), ("20172880193513", 1.0)]
LIFE = {"wake": "06:30", "breakfast": "07:00", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"}


@pytest.fixture(scope="module")
def db():
    assert DEFAULT_DB.exists(), "data/demo.sqlite missing: run scripts/build_demo_db.py"
    conn = connect()
    yield conn
    conn.close()


def first_drug(db, name, atc):
    """First permitted drug with this name and exact ATC code."""
    hits = [d for d in find_drug(db, name, 50) if d["atc"] == atc]
    assert hits, f"{name} ({atc}) not found"
    return hits[0]


def warnings_for(db, drug):
    profile = Profile(age=55, sex="F", medicines=[drug["item_seq"]])
    return check(db, profile, PERSONA)["warnings"]


def specific(warnings):
    """Warnings tied to the person's drug: not the generic 'consult when taking any medicine' label sentence
    (certainty 'general') and not supplement-only notes."""
    return [w for w in warnings if w["kind"] == "ingredient_medicine"
            or (w["kind"] == "label_medicine" and w.get("certainty") in ("exact", "class"))
            or (w["kind"] == "timing" and w.get("certainty") in ("exact", "class"))]


# --- drug lookup -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("query, atc, ingredient", [
    ("씬지로이드", "H03AA01", "레보티록신"),
    ("와파린", "B01AA03", "와파린"),
    ("쿠파린", "B01AA03", "와파린"),
    ("씨프로", "J01MA02", "시프로플록사신"),
    ("타이레놀", "N02BE01", "아세트아미노펜"),
])
def test_drug_lookup(db, query, atc, ingredient):
    hits = find_drug(db, query, 50)
    assert hits
    match = [d for d in hits if d["atc"] == atc]
    assert match, f"no {atc} among {[(d['name'], d['atc']) for d in hits]}"
    assert any(ingredient in i for i in match[0]["ingredients"])


def test_drug_table_is_complete(db):
    assert db.execute("select count(*) from drugs").fetchone()[0] == 42694


# --- scenarios ---------------------------------------------------------------------------------------------

def test_levothyroxine_spacing_iron_4h_and_calcium(db):
    w = warnings_for(db, first_drug(db, "씬지로이드", "H03AA01"))
    timing = {x["ingredient"]: x for x in w if x["kind"] == "timing" and x.get("certainty") == "exact"}
    assert timing["iron"]["hours"] == 4.0 and timing["iron"]["source"]
    assert "calcium" in timing and timing["calcium"]["source"]          # no hours in the source: consult
    cautions = {x["ingredient"] for x in w if x["kind"] == "ingredient_medicine"}
    assert {"iron", "calcium"} <= cautions


def test_warfarin_omega3_caution_has_source(db):
    for name in ("와파린", "쿠파린"):
        w = warnings_for(db, first_drug(db, name, "B01AA03"))
        omega = [x for x in w if x["kind"] == "ingredient_medicine" and x["ingredient"] == "epa_dha"]
        assert omega, name
        assert all(x["source"] for x in omega)
        assert any(x["source"] == "ODS_OMEGA3" for x in omega)


def test_ciprofloxacin_iron_spacing_6h(db):
    w = warnings_for(db, first_drug(db, "씨프로", "J01MA02"))
    iron = [x for x in w if x["kind"] == "timing" and x.get("ingredient") == "iron" and x.get("certainty") == "exact"]
    assert iron and iron[0]["hours"] == 6.0 and iron[0]["source"] == "MEDLINEPLUS_CIPRO"


def test_acetaminophen_has_no_drug_related_caution(db):
    w = warnings_for(db, first_drug(db, "타이레놀", "N02BE01"))
    assert specific(w) == []
    assert not [x for x in w if x["level"] in ("critical", "warn")]


def test_routine_places_iron_and_calcium_away_from_levothyroxine(db):
    drug = first_drug(db, "씬지로이드", "H03AA01")
    seq = drug["item_seq"]
    r = routine(db, Profile(age=55, sex="F", medicines=[seq]), PERSONA, LIFE, {seq: ["07:00"]})
    assert r["violations"] == []
    assert {c["source"] for c in r["rules"]} >= {"ODS_FE", "ODS_SCOOP2011", "MEDLINEPLUS_IRON"}
    at = {i["report_no"]: [t["time"] for t in i["times"]] for i in r["items"]}
    hour = lambda t: int(t[:2]) * 60 + int(t[3:])
    for report_no in ("20172880193513", "200400200061000"):          # iron, calcium
        assert min(abs(hour(t) - hour("07:00")) for t in at[report_no]) >= 240


# --- sources ----------------------------------------------------------------------------------------------

def test_every_returned_caution_has_existing_source(db):
    ids = {i for (i,) in db.execute("select id from sources")}
    for query, atc in (("씬지로이드", "H03AA01"), ("와파린", "B01AA03"), ("씨프로", "J01MA02"), ("타이레놀", "N02BE01")):
        for w in warnings_for(db, first_drug(db, query, atc)):
            if w["kind"] in ("ingredient_medicine", "label_medicine", "timing"):
                assert w["source"] in ids, (query, w["title"], w["source"])
            for also in w.get("also", []):
                assert also["source"] in ids


def test_no_dangling_source_ids_in_tables(db):
    ids = {i for (i,) in db.execute("select id from sources")}
    for table, column in (("cautions", "source"), ("timing_rules", "source"), ("upper_limits", "source"),
                          ("atc_names", "source"), ("drug_classes", "source"), ("source_materials", "source")):
        used = {s for (s,) in db.execute(f"select distinct {column} from {table} where {column} is not null and {column} != ''")}
        assert used <= ids, (table, sorted(used - ids))


# --- demo products ---------------------------------------------------------------------------------------

def test_persona_products_are_complete(db):
    expected = {"200700170351428": {"vitamin_d", "zinc"}, "200600200081475": {"epa_dha"},
                "200400200061000": {"calcium", "vitamin_d"}, "20172880193513": {"iron"}}
    for report_no, ingredients in expected.items():
        rows = db.execute("select ingredient_id, amount_per_day, unit from product_ingredients where report_no = ?",
                          (report_no,)).fetchall()
        assert ingredients <= {r[0] for r in rows}
        assert all(r[0] and r[1] is not None and r[2] for r in rows), "unclean ingredient row"
        assert not db.execute("select 1 from product_unread where report_no = ?", (report_no,)).fetchone()
    slots = {s for (s,) in db.execute("select distinct slot from demo_products where role = 'persona'")}
    assert slots == {"종합비타민", "오메가3", "칼슘+비타민 D", "철분"}


def test_db_is_small(db):
    # 2026-12-11: the whole supplement catalog (46,105 products) is in; budget raised from 25 MB to 40 MB (GitHub-safe)
    # 2026-12-20: DUR 병용금기 pairs are in; 40 -> 50 MB (GitHub warns at 50 MB)
    assert DEFAULT_DB.stat().st_size <= 50 * 1024 * 1024
