# Copied unchanged from supplement-partner (same author, MIT license).
# Source: 2026-10_supplements-info/src/supplement_checker/engine/alerts.py
# Commit: 7498067bc71409d480a20183e994497384059653
"""Warnings for one person and a list of products: recalls, allergens, official label warnings, supplement-medicine
cautions, spacing, conditions, and the safe-use rules of the person's own medicines.

Every warning carries its source and, where one exists, the official sentence it came from. Nothing here says a
combination is safe: an empty result means "no note in our data".
"""
import re
import sqlite3

from .intake import _rules, convert
from .memo import memo
from .profile import Profile

RANK = {"critical": 0, "warn": 1, "note": 2, "info": 3}
NO_ATC = {None, "", "None"}
AGE_RULE = re.compile(r"(\d+)\s*세\s*(미만|이하)")
GENERIC_PRODUCT_WARNING = "의약품 일반"
# Ingredient-medicine cautions that official sources tie to high doses only: below the line the caution is a note
# (decisions #101; ODS and MSD Manual describe bleeding risk with warfarin for high-dose vitamin E).
DOSE_GATE = {"vitamin_e": (180, "mg α-TE")}


def _marks(values) -> str:
    return ",".join("?" * len(values))


def atc_match(user_prefixes: list[str], rule_prefix: str) -> str | None:
    """"exact": the person's drug is in the class; "class": the person only named a class that contains it."""
    found = None
    for prefix in user_prefixes:
        if prefix.startswith(rule_prefix):
            return "exact"
        if rule_prefix.startswith(prefix):
            found = "class"
    return found


class Collector:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self._seen: set = set()

    def add(self, level: str, kind: str, title: str, text: str, source: str | None = None, **extra) -> None:
        key = (kind, title, (text or "")[:90])
        if key in self._seen:
            return
        self._seen.add(key)
        self.items.append({"level": level, "kind": kind, "title": title, "text": text, "source": source, **extra})

    def sorted(self) -> list[dict]:
        return sorted(self.items, key=lambda w: RANK[w["level"]])


def _person(db: sqlite3.Connection, profile: Profile) -> dict:
    """Names the knowledge tables use for this person's conditions, allergens and medicines."""
    label, evidence = set(), set()
    for option in profile.conditions:
        row = db.execute("select label_conditions, evidence_conditions from user_conditions where option = ?", (option,)).fetchone()
        for target, text in zip((label, evidence), row or ("", "")):
            target.update(x for x in (text or "").split("|") if x)
    if profile.pregnant or profile.planning_pregnancy:
        label.add("임신")
    if profile.pregnant:
        evidence.add("임신")
    if profile.planning_pregnancy:
        evidence.add("가임기 여성")
    if profile.lactating:
        label.add("수유")
        evidence.add("수유")
    if profile.age < 19:
        label.add("어린이·청소년")
    if profile.age >= 65:
        evidence.add("고령")
    if profile.smoker:
        label.add("흡연")
        evidence.add("흡연")
    allergens = set()
    for option in profile.allergies:
        row = db.execute("select allergens from user_allergy_options where option = ?", (option,)).fetchone()
        allergens.update(row[0].split("|") if row else [option])
    if allergens:
        label.add("알레르기")

    medicines, unknown, prefixes = [], [], []
    for item_seq in profile.medicines:
        row = db.execute("select item_seq, name, atc, otc, status from drugs where item_seq = ?", (item_seq,)).fetchone()
        if not row:
            unknown.append(item_seq)
            continue
        medicines.append({"item_seq": row[0], "name": row[1], "atc": row[2], "otc": row[3], "status": row[4]})
        if row[2] not in NO_ATC:
            prefixes.append(row[2])
    for option in profile.medicine_classes:
        prefixes += [p for (p,) in db.execute("select atc_prefix from user_medicine_classes where option = ?", (option,))]
    return {"label": label, "evidence": evidence, "allergens": allergens, "medicines": medicines,
            "unknown_medicines": unknown, "prefixes": prefixes,
            "takes_medicine": bool(profile.medicines or profile.medicine_classes)}


def product_warnings(db, out: Collector, person: dict, names: dict[str, str]) -> None:
    nos = list(names)
    if not nos:
        return
    for report_no, reason, grade, created in db.execute(
            f"select report_no, reason, grade, created from recalls where report_no in ({_marks(nos)})", nos):
        out.add("critical", "recall", names[report_no], f"회수·판매중지 대상이에요: {reason}", "MFDS_I0490",
                product=names[report_no], grade=grade, date=created)

    if person["allergens"]:
        marks = _marks(person["allergens"])
        for report_no, allergen, matched, basis in db.execute(
                f"select report_no, allergen, matched, basis from product_allergens "
                f"where report_no in ({_marks(nos)}) and allergen in ({marks})", nos + sorted(person["allergens"])):
            possible = basis == "DERIVED" or allergen == "게·갑각류" and re.search("키토산|글루코사민", matched)
            out.add("note" if possible else "warn", "allergen", f"{names[report_no]} · {allergen}",
                    f"원재료에 '{matched}'가 있어요" + (" (갑각류에서 얻은 원료일 수 있어요)" if possible else ""),
                    basis, product=names[report_no], allergen=allergen, matched=matched)

    rows = db.execute(
        f"select report_no, atc_prefix, class_ko, condition, quote, source from cautions "
        f"where origin = 'official_warning' and report_no in ({_marks(nos)})", nos).fetchall()
    for report_no, prefix, class_ko, condition, quote, source in rows:
        if condition and condition in person["label"]:
            # "알레르기 체질은 원료를 확인" is on 69% of labels and fires for anyone with any allergy; the allergens the
            # person named are matched against the ingredients above, so this general sentence is only a note.
            out.add("note" if condition == "알레르기" else "warn", "label_condition", f"{names[report_no]} · {condition}",
                    quote, source, product=names[report_no], condition=condition)
        elif prefix == "*" and person["takes_medicine"]:
            out.add("note", "label_medicine", f"{names[report_no]} · 의약품 복용", quote, source,
                    product=names[report_no], certainty="general")
        elif prefix and prefix != "*" and (certainty := atc_match(person["prefixes"], prefix)):
            out.add("warn", "label_medicine", f"{names[report_no]} · {class_ko}", quote, source,
                    product=names[report_no], medicine_class=class_ko, certainty=certainty)


def ingredient_warnings(db, out: Collector, person: dict, ingredients: dict[str, dict]) -> None:
    """Supplement ingredient against the person's medicines: curated table and official ingredient notes."""
    if not person["prefixes"]:
        return
    names = memo(db, ("atc_names",), lambda: dict(db.execute("select atc_prefix, name_ko from atc_names")))
    labels = {}
    for item in out.items:
        if item["kind"] == "label_medicine" and item.get("medicine_class"):
            labels[(item["product"], item["medicine_class"])] = item
    for ingredient, entry in ingredients.items():
        for prefix, class_ko, effect, advice, evidence, source, quote, row_level in memo(db, ("ingredient_cautions", ingredient), lambda: db.execute(
                "select atc_prefix, class_ko, effect_ko, advice_ko, evidence, source, quote, level from cautions "
                "where ingredient_id = ? and atc_prefix is not null and atc_prefix != '*'", (ingredient,)).fetchall()):
            certainty = atc_match(person["prefixes"], prefix)
            if not certainty:
                continue
            text = effect or quote
            # The same caution already shown from every product's own label: attach it there as a second source
            # instead of a second card (decisions #103).
            cards = [labels.get((p["product"], class_ko)) for p in entry["products"]]
            if class_ko and cards and all(cards):
                for card in cards:
                    also = card.setdefault("also", [])
                    if not any(a["text"] == text for a in also):
                        also.append({"ingredient": ingredient, "text": text, "source": source})
                continue
            # A curated row whose source only says "consult" (e-drug leaflets, decision #232) is a note.
            level = row_level or "warn"
            gate = DOSE_GATE.get(ingredient)
            if gate and entry["unit"] == gate[1] and entry["total"] < gate[0]:
                level = "note"
                text = f"{text} (하루 {entry['total']:g} {entry['unit']}은 고용량 기준 {gate[0]:g} {gate[1]}보다 적어 안내로 보여 줘요)"
            out.add(level, "ingredient_medicine", f"{entry['name']} · {class_ko or names.get(prefix, prefix)}", text, source,
                    ingredient=ingredient, advice=advice, evidence=evidence, certainty=certainty,
                    products=[p["product"] for p in entry["products"]])


def source_material_warnings(db, out: Collector, person: dict, ingredients: dict[str, dict], names: dict[str, str]) -> None:
    """A product whose other raw materials include a source of an ingredient with a caution for the person's medicines,
    although that ingredient is not among its read amounts: krill oil in a vitamin D capsule (decisions #130). The amount
    is unknown, so the card asks to consult whatever the dose."""
    if not person["prefixes"] or not names:
        return
    sources = memo(db, ("source_materials",), lambda: [(re.compile(p, re.I), i, m, s) for p, i, m, s in db.execute(
        "select pattern, ingredient, material_ko, source from source_materials")])
    if not sources:
        return
    atc_ko = memo(db, ("atc_names",), lambda: dict(db.execute("select atc_prefix, name_ko from atc_names")))
    # Raw materials that are themselves the ingredient (kind 'material': glucosamine, aloe, ... from the MFDS
    # supplement-medicine list, decision #235) are looked for in the functional raw materials only: a pinch of
    # licorice or pomegranate concentrate among the other materials is flavouring, not the supplement the MFDS means.
    materials = memo(db, ("material_ids",), lambda: {i for (i,) in db.execute("select id from ingredients where kind = 'material'")})
    for report_no, (raw, other, capsule) in memo(db, ("product_materials_text", tuple(sorted(names))), lambda: {
            r: (m or "", o or "", c or "") for r, m, o, c in db.execute(
                f"select report_no, raw_materials, other_materials, capsule_materials from products "
                f"where report_no in ({_marks(names)})", sorted(names))}).items():
        text, done = f"{other}, {capsule}", set()
        for pattern, ingredient, material_ko, source in sources:
            found = pattern.search(raw if ingredient in materials else text)  # a listed material counts only as a functional one
            if not found or ingredient in done:
                continue
            entry = ingredients.get(ingredient)
            if entry and any(p["report_no"] == report_no for p in entry["products"]):
                continue  # the amount is read; ingredient_warnings already covers it
            classes, details = [], []
            for prefix, class_ko, effect, quote, csource in memo(db, ("ingredient_cautions_all", ingredient), lambda: db.execute(
                    "select atc_prefix, class_ko, effect_ko, quote, source from cautions where ingredient_id = ? "
                    "and atc_prefix is not null and atc_prefix != '*'", (ingredient,)).fetchall()):
                if atc_match(person["prefixes"], prefix):
                    name = class_ko or atc_ko.get(prefix, prefix)
                    if name not in classes:
                        classes.append(name)
                    if (effect or quote) and not any(d["text"] == (effect or quote) for d in details):
                        details.append({"text": effect or quote, "source": csource})
            if not classes:
                continue
            word = re.search(r"[^,()\s]*" + re.escape(found.group(0)) + r"[^,()\s]*", raw if ingredient in materials else text)
            shown = word.group(0) if word else found.group(0)
            if ingredient in materials:
                message = (f"원재료에 '{shown}'이(가) 있어요. 식약처는 {material_ko}을(를) {'·'.join(classes)}와(과) 함께 "
                           "먹을 때 주의하라고 안내해요. 섭취 전 의사·약사와 상담 바랍니다.")
            else:
                message = (f"원재료에 '{shown}'이(가) 있어요. {material_ko}은(는) {ingredient_name(db, ingredient)} 공급원이라 "
                           f"함량 표시가 없어도 {'·'.join(classes)} 복용자는 섭취 전 약사와 상담 바랍니다.")
            out.add("warn", "source_material", f"{names[report_no]} · {material_ko}", message, source,
                    product=names[report_no], report_no=report_no, ingredient=ingredient,
                    medicine_classes=classes, details=details)
            done.add(ingredient)  # one card per product and ingredient


def ingredient_name(db, ingredient: str) -> str:
    return memo(db, ("ingredient_name", ingredient), lambda: (db.execute(
        "select name_ko from ingredients where id = ?", (ingredient,)).fetchone() or (ingredient,))[0])


def timing_warnings(db, out: Collector, person: dict, ingredients: dict[str, dict]) -> None:
    for ingredient, rule, target, hours, condition, advice, source in db.execute(
            "select ingredient_id, rule, target, hours, condition_ko, advice_ko, source from timing_rules"):
        if ingredient not in ingredients:
            continue
        name = ingredients[ingredient]["name"]
        if rule in ("separate_from_atc", "consistent_daily") and target and person["prefixes"]:
            certainty = atc_match(person["prefixes"], target)
            if certainty:
                out.add("note", "timing", f"{name} · {condition}", advice, source, ingredient=ingredient, hours=hours,
                        certainty=certainty)
        elif rule == "separate_from_ingredient" and target in ingredients:
            out.add("note", "timing", f"{name}과 {ingredients[target]['name']}", advice, source, ingredient=ingredient, hours=hours)


def condition_notes(db, out: Collector, person: dict, ingredients: dict[str, dict]) -> None:
    """Guideline notes for the person's conditions. A row names its ingredient and, when the guideline gives one, a
    minimum daily amount; rows without an ingredient are information only and never raise a warning."""
    if not ingredients:
        return
    rules = _rules(db)
    conditions = sorted(person["evidence"]) + ["공통"]
    for condition, factor, tier, statement, source, locator, ingredient, minimum, unit in db.execute(
            f"select condition, factor, tier, statement_ko, source, locator, ingredient_id, min_amount, min_unit "
            f"from condition_evidence where tier in ('caution', 'insufficient') and ingredient_id != '' "
            f"and condition in ({_marks(conditions)})", conditions):
        title = f"{condition} · {factor}"
        if ingredient == "*":
            out.add("note", "condition", title, statement, source, locator=locator)
            continue
        entry = ingredients.get(ingredient)
        if not entry:
            continue
        level = "warn" if tier == "caution" else "note"
        text = statement
        if minimum is not None:
            total = convert(rules, ingredient, entry["total"], entry["unit"], unit)
            if total is None:
                level, text = "note", f"{statement} (단위를 비교할 수 없어 용량은 확인하지 못했어요)"
            elif total < minimum:
                continue
        out.add(level, "condition", title, text, source, locator=locator, ingredients=[ingredient])


def medicine_warnings(db, out: Collector, profile: Profile, person: dict) -> list[dict]:
    """The person's own medicines: DUR rules, alcohol sentences from the leaflet, and pairs of medicines."""
    summary = []
    seqs = [m["item_seq"] for m in person["medicines"]]
    for med in person["medicines"]:
        notes = []
        if med["status"] not in ("정상", None):
            out.add("warn", "medicine_status", med["name"], f"허가 상태가 '{med['status']}'이에요.", "MFDS_DRUG", medicine=med["name"])
        alcohol = db.execute("select alcohol_note from easy_drug where item_seq = ?", (med["item_seq"],)).fetchone()
        if alcohol and alcohol[0]:
            out.add("info", "alcohol", med["name"], alcohol[0], "MFDS_EASY", medicine=med["name"])
            notes.append("alcohol")
        if profile.pregnant or profile.planning_pregnancy:
            rules = db.execute(
                "select r.grade, r.content from drug_dur d join dur_rules r using(rule_id) "
                "where d.item_seq = ? and d.side = 'own' and r.kind = '임부금기' order by r.grade", (med["item_seq"],)).fetchall()
            if rules:
                grade, content = rules[0]
                text = re.sub(r"\s+", " ", content or "임부금기로 지정되어 있어요").strip()
                out.add("critical" if profile.pregnant else "warn", "dur_pregnancy", med["name"],
                        f"임부금기 {grade}: {text}" + ("" if profile.pregnant else " (임신을 계획 중이에요)"), "MFDS_DUR",
                        medicine=med["name"])
                notes.append("pregnancy")
        if profile.age >= 65:
            row = db.execute("select r.content from drug_dur d join dur_rules r using(rule_id) "
                             "where d.item_seq = ? and d.side = 'own' and r.kind = '노인주의'", (med["item_seq"],)).fetchone()
            if row:
                out.add("warn", "dur_elderly", med["name"], re.sub(r"\s+", " ", row[0] or "노인 주의 약물이에요").strip(),
                        "MFDS_DUR", medicine=med["name"])
        for base, content in db.execute(
                "select r.age_base, r.content from drug_dur d join dur_rules r using(rule_id) "
                "where d.item_seq = ? and d.side = 'own' and r.kind = '특정연령대금기'", (med["item_seq"],)):
            m = AGE_RULE.search(base or "")
            applies = m and (profile.age < int(m[1]) if m[2] == "미만" else profile.age <= int(m[1]))
            if applies:
                detail = re.sub(r"\s+", " ", content or "").strip()
                out.add("critical", "dur_age", med["name"], f"{base}: {detail}", "MFDS_DUR", medicine=med["name"])
        summary.append({**med, "notes": notes})

    for a in seqs:
        for b in seqs:
            if a >= b:
                continue
            for first, second in ((a, b), (b, a)):
                for rule_id, content in db.execute(
                        "select r.rule_id, r.content from drug_dur x join drug_dur y on x.rule_id = y.rule_id and x.side = 'own' "
                        "and y.side = 'partner' join dur_rules r on r.rule_id = x.rule_id "
                        "where x.item_seq = ? and y.item_seq = ? and r.kind = '병용금기'", (first, second)):
                    names = {m["item_seq"]: m["name"] for m in person["medicines"]}
                    out.add("critical", "dur_combination", f"{names[a]} + {names[b]}",
                            "함께 쓰면 안 되는 조합(병용금기)이에요: " + re.sub(r"\s+", " ", content or "").strip(), "MFDS_DUR")
    return summary


def unread_warnings(db, out: Collector, intake: dict) -> None:
    """An ingredient listed on the label whose amount could not be read is left out of the totals. Say so: for an
    ingredient with an upper limit the person might be over it without the check knowing."""
    limited = {i for (i,) in db.execute("select id from ingredients where coalesce(ul_nutrient, '') != ''")}
    for u in intake.get("unread", []):
        level = "warn" if u["ingredient"] in limited else "note"
        out.add(level, "unread_amount", f"{u['name']} 함량 확인 필요",
                f"{u['product']}: 원재료에 {u['name']}이(가) 있지만 함량을 읽지 못해 합계와 상한 판정에서 빠졌어요. "
                "제품 라벨의 함량을 확인해 주세요.", source="MFDS_I0030", ingredient=u["ingredient"],
                report_no=u["report_no"])


def sugar_notes(db, out: Collector, profile: Profile, person: dict, names: dict[str, str]) -> None:
    """Products that list sugars as ingredients, for people managing blood glucose (decisions #92). The amount is not
    in the official record, so this is a note to check the label, not a warning."""
    if "당뇨병" not in person["evidence"] and "혈당" not in (profile.concerns or []):
        return
    for report_no, matched in db.execute(
            f"select report_no, matched from product_attributes where attribute = 'added_sugar' "
            f"and report_no in ({_marks(names)})", list(names)):
        out.add("note", "added_sugar", f"{names[report_no]} · 당류 원료", f"원재료에 당류({matched} 등)가 들어 있어요. "
                "양은 공공 데이터에 없으니 제품 영양정보의 당류를 확인해 주세요.", source="MFDS_I0030", report_no=report_no)


def stomach_notes(db, out: Collector, ingredients: dict[str, dict], names: dict[str, str]) -> None:
    """Stomach and bowel complaints NIH ODS ties to an ingredient, a dose or a form (decisions #109). Notes, not
    warnings: they say what may happen and how to take the product, not that it is unsafe."""
    mg = ingredients.get("magnesium")
    if mg and mg.get("limit") and mg["limit"]["status"] == "over":
        out.add("note", "stomach", "마그네슘 · 위장 불편", "보충제 마그네슘이 많으면 설사·메스꺼움·복통이 생길 수 있어요. "
                "탄산·염화·글루콘산·산화 마그네슘에서 설사가 흔히 보고돼요.", "ODS_MG", ingredient="magnesium")
    iron = ingredients.get("iron")
    if iron and iron["unit"] == "mg" and iron["total"] >= 45:
        out.add("note", "stomach", "철 · 위장 불편", f"하루 철 {iron['total']:g} mg이에요. 45 mg 이상이면 메스꺼움·변비 같은 "
                "위장 증상이 생길 수 있어요.", "ODS_FE", ingredient="iron")
    vc = ingredients.get("vitamin_c")
    if vc and vc["unit"] == "mg" and vc["total"] >= 2000:
        out.add("note", "stomach", "비타민 C · 위장 불편", f"하루 비타민 C {vc['total']:g} mg이에요. 많이 먹으면 흡수되지 않은 "
                "비타민 C 때문에 설사·메스꺼움·복통이 생길 수 있어요(미국 성인 상한 2,000 mg).", "ODS_VITC", ingredient="vitamin_c")
    if names:
        for (report_no,) in db.execute(
                f"select distinct report_no from product_forms where ingredient_id = 'calcium' and form_key = 'carbonate' "
                f"and has_amount = 1 and report_no in ({_marks(names)})", list(names)):
            out.add("note", "stomach", f"{names[report_no]} · 탄산칼슘", "탄산칼슘은 가스·복부팽만·변비가 생길 수 있어요(구연산칼슘보다 "
                    "흔해요). 식사와 함께, 한 번에 적게 나눠 드세요.", "ODS_CA", report_no=report_no)


def functional_limit_notes(db, out: Collector, ingredients: dict[str, dict]) -> None:
    """Functional ingredients with no Korean upper limit whose total reaches an amount an official foreign body
    assessed (overdose research 2026-12-11). A note, not a warning: the source assesses risk, it does not forbid,
    and the Korean standard allows the amount (decision #232 grading)."""
    rules = _rules(db)
    for ingredient, threshold, unit, title, text, source, detail, detail_source in db.execute(
            "select ingredient, threshold, unit, title_ko, text_ko, source, detail_ko, detail_source from functional_limits"):
        e = ingredients.get(ingredient)
        total = convert(rules, ingredient, e["total"], e["unit"], unit) if e else None
        if total is not None and total >= threshold:
            details = [{"text": t, "source": src} for t, src in zip(detail.split("|"), detail_source.split("|"))] if detail else []
            out.add("note", "functional_limit", title, text.format(total=f"{total:g}"), source,
                    details=details, ingredient=ingredient)


def check_warnings(db: sqlite3.Connection, profile: Profile, products: list[tuple[str, float]], intake: dict) -> dict:
    person = _person(db, profile)
    names = {no: name for no, name in db.execute(
        f"select report_no, name from products where report_no in ({_marks(products)})", [p[0] for p in products])} if products else {}
    ingredients = {e["ingredient"]: e for e in intake["ingredients"]}
    out = Collector()
    product_warnings(db, out, person, names)
    ingredient_warnings(db, out, person, ingredients)
    source_material_warnings(db, out, person, ingredients, names)
    timing_warnings(db, out, person, ingredients)
    condition_notes(db, out, person, ingredients)
    unread_warnings(db, out, intake)
    sugar_notes(db, out, profile, person, names)
    stomach_notes(db, out, ingredients, names)
    functional_limit_notes(db, out, ingredients)
    medicines = medicine_warnings(db, out, profile, person)
    return {"warnings": out.sorted(), "medicines": medicines, "unknown_medicines": person["unknown_medicines"]}
