# Copied unchanged from supplement-partner (same author, MIT license).
# Source: 2026-10_supplements-info/src/supplement_checker/engine/intake.py
# Commit: 7498067bc71409d480a20183e994497384059653
"""Sums, duplicates and upper limits for a list of products.

Amounts are the daily amounts stored in the knowledge base (the official amount counts as one day unless the
intake text shows otherwise, #48). Every amount that cannot be used is reported, never dropped silently.
"""
import sqlite3
from collections import Counter, defaultdict

from .memo import memo
from .profile import Profile

# Shown when a conversion or a convention was used, so the reader can see what the number rests on.
NOTES = {
    ("vitamin_a", "µg RE"): "레티놀당량(RE) 표기를 RAE와 같게 계산했어요. 카로티노이드가 든 제품은 실제보다 높게 나올 수 있어요.",
    ("folate", "µg DFE"): "엽산 DFE를 보충제 엽산(식사와 함께 먹을 때 0.6)으로 환산해 상한과 비교했어요.",
    ("vitamin_d", "IU"): "IU를 µg으로 환산했어요 (1 IU = 0.025 µg).",
}
NOTES.update({
    ("vitamin_e", "mg"): "비타민 E가 단위 표기 없이 mg으로만 적혀 있어 mg α-TE와 같게 계산했어요.",
    ("vitamin_a", "µg"): "비타민 A가 단위 표기 없이 µg으로만 적혀 있어 µg RAE와 같게 계산했어요.",
    ("vitamin_a", "mg"): "비타민 A가 단위 표기 없이 mg으로만 적혀 있어 µg RAE로 환산했어요.",
})
# Where the standard gives a stricter and a looser limit for forms the label rarely names, the stricter one is
# tried first; if only the looser one holds, the status is "check_form" (never "within") (#49).
ALT_LIMIT = {"niacin_nicotinic_acid": "niacin_nicotinamide"}
NOTE_NIACIN = "나이아신 형태(니코틴산·니코틴아마이드)가 표기되지 않았어요. 니코틴산 기준(35 mg NE)은 넘고 니코틴아마이드 기준(850 mg NE) 이내예요. 제품 라벨에서 형태를 확인해 주세요."
# When every product's own text names one and the same form, that form's limit is used and "check_form" is not
# needed (decisions #102). Mixed or unnamed forms keep the rule above.
FORM_LIMIT = {"niacin": {"nicotinamide": "niacin_nicotinamide", "nicotinic_acid": "niacin_nicotinic_acid"}}
FORM_NOTES = {"nicotinamide": "원재료에 니코틴산아미드가 적혀 있어 니코틴아마이드 기준(850 mg NE)으로 비교했어요.",
              "nicotinic_acid": "원재료에 니코틴산이 적혀 있어 니코틴산 기준(35 mg NE)으로 비교했어요."}
NOTE_TOTAL ="상한은 식사와 보충제를 합친 총량 기준이에요. 식사량을 모르므로 보충제만의 비율을 보여 줘요."
# Shown when the total is over the limit (decisions #77).
OVER_NOTES = {"vitamin_d": "하루 100 µg(4,000 IU)을 넘는 비타민 D는 결핍을 진단받고 의사 감독과 혈액검사 아래 몇 주 쓰는 치료 용량이에요. 의사가 권한 경우가 아니라면 상담해 주세요. 골다공증에도 일반 권고는 하루 800~1,000 IU예요."}
# Within the upper limit but at a dose where large trials reported harm (decisions #82).
HIGH_DOSE = {"vitamin_e": (180, "mg α-TE", "하루 180 mg α-TE(합성 400 IU) 이상이에요. 상한 안이지만, 대규모 시험에서 이 정도 용량의 비타민 E는 출혈성 뇌졸중과 전립선암 위험을 높였어요. 꼭 필요한지 의사·약사와 상담해 주세요.")}
# Above the limit: what the source says may happen (overdose research 2026-12-11). The limit itself is the most
# that is taken to cause no harm, so the text says what may happen, not that it will.
SOURCE_KO = {"MEDLINEPLUS": "미국 국립의학도서관 MedlinePlus", "EFSA": "유럽식품안전청"}


def over_effect(db: sqlite3.Connection, nutrient: str) -> dict | None:
    row = memo(db, ("overdose_effects", nutrient), lambda: db.execute(
        "select effect_ko, source from overdose_effects where nutrient = ?", (nutrient,)).fetchone())
    if not row:
        return None
    who = SOURCE_KO.get(row[1].split("_")[0], row[1])
    return {"text": row[0], "source": row[1], "note": f"많이 먹으면 생길 수 있는 문제({who}): {row[0]} 상한을 넘었다고 바로 이런 문제가 생긴다는 뜻은 아니에요."}


NOTE_UNREAD = "이 성분이 들어 있다고 적혀 있지만 함량을 읽지 못한 제품이 있어요. 실제 합계는 이보다 많을 수 있어요. 해당 제품 라벨의 함량을 확인해 주세요."


def _rules(db: sqlite3.Connection) -> dict:
    return memo(db, ("unit_rules",), lambda: {(n, f, t): factor for f, t, n, factor in db.execute(
        "select from_unit, to_unit, nutrient, factor from unit_conversions")})


def _profile_key(profile: Profile) -> tuple:
    return profile.age, profile.sex, tuple(sorted(profile.stages))


def convert(rules: dict, ingredient: str, amount: float, src: str, dst: str) -> float | None:
    """The amount in the target unit, or None when no rule connects the two units."""
    if src == dst:
        return amount
    for key in ((ingredient, src, dst), ("*", src, dst)):
        if key in rules:
            return amount * rules[key]
    # One ingredient-specific step followed by a generic one (µg DFE -> µg -> mg).
    for (name, frm, to), factor in rules.items():
        if name == ingredient and frm == src and ("*", to, dst) in rules:
            return amount * factor * rules[("*", to, dst)]
    return None


def upper_limit(db: sqlite3.Connection, nutrient: str, profile: Profile) -> dict | None:
    """The tightest limit that applies to this person, or None when the standard sets none for the group."""
    rows = memo(db, ("upper_limits", nutrient, profile.age, profile.sex), lambda: db.execute(
        "select upper_limit, unit, scope, source, life_stage from upper_limits "
        "where nutrient = ? and ? between age_min and age_max and sex in ('all', ?)",
        (nutrient, profile.age, profile.sex)).fetchall())
    stages = profile.stages
    applicable = [r for r in rows if r[4] == "all" or r[4] in stages or (r[4] == "not_pregnant" and not stages)]
    specific = [r for r in applicable if r[4] in stages]
    chosen = specific or applicable
    if not chosen:
        return None
    value, unit, scope, source, _ = min(chosen)
    return {"value": value, "unit": unit, "scope": scope, "source": source}


KIND_KO = {"RNI": "권장섭취량", "AI": "충분섭취량"}


def reference(db: sqlite3.Connection, nutrient: str, profile: Profile) -> dict | None:
    """The person's recommended (RNI) or adequate (AI) intake from the Korean standard, with the pregnancy and
    lactation additions it gives (#182). None when the standard sets neither for this nutrient."""
    rows = memo(db, ("intake_reference", nutrient, profile.sex, profile.age), lambda: db.execute(
        "SELECT value, unit, kind, life_stage, is_addition, source FROM intake_reference WHERE nutrient = ? "
        "AND sex IN ('all', ?) AND ? BETWEEN age_min AND age_max AND kind IN ('RNI', 'AI') "
        "ORDER BY kind = 'RNI' DESC", (nutrient, profile.sex, profile.age)).fetchall())
    base = next((r for r in rows if r[3] == "all"), None)
    if not base:
        return None
    value, unit, kind, _, _, source = base
    for extra, _, extra_kind, stage, addition, _ in rows:
        if stage in profile.stages and extra_kind == kind:
            value = value + extra if addition else extra
    return {"value": round(value, 4), "unit": unit, "kind": kind, "kind_ko": KIND_KO[kind], "source": source}


def _stated_form(db: sqlite3.Connection, ingredient: str, report_nos: set[str]) -> str | None:
    """The one form every product names for this ingredient, or None."""
    if ingredient not in FORM_LIMIT:
        return None
    found = set()
    for report_no in report_nos:
        keys = {k for (k,) in db.execute("select form_key from product_forms where report_no = ? and ingredient_id = ? "
                                         "and has_amount = 1", (report_no, ingredient))} & set(FORM_LIMIT[ingredient])
        if len(keys) != 1:
            return None
        found |= keys
    return found.pop() if len(found) == 1 else None


def _product_rows(db: sqlite3.Connection, report_no: str) -> tuple:
    """A product's name, unread ingredients and ingredient rows (read once per request inside lookups())."""
    def fetch():
        product = db.execute("select name from products where report_no = ?", (report_no,)).fetchone()
        if not product:
            return None, [], []
        return (product,
                db.execute("select ingredient_id, raw_name from product_unread where report_no = ?", (report_no,)).fetchall(),
                db.execute("select ingredient_id, raw_name, amount_per_day, unit from product_ingredients "
                           "where report_no = ?", (report_no,)).fetchall())
    return memo(db, ("product_rows", report_no), fetch)


def check_intake(db: sqlite3.Connection, profile: Profile, products: list[tuple[str, float]]) -> dict:
    """products: (report_no, servings) pairs; servings is how many daily doses the person takes (1.0 = as labelled)."""
    rules = _rules(db)
    info = memo(db, ("ingredient_info",), lambda: {i: (name, summable, ul) for i, name, summable, ul in db.execute(
        "select id, name_ko, summable, ul_nutrient from ingredients")})
    by_ingredient: dict[str, list[dict]] = defaultdict(list)
    unknown, unmapped, skipped, not_summed, unread = [], [], [], [], []

    for report_no, servings in products:
        product, unread_rows, rows = _product_rows(db, report_no)
        if not product:
            unknown.append(report_no)
            continue
        # Named in the ingredient list but no amount could be read: the total below may be too low.
        for ingredient, raw_name in unread_rows:
            unread.append({"report_no": report_no, "product": product[0], "ingredient": ingredient,
                           "name": info.get(ingredient, (raw_name,))[0], "raw_name": raw_name,
                           "reason": "원재료에는 있지만 함량을 읽지 못해 합계에서 빠졌어요"})
        for ingredient, raw_name, amount, unit in rows:
            row = {"report_no": report_no, "product": product[0], "raw_name": raw_name, "amount": amount, "unit": unit}
            if ingredient is None:
                unmapped.append(row)
            elif amount is None or unit is None:
                skipped.append({**row, "ingredient": ingredient, "reason": "함량이나 단위를 읽지 못했어요"})
            elif not info[ingredient][1]:
                not_summed.append({**row, "ingredient": ingredient})
            else:
                by_ingredient[ingredient].append({**row, "amount": amount * servings})

    results = []
    for ingredient, items in by_ingredient.items():
        name, _, ul_nutrient = info[ingredient]
        form = _stated_form(db, ingredient, {i["report_no"] for i in items})
        if form:
            ul_nutrient = FORM_LIMIT[ingredient][form]
        limit = upper_limit(db, ul_nutrient, profile) if ul_nutrient else None
        target = limit["unit"] if limit else Counter(i["unit"] for i in items).most_common(1)[0][0]
        total, used, notes = 0.0, [], []
        for item in items:
            value = convert(rules, ingredient, item["amount"], item["unit"], target)
            if value is None:
                skipped.append({**item, "ingredient": ingredient, "reason": f"{item['unit']}를 {target}로 바꿀 수 없어요"})
                continue
            total += value
            used.append({"report_no": item["report_no"], "product": item["product"], "amount": round(value, 4)})
            note = NOTES.get((ingredient, item["unit"]))
            if note and note not in notes:
                notes.append(note)
        if not used:
            continue
        missing = [u for u in unread if u["ingredient"] == ingredient]
        if missing:
            notes.append(NOTE_UNREAD)
        entry = {"ingredient": ingredient, "name": name, "total": round(total, 4), "unit": target, "products": used,
                 "product_count": len({u["report_no"] for u in used} | {u["report_no"] for u in missing}),
                 "limit": None, "notes": notes, "unread_products": [u["product"] for u in missing]}
        ref = reference(db, ingredient, profile)
        if ref:
            in_unit = convert(rules, ingredient, total, target, ref["unit"])
            if in_unit is None and total:
                # Only the opposite rule is stored for some pairs (µg DFE -> µg folic acid): use its inverse.
                back = convert(rules, ingredient, 1.0, ref["unit"], target)
                in_unit = total / back if back else None
            # percent is None when the label unit can't be turned into the standard's unit.
            ref["percent"] = round(in_unit / ref["value"] * 100, 1) if in_unit is not None and ref["value"] else None
        entry["reference"] = ref
        if limit:
            percent = round(total / limit["value"] * 100, 1)
            entry["limit"] = {**limit, "percent": percent, "status": "over" if percent > 100 else "within"}
            if entry["limit"]["status"] == "over" and ingredient in OVER_NOTES:
                notes.append(OVER_NOTES[ingredient])
            effect = over_effect(db, ul_nutrient) if entry["limit"]["status"] == "over" else None
            if effect:
                entry["over_effect"] = {"text": effect["text"], "source": effect["source"]}
                notes.append(effect["note"])
            if form:
                notes.append(FORM_NOTES[form])
            alternative = upper_limit(db, ALT_LIMIT[ul_nutrient], profile) if ul_nutrient in ALT_LIMIT and not form else None
            if alternative and entry["limit"]["status"] == "over" and total <= alternative["value"]:
                entry["limit"]["status"] = "check_form"
                entry["limit"]["alternative"] = {**alternative, "percent": round(total / alternative["value"] * 100, 1)}
                notes.append(NOTE_NIACIN)
            if limit["scope"] == "total":
                notes.append(NOTE_TOTAL)
        else:
            entry["limit_reason"] = "섭취기준에 상한이 없어요" if not ul_nutrient else "이 연령·상태의 상한이 설정되지 않았어요"
        high = HIGH_DOSE.get(ingredient)
        if high and target == high[1] and total >= high[0] and not (entry["limit"] and entry["limit"]["status"] == "over"):
            notes.append(high[2])
        results.append(entry)

    rank = {"over": 0, "check_form": 1}
    results.sort(key=lambda e: (rank.get(e["limit"]["status"], 2) if e["limit"] else 2, e["product_count"] < 2, e["name"]))
    return {
        "profile": profile.describe(),
        "ingredients": results,
        "over_limit": [e["ingredient"] for e in results if e["limit"] and e["limit"]["status"] == "over"],
        "check_form": [e["ingredient"] for e in results if e["limit"] and e["limit"]["status"] == "check_form"],
        "duplicates": [e["ingredient"] for e in results if e["product_count"] >= 2],
        "unknown_products": unknown,
        "unmapped": unmapped,
        "skipped": skipped,
        "not_summed": not_summed,
        "unread": unread,
    }
