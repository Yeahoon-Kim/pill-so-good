"""Build data/demo.sqlite, a small slice of our full knowledge base (kb.sqlite).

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
    (recalls), so the engine runs unchanged
  * DUR rules of the kind 병용금기 (medicines that must not be used together) and which medicines they cover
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
    # core decisions #238/#239 (core 7498067): what may happen above an upper limit, and functional ingredients whose
    # total reaches an amount a foreign body assessed (red yeast rice monacolin K, EPA+DHA)
    "overdose_effects", "functional_limits",
]
# Schema only (the engine queries them; the demo carries no rows).
EMPTY_TABLES = ["recalls"]
# MFDS DUR: only the pairs that must not be used together (병용금기, 2026-12-20). Age, pregnancy and elderly rules stay out.
DUR_TABLES = ["drug_dur", "dur_rules"]
DUR_KIND = "병용금기"
# Rows kept only for the chosen products.
# Only the alcohol sentence of the e-yak leaflet is read by the engine; the rest of the row is dropped.
EASY_DRUG_SQL = ("insert into main.easy_drug (item_seq, name, alcohol_note) select item_seq, name, alcohol_note "
                 "from src.easy_drug where coalesce(alcohol_note, '') != '' order by rowid")
PRODUCT_TABLES = ["products", "product_ingredients", "product_forms", "product_unread", "product_allergens",
                  "product_attributes"]
# The whole supplement catalog (all registered products, 2026-12-11) so a product the person types or photographs can
# be found and checked: every product row with its search columns and the columns the engine reads for amounts and
# spacing, all ingredient / form / unread rows, and the label cautions tied to a drug class. Long label texts
# (functions, spec, warnings, packaging, other / capsule materials) and allergen / sugar rows stay only for the demo
# products (the persona names no allergy or blood-sugar condition); this keeps the file small enough for GitHub.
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
    wanted = set(FULL_TABLES + EMPTY_TABLES + DUR_TABLES + PRODUCT_TABLES + ["cautions", "easy_drug"])
    for kind, name, table, sql in schema:
        if table in wanted and name != "pi_ingredient":   # nothing queries product rows by ingredient
            db.execute(sql)
    nos = [p[0] for p in PRODUCTS]
    marks = ",".join("?" * len(nos))
    missing = [n for n in nos if not db.execute("select 1 from src.products where report_no = ?", (n,)).fetchone()]
    if missing:
        raise SystemExit(f"products not in source: {missing}")

    for table in FULL_TABLES:
        db.execute(f"insert into main.{table} select * from src.{table} order by rowid")
    db.execute(EASY_DRUG_SQL)
    db.execute("insert into main.dur_rules select * from src.dur_rules where kind = ? order by rule_id", (DUR_KIND,))
    db.execute("insert into main.drug_dur select d.* from src.drug_dur d join src.dur_rules r on r.rule_id = d.rule_id "
               "where r.kind = ? order by d.item_seq, d.rule_id, d.side", (DUR_KIND,))
    for table in PRODUCT_TABLES:
        db.execute(f"insert into main.{table} select * from src.{table} where report_no in ({marks}) order by rowid", nos)
    db.execute(f"insert into main.cautions select * from src.cautions where report_no is null or report_no in ({marks}) "
               "order by rowid", nos)
    # catalog: every other product, slim. Repeated texts (label directions, ingredient names, label sentences) are
    # stored once; `products`, `product_ingredients` and `cautions` become views over the demo rows (all columns) and the
    # catalog rows, so the engine reads them unchanged.
    q = f"where report_no not in ({marks})"
    db.execute("create table intake_texts (id integer primary key, text text unique)")
    db.execute(f"insert into intake_texts (text) select distinct intake_text from src.products {q} "
               "and intake_text is not null order by intake_text", nos)
    db.execute("create table catalog_products (report_no text primary key, name text, manufacturer text, "
               "intake_id integer references intake_texts(id), daily_units real, per_day_factor real, per_day_method text) "
               "without rowid")
    db.execute(f"insert into catalog_products select p.report_no, p.name, p.manufacturer, t.id, p.daily_units, "
               f"p.per_day_factor, p.per_day_method from src.products p left join intake_texts t on t.text = p.intake_text "
               f"where p.report_no not in ({marks}) order by p.rowid", nos)
    db.execute("create table ingredient_names (id integer primary key, raw_name text unique)")
    db.execute(f"insert into ingredient_names (raw_name) select distinct raw_name from src.product_ingredients {q} "
               "and raw_name is not null order by raw_name", nos)
    db.execute("create table catalog_ingredients (report_no text, position integer, ingredient_id text, "
               "name_id integer references ingredient_names(id), unit text, amount_per_day real, "
               "primary key (report_no, position)) without rowid")
    db.execute(f"insert into catalog_ingredients select i.report_no, i.position, i.ingredient_id, n.id, i.unit, "
               f"i.amount_per_day from src.product_ingredients i left join ingredient_names n on n.raw_name = i.raw_name "
               f"where i.report_no not in ({marks}) order by i.rowid", nos)
    for table in ("product_forms", "product_unread"):
        db.execute(f"insert into main.{table} select * from src.{table} {q} order by rowid", nos)
    # Label cautions tied to a drug class (the general '의약품 복용 시 상담' sentence and allergy / condition sentences
    # stay only for the demo products).
    db.execute("create table label_quotes (id integer primary key, quote text unique)")
    db.execute(f"insert into label_quotes (quote) select distinct quote from src.cautions where origin = 'official_warning' "
               f"and report_no not in ({marks}) and atc_prefix is not null and atc_prefix != '*' order by quote", nos)
    db.execute("create table label_cautions (report_no text, seq integer, atc_prefix text, class_ko text, source text, "
               "quote_id integer references label_quotes(id), level text, primary key (report_no, seq)) without rowid")
    db.execute(f"insert into label_cautions select c.report_no, c.rowid, c.atc_prefix, c.class_ko, c.source, q.id, c.level "
               f"from src.cautions c join label_quotes q on q.quote = c.quote where c.origin = 'official_warning' and "
               f"c.report_no not in ({marks}) and c.atc_prefix is not null and c.atc_prefix != '*' order by c.rowid", nos)
    db.execute("alter table products rename to demo_product_rows")
    db.execute("create view products as select * from demo_product_rows union all select c.report_no, c.name, "
               "replace(c.name, ' ', ''), c.manufacturer, null, null, null, t.text, c.daily_units, c.per_day_factor, "
               "c.per_day_method, null, null, null, null, null, null, null, null, null from catalog_products c "
               "left join intake_texts t on t.id = c.intake_id")
    db.execute("alter table product_ingredients rename to demo_ingredient_rows")
    db.execute("create view product_ingredients as select * from demo_ingredient_rows union all select c.report_no, "
               "c.position, c.ingredient_id, n.raw_name, null, c.unit, null, null, null, c.amount_per_day from "
               "catalog_ingredients c left join ingredient_names n on n.id = c.name_id")
    db.execute("alter table cautions rename to caution_rows")
    db.execute("create view cautions as select origin, ingredient_id, report_no, atc_prefix, class_ko, condition, "
               "effect_ko, advice_ko, evidence, source, quote, level from caution_rows union all "
               "select 'official_warning', null, l.report_no, l.atc_prefix, l.class_ko, null, null, null, null, l.source, "
               "q.quote, l.level from label_cautions l join label_quotes q on q.id = l.quote_id")

    # Which products are the persona's, and what role they play. New table, not in the source.
    db.execute("create table demo_products (report_no text primary key, "
               "slot text, role text)")
    db.executemany("insert into demo_products values (?, ?, ?)", PRODUCTS)
    db.commit()
    db.execute("detach database src")
    db.execute("vacuum")
    db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path, help="path to the full kb.sqlite")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "demo.sqlite")
    args = ap.parse_args()
    tmp = args.out.with_suffix(".building")
    build(args.source, tmp)
    try:
        tmp.replace(args.out)
    except PermissionError:      # Windows: the file is open (a running web screen); copy the pages in through SQLite
        src, dst = sqlite3.connect(tmp), sqlite3.connect(args.out)
        src.backup(dst)
        src.close(), dst.close()
        tmp.unlink()
    size = args.out.stat().st_size
    print(f"wrote {args.out} ({size / 1e6:.1f} MB)")
