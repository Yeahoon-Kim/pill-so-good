"""Which DB record did the person mean? (item confirmation, docs/design.md section 5-4)

Before the assistant judges a medicine or a supplement, the item the person presented (pharmacy text, a box name, a
photo) must be the DB record the engine checks. This module only *matches*; it never picks for the person:

- `exact`: one record and nothing that would make a person hesitate (the full name, with the strength for a medicine;
  same-name products told apart by the manufacturer on the box; no longer product name that also fits).
- `confirm`: anything else that still has candidates: several records, a fuzzy or partial name, a different strength,
  a manufacturer that does not fit, or photo label amounts that disagree with the DB. The caller asks the person to
  pick (top candidates with manufacturer / strength / ingredients and the DB id) or say "목록에 없음".
- `none`: nothing close in the official list.

Products come from the whole MFDS supplement catalog (46,105 registered products, data/README.md); medicines from the
MFDS permit list (42,694). Export-only products ("수출용") are not offered as candidates.
"""
from __future__ import annotations

import difflib
import re

NOT_FOUND_PRODUCT = ("식약처 신고 목록에서 이 이름을 찾지 못했어요. 상자 뒷면의 제품명/제조사/신고번호를 알려 주세요.")
NOT_FOUND_DRUG = "허가 의약품 목록에서 이 이름을 찾지 못했어요. 약 봉투나 처방전의 약 이름·함량을 다시 확인해 주세요."
TOP = 5
# Brand on the box → the manufacturer in the MFDS record (only names that are plainly the same company).
BRANDS = {"정관장": "한국인삼공사", "kgc": "한국인삼공사", "케이지씨": "한국인삼공사"}

_catalog: dict[int, list[tuple[str, str, str, str]]] = {}
_drug_names: dict[int, list[tuple[str, str]]] = {}


def norm(text: str) -> str:
    """No spaces, lower case: '홍삼정 에브리타임 마일드' → '홍삼정에브리타임마일드'."""
    return re.sub(r"\s+", "", text or "").lower()


def norm_maker(text: str) -> str:
    """'(주)한국인삼공사', '주식회사한미양행', '대원헬스케어 주식회사 2공장' → company name only."""
    t = re.sub(r"\(주\)|㈜|주식회사|\(유\)|유한회사|농업회사법인|\d*공장|[가-힣]+지점|\s+", "", text or "")
    return re.sub(r"[()\[\]·,./-]", "", t).lower()


def _strip(text: str) -> str:
    return re.sub(r"[()\[\]·,./:\-_]|\s+", "", text or "").lower()


def _export(name: str) -> bool:
    return "수출" in (name or "")


# --- supplements ------------------------------------------------------------------------------------------------------

def catalog(kb) -> list[tuple[str, str, str, str]]:
    """(report_no, name, normalized name, manufacturer) of every product, cached per connection."""
    key = id(kb)
    if key not in _catalog:
        _catalog[key] = [(r, n, norm(n), m or "") for r, n, m in
                         kb.execute("select report_no, name, manufacturer from products order by report_no")]
    return _catalog[key]


def product_row(kb, report_no: str) -> dict | None:
    row = kb.execute("select p.report_no, p.name, p.manufacturer, coalesce(d.slot, '') from products p "
                     "left join demo_products d on d.report_no = p.report_no where p.report_no = ?",
                     (report_no,)).fetchone()
    if not row:
        return None
    names = dict(kb.execute("select id, name_ko from ingredients"))
    ings = [{"ingredient": i, "name": names.get(i, raw) if i else raw, "label_name": raw, "amount": a, "unit": u}
            for i, raw, a, u in kb.execute("select ingredient_id, raw_name, amount_per_day, unit from product_ingredients "
                                           "where report_no = ? order by position", (report_no,))]
    return {"report_no": row[0], "name": row[1], "manufacturer": row[2], "category": row[3], "ingredients": ings}


def _maker_fits(hint: str, maker: str) -> bool:
    h, m = _strip(hint), norm_maker(maker)
    if not h:
        return True
    h = BRANDS.get(h, h)
    return bool(m) and (h in m or m in h)


def _brief(kb, report_nos: list[str]) -> list[dict]:
    out = []
    for no in report_nos[:TOP]:
        p = product_row(kb, no)
        if p:
            amounts = [f"{i['name']} {i['amount']:g} {i['unit']}" for i in p["ingredients"] if i["amount"] is not None]
            out.append({"report_no": p["report_no"], "name": p["name"], "manufacturer": p["manufacturer"],
                        "ingredients": amounts[:4] + (["…"] if len(amounts) > 4 else [])})
    return out


def _rank(kb, q: str, rows: list[tuple]) -> list[str]:
    demo = {r for (r,) in kb.execute("select report_no from demo_products")}
    rows = [r for r in rows if not _export(r[1])]
    rows.sort(key=lambda r: (r[2] != q, r[0] not in demo, -difflib.SequenceMatcher(None, q, r[2]).ratio(), len(r[2]),
                             r[0]))
    return [r[0] for r in rows]


def find_product(kb, text: str, report_no: str = "", exclude: tuple = ()) -> dict:
    """{match: exact|confirm|none, product (exact only), candidates (top 5 with manufacturer, amounts), total, why}."""
    if report_no:
        p = product_row(kb, report_no.strip())
        if p and p["report_no"] not in exclude:
            return {"match": "exact", "product": p, "candidates": _brief(kb, [p["report_no"]]), "total": 1,
                    "why": ["신고번호가 같음"]}
        return {"match": "none", "product": None, "candidates": [], "total": 0, "why": [NOT_FOUND_PRODUCT]}
    q = norm(text)
    if len(q) < 2:
        return {"match": "none", "product": None, "candidates": [], "total": 0, "why": [NOT_FOUND_PRODUCT]}
    rows = [r for r in catalog(kb) if r[0] not in exclude]
    domestic = [r for r in rows if not _export(r[1])]
    picked = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", text or "")     # 'name (maker)' as the suggestion box writes it
    if picked:
        fit = [r for r in rows if r[2] == norm(picked[1]) and _maker_fits(picked[2], r[3])]
        if len(fit) == 1:
            p = product_row(kb, fit[0][0])
            return {"match": "exact", "product": p, "candidates": _brief(kb, [p["report_no"]]), "total": 1,
                    "why": [f"이름이 목록과 같음(제조사 '{picked[2].strip()}' 확인)"]}
    supers = lambda n: [r for r in domestic if n in r[2] and r[2] != n]
    equal = [r for r in rows if r[2] == q]
    inside = [r for r in rows if len(r[2]) >= 4 and r[2] in q and r[2] != q]
    why: list[str] = []
    if equal or inside:
        if equal:
            top, leftover = equal, ""
        else:
            longest = max(len(r[2]) for r in inside)
            top = [r for r in inside if len(r[2]) == longest]
            leftover = _strip(q.replace(top[0][2], "", 1))
        fit = [r for r in top if _maker_fits(leftover, r[3])] if leftover else top
        if len(fit) > 1 and not leftover:
            why.append(f"이름이 같은 제품이 {len(fit)}개(제조사가 다름)")
        elif len(fit) > 1:
            why.append(f"이름이 같은 제품이 {len(fit)}개이고 '{leftover}'로 제조사를 가릴 수 없음")
        elif not fit:
            why.append(f"'{leftover}'에 맞는 제품을 목록에서 찾지 못함: 이름이 비슷한 제품만 있음")
        elif not leftover and supers(fit[0][2]):
            why.append(f"'{fit[0][1]}'로 시작하거나 그 이름이 들어간 다른 제품이 {len(supers(fit[0][2]))}개 더 있음")
        else:
            p = product_row(kb, fit[0][0])
            return {"match": "exact", "product": p, "candidates": _brief(kb, [p["report_no"]]), "total": 1,
                    "why": ["이름이 목록과 같음" + (f"(제조사 '{leftover}' 확인)" if leftover else "")]}
        pool = (fit or top) + [r for r in supers((fit or top)[0][2]) if r not in (fit or top)]
        if not fit:
            pool += [r for r in inside if r not in pool]
        return {"match": "confirm", "product": None, "candidates": _brief(kb, _rank(kb, q, pool)),
                "total": len(pool), "why": why}
    contains = [r for r in rows if q in r[2]]
    if contains:
        return {"match": "confirm", "product": None, "candidates": _brief(kb, _rank(kb, q, contains)),
                "total": len(contains), "why": [f"이름 일부만 맞음: '{text.strip()}'이(가) 들어간 제품 {len(contains)}개"]}
    words = [norm(w) for w in re.split(r"[\s,()/·]+", text or "") if len(norm(w)) >= 2]
    scored = []
    for r in rows:
        s = sum(len(w) for w in words if w in r[2])
        if s:
            scored.append((s, r))
    if scored:
        best = max(s for s, _ in scored)
        pool = [r for s, r in scored if s >= best * 0.6]
        pool = _rank(kb, q, pool)
        missing = [w for w in words if not any(w in norm(c["name"]) for c in _brief(kb, pool))]
        return {"match": "confirm", "product": None, "candidates": _brief(kb, pool), "total": len(pool),
                "why": ["같은 이름은 목록에 없음" + (f"('{', '.join(missing)}'은(는) 어느 후보에도 없음)" if missing else "")
                        + ": 비슷한 제품"]}
    close = difflib.get_close_matches(q, [r[2] for r in domestic], n=TOP, cutoff=0.75)
    if close:
        pool = [r for r in domestic if r[2] in close]
        return {"match": "confirm", "product": None, "candidates": _brief(kb, _rank(kb, q, pool)), "total": len(pool),
                "why": ["철자가 비슷한 제품"]}
    part = _bigram_pool(domestic, text)
    if part and _plausible_part(text, part[1]):
        pool, shared = part
        return {"match": "confirm", "product": None, "candidates": _brief(kb, _rank(kb, q, pool)), "total": len(pool),
                "why": [f"같은 이름은 목록에 없음: 이름 일부({', '.join(repr(b) for b in shared)})만 겹치는 제품. "
                        "상자의 제품명과 다르면 [목록에 없음]을 고르세요"]}
    return {"match": "none", "product": None, "candidates": [], "total": 0, "why": [NOT_FOUND_PRODUCT]}


def _bigrams(text: str) -> set[str]:
    """Hangul two-letter pieces of each word: '담백하루' → {'담백', '백하', '하루'} (Latin-only names give none)."""
    out = set()
    for w in re.findall(r"[가-힣]+", text or ""):
        out |= {w[i:i + 2] for i in range(len(w) - 1)}
    return out


def _bigram_pool(rows: list[tuple], text: str) -> tuple[list[tuple], list[str]] | None:
    """Last resort before 'none': products sharing the most Hangul pieces with the name (a brand the list does not
    know, e.g. '담백하루'). Returns (pool, the shared pieces) or None."""
    grams = _bigrams(text)
    if not grams:
        return None
    best, pool = 0, []
    for r in rows:
        n = sum(1 for g in grams if g in r[2])
        if n > best:
            best, pool = n, [r]
        elif n == best and n:
            pool.append(r)
    if not best:
        return None
    shared = sorted(g for g in grams if any(g in r[2] for r in pool[:50]))
    return pool, shared


def _plausible_part(text: str, shared: list[str]) -> bool:
    """Offer the partial-name candidates as a confirmation only when the shared piece looks like the generic half of a
    brand name ('담백' + '하루'): it sits at the start or end of a typed word and covers at least half the letters."""
    words = re.findall(r"[가-힣]+", text or "")
    edge = any(w.startswith(g) or w.endswith(g) for w in words for g in shared)
    covered = set()
    for w in words:
        for g in shared:
            i = w.find(g)
            while i >= 0:
                covered |= {(w, i), (w, i + 1)}
                i = w.find(g, i + 1)
    return edge and len(covered) * 2 >= sum(len(w) for w in words)


def suggest(kb, text: str, n: int = 8) -> dict:
    """Autocomplete for the '영양제 추가' box over the whole catalog: {items: [{value, name, manufacturer, report_no}],
    kind: contains|words|partial|none}. value carries the maker when several makers use the same name."""
    q = norm(text)
    if len(q) < 2:
        return {"items": [], "kind": "none"}
    rows = [r for r in catalog(kb) if not _export(r[1])]
    kind, pool = "contains", [r for r in rows if q in r[2]]
    if not pool:
        words = [norm(w) for w in re.split(r"[\s,()/·]+", text or "") if len(norm(w)) >= 2]
        scored = [(sum(len(w) for w in words if w in r[2]), r) for r in rows]
        best = max((s for s, _ in scored), default=0)
        if best and best >= len(q) * 0.5:
            kind, pool = "words", [r for s, r in scored if s >= best * 0.8]
    if not pool:
        part = _bigram_pool(rows, text)
        kind, pool = ("partial", part[0]) if part else ("none", [])
    ranked = sorted(pool, key=lambda r: (not r[2].startswith(q), -difflib.SequenceMatcher(None, q, r[2]).ratio(),
                                         len(r[2]), r[0]))
    counts: dict[str, int] = {}
    for r in rows:
        counts[r[2]] = counts.get(r[2], 0) + 1
    items, seen = [], set()
    for r in ranked:
        maker = re.sub(r"\(?주\)|㈜|주식회사|\(유\)|유한회사|농업회사법인|\d*공장", "", r[3] or "").strip(" ()")
        value = f"{r[1]} ({maker})" if maker else r[1]     # with the maker, a pick resolves to one record
        if value in seen:
            continue
        seen.add(value)
        items.append({"value": value, "name": r[1], "manufacturer": r[3], "report_no": r[0]})
        if len(items) >= n:
            break
    return {"items": items, "kind": kind, "total": len(pool)}


# --- medicines --------------------------------------------------------------------------------------------------------

def norm_drug(text: str) -> str:
    """Name + strength + form for matching: no spaces, no '(ingredient)', mg/밀리그램/밀리그람/㎎ → 'mg'."""
    t = re.sub(r"\(.*?\)|\(.*$|\s+", "", text or "")
    return re.sub(r"밀리그램|밀리그람|㎎", "mg", t).lower()


def drug_row(kb, item_seq: str) -> dict | None:
    row = kb.execute("select item_seq, name, atc, company from drugs where item_seq = ?", (item_seq,)).fetchone()
    if not row:
        return None
    ings = [i for (i,) in kb.execute("select name from drug_ingredients where item_seq = ?", (row[0],))]
    return {"item_seq": row[0], "name": row[1], "atc": row[2], "company": row[3], "ingredients": ings}


def _drug_brief(kb, seqs: list[str]) -> list[dict]:
    out = []
    for s in seqs[:TOP]:
        d = drug_row(kb, s)
        if d:
            out.append({k: d[k] for k in ("item_seq", "name", "company", "atc", "ingredients")})
    return out


def _strength(text: str) -> str:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(mg|밀리그램|밀리그람|㎎|마이크로그램|mcg|g)", text or "")
    return f"{float(m[1]):g}{'mg' if m[2] in ('mg', '밀리그램', '밀리그람', '㎎') else m[2]}" if m else ""


def match_drug(kb, drug_text: str, event_text: str = "", exclude: tuple = ()) -> dict:
    """{match, drug (exact only), candidates (top 5: item_seq, name, company, atc, ingredients), total, why}."""
    from .tools import lookup_drug
    hits = [h for h in lookup_drug(kb, drug_text, limit=15) if h["item_seq"] not in exclude]
    if exclude:          # '다른 제품이에요': other strengths of the same name, then other drugs with the same ingredient
        base_name = re.sub(r"[\d.]+\s*(mg|밀리그램|밀리그람|㎎|mcg|g)?\s*$", "", re.sub(r"\(.*$", "", drug_text or "")).strip()
        more = lookup_drug(kb, base_name, limit=15) if len(base_name) >= 2 else []
        ings = {i for (i,) in kb.execute(f"select name from drug_ingredients where item_seq in ({','.join('?' * len(exclude))})",
                                         list(exclude))}
        if ings:
            more += [{"item_seq": s_, "name": n} for s_, n in kb.execute(
                f"select d.item_seq, d.name from drugs d join drug_ingredients i using (item_seq) where i.name in "
                f"({','.join('?' * len(ings))}) and d.status = '정상' order by length(d.name), d.item_seq limit 15", sorted(ings))]
        seen = {h["item_seq"] for h in hits}
        hits += [h for h in more if h["item_seq"] not in exclude and h["item_seq"] not in seen
                 and not seen.add(h["item_seq"])]
    q, body = norm_drug(drug_text), norm_drug(event_text)
    # exact = the full name + strength is in what the person gave (the pharmacy text), not in the model's rewrite of it
    same = [h for h in hits if (norm_drug(h["name"]) in body if body else norm_drug(h["name"]) == q)]
    if len(same) > 1:        # the text names one of them in full; keep the longest (0.1mg vs 0.125mg never both fit)
        longest = max(len(norm_drug(h["name"])) for h in same)
        same = [h for h in same if len(norm_drug(h["name"])) == longest]
    if len(same) == 1:
        return {"match": "exact", "drug": drug_row(kb, same[0]["item_seq"]),
                "candidates": _drug_brief(kb, [same[0]["item_seq"]]), "total": 1, "why": ["약 이름·함량이 목록과 같음"]}
    why = []
    base = re.sub(r"[\d.]+(mg|mcg|g)?$", "", q)
    related = [h for h in hits if norm_drug(h["name"]).startswith(base[:3])] if len(base) >= 3 else hits
    if exclude:
        related += [h for h in hits if h not in related]
    if not related:      # a misspelt name: the prefix search found unrelated drugs; try the closest names instead
        names = _drug_names.setdefault(id(kb), [(norm_drug(n), s) for s, n in kb.execute(
            "select item_seq, name from drugs where status = '정상'")])
        close = difflib.get_close_matches(q, [n for n, _ in names], n=TOP, cutoff=0.7)
        related = [{"item_seq": s, "name": n} for c in close for n, s in names if n == c and s not in exclude][:TOP]
        if related:
            why.append("철자가 비슷한 약")
    if not related:
        return {"match": "none", "drug": None, "candidates": [], "total": 0, "why": [NOT_FOUND_DRUG]}
    st = _strength(drug_text)
    related = [h for h in related if not _export(h["name"])] or related
    if st and not exclude and not any(_strength(h["name"]) == st for h in related):
        why.append(f"처방의 함량({st})과 같은 약이 목록에 없음")
    if len(same) > 1:
        why.append("이름이 같은 약이 여럿")
    if not why:
        why.append(f"같은 이름의 다른 약 {len(related)}개" if exclude else f"이름이 정확히 같은 약이 없음: 비슷한 약 {len(related)}개")
    return {"match": "confirm", "drug": None, "candidates": _drug_brief(kb, [h["item_seq"] for h in related]),
            "total": len(related), "why": why}


# --- photo vs record ------------------------------------------------------------------------------------------------

def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


_UNIT = {"mg": 1.0, "밀리그램": 1.0, "g": 1000.0, "µg": 0.001, "μg": 0.001, "ug": 0.001, "mcg": 0.001,
         "마이크로그램": 0.001}


def _same_amount(a, ua: str, b, ub: str) -> bool:
    fa, fb = _UNIT.get((ua or "").strip().lower()), _UNIT.get((ub or "").strip().lower())
    if a is None or b is None:
        return True
    if fa and fb:
        a, b = a * fa, b * fb
    elif (ua or "").strip().lower() != (ub or "").strip().lower():
        return True              # units we cannot compare (IU vs µg RAE): not called a mismatch
    return abs(a - b) <= max(abs(b) * 0.1, 1e-9)


def _ing_key(name: str) -> str:
    return re.sub(r"및|과|와|의|합|총|함량|[+&]", "", _strip(name))


def _best_ingredient(name: str, rows: list[dict]) -> dict | None:
    """The DB ingredient row a label line means ('진세노사이드 Rg1, Rb1 및 Rg3의 합' ↔ '진세노사이드 Rg1·Rb1·Rg3의 합')."""
    key, best = _ing_key(name), (0.0, None)
    if not key:
        return None
    for r in rows:
        for cand in (r.get("name"), r.get("label_name")):
            k = _ing_key(cand or "")
            if not k:
                continue
            score = 1.0 if (key in k or k in key) else difflib.SequenceMatcher(None, key, k).ratio()
            if score > best[0]:
                best = (score, r)
    return best[1] if best[0] >= 0.75 else None


def compare_photo(kind: str, photo: dict | None, record: dict | None) -> list[str]:
    """What the photo shows that does not fit the DB record (name, manufacturer, label amounts), in words."""
    if not photo or not record:
        return []
    out = []
    if kind == "supplement":
        pn = norm(photo.get("name") or "")
        if pn and pn != norm(record["name"]) and norm(record["name"]) not in pn:
            out.append(f"사진의 제품명 '{photo.get('name')}' ≠ 목록 '{record['name']}'")
        pm = photo.get("manufacturer") or ""
        if pm and not _maker_fits(norm_maker(pm), record.get("manufacturer") or ""):
            out.append(f"사진의 제조사 '{pm}' ≠ 목록 '{record.get('manufacturer')}'")
        for ing in photo.get("ingredients") or []:
            a = _num(ing.get("amount"))
            if a is None:
                continue
            hit = _best_ingredient(ing.get("name") or "", record["ingredients"])
            if hit is None:
                continue
            if not _same_amount(a, ing.get("unit"), hit["amount"], hit["unit"]):
                out.append(f"{hit['name']}: 사진 {a:g} {ing.get('unit') or ''} ≠ 목록 {hit['amount']:g} {hit['unit']}".replace("  ", " "))
    else:
        pn = norm_drug(photo.get("drug_name") or "")
        rn = norm_drug(record["name"])
        if pn and pn != rn and pn not in rn and rn not in pn:
            out.append(f"사진의 약 이름 '{photo.get('drug_name')}' ≠ 목록 '{record['name']}'")
    return out
