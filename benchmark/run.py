"""Offline replication. Run with Python 3.10 or later."""

import argparse
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "frozen"
sys.dont_write_bytecode = True


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_integrity():
    for stage in ("plan", "frozen", "sample", "signals", "reference"):
        for line in (HERE / (stage + ".sha256")).read_text().splitlines():
            digest, filename = line.split(maxsplit=1)
            require(
                sha256((HERE / filename).read_bytes()).hexdigest() == digest,
                "Changed locked input: " + filename,
            )
    sample = json.loads((HERE / "sample.json").read_text())
    exclusions = set((HERE / "exclusions.sha256").read_text().split())

    def h(url):
        return sha256(url.lower().encode()).hexdigest()

    old = json.loads((FROZEN / "reference.json").read_text())
    require(
        len(exclusions) == 1099 and all(h(r["issue"]) in exclusions for r in old),
        "Exclusion list differs from protocol",
    )
    require(
        len(sample) == 50 and not any(h(x["url"]) in exclusions for x in sample.values()),
        "Case overlap or unexpected sample size",
    )

    def repo(x):
        return x["url"].lower().split("/issues/")[0]

    require(max(Counter(repo(x) for x in sample.values()).values()) <= 4, "Repo limit")
    require(max(Counter((k[0], repo(x)) for k, x in sample.items()).values()) <= 3, "Group limit")
    for r in json.loads((HERE / "reference.json").read_text()):
        x = sample[r["key"]]
        require(
            (r["issue"], r["opened"], r["closed"], r["reason_closed"])
            == (x["url"], x["opened"], x["closed"], x["reason"]),
            "Reference manifest changed",
        )


check_integrity()
sys.path.insert(0, str(FROZEN))
import evaluate as engine  # noqa: E402
from diagnose import diagnose  # noqa: E402


def evaluate_at(directory):
    # Only redirect the data directory. Prediction and scoring use the original modules.
    engine.HERE = directory
    inputs = engine.read("signals.json")
    minimal = [{"key": str(i), "observed": r["observed"]} for i, r in enumerate(inputs)]
    require(
        list(engine.predict(minimal).values()) == list(engine.predict(inputs).values()),
        "Prediction depends on metadata",
    )
    return engine.evaluate()


def subset(rows):
    confirmed = [r for r in rows if r["grade"] == "follow-up"]
    observable = [r for r in confirmed if r["provenance"] not in ("source", "fixture")]

    def score(group):
        scores = {
            name: sum(r["match"][name] for r in group) for name in ("basic", "cheap", "richer")
        }
        pairs = {}
        for base in ("basic", "cheap"):
            wins = [r["key"] for r in group if r["match"]["richer"] and not r["match"][base]]
            losses = [r["key"] for r in group if r["match"][base] and not r["match"]["richer"]]
            pairs[base] = dict(wins=wins, losses=losses, net=len(wins) - len(losses))
            require(len(wins) - len(losses) == scores["richer"] - scores[base], "Bad pairing")
        return dict(n=len(group), matches=scores, versus=pairs)

    def host_off(r):
        return diagnose(r["observed"], include_host=False) in r["accepted"]

    gains = [r for r in confirmed if r["observed_gain"] and not r["match"]["cheap"]]
    return dict(
        n=len(rows),
        repositories=len({r["issue"].lower().split("/issues/")[0] for r in rows}),
        follow_up=score(confirmed),
        reported_behavior=score(observable),
        nested=[
            sum(r["result"] == "Richer only" for r in confirmed),
            sum(r["observed_gain"] for r in confirmed),
            len(gains),
        ],
        beyond_cheap=[r["key"] for r in gains],
        beyond_cheap_basic_abstained=[r["key"] for r in gains if r["basic"] == "unknown"],
        beyond_cheap_retained_with_host_rules_off=[r["key"] for r in gains if host_off(r)],
        host_off_vs_basic_on_reported_behavior={
            "gains": [r["key"] for r in observable if host_off(r) and not r["match"]["basic"]],
            "losses": [r["key"] for r in observable if not host_off(r) and r["match"]["basic"]],
        },
    )


def run(output=None):
    pilot = evaluate_at(FROZEN)
    require(engine.summarize(pilot) == engine.read("summary.json"), "Pilot mismatch")
    if output:
        output.mkdir(exist_ok=True, parents=True)
        engine.HERE = output
        engine.export(pilot)
        (output / "cases.csv").replace(output / "pilot.csv")
    rows = evaluate_at(HERE)
    old_repos = {r["issue"].split("/issues/")[0].lower() for r in pilot}
    unique = {}
    for r in rows:
        unique.setdefault(r["issue"].split("/issues/")[0].lower(), r)
    data = {
        "pilot": subset(pilot),
        "holdout": subset(rows),
        "after_october": subset([r for r in rows if r["opened"] >= "2026-11-01"]),
        "outside_pilot_repos": subset(
            [r for r in rows if r["issue"].split("/issues/")[0].lower() not in old_repos]
        ),
        "first_per_repo_in_draw_order": subset(list(unique.values())),
        "literal_byok": subset([r for r in rows if r["key"][0] == "1"]),
    }
    summary = engine.summarize(rows)
    require(
        data["holdout"]["nested"]
        == [
            len(summary[k])
            for k in (
                "incremental_follow_up",
                "incremental_observed",
                "observed_still_incremental_over_cheap",
            )
        ],
        "Mismatch between derived counts and original scorer",
    )
    require(summary == engine.read("summary.json"), "Holdout summary mismatch")
    require(data == engine.read("comparison.json"), "Paired scores changed")
    if output:
        engine.HERE = output
        engine.export(rows)
        (output / "cases.csv").replace(output / "holdout.csv")
        engine.save("summary.json", summary)
        engine.save("comparison.json", data)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export", type=Path, help="Write two CSVs and summary JSON to a new directory"
    )
    args = parser.parse_args()
    if args.export and args.export.exists():
        parser.error("Use a new directory for --export")
    if not __debug__:
        parser.error("The frozen scorer requires Python assertions")
    comparison = run(args.export)
    print("Verified 100 distinct issues and all locked inputs.")
    print("Sample                       N   Follow-up   Basic   DIY   Richer   Nested gains")
    for name, d in comparison.items():
        f = d["follow_up"]
        m = f["matches"]
        print(
            f"{name:<27} {d['n']:2}       {f['n']:2}       {m['basic']:2}    {m['cheap']:2}      {m['richer']:2}    {d['nested']}"
        )
    print("Nested gains = richer-only, then excluding source/fixtures, then excluding DIY wins.")
