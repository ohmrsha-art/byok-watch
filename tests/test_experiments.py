import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from benchmark import replay
from lab import run, upstream, workloads
from lab.provider import provider

ROOT = Path(__file__).resolve().parents[1]


def test_locked_benchmark_exports(tmp_path):
    output = tmp_path / "scores"
    subprocess.run(
        [sys.executable, str(ROOT / "benchmark/run.py"), "--export", str(output)],
        check=True,
        cwd=tmp_path,
    )
    seen = set()
    for name, counts in [("pilot", [13, 7, 4]), ("holdout", [16, 9, 5])]:
        with (output / f"{name}.csv").open(encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 50
        assert json.loads((output / "comparison.json").read_text())[name]["nested"] == counts
        seen.update(row["issue"].lower() for row in rows)
    assert len(seen) == 100


def test_changed_input_rejected(tmp_path):
    path = tmp_path / "benchmark"
    shutil.copytree(ROOT / "benchmark", path)
    with (path / "signals.json").open("a") as f:
        f.write(" ")
    r = subprocess.run([sys.executable, str(path / "run.py")], capture_output=True)
    assert r.returncode != 0 and b"Changed locked input" in r.stderr


def test_original_replays_and_controls():
    traces = replay.run()
    assert len(traces) == 14
    answer = {
        x["key"]: x["accepted"]
        for x in json.loads((ROOT / "benchmark/frozen/reference.json").read_text())
    }
    for t in traces:
        if t["kind"] == "healthy":
            assert t["richer"] == t["basic"] == "unknown"
        else:
            assert t["richer"] in answer[t["key"]]
            assert t["basic"] not in answer[t["key"]]


def test_frozen_labels_match_both_issue_samples():
    run.verify()
    expected = []
    comparison = json.loads((ROOT / "benchmark/comparison.json").read_text())
    for sample, directory in [("pilot", "benchmark/frozen"), ("holdout", "benchmark")]:
        subset = comparison[sample]["beyond_cheap"]
        refs = json.loads((ROOT / directory / "reference.json").read_text())
        expected.extend(
            {k: r[k] for k in ("key", "issue", "ref", "accepted")}
            for r in refs
            if r["key"] in subset
        )
    assert expected == json.loads((ROOT / "lab/answer_key.json").read_text())


def test_upstream_digest_is_checked_before_use(tmp_path, monkeypatch):
    monkeypatch.setattr(upstream, "CACHE", tmp_path)
    (tmp_path / "video-before.py").write_text("x=1")
    with pytest.raises(ValueError, match="digest"):
        upstream.source("video", False)


@pytest.mark.parametrize(
    "scenario", [fn for fn in workloads.CASES if fn not in (workloads.stream, workloads.precedence)]
)
def test_local_replays_match_snapshot(scenario):
    snapshot = json.loads((run.EXPECTED / "benchmark.json").read_text())["cases"]
    case = next(c for c in snapshot if c["workload"] == scenario.__name__)
    with provider() as srv:
        for fixed in (False, True):
            for level in workloads.LEVELS:
                actual = workloads.execute(srv, scenario, fixed, level)
                expected = case["healthy" if fixed else "fault"][level]
                assert actual == {k: expected[k] for k in ("events", "statuses", "outcome")}
