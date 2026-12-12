"""The judgment evaluation (eval.compare) as a LangSmith Evaluation: dataset + one experiment per system.

    uv run python scripts/langsmith_eval.py --fixture demo                      # agent (Haiku) + B1 + B2
    uv run python scripts/langsmith_eval.py --fixture recheck --model anthropic:claude-haiku-5-5
    uv run python scripts/langsmith_eval.py --fixture demo --systems B1,B2      # baselines only (free)
    uv run python scripts/langsmith_eval.py --fixture demo --agent-run runs/demo_haiku_x2   # score a saved run
    uv run python scripts/langsmith_eval.py --fixture demo --offline            # no upload: local totals only

Design: the events of a track depend on the state left by the earlier ones (stock, schedule, rejected proposals),
so an example cannot be replayed alone. Each system runs the whole fixture once, in order, with the real code
(agent.run.run_once = rule gate + Deep Agents agent; eval.baselines.run_baseline for B1/B2). The evaluate() target
then returns that run's row for the example's (track, event). Evaluators: eval.judgments (eval.score.score_rows).
Needs LANGSMITH_API_KEY (from .env). The agent run is traced to LANGSMITH_PROJECT as usual.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.baselines import BASELINES, run_baseline  # noqa: E402
from eval.judgments import METRICS, build_examples, judgment, row_output, totals  # noqa: E402
from eval.score import expected_items, load_run_rows, score_rows  # noqa: E402

FIXTURES = {"demo": ROOT / "fixtures" / "scenario_demo.json", "recheck": ROOT / "fixtures" / "scenario_recheck.json"}
DATASET = "pill-so-good-judgments-{}"
SYSTEM_KEYS = {"B1": "B1 항상 알림", "B2": "B2 엔진 그대로 전달"}
PREFIX = {"agent": "agent", "B1": "B1-always-notify", "B2": "B2-engine-passthrough"}


def sync_dataset(client, name: str, examples: list[dict], fixture_name: str) -> str:
    """Create the dataset if missing; create missing examples, update changed ones, delete stale ones (by fixed id)."""
    if client.has_dataset(dataset_name=name):
        ds = client.read_dataset(dataset_name=name)
    else:
        ds = client.create_dataset(name, description=(
            f"Pill so good: scored judgments of fixtures/{fixture_name} (mock persona, no real user data). "
            "One example per scored event; reference = expected action from the fixture."))
    have = {str(e.id): e for e in client.list_examples(dataset_id=ds.id)}
    want = {e["id"]: e for e in examples}
    new = [e for i, e in want.items() if i not in have]
    changed = [e for i, e in want.items() if i in have and
               (have[i].inputs != e["inputs"] or have[i].outputs != e["outputs"])]
    stale = [i for i in have if i not in want]
    if new:
        client.create_examples(dataset_id=ds.id, examples=new)
    if changed:
        client.update_examples(dataset_id=ds.id, updates=changed)
    if stale:
        client.delete_examples(stale)
    print(f"dataset {name}: {len(want)} examples (new {len(new)}, updated {len(changed)}, removed {len(stale)})")
    return str(ds.id)


def agent_rows(fixture: dict, model_name: str, fixture_key: str) -> tuple[list[dict], dict]:
    from agent.graph import load_model, model_label
    from agent.run import PRICE, run_once
    model = load_model(model_name)
    label = model_label(model)
    out = ROOT / "runs" / f"ls_{fixture_key}_{datetime.now():%Y%m%d_%H%M%S}"
    rows = run_once(fixture, model, out)
    tin = sum(r["tokens"]["input"] for r in rows)
    tout = sum(r["tokens"]["output"] for r in rows)
    cost = tin * PRICE["input"] + tout * PRICE["output"]
    meta = {"model": label, "run_dir": out.relative_to(ROOT).as_posix(), "tokens_in": tin, "tokens_out": tout,
            "cost_usd_est": round(cost, 4), "replay_pass": sum(bool(r["pass"]) for r in rows), "replay_rows": len(rows)}
    (out / "summary.json").write_text(json.dumps([{k: v for k, v in r.items() if k not in ("config", "before", "seen", "ctx")}
                                                  for r in rows], ensure_ascii=False, indent=1, default=str),
                                      encoding="utf-8")
    return rows, meta


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", choices=sorted(FIXTURES), default="demo")
    ap.add_argument("--systems", default="agent,B1,B2", help="comma list of agent,B1,B2")
    ap.add_argument("--model", default="anthropic:claude-haiku-5-5", help="agent model (stub = free dry run)")
    ap.add_argument("--agent-run", default=None, help="score a saved run dir (first repeat) instead of running the agent")
    ap.add_argument("--offline", action="store_true", help="no LangSmith: print local totals only")
    ap.add_argument("--suffix", default="", help="extra experiment-name suffix, e.g. -dryrun")
    args = ap.parse_args(argv)

    fp = FIXTURES[args.fixture]
    fixture = json.loads(fp.read_text(encoding="utf-8"))
    dataset = DATASET.format(args.fixture)
    examples = build_examples(fixture, fp.name, dataset)
    items = expected_items(fixture)
    assert len(examples) == len(items)

    systems = [s.strip() for s in args.systems.split(",") if s.strip()]
    runs: dict[str, tuple[list[dict], dict]] = {}
    for s in systems:
        if s in SYSTEM_KEYS:
            runs[s] = (run_baseline(BASELINES[SYSTEM_KEYS[s]], fixture), {"system": SYSTEM_KEYS[s]})
        elif s == "agent":
            if args.agent_run:
                runs[s] = (load_run_rows(args.agent_run)[0], {"run_dir": args.agent_run, "model": "saved run"})
            else:
                runs[s] = agent_rows(fixture, args.model, args.fixture)
        else:
            ap.error(f"unknown system {s}")

    # local totals with eval.score (the reference numbers) and with the per-example evaluators (must agree)
    local = {}
    for s, (rows, meta) in runs.items():
        ref = score_rows(items, rows)
        by = {(r["track"], r["event"]): r for r in rows}
        outs = [row_output(by.get((e["inputs"]["track"], e["inputs"]["event_id"]))) for e in examples]
        tot = {r["key"]: r["score"] for r in totals(outs, [e["outputs"] for e in examples])["results"]}
        assert all(tot[f"total_{k}"] == ref[k] for k in METRICS), (s, tot, ref)
        local[s] = (by, ref)
        extra = f" (model {meta.get('model')}, cost ~${meta['cost_usd_est']}, {meta['run_dir']})" if "cost_usd_est" in meta else ""
        print(f"{args.fixture} {s}: n={ref['n']} miss/false_alarm/duplicate = "
              f"{ref['miss']}/{ref['false_alarm']}/{ref['duplicate']}{extra}")
    if args.offline:
        return 0

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=True)
    from langsmith import Client, evaluate
    client = Client()
    sync_dataset(client, dataset, examples, fp.name)

    for s, (rows, meta) in runs.items():
        by = local[s][0]

        def target(inputs: dict, _by=by) -> dict:
            # cached lookup: the whole track already ran once in order (see module docstring)
            return row_output(_by.get((inputs["track"], inputs["event_id"])))

        prefix = f"{PREFIX[s]}{'-' + args.model.split(':')[-1] if s == 'agent' and not args.agent_run else ''}" \
                 f"-{args.fixture}{args.suffix}"
        res = evaluate(target, data=dataset, evaluators=[judgment], summary_evaluators=[totals],
                       experiment_prefix=prefix, max_concurrency=4, client=client,
                       description=f"{s} on {fp.name}: target = row of one in-order replay of the whole fixture",
                       metadata={"system": s, "fixture": fp.name, "cached_track_run": True,
                                 **{k: v for k, v in meta.items()}})
        print(f"experiment {res.experiment_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
