"""Check that data/demo.sqlite + agent/engine give the same answers as the full engine on the full kb.sqlite.

    uv run python scripts/compare_with_full_kb.py <path to the development repo with the full DB>

Runs the persona's 4 supplements against the 4 scenario drugs (levothyroxine, warfarin, ciprofloxacin,
acetaminophen) through `check()` and `routine()` on both databases and compares the results as JSON.
Reads the other repo's code and data; changes nothing there. Not a test (the tests must not need the source).
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PERSONA = [("200700170351428", 1.0), ("200600200081475", 1.0), ("200400200061000", 1.0), ("20172880193513", 1.0)]
LIFE = {"wake": "06:30", "breakfast": "07:00", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"}
DRUGS = {"씬지로이드": ("197400278", "07:00"), "쿠파린": ("200502107", "07:00"), "씨프로": ("201905731", "07:30"),
         "타이레놀": ("202106092", "07:00")}
# Cases that reach the core's overdose additions (decisions #238, #239, core 7498067): iron over its upper limit
# (persona iron at 2 servings -> over_effect), a red yeast rice product with monacolin K 4 mg (functional_limit note)
# and a 2,250 mg EPA+DHA fish oil at 2 servings on top of the persona's omega-3 (>= 5 g, functional_limit note).
EXTRA = {"철분 2회분(상한 초과)": PERSONA[:3] + [("20172880193513", 2.0)],
         "홍국 모나콜린 K 4 mg": PERSONA + [("200400150831016", 1.0)],
         "EPA+DHA 5 g 이상": PERSONA + [("200400200061175", 2.0)]}


def main(source_repo: Path) -> int:
    sys.path.insert(0, str(source_repo / "src"))
    from supplement_checker.engine import checker as src_checker, routine as src_routine
    from supplement_checker.engine.profile import Profile as SrcProfile
    from agent.engine import checker, routine
    from agent.engine.drugs import connect, find_drug
    from agent.engine.profile import Profile

    full = sqlite3.connect(f"file:{(source_repo / 'data' / 'kb.sqlite').as_posix()}?mode=ro", uri=True)
    demo = connect()
    bad = 0
    for query, (item_seq, time) in DRUGS.items():
        hit = [d["item_seq"] for d in find_drug(demo, query, 15)]
        # same lookup SQL as the original app (web/app.py drugs())
        src_hit = [r[0] for r in full.execute("select item_seq from drugs where name like ? and status = '정상' "
                                              "order by length(name) limit 15", (f"%{query}%",))]
        same_lookup = set(hit) == set(src_hit)
        a = src_checker.check(full, SrcProfile(age=55, sex="F", medicines=[item_seq]), PERSONA)
        b = checker.check(demo, Profile(age=55, sex="F", medicines=[item_seq]), PERSONA)
        ra = src_routine.routine(full, SrcProfile(age=55, sex="F", medicines=[item_seq]), PERSONA, LIFE, {item_seq: [time]})
        rb = routine.routine(demo, Profile(age=55, sex="F", medicines=[item_seq]), PERSONA, LIFE, {item_seq: [time]})
        same_check = json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)
        same_routine = json.dumps(ra, sort_keys=True, ensure_ascii=False) == json.dumps(rb, sort_keys=True, ensure_ascii=False)
        print(f"{query}: lookup same={same_lookup} ({len(hit)} hits)  check same={same_check} "
              f"({len(a['warnings'])} warnings)  routine same={same_routine}")
        if not (same_lookup and same_check and same_routine):
            bad += 1
            for w in a["warnings"]:
                if w not in b["warnings"]:
                    print("  only in full:", w["level"], w["kind"], w["title"])
            for w in b["warnings"]:
                if w not in a["warnings"]:
                    print("  only in demo:", w["level"], w["kind"], w["title"])
    for label, products in EXTRA.items():
        a = src_checker.check(full, SrcProfile(age=55, sex="F", medicines=[]), products)
        b = checker.check(demo, Profile(age=55, sex="F", medicines=[]), products)
        same = json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)
        effects = [e["ingredient"] for e in b["ingredients"] if e.get("over_effect")]
        notes = [w["ingredient"] for w in b["warnings"] if w["kind"] == "functional_limit"]
        print(f"{label}: check same={same}  over_effect={effects}  functional_limit={notes}")
        if not same or not (effects or notes):
            bad += 1
    print("IDENTICAL" if not bad else f"{bad} case(s) differ")
    return bad


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
