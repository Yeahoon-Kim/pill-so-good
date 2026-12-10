"""Which prescriptions get a refill reminder (stock_low).

Whitelist: ATC groups of medicines a person keeps taking for months or for life, so running out matters and a
new prescription is needed before it does. Chosen by reviewing every ATC group in the demo drug DB
(scripts/survey_chronic.py → docs/chronic_survey.md).

Safety net for chronic medicines outside the list: one fill of ≥ LONG_FILL_DAYS days, or the same medicine
received more than once, also counts as "keeps taking it". Everything else (antibiotics, pain relievers,
cold medicine, short courses) is finished and stopped: the stock is still counted and shown, but no reminder.
"""

LONG_FILL_DAYS = 28

# ATC prefix → why it is kept up (Korean, shown in the reason text). Matched by prefix, longest first.
CHRONIC_ATC: dict[str, str] = {
    "A07E": "염증성 장질환 유지 치료",
    "A10": "당뇨병 약",
    "A11CC03": "활성형 비타민 D(알파칼시돌)",
    "A11CC04": "활성형 비타민 D(칼시트리올)",
    "B01AA": "항응고제(와파린)",
    "B01AC": "항혈소판제",
    "B01AE": "항응고제(직접 트롬빈 억제)",
    "B01AF": "항응고제(Xa 억제)",
    "C01A": "강심제(디곡신)",
    "C01B": "부정맥 약",
    "C01D": "협심증 약(질산염 등)",
    "C01EB": "협심증 약(트리메타지딘 등)",
    "C02": "혈압약",
    "C03A": "이뇨제(혈압·심부전)",
    "C03B": "이뇨제(혈압·심부전)",
    "C03C": "이뇨제(혈압·심부전)",
    "C03D": "이뇨제(혈압·심부전)",
    "C03E": "이뇨제(혈압·심부전)",
    "C07": "베타차단제(혈압·심장)",
    "C08": "칼슘채널차단제(혈압)",
    "C09": "혈압약(ACE 억제제·ARB)",
    "C10": "고지혈증 약",
    "G03A": "피임약",
    "G03C": "여성호르몬 보충",
    "G03F": "여성호르몬 보충",
    "G04BD": "과민성 방광 약",
    "G04C": "전립선비대증 약",
    "H03A": "갑상선 호르몬",
    "H03B": "항갑상선제",
    "H05AA": "골다공증 주사(부갑상선호르몬)",
    "J05AE": "HIV 약",
    "J05AF": "HIV·B형간염 약",
    "J05AG": "HIV 약",
    "J05AJ": "HIV 약",
    "J05AR": "HIV 약",
    "L01E": "표적항암제(먹는 약)",
    "L02B": "호르몬 항암제(타목시펜 등)",
    "L04A": "면역억제제",
    "M01C": "류마티스·윌슨병 약(페니실라민)",
    "M04AA": "통풍 예방(요산 생성 억제)",
    "M05B": "골다공증 약",
    "N03A": "항경련제(뇌전증)",
    "N04": "파킨슨병 약",
    "N05A": "조현병·양극성장애 약",
    "N06A": "항우울제",
    "N06BA": "ADHD 약",
    "N06DA": "치매 약",
    "N07AA": "중증근무력증 약",
    "P01BA": "루푸스·류마티스 약(히드록시클로로퀸)",
    "R03AK": "천식·COPD 흡입제(복합)",
    "R03AL": "COPD 흡입제(복합)",
    "R03BA": "천식 흡입 스테로이드",
    "R03BB": "COPD 흡입제(항콜린)",
    "R03DA": "천식·COPD 약(테오필린)",
    "R03DC": "천식 약(몬테루카스트)",
    "S01E": "녹내장 안약",
    "V03AE": "신장질환 약(인·칼륨 결합제)",
}
_PREFIXES = sorted(CHRONIC_ATC, key=len, reverse=True)


def chronic_class(atc: str | None) -> tuple[str, str] | None:
    """(prefix, label) if the ATC code is in the whitelist."""
    if not atc:
        return None
    return next(((p, CHRONIC_ATC[p]) for p in _PREFIXES if atc.startswith(p)), None)


def refill_basis(atc: str | None, fill_days: int | None, fills: int) -> tuple[bool, str]:
    """Whether running low on this medicine should lead to a refill reminder, and why (Korean)."""
    hit = chronic_class(atc)
    if hit:
        return True, f"계속 먹는 약({hit[1]}, ATC {hit[0]})"
    if fill_days and int(fill_days) >= LONG_FILL_DAYS:
        return True, f"계속 먹는 약 목록에는 없지만 한 번에 {int(fill_days)}일분(기준 {LONG_FILL_DAYS}일 이상) 처방"
    if fills > 1:
        return True, f"계속 먹는 약 목록에는 없지만 같은 약을 {fills}번 처방받음"
    return False, (f"다 먹으면 끝나는 약으로 봄: 계속 먹는 약 목록에 없고, {int(fill_days) if fill_days else '?'}일분 "
                   f"한 번 처방(기준 {LONG_FILL_DAYS}일 미만)")
