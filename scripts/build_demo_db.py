"""Build data/demo.sqlite, a small slice of the supplement-partner knowledge base (kb.sqlite).

    uv run python scripts/build_demo_db.py <path to kb.sqlite> [--out data/demo.sqlite]

The source file is only read (opened with mode=ro). The output is rebuilt from scratch every run and is
deterministic: the same kb.sqlite gives the same demo.sqlite.

What goes in:
  * every small rule / reference table the engine reads (interactions live in `cautions`, spacing rules in
    `timing_rules`, plus upper limits, units, ingredients, drug classes, ATC names, sources ...), copied whole
  * `drugs` + `drug_ingredients` in full (the result is far below the 25 MB budget)
  * a handful of real products (the persona's 4 supplements and a few alternatives) with their ingredient rows,
    forms, label warnings and allergen / attribute rows
  * empty tables with the source schema where the engine code queries them but the demo has no data
    (recalls, DUR rules), so the vendored engine runs unchanged
  * `easy_drug` (e-yak leaflets) keeps only item_seq, name and the alcohol sentence the engine reads; the long
    leaflet text columns are left NULL
"""
import argparse
import sqlite3
from pathlib import Path

# Persona supplements first (종합비타민, 오메가3, 칼슘+비타민 D, 철분), then alternatives for each, then products the
# person can add during the story (role "addable").
PRODUCTS = [
    ("200700170351428", "종합비타민", "persona"),   # 뉴라이프 뉴트리션 종합비타민16
    ("200600200081475", "오메가3", "persona"),                                      # GC녹십자웰빙 초임계 알티지 오메가3
    ("200400200061000", "칼슘+비타민 D", "persona"),                                # Calcium 600mg (탄산칼슘 + D3)
    ("20172880193513", "철분", "persona"),                                          # 대원헬스 철분35
    ("20230029284221", "종합비타민", "alternative"),                                # 88루틴 종합비타민
    ("200600200032447", "종합비타민", "alternative"),                               # 락티브 멀티케어 종합비타민 미네랄
    ("20140020012234", "오메가3", "alternative"),                                   # Vitahalo Plus 알티지오메가3
    ("2018000391580", "오메가3", "alternative"),                                    # RTG오메가-3
    ("2012001507923", "칼슘+비타민 D", "alternative"),                              # 닥터스뷰 칼슘 플러스
    ("20210016229117", "칼슘+비타민 D", "alternative"),                             # 닥터스드림 액상 칼슘 500
    ("202500287596", "칼슘+비타민 D", "alternative"),                               # 3중케어 칼슘마그네슘비타민D
    ("20190009483948", "철분", "alternative"),                                      # 건기남의 액티브 철분 수용성 헴철
    ("200700170351271", "철분", "alternative"),                                     # 더팜 액상 철분
    # Products the person may add later (supplement_added): a calcium-magnesium tablet (spacing from levothyroxine
    # and iron, overlaps calcium / vitamin D / zinc / manganese) and two red ginseng products (ginsenosides:
    # anticoagulant cautions MFDS_HID_DRUG / MFDS_I2710 and the label's own warning).
    ("200400150831812", "칼슘마그네슘", "addable"),                                 # 뼈 건강엔 칼슘마그네슘
    ("2015000215265", "홍삼", "addable"),                                           # 홍삼정에브리타임마일드 (한국인삼공사)
    ("2015000215226", "홍삼", "addable"),                                           # 에브리타임로얄 (한국인삼공사)
]

# Copied whole.
FULL_TABLES = [
    "sources", "build_info", "ingredients", "ingredient_aliases", "ingredient_forms", "unit_conversions",
    "upper_limits", "intake_reference", "timing_rules", "atc_names", "drug_classes", "user_medicine_classes",
    "user_conditions", "user_allergy_options", "conditions", "condition_evidence", "source_materials",
    "drugs", "drug_ingredients",
]
# Schema only (the engine queries them; the demo carries no rows).
EMPTY_TABLES = ["recalls", "drug_dur", "dur_rules"]
# Rows kept only for the chosen products.
# Only the alcohol sentence of the e-yak leaflet is read by the engine; the rest of the row is dropped.
EASY_DRUG_SQL = ("insert into main.easy_drug (item_seq, name, alcohol_note) select item_seq, name, alcohol_note "
                 "from src.easy_drug where coalesce(alcohol_note, '') != '' order by rowid")
PRODUCT_TABLES = ["products", "product_ingredients", "product_forms", "product_unread", "product_allergens",
                  "product_attributes"]
# `cautions` also holds the curated ingredient-drug rows (report_no is NULL); keep those plus the chosen products'.


def build(source: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    # ATTACH needs a URI-enabled connection to honour mode=ro.
    db = sqlite3.connect(f"file:{out.resolve().as_posix()}", uri=True)
    db.execute("attach database ? as src", (f"file:{source.resolve().as_posix()}?mode=ro",))
    schema = db.execute("select type, name, tbl_name, sql from src.sqlite_master where sql is not null "
                        "order by case type when 'table' then 0 else 1 end, rowid").fetchall()
    wanted = set(FULL_TABLES + EMPTY_TABLES + PRODUCT_TABLES + ["cautions", "easy_drug"])
    for kind, name, table, sql in schema:
        if table in wanted:
            db.execute(sql)
    nos = [p[0] for p in PRODUCTS]
    marks = ",".join("?" * len(nos))
    missing = [n for n in nos if not db.execute("select 1 from src.products where report_no = ?", (n,)).fetchone()]
    if missing:
        raise SystemExit(f"products not in source: {missing}")

    for table in FULL_TABLES:
        db.execute(f"insert into main.{table} select * from src.{table} order by rowid")
    db.execute(EASY_DRUG_SQL)
    for table in PRODUCT_TABLES:
        db.execute(f"insert into main.{table} select * from src.{table} where report_no in ({marks}) order by rowid", nos)
    db.execute(f"insert into main.cautions select * from src.cautions where report_no is null or report_no in ({marks}) "
               "order by rowid", nos)

    # Which products are the persona's, and what role they play. New table, not in the source.
    db.execute("create table demo_products (report_no text primary key references products(report_no), "
               "slot text, role text)")
    db.executemany("insert into demo_products values (?, ?, ?)", PRODUCTS)
    db.commit()
    db.execute("detach database src")
    db.execute("vacuum")
    db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path, help="path to the supplement-partner data/kb.sqlite")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "demo.sqlite")
    args = ap.parse_args()
    build(args.source, args.out)
    size = args.out.stat().st_size
    print(f"wrote {args.out} ({size / 1e6:.1f} MB)")
