"""Survey every ATC group in the demo drug DB against the refill whitelist (agent/chronic.py).

    uv run python -m scripts.survey_chronic   → docs/chronic_survey.md
"""
import sqlite3
from collections import defaultdict
from pathlib import Path

from agent.chronic import CHRONIC_ATC, LONG_FILL_DAYS, chronic_class

ROOT = Path(__file__).resolve().parents[1]
RX = "전문의약품"

# Borderline groups left out of the list on purpose: the safety net (long fill / refill) catches the
# long-term cases, and a short fill of these is usually a finished course.
BORDERLINE = {
    "A02B": "위산 억제제: 며칠~몇 주 치료가 많고, 역류성 식도염 장기 복용은 긴 처방·재처방으로 잡힘",
    "A05A": "우르소데옥시콜산: 담석 용해·간 질환에 장기도 단기도 씀",
    "A12B": "칼륨 보충: 이뇨제와 함께 장기 복용할 때만 해당",
    "B03X": "빈혈 주사(EPO): 병원에서 맞는 주사",
    "C04A": "말초혈관 확장제: 증상 따라 기간이 다양",
    "H02A": "먹는 스테로이드: 대부분 단기, 장기는 긴 처방으로 잡힘",
    "J04A": "결핵 약: 6개월 이상이지만 끝나는 치료. 보통 28일분 이상이라 안전망에 걸림",
    "N02C": "편두통 약: 발작 시 복용이 대부분",
    "N05B": "항불안제: 단기 처방 원칙, 장기는 안전망",
    "N05C": "수면제: 단기 처방 원칙, 장기는 안전망",
    "N06D": "N06DX(은행잎 등)는 보조 치료라 제외, N06DA(치매 약)만 포함",
    "R03A": "R03AC(속효성 흡입제)는 증상 시 사용이라 제외, 복합 흡입제(R03AK·AL)만 포함",
    "A11C": "비타민 D: 콜레칼시페롤(일반 비타민 D)은 보충제라 제외, 활성형(알파칼시돌·칼시트리올)만 포함",
    "D10B": "여드름 약(이소트레티노인): 몇 달 치료 후 끝남",
    "L01E": "표적항암제: 먹는 약은 장기 복용이라 포함(주사는 병원 투여라 재고 무관)",
}


def main() -> None:
    c = sqlite3.connect(ROOT / "data" / "demo.sqlite")
    names = dict(c.execute("select atc_prefix, name_ko from atc_names"))
    g = defaultdict(lambda: {"all": 0, "rx": 0, "in": 0, "rx_in": 0, "pref": set()})
    no_atc = 0
    for atc, otc in c.execute("select atc, otc from drugs"):
        if not atc:
            no_atc += 1
            continue
        k = g[atc[:4]]
        hit = chronic_class(atc)
        k["all"] += 1
        k["rx"] += otc == RX
        if hit:
            k["in"] += 1
            k["rx_in"] += otc == RX
            k["pref"].add(hit[0])
    total = sum(v["all"] for v in g.values())
    rx = sum(v["rx"] for v in g.values())
    rx_in = sum(v["rx_in"] for v in g.values())
    full = sum(1 for v in g.values() if v["in"] and v["in"] == v["all"])
    part = sum(1 for v in g.values() if v["in"] and v["in"] < v["all"])
    out = [
        "# 계속 먹는 약 목록: 의약품 DB 전수조사",
        "",
        f"`data/demo.sqlite`의 의약품 {total + no_atc:,}개 중 ATC 코드가 있는 {total:,}개를 ATC 3단계 묶음 {len(g)}개로 "
        f"나눠 하나씩 판단했다(ATC 없음 {no_atc:,}개는 목록 밖 → 안전망 규칙만 적용). 생성: `scripts/survey_chronic.py`.",
        "",
        "## 규칙",
        "",
        "약이 떨어져 갈 때(남은 일수 ≤ 기준) 재처방 알림을 만드는 경우:",
        f"1. ATC가 아래 **계속 먹는 약 목록**에 들어감 ({len(CHRONIC_ATC)}개 묶음, `agent/chronic.py`), 또는",
        f"2. 목록 밖이어도 한 번에 {LONG_FILL_DAYS}일분 이상 받았거나, 같은 약을 두 번 이상 받음(안전망).",
        "",
        "그 밖의 약(항생제·진통제·감기약 등)은 남은 개수만 계산해 보여 주고 알림은 만들지 않는다.",
        "",
        "## 결과 요약",
        "",
        f"- 전문의약품 {rx:,}개 중 목록에 드는 약 **{rx_in:,}개 ({rx_in / rx:.0%})**.",
        f"- ATC 3단계 묶음: 전부 포함 {full}개, 일부만 포함 {part}개, 제외 {len(g) - full - part}개.",
        "",
        "## 계속 먹는 약 목록",
        "",
        "| ATC | 이유 | 약 개수(전문/전체) |",
        "|---|---|---|",
    ]
    cnt = defaultdict(lambda: [0, 0])
    for atc, otc in c.execute("select atc, otc from drugs where atc is not null and atc != ''"):
        hit = chronic_class(atc)
        if hit:
            cnt[hit[0]][0] += otc == RX
            cnt[hit[0]][1] += 1
    for p, why in CHRONIC_ATC.items():
        out.append(f"| {p} | {why} | {cnt[p][0]:,}/{cnt[p][1]:,} |")
    out += ["", "## 일부러 뺀 경계 사례", "", "| ATC | 이유 |", "|---|---|"]
    out += [f"| {k} | {v} |" for k, v in BORDERLINE.items()]
    out += ["", "## 전체 ATC 3단계 묶음 판단", "", "| ATC | 이름 | 약 개수(전문/전체) | 판단 |", "|---|---|---|---|"]
    for a3 in sorted(g):
        v = g[a3]
        if v["in"] == v["all"] and v["in"]:
            d = "포함"
        elif v["in"]:
            d = f"일부 포함({', '.join(sorted(v['pref']))}) {v['in']:,}/{v['all']:,}"
        else:
            d = "제외 — 경계 사례" if a3 in BORDERLINE else "제외"
        nm = names.get(a3) or names.get(a3[:3]) or ""
        out.append(f"| {a3} | {nm} | {v['rx']:,}/{v['all']:,} | {d} |")
    (ROOT / "docs" / "chronic_survey.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"rx {rx} rx_in {rx_in} groups {len(g)} full {full} part {part}")


if __name__ == "__main__":
    main()
