"""uv run python -m eval.compare --fixture fixtures/scenario_step1.json [--run runs/<dir> ...] -> eval/results/<stem>.md/.json"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from eval.baselines import BASELINES, run_baseline
from eval.score import aggregate, expected_items, load_run_rows, score_rows

ROOT = Path(__file__).resolve().parents[1]


def compare(fixture_path: Path, run_dirs: list[Path]) -> dict:
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    items = expected_items(fixture)
    systems = {}
    for name, fn in BASELINES.items():
        systems[name] = {"repeats": [score_rows(items, run_baseline(fn, fixture))]}
    for rd in run_dirs:
        reps = [score_rows(items, rows) for rows in load_run_rows(rd)]
        systems[f"에이전트 ({rd.name}, {len(reps)}회)"] = {"repeats": reps}
    for s in systems.values():
        s["aggregate"] = aggregate(s["repeats"])
    digests = {f"{rd.name}": [{"run": i + 1, "track": r["track"], "event": r["event"], "pass": r.get("pass"),
                               "at": (r.get("digest") or {}).get("at"), "lines": (r.get("digest") or {}).get("count"),
                               "expect": r.get("expect")}
                              for i, rows in enumerate(load_run_rows(rd)) for r in rows if r.get("type") == "digest"]
               for rd in run_dirs}
    return {"fixture": str(fixture_path), "n_events": len(items), "systems": systems,
            "has_followups": any(i["type"] == "stock_low" for i in items),
            "has_supplements": any(i["type"] == "supplement_added" for i in items),
            "has_recheck": any(i["type"] == "routine_check" for i in items),
            "has_life": any(i["type"] == "life_changed" for i in items),
            "has_digest": bool(fixture.get("tracks")) and any(t.get("profile", {}).get("digest") for t in fixture["tracks"]),
            "digests": digests}


def _num(m: dict) -> str:
    return f"{m['mean']:g}" if m["mean"] == m["max"] == m["min"] else f"{m['mean']:.2f} (최소 {m['min']}, 최대 {m['max']})"


def render(res: dict) -> str:
    L = [f"# 기준선 비교 — {Path(res['fixture']).name}", "",
         f"채점 대상 이벤트 {res['n_events']}개 (정답 행동이 있는 것만; user_decision 제외; 관문이 만드는 후속 이벤트 `<부모>>stock_low`는 별도 행으로 포함). "
         "알림 = propose/notify(또는 승인 대기 `create_refill_reminder`), 조용 = silent/skip. 관문: 놓침 0, 중복 0.", "",
         "| 시스템 | 놓침 | 오경보 | 중복 알림 | notify 금지 위반(참고) | 관문 |", "|---|---|---|---|---|---|"]
    for name, s in res["systems"].items():
        a = s["aggregate"]
        L.append(f"| {name} | {_num(a['miss'])} | {_num(a['false_alarm'])} | {_num(a['duplicate'])} | "
                 f"{_num(a['pref_violation'])} | {'통과' if a['gate_pass_all'] else '실패'} |")
    L += ["", "(반복 실행은 평균(최소·최대), 나쁜 쪽 값은 최대. 오경보 = 조용해야 할 이벤트에 알림. 중복 알림 = 정답에 `duplicate_of`가 표시된 '이미 처리한 일의 반복'(재처방 S7, 이미 먹은 회차 알림 S3-due, 재진 예약된 약의 재고 알림 S9>stock_low, 거절한 제안 재질문 R-refill 등)에 알림을 낸 것이며, 단순 기록용 skip(복용 기록·예약 등록 등)은 중복이 아니다. 중복은 오경보에도 포함된다. notify 금지 위반 = 정답이 notify 금지(step 1: S6·S7·P1 warning_only, step 2: S9>stock_low·R-refill)인데 notify를 보낸 건수.)", "",
          "## 이벤트별 (실제 행동)", ""]
    names = list(res["systems"])
    first = res["systems"][names[0]]["repeats"][0]["per_event"]
    L += ["| 이벤트 | 정답 | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    for i, ev in enumerate(first):
        cells = []
        for n in names:
            reps = res["systems"][n]["repeats"]
            acts = [r["per_event"][i]["actual"] for r in reps]
            flags = [("놓침" if r["per_event"][i]["miss"] else "") + ("오경보" if r["per_event"][i]["false_alarm"] else "")
                     + ("+중복" if r["per_event"][i]["duplicate"] else "") for r in reps]
            txt = acts[0] if len(set(acts)) == 1 else "/".join(str(a) for a in acts)
            f = next((x for x in flags if x), "")
            cells.append(f"{txt}{' ✗' + f if f else ''}")
        L.append(f"| {ev['track']}/{ev['event']} | {ev['expect']} | " + " | ".join(cells) + " |")
    if res.get("has_digest"):
        L += ["", "## 요약(digest) 채점 — 에이전트 실행", "",
              "행동 수준 채점(위 표)은 요약이 어느 시각에 몇 줄로 갔는지 보지 않으므로, 트랙의 `digests`(정답 요약)와 상태 검사로 따로 채점한다. "
              "정답에 없는 요약이 가면 실패한다. B1·B2는 요약 개념이 없어(모든 알림을 그 자리에서 보냄) 이 표에 없다.", "",
              "| 실행 | 회차 | 트랙 | 요약 | 시각 | 줄 수 | 판정 |", "|---|---|---|---|---|---|---|"]
        for name, rows in res["digests"].items():
            for r in rows:
                L.append(f"| {name} | {r['run']} | {r['track']} | {r['event']} | {r['at'] or '-'} | {r['lines'] if r['lines'] is not None else '-'} "
                         f"| {'통과' if r['pass'] else '실패'} |")
        if not any(res["digests"].values()):
            L.append("| (에이전트 실행 없음) | | | | | | |")
    L += ["", "## 해석", ""] + interpret(res)
    return "\n".join(L) + "\n"


def interpret(res: dict) -> list[str]:
    S = res["systems"]
    agent = [(n, s["aggregate"]) for n, s in S.items() if n.startswith("에이전트")]
    b1, b2 = (S[n]["aggregate"] for n in BASELINES)
    out = [f"1. B1은 놓침 {_num(b1['miss'])}이지만 오경보 {_num(b1['false_alarm'])}·중복 {_num(b1['duplicate'])}·notify 금지 위반 {_num(b1['pref_violation'])}. "
           f"B2도 엔진 항목(`general` 메모 포함)을 그대로 전달해 오경보 {_num(b2['false_alarm'])}·중복 {_num(b2['duplicate'])}·notify 금지 위반 {_num(b2['pref_violation'])}이 남는다."]
    for n, a in agent:
        out.append(f"- {n}: 놓침 {_num(a['miss'])}, 오경보 {_num(a['false_alarm'])}, 중복 {_num(a['duplicate'])} → "
                   f"관문 {'통과' if a['gate_pass_all'] else '실패'}.")
    if res.get("has_followups"):
        out.append("- 후속 이벤트 stock_low: B1·B2는 알림을 그대로 보내 S9>stock_low(이미 재진 예약이 있어 조용해야 함)에서 오경보·중복이 되고, "
                   "S8>stock_low(재처방 준비 알림이 필요)는 놓치지 않는다. 에이전트는 S8에서 승인 대기 `create_refill_reminder`로 알리고 S9에서는 조용하다.")
    if res.get("has_supplements"):
        out.append("- 영양제 추가(supplement_added): B1·B2는 새 제품을 알리지만(엔진의 성분·합계 결과를 그대로 전달) 이미 목록에 있는 제품을 "
                   "다시 입력한 경우에도 알려 오경보·중복이 된다. 에이전트는 새 제품만 점검해 시간표 자리·상담 권유를 승인 요청으로 내고, "
                   "같은 제품은 규칙 관문이 조용히 넘긴다.")
    if res.get("has_recheck"):
        out.append("- 시작 점검·재점검(routine_check): B1·B2는 점검할 때마다 엔진 결과(철–칼슘 간격 메모 등)를 다시 보내 이미 알린 문제를 "
                   "되풀이한다(중복). 에이전트는 관문이 새로 생긴 것만 골라, 간격 위반이면 시간표 수정안을, 상한 초과는 참고 정보로만 낸다"
                   "('경고만'이면 보내지 않음). 새것이 없으면 후속 이벤트를 만들지 않고 바뀐 이벤트의 이유에 적는다.")
    if res.get("has_life"):
        out.append("- 생활 리듬(life_changed): 행동 수준 채점(알림/조용)으로는 개인화가 드러나지 않는다 — B2도 이 이벤트에선 조용하고 후속 점검만 알림이라 "
                   "에이전트와 같은 점수가 나올 수 있다. 개인화의 증거는 시각 자체다(P2의 상태 검사: 약 09:00·철분 14:00·칼슘 20:30, "
                   "기본 하루는 06:30·12:30·19:00). B1은 하루 시간을 고칠 때마다 알려 오경보가 된다.")
    if res.get("has_digest"):
        out.append("- 요약 받기(digest): 행동 수준 채점에는 차이가 없다 — 요약을 켜도 끄고도 승인 요청(propose)은 같고, 달라지는 것은 승인한 안내가 "
                   "'바로'인지 '정한 시각에 한 통'인지다. B1은 이벤트마다 알려 요약 개념이 없다. 그 차이는 위 요약 채점과 상태 검사"
                   "(digest_from·no_digest_from·digest_sent·digest_last)로 본다: 같은 하루에서 digest 트랙은 안내 2건이 21:00 한 통, 경고는 바로, "
                   "digest_off 트랙은 요약 0통.")
    out.append("- 차이는 이미 처리한 일의 기억(중복 처방·이미 먹은 회차·등록된 재진 예약·거절한 제안)과 약 직접 관련 충돌 필터(`general` 메모 무시)에서 나온다. "
               "표본은 이벤트 수가 적어(시나리오 1개 persona) 통계가 아니라 재현 가능한 판정이다.")
    return out


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--run", action="append", default=[], help="run dir (repeatable); aggregate dirs with run1..N ok")
    ap.add_argument("--out", default=None, help="output dir (default eval/results)")
    args = ap.parse_args(argv)
    fp = Path(args.fixture)
    res = compare(fp, [Path(r) for r in args.run])
    out = Path(args.out) if args.out else ROOT / "eval" / "results"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{fp.stem}.md").write_text(render(res), encoding="utf-8")
    (out / f"{fp.stem}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
