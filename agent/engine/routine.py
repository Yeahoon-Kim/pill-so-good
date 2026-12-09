# Copied unchanged from supplement-partner (same author, MIT license).
# Source: 2026-10_supplements-info/src/supplement_checker/engine/routine.py
# Commit: f2c8a5d8a5981bea3280004e9f15dca264f54a65
"""Daily routine for the products a person takes (F5): when to take each one, and checks on a routine the person edits.

    routine(db, profile, current, life=None, medicine_times=None, schedule=None)

life            the person's day: wake, breakfast, lunch, dinner, bed as "HH:MM" (DEFAULT_LIFE where missing)
medicine_times  {item_seq: ["HH:MM", ...]} the times the person takes their medicines. These are fixed: the routine is
                built around them and never moves them (#40).
schedule        {report_no: ["HH:MM", ...]} times the person set. Products named here keep those times and are only
                checked; the others get a proposal that fits around them.

What decides a product's times, in order:
  1. its label's directions (MFDS I0030 '섭취방법'): times a day, before/after meals, a named meal, bedtime
  2. knowledge/timing_rules.csv: take with a meal (vitamin D; calcium carbonate), split calcium over 500 mg a dose
  3. spacing rules from the same table: iron and calcium 2 hours apart, minerals away from certain medicines
  4. otherwise the default slot (DEFAULT_SLOT)
Every time carries its reasons with sources. The server proposes and checks; approving and changing happen in the app.
"""
import re
import sqlite3

from .alerts import _person, atc_match
from .profile import Profile

DEFAULT_LIFE = {"wake": "07:00", "breakfast": "07:30", "lunch": "12:30", "dinner": "18:30", "bed": "23:00"}  # #124
BEFORE, AFTER = 30, 30          # minutes before / after a meal for '식전' / '식후' (#124)
BEDTIME = 30                    # minutes before bed for '취침 전'
DEFAULT_SLOT = ("breakfast", "after")  # label gives no time and no rule applies (#125)
UNSPECIFIED_GAP = 240           # a rule says 'at a different time' without hours: same as the iron rule of that table (#127)
MEAL_WINDOW = 90            # minutes from a meal still counted as "with / before / after a meal" when checking edits
MEALS = ("breakfast", "lunch", "dinner")
MEAL_KO = {"breakfast": "아침", "lunch": "점심", "dinner": "저녁"}
RELATION_KO = {"before": "식사 전", "after": "식사 후", "with": "식사와 함께"}
LABEL_SOURCE = "MFDS_I0030"

TIMES = re.compile(r"1\s*일\s*(\d+)(?:\s*[~\-]\s*(\d+))?\s*회")
BEFORE_RE = re.compile(r"식전|식사\s*전|공복")
AFTER_RE = re.compile(r"식후|식사\s*후")
WITH_RE = re.compile(r"식사와\s*함께|식사\s*중|식사\s*시")
BED_RE = re.compile(r"취침|잠들기|자기\s*전|잠자기")
MEAL_RE = {"breakfast": re.compile("아침"), "lunch": re.compile("점심"), "dinner": re.compile("저녁")}


def _minutes(hhmm: str) -> int:
    h, m = str(hhmm).strip().split(":")
    value = int(h) * 60 + int(m)
    if not 0 <= value < 24 * 60:
        raise ValueError(f"시각 형식이 아니에요: {hhmm}")
    return value


def _hhmm(minutes: int) -> str:
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _gap(a: int, b: int) -> int:
    d = abs(a - b) % (24 * 60)
    return min(d, 24 * 60 - d)


def read_label(text: str) -> dict:
    """What a label's directions say about timing. Unknown parts stay None."""
    text = text or ""
    m = TIMES.search(text)
    times = int(m[1]) if m else None
    relation = ("before" if BEFORE_RE.search(text) else "after" if AFTER_RE.search(text) else
                "with" if WITH_RE.search(text) else None)
    meals = [k for k, r in MEAL_RE.items() if r.search(text)]
    return {"times": times, "range": bool(m and m[2]), "relation": relation, "bedtime": bool(BED_RE.search(text)),
            "meals": meals}


class Slot:
    def __init__(self, anchor: str, relation: str | None, life: dict):
        self.anchor, self.relation = anchor, relation
        base = _minutes(life[anchor])
        if anchor == "bed":
            self.minute, self.label = base - BEDTIME, "취침 전"
        else:
            offset = {"before": -BEFORE, "after": AFTER}.get(relation, 0)
            self.minute = base + offset
            self.label = f"{MEAL_KO[anchor]} {RELATION_KO.get(relation, '식사 후')}"


def _slot_sets(info: dict, life: dict) -> list[list[Slot]]:
    """Possible time sets for a product, preferred first."""
    n = max(1, min(info["times"], 3))
    if info["bedtime"] and n == 1:
        return [[Slot("bed", None, life)]]
    relation = info["relation"]
    named = [m for m in MEALS if m in info["meals"]]
    if n == 1:
        order = named + [m for m in (DEFAULT_SLOT[0], "dinner", "lunch", "breakfast") if m not in named]
        seen = list(dict.fromkeys(order))
        return [[Slot(m, relation, life)] for m in seen]
    if n == 2:
        pairs = [("breakfast", "dinner"), ("breakfast", "lunch"), ("lunch", "dinner")]
        if len(named) == 2:
            pairs.insert(0, tuple(named))
        return [[Slot(a, relation, life), Slot(b, relation, life)] for a, b in dict.fromkeys(pairs)]
    return [[Slot(m, relation, life) for m in MEALS]]


def _products(db: sqlite3.Connection, current: list[tuple[str, float]]) -> list[dict]:
    out = []
    for report_no, servings in current:
        row = db.execute("select name, intake_text from products where report_no = ?", (report_no,)).fetchone()
        if not row:
            continue
        amounts = {}
        for ingredient, amount, unit in db.execute(
                "select ingredient_id, amount_per_day, unit from product_ingredients where report_no = ? "
                "and ingredient_id is not null and amount_per_day is not null", (report_no,)):
            amounts.setdefault(ingredient, (amount * servings, unit))
        forms = {(i, f) for i, f in db.execute(
            "select ingredient_id, form_key from product_forms where report_no = ? and has_amount = 1", (report_no,))}
        out.append({"report_no": report_no, "name": row[0], "intake_text": row[1] or "", "amounts": amounts,
                    "forms": forms, "label": read_label(row[1])})
    return out


def _rules(db: sqlite3.Connection) -> list[dict]:
    keys = ("ingredient", "rule", "target", "hours", "condition", "advice", "source")
    return [dict(zip(keys, r)) for r in db.execute(
        "select ingredient_id, rule, target, hours, condition_ko, advice_ko, source from timing_rules")]


def _with_meal_applies(rule: dict, product: dict) -> bool:
    if rule["ingredient"] not in product["amounts"]:
        return False
    if rule["ingredient"] == "calcium":
        return ("calcium", "carbonate") in product["forms"]  # the rule is for calcium carbonate only
    return True


def _constraints(products: list[dict], medicines: list[dict], rules: list[dict], person: dict) -> tuple[list, list]:
    """Spacing rules that apply: (constraints, notes). A constraint ties a product to another product or a medicine."""
    constraints, notes = [], []
    for rule in rules:
        if rule["rule"] == "separate_from_ingredient":
            holders = [p for p in products if rule["ingredient"] in p["amounts"]]
            others = [p for p in products if rule["target"] in p["amounts"]]
            for a in holders:
                for b in others:
                    if a is b:
                        notes.append({"kind": "same_product", "text": f"'{a['name']}' 한 제품에 {rule['condition']} 규칙의 두 성분이 "
                                      "함께 들어 있어 시간을 나눌 수 없어요.", "source": rule["source"]})
                        continue
                    constraints.append({"a": a["report_no"], "b": ("product", b["report_no"]), "minutes": int(rule["hours"] * 60),
                                        "rule": rule, "title": f"{a['name']} ↔ {b['name']}"})
        elif rule["rule"] == "separate_from_atc":
            holders = [p for p in products if rule["ingredient"] in p["amounts"]]
            if not holders:
                continue
            matched = False
            for med in medicines:
                if med["atc"] and med["atc"].startswith(rule["target"]):
                    matched = True
                    if not med["times"]:
                        notes.append({"kind": "medicine_time_missing", "text": f"{med['name']}: {rule['condition']} — 약 먹는 "
                                      f"시간을 알려 주면 간격을 맞춰 드려요. {rule['advice']}", "source": rule["source"]})
                        continue
                    minutes = int(rule["hours"] * 60) if rule["hours"] else UNSPECIFIED_GAP
                    for p in holders:
                        constraints.append({"a": p["report_no"], "b": ("medicine", med["item_seq"]), "minutes": minutes,
                                            "rule": rule, "title": f"{p['name']} ↔ {med['name']}",
                                            "unspecified": not rule["hours"]})
            if not matched and atc_match(person["prefixes"], rule["target"]):
                notes.append({"kind": "medicine_class", "text": f"{rule['condition']}: 약 이름을 등록하면 약 시간에 맞춰 간격을 "
                              f"확인해요. {rule['advice']}", "source": rule["source"]})
        elif rule["rule"] == "consistent_daily":
            holders = [p for p in products if rule["ingredient"] in p["amounts"]]
            if holders and atc_match(person["prefixes"], rule["target"]):
                notes.append({"kind": "consistent_daily", "text": f"{rule['condition']}: {rule['advice']} "
                              f"({', '.join(p['name'] for p in holders)}). 루틴을 정하면 매일 같은 시간에 드시는 것이 도움이 돼요.",
                              "source": rule["source"]})
    return constraints, notes


def _violations(constraints: list, times: dict[str, list[int]], med_times: dict[str, list[int]]) -> list[dict]:
    out = []
    for c in constraints:
        mine = times.get(c["a"])
        kind, other = c["b"]
        theirs = times.get(other) if kind == "product" else med_times.get(other)
        if not mine or not theirs:
            continue
        gap = min(_gap(x, y) for x in mine for y in theirs)
        if gap < c["minutes"]:
            out.append({"title": c["title"], "need_minutes": c["minutes"], "gap_minutes": gap,
                        "text": f"{c['rule']['advice']} (지금 간격 {gap}분, 필요 {c['minutes']}분"
                                + (" — 출처에 시간 숫자가 없어 같은 약의 철 규칙과 같은 4시간을 썼어요. 간격은 의사·약사와 상담해 주세요" if c.get("unspecified") else "") + ")",
                        "source": c["rule"]["source"], "products": [c["a"]] + ([other] if kind == "product" else []),
                        "medicine": other if kind == "medicine" else None})
    return out


def _basis(product: dict, info: dict, slots: list[Slot], rules: list[dict], defaulted: bool) -> list[dict]:
    basis = []
    if product["intake_text"]:
        basis.append({"text": f"라벨 섭취방법: {product['intake_text'][:120]}", "source": LABEL_SOURCE})
    if info["range"]:
        basis.append({"text": f"라벨이 횟수를 범위로 적어 적은 쪽({info['times']}회)으로 잡았어요.", "source": LABEL_SOURCE})
    for rule in rules:
        if rule["rule"] == "with_meal" and _with_meal_applies(rule, product):
            basis.append({"text": f"{rule['condition'] + ': ' if rule['condition'] else ''}{rule['advice']}", "source": rule["source"]})
        if rule["rule"] == "split_dose" and rule["ingredient"] in product["amounts"]:
            amount, unit = product["amounts"][rule["ingredient"]]
            per = amount / max(len(slots), 1)
            if unit == "mg" and per > 500:
                basis.append({"text": f"한 번에 {per:g} mg이에요. {rule['advice']}", "source": rule["source"]})
    if defaulted:
        basis.append({"text": "라벨과 규칙에 시간 안내가 없어 기본 시간대에 두었어요. 편한 시간으로 바꿔도 돼요.", "source": None})
    return basis


def routine(db: sqlite3.Connection, profile: Profile, current: list[tuple[str, float]], life: dict | None = None,
            medicine_times: dict | None = None, schedule: dict | None = None) -> dict:
    life = {**DEFAULT_LIFE, **{k: v for k, v in (life or {}).items() if v}}
    for value in life.values():
        _minutes(value)
    person = _person(db, profile)
    medicine_times = medicine_times or {}
    medicines = [{"item_seq": m["item_seq"], "name": m["name"], "atc": m["atc"] if m["atc"] not in (None, "", "None") else None,
                  "times": list(medicine_times.get(m["item_seq"]) or [])} for m in person["medicines"]]
    med_minutes = {m["item_seq"]: [_minutes(t) for t in m["times"]] for m in medicines}
    products = _products(db, current)
    rules = _rules(db)
    constraints, notes = _constraints(products, medicines, rules, person)
    schedule = {str(k): v for k, v in (schedule or {}).items()}

    placed: dict[str, list[int]] = {}
    chosen: dict[str, dict] = {}
    for p in products:
        if p["report_no"] in schedule:
            placed[p["report_no"]] = [_minutes(t) for t in schedule[p["report_no"]]]
    # Products with spacing rules are placed first so the others fill around them.
    load = {p["report_no"]: sum(c["a"] == p["report_no"] or c["b"] == ("product", p["report_no"]) for c in constraints)
            for p in products}
    for p in sorted(products, key=lambda p: -load[p["report_no"]]):
        info = dict(p["label"])
        defaulted = False
        if info["relation"] is None and not info["bedtime"]:
            if any(r["rule"] == "with_meal" and _with_meal_applies(r, p) for r in rules):
                info["relation"] = "with"
            elif not info["meals"]:
                info["relation"], defaulted = DEFAULT_SLOT[1], True
        info["times"] = info["times"] or 1
        options = _slot_sets(info, life)
        if p["report_no"] in schedule:
            chosen[p["report_no"]] = {"info": info, "slots": None, "defaulted": defaulted, "options": options}
            continue
        best = None
        for slots in options:
            trial = {**placed, p["report_no"]: [s.minute for s in slots]}
            count = sum(p["report_no"] in v["products"] for v in _violations(constraints, trial, med_minutes))
            if best is None or count < best[0]:
                best = (count, slots)
            if count == 0:
                break
        placed[p["report_no"]] = [s.minute for s in best[1]]
        moved = best[1] is not options[0]
        chosen[p["report_no"]] = {"info": info, "slots": best[1], "defaulted": defaulted, "moved": moved}

    items = []
    for p in products:
        c = chosen[p["report_no"]]
        if c["slots"] is None:
            known = {s.minute: s.label for slots in c["options"] for s in slots}
            times = [{"time": _hhmm(m), "label": known.get(m, "직접 정한 시간")} for m in placed[p["report_no"]]]
            basis = [{"text": "사용자가 정한 시간이에요. 간격 규칙과 식사 관계만 확인했어요.", "source": None}]
            basis += _basis(p, c["info"], c["options"][0], rules, c["defaulted"])
            edited = True
        else:
            times = [{"time": _hhmm(s.minute), "label": s.label} for s in c["slots"]]
            basis = _basis(p, c["info"], c["slots"], rules, c["defaulted"])
            if c.get("moved"):
                basis.append({"text": "간격 규칙을 지키려고 첫 후보 시간대에서 옮겼어요.", "source": None})
            edited = False
        items.append({"report_no": p["report_no"], "name": p["name"], "times": times, "basis": basis, "edited": edited,
                      "label": p["label"]})

    violations = _violations(constraints, placed, med_minutes)
    if schedule:
        notes += _meal_mismatch(products, chosen, schedule, life, rules)
    timeline: dict[str, list] = {}
    for m in medicines:
        for t in m["times"]:
            timeline.setdefault(_hhmm(_minutes(t)), []).append({"type": "medicine", "name": m["name"], "fixed": True})
    for it in items:
        for t in it["times"]:
            timeline.setdefault(t["time"], []).append({"type": "supplement", "name": it["name"], "label": t["label"]})
    return {"life": life, "items": items,
            "medicines": [{**m, "fixed": True, "note": "약 시간은 사용자가 정한 대로 두고 바꾸지 않아요."} for m in medicines],
            "timeline": [{"time": t, "entries": timeline[t]} for t in sorted(timeline)],
            "violations": violations, "notes": notes,
            "rules": [{"title": c["title"], "minutes": c["minutes"], "source": c["rule"]["source"]} for c in constraints],
            "settings": {"before_minutes": BEFORE, "after_minutes": AFTER, "default_slot": "아침 식사 후"},
            "disclaimer": "제안이에요. 승인하거나 바꾸는 것은 앱에서 해요. 처방약의 시간은 바꾸지 않아요."}


def _meal_mismatch(products: list[dict], chosen: dict, schedule: dict, life: dict, rules: list[dict]) -> list[dict]:
    """A time the person set that is far from every meal although the label or a rule ties the product to meals.
    Products placed after a meal only by default are not checked: nothing official asks for a meal."""
    out = []
    meals = [_minutes(life[m]) for m in MEALS]
    for p in products:
        times = schedule.get(p["report_no"])
        c = chosen.get(p["report_no"])
        relation = c["info"]["relation"] if c and not c["defaulted"] else None
        if not times or not relation:
            continue
        far = [t for t in times if min(_gap(_minutes(t), m) for m in meals) > MEAL_WINDOW]
        if far:
            why = "라벨" if p["label"]["relation"] else "복용 규칙"
            source = LABEL_SOURCE if p["label"]["relation"] else next(
                (r["source"] for r in rules if r["rule"] == "with_meal" and _with_meal_applies(r, p)), None)
            out.append({"kind": "meal_mismatch", "text": f"{p['name']}: {why}에 '{RELATION_KO[relation]}'로 되어 있는데 "
                        f"{', '.join(far)}는 식사 시간과 {MEAL_WINDOW}분 넘게 떨어져 있어요.", "source": source})
    return out
