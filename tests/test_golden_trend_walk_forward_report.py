from copy import deepcopy
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import statistics
import subprocess
import sys

import pytest

from scripts.render_golden_trend_walk_forward import OUTPUT_FILES, render_report


def payload():
    data = dict(
        metadata=dict(schema_version=1, status="completed", study_type="golden-trend-walk-forward",
                      symbols=["005930", "000660"], raw_end="2026-01-16", eligible_rows=8,
                      initial_equity=1_000_000, train_observations=2, validation_observations=2,
                      step_observations=2, fold_count=2, validation_observations_total=4,
                      unused_tail=dict(observations=2, start_date="2026-01-15", end_date="2026-01-16")),
        parameters={"golden-cross": dict(short_window=5, long_window=20),
                    "golden-cross-trend": dict(short_window=5, long_window=20, trend_window=60)},
        assumptions={}, folds=[], stock_rows=[], portfolio_rows=[], selection_rows=[], portfolio_series=[], stability_rows=[])
    for index, (train, validation) in enumerate([
        (["2026-01-05", "2026-01-06"], ["2026-01-07", "2026-01-08"]),
        (["2026-01-07", "2026-01-08"], ["2026-01-09", "2026-01-12"]),
    ], 1):
        fold = f"fold-{index:02}"
        data["folds"].append(dict(fold_id=fold, **{key: dict(start_date=days[0], end_date=days[-1], observations=2)
                                                     for key, days in [("train", train), ("validation", validation)]}))
        for symbol, model in zip(data["metadata"]["symbols"], ["golden-cross", "golden-cross-trend"]):
            data["selection_rows"].append(dict(fold_id=fold, symbol=symbol, selected_model_id=model, selection_cost_rate=.001))
        for cost in (0., .001, .003):
            for model, gross in [("golden-cross", 10.), ("golden-cross-trend", 20.), ("buy-and-hold", 30.), ("train-selected", 15.)]:
                value = gross * (1 if index == 1 else -1) - cost * 200
                row = dict(fold_id=fold, period="validation", model_id=model, cost_rate=cost,
                           net_return_pct=value, net_mdd_pct=abs(value)/2,
                           trade_count=None if model == "buy-and-hold" else index, bh_net_return_pct=30*(1 if index == 1 else -1)-cost*200)
                data["portfolio_rows"].append(row)
                data["portfolio_series"].extend(dict(fold_id=fold, period="validation", model_id=model, cost_rate=cost,
                                                     date=day, equity=1_000_000*(1+(value if point else 0)/100))
                                                for point, day in enumerate(validation))
                if model in ("golden-cross", "golden-cross-trend"):
                    data["stock_rows"].extend(dict(row, symbol=symbol, period=period)
                                              for symbol in data["metadata"]["symbols"] for period in ("train", "validation"))
    for cost in (0., .001, .003):
        for model in ("golden-cross", "golden-cross-trend", "buy-and-hold", "train-selected"):
            rows = [r for r in data["portfolio_rows"] if r["model_id"] == model and r["cost_rate"] == cost]
            values = [r["net_return_pct"] for r in rows]
            data["stability_rows"].append(dict(model_id=model, cost_rate=cost, fold_count=2,
                mean_net_return_pct=statistics.mean(values), median_net_return_pct=statistics.median(values),
                min_net_return_pct=min(values), max_net_return_pct=max(values), worst_fold_mdd_pct=max(r["net_mdd_pct"] for r in rows),
                profitable_folds=sum(v > 0 for v in values), beat_golden_folds=0 if model == "golden-cross" else 1,
                trade_count_sum=None if model == "buy-and-hold" else 3))
    return data


class Curves(HTMLParser):
    def __init__(self):
        super().__init__(); self.key = None; self.data = {}; self.external = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("class") == "curve-data": self.key = attrs["id"]
        if tag in ("script", "iframe", "img", "link") and ("src" in attrs or "href" in attrs): self.external.append(attrs)

    def handle_data(self, text):
        if self.key: self.data[self.key] = json.loads(text)

    def handle_endtag(self, tag):
        if tag == "script": self.key = None


def test_report_preserves_fold_units_tail_and_independent_period_interpretation():
    html = render_report(payload(), dict(analysis_date="2026-12-14", symbol_names={"005930": "가상 종목"}))
    curves = Curves(); curves.feed(html)
    assert len(curves.data) == 6 and not curves.external
    assert curves.data["curve-fold-01-0.001"]["series"][1]["values"][-1] == pytest.approx(19.8)
    assert "가상 종목 (005930)" in html and "+19.80%" in html
    assert "2026-01-15" in html and "2026-01-16" in html and "미완성" in html
    assert "독립" in html and "합산" in html and "중앙값" in html and "최악 회차 MDD" in html
    assert "앞70%" not in html and "뒤30%" not in html


def test_report_rejects_incomplete_calendars_and_incorrect_net_curve():
    for mode in ("missing_all", "duplicate", "gross"):
        data = deepcopy(payload())
        first = [r for r in data["portfolio_series"] if r["fold_id"] == "fold-01" and r["cost_rate"] == .001]
        if mode == "missing_all":
            data["portfolio_series"] = [r for r in data["portfolio_series"] if not (r in first and r["date"] == "2026-01-07")]
        elif mode == "duplicate": data["portfolio_series"].append(dict(first[0]))
        else: first[-1]["equity"] = 1_900_000
        with pytest.raises(ValueError): render_report(data)


def test_report_escapes_provenance_and_refuses_wrong_study_or_nonfinite_metrics():
    unsafe = "</script><img src=x onerror=alert(1)>"
    html = render_report(payload(), dict(symbol_names={"005930": unsafe}, analysis_date=unsafe, secret="SYNTHETIC-PRIVATE-VALUE"))
    assert unsafe not in html and "&lt;/script&gt;" in html and "SYNTHETIC-PRIVATE-VALUE" not in html
    for mode in ("type", "nan"):
        data = payload()
        if mode == "type": data["metadata"]["study_type"] = "different"
        else: data["stability_rows"][0]["mean_net_return_pct"] = float("nan")
        with pytest.raises(ValueError): render_report(data)


def test_cli_checks_complete_hashes_and_never_overwrites_existing_report(tmp_path):
    folder = tmp_path/"report"; folder.mkdir()
    for name in OUTPUT_FILES: (folder/name).write_bytes(json.dumps(payload()).encode() if name == "comparison.json" else b"synthetic\n")
    manifest = {"outputs_sha256": {n: sha256((folder/n).read_bytes()).hexdigest() for n in OUTPUT_FILES}}
    (folder/"manifest.json").write_text(json.dumps(manifest))
    script = Path(__file__).resolve().parents[1]/"scripts/render_golden_trend_walk_forward.py"
    command = [sys.executable, "-B", str(script), str(folder)]
    assert subprocess.run(command, capture_output=True).returncode == 0
    original = (folder/"comparison.html").read_bytes()
    assert subprocess.run(command, capture_output=True).returncode == 2
    assert (folder/"comparison.html").read_bytes() == original
    (folder/"comparison.html").unlink(); (folder/"stability.csv").write_text("tampered")
    assert subprocess.run(command, capture_output=True).returncode == 2
    assert not (folder/"comparison.html").exists()
