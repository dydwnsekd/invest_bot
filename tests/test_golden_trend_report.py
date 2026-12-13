from html.parser import HTMLParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.render_golden_trend_study import OUTPUT_FILES, SCRIPT, render_report


def report_data():
    data = {
        "metadata": {"schema_version": 1, "status": "completed", "initial_equity": 1_000_000, "selection_cost_rate": .001},
        "parameters": {
            "golden-cross": {"short_window": 5, "long_window": 20},
            "golden-cross-trend": {"short_window": 5, "long_window": 20, "trend_window": 60},
        },
        "stock_rows": [], "portfolio_rows": [], "portfolio_series": [],
        "selection_rows": [{"symbol": symbol, "selected_model_id": "golden-cross-trend"} for symbol in ("005930", "000660")],
        "reference_replay": [{"symbol": "005930", "status": "match", "deltas": {"net_return_pct": 0}}],
    }
    for period, dates in {
        "full": ["2025-01-02", "2026-10-23"],
        "train": ["2025-01-02", "2026-04-09"],
        "validation": ["2026-04-10", "2026-10-23"],
    }.items():
        for cost in (0., .001, .003):
            for model, gross in (("golden-cross", 10.), ("golden-cross-trend", 20.), ("buy-and-hold", 30.)):
                value = gross - cost * 200
                metric = dict(period=period, model_id=model, cost_rate=cost, net_return_pct=value, net_mdd_pct=cost * 100,
                              trade_count=None if model == "buy-and-hold" else 1, bh_net_return_pct=30 - cost * 200)
                data["portfolio_rows"].append(metric)
                if model != "buy-and-hold":
                    data["stock_rows"].extend(dict(metric, symbol=symbol) for symbol in ("005930", "000660"))
                data["portfolio_series"].extend([
                    dict(period=period, model_id=model, cost_rate=cost, date=dates[0], equity=1_000_000 * (1 - cost)),
                    dict(period=period, model_id=model, cost_rate=cost, date=dates[1], equity=1_000_000 * (1 + value / 100)),
                ])
    return data


class Curves(HTMLParser):
    def __init__(self):
        super().__init__()
        self.current = None
        self.data = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("class") == "curve-data":
            self.current = attrs["id"]

    def handle_data(self, text):
        if self.current:
            self.data[self.current] = json.loads(text)

    def handle_endtag(self, tag):
        if tag == "script":
            self.current = None


def test_report_keeps_net_percentage_units_periods_and_offline_source_boundaries():
    provenance = {"analysis_date": "2026-12-12", "source_metadata": {"as_of": "2026-10-23"}, "symbol_names": {"005930": "가상 종목"}}
    html = render_report(report_data(), provenance)
    curves = Curves()
    curves.feed(html)
    assert len(curves.data) == 9
    chosen = curves.data["curve-validation-0.001"]
    assert chosen["dates"] == ["2026-04-10", "2026-10-23"]
    assert chosen["series"][1]["values"][-1] == pytest.approx(19.8)
    assert "+19.80%" in html and "+1,980.00%" not in html
    assert "2026-12-12" in html and "2026-10-23" in html and "가상 종목 (005930)" in html
    assert 'type="application/json"' in html
    assert '<script src=' not in html and 'fetch(' not in SCRIPT
    assert "Plotly.react" in SCRIPT and "plotly.js" in html
    assert "앞70%" in html and "뒤30%" in html and "편도" in html


def test_chart_cannot_silently_present_gross_equity_as_net_results():
    data = report_data()
    row = next(row for row in data["portfolio_series"] if row["period"] == "validation" and row["cost_rate"] == .001 and row["model_id"] == "golden-cross-trend" and row["date"] == "2026-10-23")
    row["equity"] = 1_200_000
    with pytest.raises(ValueError, match="disagree"):
        render_report(data)
    invalid = report_data()
    invalid["portfolio_rows"][0]["net_return_pct"] = float("nan")
    with pytest.raises(ValueError):
        render_report(invalid)


def test_report_escapes_names_and_does_not_dump_unrecognized_provenance_fields():
    unsafe = "</script><script>alert(1)</script>"
    provenance = {"symbol_names": {"005930": unsafe}, "unrecognized_credential": "SYNTHETIC_SECRET_NOT_FOR_REPORT"}
    html = render_report(report_data(), provenance)
    assert unsafe not in html
    assert "&lt;/script&gt;" in html
    assert "SYNTHETIC_SECRET_NOT_FOR_REPORT" not in html


def test_renderer_cli_preserves_existing_reports_and_rejects_incomplete_data(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts/render_golden_trend_study.py"
    folder = tmp_path / "study"
    folder.mkdir()
    (folder / "comparison.json").write_text(json.dumps(report_data()))
    for name in OUTPUT_FILES - {"comparison.json"}:
        (folder / name).write_bytes(b"synthetic,artifact\n")
    (folder / "manifest.json").write_text(json.dumps({
        "outputs_sha256": {name: sha256((folder / name).read_bytes()).hexdigest() for name in OUTPUT_FILES},
    }))
    command = [sys.executable, "-B", str(script), str(folder)]
    first = subprocess.run(command, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    original = (folder / "comparison.html").read_bytes()
    again = subprocess.run(command, capture_output=True, text=True)
    assert again.returncode == 2
    assert (folder / "comparison.html").read_bytes() == original
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "comparison.json").write_text('{"metadata":{}}')
    assert subprocess.run([sys.executable, "-B", str(script), str(broken)], capture_output=True).returncode == 2
    assert not (broken / "comparison.html").exists()
    tampered = tmp_path / "tampered"
    tampered.mkdir()
    for source in folder.iterdir():
        if source.name != "comparison.html":
            (tampered / source.name).write_bytes(source.read_bytes())
    (tampered / "summary.csv").write_text("changed\n")
    assert subprocess.run([sys.executable, "-B", str(script), str(tampered)], capture_output=True).returncode == 2
    assert not (tampered / "comparison.html").exists()
