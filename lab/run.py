"""Run local integrations before loading the nine labels. No API key needed."""

import json
from hashlib import sha256
from pathlib import Path

from .provider import provider
from .workloads import CASES, FAULTS, FIXES, LEVELS, execute

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "lab"
EXPECTED = ROOT / "lab" / "expected"


def verify():
    if not __debug__:
        raise RuntimeError("Replays require Python assertions")
    for row in (ROOT / "lab/frozen.sha256").read_text().splitlines():
        digest, name = row.split()
        if name.startswith("byok_watch/"):
            name = "src/" + name
        if sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Locked file changed: " + name)


def one_run():
    matrix = []
    with provider() as srv:
        for i, fn in enumerate(CASES):
            pair = {}
            for fixed in (False, True):
                group = {mode: execute(srv, fn, fixed, mode) for mode in LEVELS}
                for r in group.values():
                    assert r["outcome"] == (FIXES if fixed else FAULTS)[i], (
                        fn.__name__,
                        r["outcome"],
                    )
                    assert r["statuses"] == group["off"]["statuses"]
                pair["healthy" if fixed else "fault"] = group
            matrix.append({"workload": fn.__name__, **pair})
    return matrix


def score(matrix, labels):
    assert len(labels) == len(matrix) == 9
    # Guard against a changed ordering in the two frozen lists.
    assert [r["key"] for r in labels] == "103 106 107 120 2007 2011 4004 5013 5083".split()
    results = {}
    for level in LEVELS[1:]:
        totals = dict(
            final_match=0,
            any_match=0,
            wrong=0,
            abstain=0,
            healthy_alerts=0,
            baseline_matches=0,
            requests=0,
        )
        for case, label in zip(matrix, labels, strict=True):
            record = case["fault"][level]
            events = record["events"]
            final = events[-1]["code"] if events else "unknown"
            accepted = label["accepted"]
            verdict = "final_match" if final in accepted else "abstain" if not events else "wrong"
            totals[verdict] += 1
            totals["any_match"] += int(any(e["code"] in accepted for e in events))
            baselines = [e["baseline"] for e in events if e["baseline"] != "unknown"]
            totals["baseline_matches"] += int(bool(baselines) and baselines[-1] in accepted)
            totals["healthy_alerts"] += int(bool(case["healthy"][level]["events"]))
            totals["requests"] += len(record["statuses"]) + len(case["healthy"][level]["statuses"])
            record.update(final=final, score=verdict)
            case.update(label)
        results[level] = totals
    return results


def main():
    verify()
    trials = [one_run() for _ in range(3)]
    assert trials[0] == trials[1] == trials[2]
    matrix = trials[0]
    scores = score(matrix, json.loads((ROOT / "lab/answer_key.json").read_text()))
    data = dict(
        trials=len(trials),
        identical=True,
        levels=scores,
        cases=matrix,
        total_workflows=3 * 9 * 2 * len(LEVELS),
        total_requests=3 * len(LEVELS) * scores["deep"]["requests"],
    )
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "benchmark.json").write_text(json.dumps(data, indent=2) + "\n")
    if data != json.loads((EXPECTED / "benchmark.json").read_text()):
        raise ValueError(f"Replay changed. Inspect {OUT / 'benchmark.json'}")
    print("All case outcomes, ordered alerts and request counts match the snapshot.")
    for mode, stats in scores.items():
        print(f"{mode:10s} {stats['final_match']}/9 final, {stats['any_match']}/9 at any point")
    print(
        "Identical trials:",
        len(trials),
        "Workflows:",
        data["total_workflows"],
        "HTTP requests:",
        data["total_requests"],
    )


if __name__ == "__main__":
    main()
