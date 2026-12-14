"""Render recorded walk-forward results as a standalone offline report."""
from __future__ import annotations

import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys

from plotly.offline import get_plotlyjs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.render_backtest_comparison import performance, table
from scripts.render_golden_trend_study import (
    CSS, EXTRA_CSS, LABELS, SCRIPT, _curve_data, _finite,
    _selected_map, _selection_table, _stock_table,
)

OUTPUT_FILES = {"comparison.json", "signals.csv.gz", "equity.csv.gz", "trades.csv",
                "summary.csv", "portfolios.csv", "selections.csv", "stability.csv"}
MODELS = {"golden-cross", "golden-cross-trend", "buy-and-hold", "train-selected"}
COSTS = (0., .001, .003)
PARAMETERS = {"golden-cross": dict(short_window=5, long_window=20),
              "golden-cross-trend": dict(short_window=5, long_window=20, trend_window=60)}
SUMMARY_SCRIPT = """
function showSummary(){document.querySelectorAll('.stability').forEach(p=>p.hidden=p.dataset.cost!==cost.value);}
cost.addEventListener('change',showSummary);showSummary();
"""


def render_report(payload, provenance=None):
    json.dumps(payload, allow_nan=False)
    meta = payload["metadata"]
    if (meta.get("schema_version") != 1 or meta.get("status") != "completed"
            or meta.get("study_type") != "golden-trend-walk-forward" or payload["parameters"] != PARAMETERS):
        raise ValueError("Expected a completed fixed-default walk-forward study.")
    initial = _finite(meta["initial_equity"])
    if initial <= 0:
        raise ValueError("Invalid initial equity.")
    provenance = provenance or {}
    names = provenance.get("symbol_names", {})
    folds = payload["folds"]
    if not folds or len(folds) != meta["fold_count"] or len({f["fold_id"] for f in folds}) != len(folds):
        raise ValueError("Invalid fold list.")
    summaries = []
    for cost in COSTS:
        rows = [r for r in payload["stability_rows"] if r["cost_rate"] == cost]
        if len(rows) != 4 or {r["model_id"] for r in rows} != MODELS:
            raise ValueError("Incomplete stability summary.")
        cells = []
        for row in rows:
            cells.append([LABELS[row["model_id"]], performance(_finite(row["mean_net_return_pct"])),
                          performance(_finite(row["median_net_return_pct"])),
                          f'{_finite(row["min_net_return_pct"]):.2f}% ~ {_finite(row["max_net_return_pct"]):.2f}%',
                          f'{_finite(row["worst_fold_mdd_pct"]):.2f}%',
                          f'{int(row["profitable_folds"])} / {int(row["fold_count"])}',
                          f'{int(row["beat_golden_folds"])} / {int(row["fold_count"])}',
                          "—" if row["trade_count_sum"] is None else str(int(row["trade_count_sum"]))])
        summaries.append(f'<div class="stability" data-cost="{cost}" hidden>' + table(
            ["비교 대상", "회차 평균", "중앙값", "회차 수익률 범위", "최악 회차 MDD", "수익 회차", "골든 초과 회차", "거래 합계"], cells) + "</div>")
    panels = []
    previous_end = None
    for fold in folds:
        key, train, validation = fold["fold_id"], fold["train"], fold["validation"]
        if (train["end_date"] >= validation["start_date"]
                or (previous_end is not None and previous_end >= validation["start_date"])):
            raise ValueError("Validation periods must follow training and cannot overlap.")
        previous_end = validation["end_date"]
        selections = [r for r in payload["selection_rows"] if r["fold_id"] == key]
        selected = _selected_map(selections)
        if len(selections) != len(meta["symbols"]) or set(selected) != set(meta["symbols"]):
            raise ValueError("Incomplete fold selection.")
        stock = [r for r in payload["stock_rows"] if r["fold_id"] == key]
        for cost in COSTS:
            metrics = [r for r in payload["portfolio_rows"] if r["fold_id"] == key and r["cost_rate"] == cost]
            if len(metrics) != 4 or {r["model_id"] for r in metrics} != MODELS:
                raise ValueError("Incomplete fold portfolios.")
            points = [r for r in payload["portfolio_series"] if r["fold_id"] == key and r["cost_rate"] == cost]
            curve = _curve_data(points, metrics, initial)
            if (len(curve["dates"]) != validation["observations"]
                    or curve["dates"][0] != validation["start_date"] or curve["dates"][-1] != validation["end_date"]):
                raise ValueError("Incomplete validation curve calendar.")
            bh = next(r for r in metrics if r["model_id"] == "buy-and-hold")
            cells = [[LABELS[r["model_id"]], performance(_finite(r["net_return_pct"])),
                      performance(_finite(r["net_return_pct"]) - _finite(bh["net_return_pct"]), "%p"),
                      f'{_finite(r["net_mdd_pct"]):.2f}%', "—" if r["trade_count"] is None else str(int(r["trade_count"]))]
                     for r in metrics]
            encoded = json.dumps(curve, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
            panels.append(
                f'<section class="panel scenario" data-period="{escape(key)}" data-cost="{cost}" hidden>'
                f'<h2>{escape(key)} · 확인 {escape(validation["start_date"])}~{escape(validation["end_date"])}</h2>'
                f'<p>선택 근거: {escape(train["start_date"])}~{escape(train["end_date"])} · {train["observations"]}관측. '
                f'확인 {validation["observations"]}관측 · 편도 합산 비용 가정 {cost*100:.2f}%.</p>'
                + table(["비교 대상", "회차 순수익률", "보유 대비", "회차 MDD", "거래 합계"], cells)
                + '<div class="chart-host"></div><div class="legend"></div>'
                f'<script type="application/json" class="curve-data" id="curve-{escape(key)}-{cost}">{encoded}</script>'
                '<h3>종목별 확인 구간</h3>'
                + _stock_table([r for r in stock if r["period"] == "validation" and r["cost_rate"] == cost], names)
                + _selection_table(dict(stock_rows=stock), "validation", cost, names, selected, .001) + '</section>')
    controls = (
        '<section class="panel controls"><div><label for="period">확인 회차</label><select id="period">'
        + ''.join(f'<option value="{escape(f["fold_id"])}"{" selected" if f == folds[-1] else ""}>{escape(f["fold_id"])} · {escape(f["validation"]["start_date"])}</option>' for f in folds)
        + '</select></div><div><label for="cost">편도 합산 비용 가정</label><select id="cost">'
        + ''.join(f'<option value="{c}"{" selected" if c == .001 else ""}>{c*100:.2f}%</option>' for c in COSTS)
        + '</select></div><div><label for="search">종목 찾기</label><input id="search" type="search" placeholder="종목명 또는 6자리 코드"></div></section>')
    tail = meta["unused_tail"]
    body = (
        '<main><header class="hero"><p>INVEST_BOT · 과거 시점별 반복 확인</p><h1>골든크로스·추세 필터 반복 검증</h1>'
        f'<p>분석일 {escape(str(provenance.get("analysis_date", "manifest 참조")))} · 저장 가격 최종일 {escape(meta["raw_end"])} · {len(meta["symbols"])}종목</p>'
        f'<p>선택 {meta["train_observations"]}관측 → 확인 {meta["validation_observations"]}관측 · {meta["fold_count"]}회 · 확인 구간 총 {meta["validation_observations_total"]}관측</p></header>'
        '<nav><a href="#stability">기간별 안정성</a><a href="#comparison">회차별 비교</a><a href="#assumptions">조건·출처</a></nav>'
        + controls + '<section class="panel" id="stability"><h2>기간별 안정성</h2>'
        '<p>각 회차는 독립 현금에서 시작합니다. 아래 평균·중앙값·범위는 회차별 수익률 통계이며, 수익률을 합산하거나 복리로 연결한 계좌 성과가 아닙니다. 최악 회차 MDD도 전 기간을 이은 MDD가 아닙니다.</p>'
        + ''.join(summaries) + '</section><div id="comparison">' + ''.join(panels) + '</div>'
        '<section class="panel" id="assumptions"><h2>조건과 출처</h2>'
        '<p>기본5/20·5/20/60을 고정하고 동일 종가의 과거 SMA만 사용합니다. 종목별 선택은 앞 구간·편도0.1% 순수익률, 낮은 MDD, 전략 ID 순서입니다. 확인 결과로 같은 회차의 선택을 바꾸지 않습니다.</p>'
        '<p>각 회차의 선택·확인 구간은 현금부터 독립 실행합니다. 다음 관측일 종가 체결·구간 끝 청산·양방향 편도 비용, 소수 수량·전액 재투자를 가정합니다. 배당·현금 이자·실제 호가·실제 브로커 비용은 반영하지 않습니다.</p>'
        '<p>종목별 동일 초기 자금의 평가곡선을 평균하고 그 평균곡선에서 MDD를 계산합니다. 확인 구간은 서로 겹치지 않으며, 시간이 지난 확인 자료는 이후 회차의 선택 자료가 될 수 있습니다.</p>'
        f'<p>미완성 확인 구간 제외: {int(tail["observations"])}관측 · {escape(str(tail.get("start_date") or "—"))}~{escape(str(tail.get("end_date") or "—"))}. '
        f'마지막 완성 확인일은 {escape(folds[-1]["validation"]["end_date"])}입니다.</p>'
        '<p>고른 과거 표본의 반복 검증으로, 진정한 미래 성과·시장 대표성·생존자 편향·당시 수정주가 이용 가능성을 보증하지 않습니다. 구간별 유불리를 읽기 위한 결과이며 수치 최적화나 종목 추천이 아닙니다.</p>'
        '<p>' + ' · '.join(f'<a href="{n}">{label}</a>' for n, label in [
            ("comparison.json", "전체 JSON"), ("stability.csv", "회차 통계"), ("portfolios.csv", "포트폴리오"),
            ("summary.csv", "종목 지표"), ("selections.csv", "선택 근거"), ("trades.csv", "거래"),
            ("equity.csv.gz", "일별 평가"), ("signals.csv.gz", "전체 신호"), ("manifest.json", "입력·코드·결과 해시")])
        + '</p></section><footer>회차·비용·종목 필터는 표시만 바꿉니다. 새 계산·수집·계좌 주문은 수행하지 않습니다.</footer></main>')
    return '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>골든크로스·추세 필터 반복 검증</title><style>' + CSS + EXTRA_CSS + '</style>' + body + '<script>' + get_plotlyjs() + '</script><script>' + SCRIPT + SUMMARY_SCRIPT + '</script></html>'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    folder = parser.parse_args().output_dir
    try:
        if folder.is_symlink() or not folder.is_dir(): raise ValueError("Regular result directory required.")
        manifest = folder/"manifest.json"
        if manifest.is_symlink(): raise ValueError("Regular manifest required.")
        hashes = json.loads(manifest.read_text())["outputs_sha256"]
        if set(hashes) != OUTPUT_FILES: raise ValueError("Incomplete artifact list.")
        for name, digest in hashes.items():
            file = folder/name
            if file.is_symlink() or sha256(file.read_bytes()).hexdigest() != digest: raise ValueError("Output hash mismatch.")
        data = json.loads((folder/"comparison.json").read_text(), parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        source = folder/"source-provenance.json"
        if source.is_symlink(): raise ValueError("Regular provenance required.")
        html = render_report(data, json.loads(source.read_text()) if source.exists() else None)
        with (folder/"comparison.html").open("x", encoding="utf-8") as out: out.write(html)
    except (ValueError, KeyError, TypeError, OSError, StopIteration):
        parser.exit(2, "Report failed. Check completed study data and a new report file.\n")
    print(folder/"comparison.html")


if __name__ == "__main__":
    main()
