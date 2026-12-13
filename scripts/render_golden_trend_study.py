"""Render a completed offline study without external resources or recomputation."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import sys
from html import escape
from math import isclose, isfinite
from pathlib import Path

from plotly.offline import get_plotlyjs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.render_backtest_comparison import CSS, performance, table

LABELS = {
    "golden-cross": "골든크로스 5/20",
    "golden-cross-trend": "매수 추세 필터 5/20/60",
    "buy-and-hold": "매수 후 보유",
    "train-selected": "앞 구간 선택 · 종목별",
}
COLORS = ["#3267c9", "#a443ad", "#058675", "#e58c19"]
PERIODS = {"full": "전체 공통 기간", "train": "앞 70% · 선택 구간", "validation": "뒤 30% · 확인 구간"}
OUTPUT_FILES = {"comparison.json", "signals.csv.gz", "equity.csv.gz", "trades.csv", "summary.csv", "portfolios.csv", "selections.csv"}
EXTRA_CSS = """
[hidden]{display:none!important}.controls{display:flex;gap:16px;flex-wrap:wrap;align-items:end}
label{display:block;font-weight:600}select,input{font:inherit;padding:8px 12px;max-width:100%;border:1px solid #aebbd0;border-radius:8px;background:white;color:#17243b}
.chart-host{width:100%;min-width:0}.chart-host svg{width:100%;height:auto}.panel{min-width:0}
th{cursor:pointer}th:focus{outline:2px solid #3267c9}code{overflow-wrap:anywhere}
@media(max-width:700px){.controls{display:block}.controls>div{margin:12px 0}.hero h1{font-size:25px}.panel{padding:18px}.legend{font-size:13px}}
"""


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError("Report metrics must contain finite numeric values.")
    return float(value)


def _match(rows, period, cost):
    return [row for row in rows if row["period"] == period and row["cost_rate"] == cost]


def _curve_data(rows, metrics, initial):
    models = list(dict.fromkeys(row["model_id"] for row in metrics))
    dates = None
    series = []
    for index, model in enumerate(models):
        if model not in LABELS:
            raise ValueError("Unknown report model.")
        points = sorted((row for row in rows if row["model_id"] == model), key=lambda row: row["date"])
        observed = [row["date"] for row in points]
        if not observed or len(observed) != len(set(observed)) or (dates is not None and dates != observed):
            raise ValueError("Portfolio curve calendars differ.")
        dates = observed
        returns = [(_finite(row["equity"]) / initial - 1) * 100 for row in points]
        metric = next(row for row in metrics if row["model_id"] == model)
        if not isclose(returns[-1], _finite(metric["net_return_pct"]), abs_tol=1e-8, rel_tol=1e-10):
            raise ValueError("Chart and reported net return disagree.")
        series.append({"label": LABELS[model], "color": COLORS[index], "values": returns})
    return {"dates": dates, "series": series}


def _selected_map(rows):
    selected = {}
    for row in rows:
        symbol, model = row["symbol"], row["selected_model_id"]
        if model not in ("golden-cross", "golden-cross-trend") or (symbol in selected and selected[symbol] != model):
            raise ValueError("Inconsistent training selection.")
        selected[symbol] = model
    return selected


def _stock_table(rows, names):
    symbols = sorted({row["symbol"] for row in rows})
    cells = []
    for symbol in symbols:
        models = {row["model_id"]: row for row in rows if row["symbol"] == symbol}
        golden, trend = (models[key] for key in ("golden-cross", "golden-cross-trend"))
        if not isclose(_finite(golden["bh_net_return_pct"]), _finite(trend["bh_net_return_pct"]), abs_tol=1e-8):
            raise ValueError("Stock benchmark inputs disagree.")
        cells.append([
            escape(f"{names.get(symbol, symbol)} ({symbol})"),
            performance(_finite(golden["net_return_pct"])),
            performance(_finite(trend["net_return_pct"])),
            performance(_finite(trend["net_return_pct"]) - _finite(golden["net_return_pct"]), "%p"),
            performance(_finite(golden["bh_net_return_pct"])),
            f'{_finite(golden["net_mdd_pct"]):.2f}% / {_finite(trend["net_mdd_pct"]):.2f}%',
            f'{int(golden["trade_count"])} / {int(trend["trade_count"])}',
        ])
    return '<div class="stock-table">' + table(
        ["종목", "골든 순수익률", "필터 순수익률", "필터−골든", "보유 순수익률", "MDD 골든/필터", "거래 수 골든/필터"], cells
    ) + "</div>"


def _selection_table(payload, period, cost, names, selected, selection_cost):
    if period != "validation":
        return ""
    rows = payload["stock_rows"]
    cells = []
    for symbol, model in sorted(selected.items()):
        training = next(row for row in _match(rows, "train", selection_cost) if row["symbol"] == symbol and row["model_id"] == model)
        validation = next(row for row in _match(rows, "validation", cost) if row["symbol"] == symbol and row["model_id"] == model)
        cells.append([
            escape(f"{names.get(symbol, symbol)} ({symbol})"), LABELS[model],
            performance(_finite(training["net_return_pct"])),
            f'{_finite(training["net_mdd_pct"]):.2f}%',
            performance(_finite(validation["net_return_pct"])),
            f'{_finite(validation["net_mdd_pct"]):.2f}%', str(int(validation["trade_count"])),
        ])
    return (
        f'<h3>앞 구간에서 고정한 선택</h3><p class="muted">선택 근거는 앞 구간·편도 {selection_cost * 100:.2f}%입니다. '
        "뒤 구간이나 현재 비용 표시를 보고 다시 고르지 않습니다. 수치 최적화가 아닌 두 기본 전략의 과거 시간 분할 검증입니다.</p>"
        + table(["종목", "앞 구간 선택", "앞 구간 순수익률", "앞 구간 MDD", "뒤 구간 순수익률", "뒤 구간 MDD", "뒤 거래 수"], cells)
    )


def render_report(payload, provenance=None):
    """Render only recorded metrics; the browser merely filters and draws them."""
    json.dumps(payload, allow_nan=False)
    provenance = provenance or {}
    if payload["metadata"].get("schema_version") != 1 or payload["metadata"].get("status") != "completed":
        raise ValueError("Expected a completed version-one study.")
    initial = _finite(payload["metadata"]["initial_equity"])
    if initial <= 0:
        raise ValueError("Invalid initial equity.")
    names = provenance.get("symbol_names", {})
    costs = sorted({_finite(row["cost_rate"]) for row in payload["portfolio_rows"]})
    if not costs or any(not 0 <= cost < 1 for cost in costs):
        raise ValueError("Invalid cost scenarios.")
    selected = _selected_map(payload["selection_rows"])
    selection_cost = _finite(payload["metadata"]["selection_cost_rate"])
    if payload["parameters"] != {
        "golden-cross": {"short_window": 5, "long_window": 20},
        "golden-cross-trend": {"short_window": 5, "long_window": 20, "trend_window": 60},
    }:
        raise ValueError("This report requires the recorded fixed 5/20 and 5/20/60 models.")
    if selection_cost not in costs:
        raise ValueError("Selection cost is not a displayed scenario.")
    panels = []
    for period, title in PERIODS.items():
        for cost in costs:
            metrics = _match(payload["portfolio_rows"], period, cost)
            if len(metrics) < 3 or len({row["model_id"] for row in metrics}) != len(metrics):
                raise ValueError("Missing or duplicate portfolio metrics.")
            curve = _curve_data(_match(payload["portfolio_series"], period, cost), metrics, initial)
            start, end = curve["dates"][0], curve["dates"][-1]
            benchmark = next(row for row in metrics if row["model_id"] == "buy-and-hold")
            rows = [[LABELS[row["model_id"]], performance(_finite(row["net_return_pct"])),
                     performance(_finite(row["net_return_pct"]) - _finite(benchmark["net_return_pct"]), "%p"),
                     f'{_finite(row["net_mdd_pct"]):.2f}%', "—" if row["trade_count"] is None else str(int(row["trade_count"]))]
                    for row in metrics]
            curve_json = json.dumps(curve, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
            key = f"{period}-{cost}"
            panels.append(
                f'<section class="panel scenario" data-period="{period}" data-cost="{cost}" hidden>'
                f'<h2>{escape(title)} · {escape(start)}~{escape(end)}</h2>'
                f'<p>편도 합산 비용 가정 {cost * 100:.2f}% · {len(curve["dates"])}관측 · 각 구간 현금에서 독립 시작</p>'
                '<p class="muted">종목마다 같은 초기 자금으로 시작한 평가곡선의 평균입니다. MDD는 평균곡선에서 계산하며 개별 MDD의 평균이 아닙니다.</p>'
                + table(["비교 대상", "구간 순수익률", "보유 대비", "최대낙폭", "거래 합계"], rows)
                + '<div class="chart-host"></div><div class="legend"></div>'
                f'<script type="application/json" class="curve-data" id="curve-{key}">{curve_json}</script>'
                '<h3>종목별 같은 조건 비교</h3><p class="muted">표 머리글로 정렬할 수 있습니다. 사후 순위가 종목 추천을 뜻하지 않습니다.</p>'
                + _stock_table(_match(payload["stock_rows"], period, cost), names)
                + _selection_table(payload, period, cost, names, selected, selection_cost) + "</section>"
            )
    replay = payload.get("reference_replay", [])
    replay_rows = [[escape(str(row.get("symbol", ""))), escape(str(row.get("status", ""))),
                    escape(json.dumps(row.get("deltas", {}), ensure_ascii=False, allow_nan=False))] for row in replay]
    input_rows = [[escape(str(row["symbol"])), escape(Path(row["source_file"]).name), escape(row["source_sha256"])]
                  for row in provenance.get("inputs", [])]
    source_metadata = provenance.get("source_metadata", {})
    source_end = source_metadata.get("as_of", "manifest 참조")
    analysis_date = provenance.get("analysis_date", "manifest 참조")
    controls = (
        '<section class="panel controls"><div><label for="period">평가 구간</label><select id="period">'
        + "".join(f'<option value="{key}"{" selected" if key == "validation" else ""}>{label}</option>' for key, label in PERIODS.items())
        + '</select></div><div><label for="cost">편도 합산 비용 가정</label><select id="cost">'
        + "".join(f'<option value="{cost}"{" selected" if cost == selection_cost else ""}>{cost * 100:.2f}%</option>' for cost in costs)
        + '</select></div><div><label for="search">종목 찾기</label><input id="search" type="search" placeholder="종목명 또는 6자리 코드"></div></section>'
    )
    body = (
        '<main><header class="hero"><p>INVEST_BOT · 저장 자료의 재현 가능한 비교</p><h1>골든크로스와 매수 추세 필터</h1>'
        f'<p>분석일 {escape(str(analysis_date))} · 저장 가격 최종일 {escape(str(source_end))} · {len(selected)}종목</p>'
        '<p>기본 5/20과 5/20/60을 고정했습니다. 비용은 가정이며 실제 계좌 수익률이나 종목 추천이 아닙니다.</p></header>'
        '<nav><a href="#comparison">조건별 비교</a><a href="#replay">저장 결과 재현</a><a href="#inputs">출처·가정</a></nav>'
        '<div id="comparison">' + controls + "".join(panels) + "</div>"
        '<section class="panel" id="replay"><h2>저장된 골든크로스 결과 대조</h2>'
        '<p>동일 자료·기간·비용의 기존 골든크로스만 대조합니다. 추세 필터의 과거 동일 결과가 있었음을 뜻하지 않습니다.</p>'
        + table(["종목코드", "대조 상태", "기록된 차이"], replay_rows)
        + '</section><section class="panel" id="inputs"><h2>입력과 해석 조건</h2>'
        '<p>같은 전체 종가에서 SMA를 다시 계산하고 초기 준비 관측은 평가에서 제외합니다. 앞70%에서 선택한 전략을 뒤30%에서 확인하며 각 구간은 독립 현금으로 시작하고 끝에서 청산합니다. 구간 수익률을 더하지 않습니다.</p>'
        '<p>다음 관측일 종가 체결, 소수 수량·전액 재투자, 초기 현금 포함 MDD, 매수·매도 및 최종 청산의 편도 비용을 사용합니다. 배당·현금 이자·실제 호가/체결·브로커 세율은 반영하지 않습니다.</p>'
        '<p>선정한 과거16종목 표본으로 시장 전체 대표성·생존자 편향이나 진정한 미래 성과를 보증하지 않습니다. 저장 가격의 수정 이력과 당시 이용 가능성을 함께 확인해야 합니다.</p>'
        f'<p class="muted">이 스냅샷의 가격 수정 기록: {escape(str(source_metadata.get("price_revision_count", "미기록")))}건 · '
        f'{escape(str(source_metadata.get("price_revision_dates", [])))}</p>'
        '<details><summary>입력 파일 해시</summary>' + table(["종목", "원본 스냅샷 파일", "SHA-256"], input_rows) + "</details>"
        '<p><a href="comparison.json">수치 JSON</a> · <a href="summary.csv">종목 지표 CSV</a> · <a href="portfolios.csv">합산 지표 CSV</a> · '
        '<a href="selections.csv">앞 구간 선택 CSV</a> · <a href="trades.csv">거래 CSV</a> · '
        '<a href="equity.csv.gz">개별 일별 평가곡선</a> · <a href="signals.csv.gz">전체 입력 신호</a> · <a href="manifest.json">실행 manifest</a></p>'
        '</section><footer>원본·결과는 별도 보존합니다. 웹 필터는 기록된 결과의 표시만 바꾸며 수집·주문·새 계산을 수행하지 않습니다.</footer></main>'
    )
    return '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>골든크로스·추세 필터 저장 데이터 비교</title><style>' + CSS + EXTRA_CSS + "</style>" + body + "<script>" + get_plotlyjs() + "</script><script>" + SCRIPT + "</script></html>"


SCRIPT = r"""
const period=document.getElementById('period'),cost=document.getElementById('cost'),search=document.getElementById('search');
function draw(panel){
 const d=JSON.parse(panel.querySelector('.curve-data').textContent),host=panel.querySelector('.chart-host'),legend=panel.querySelector('.legend');
 const w=host.clientWidth;host.style.height='360px';host.setAttribute('aria-label','동일 초기 자금 대비 비용 후 누적 수익률');
 Plotly.react(host,d.series.map(s=>({type:'scatter',mode:'lines',x:d.dates,y:s.values,name:s.label,line:{color:s.color,width:2},hovertemplate:'%{x}<br>%{y:.2f}%<extra>%{fullData.name}</extra>'})),
 {autosize:true,height:360,margin:{l:62,r:16,t:24,b:48},showlegend:false,font:{size:13,color:'#17243b'},paper_bgcolor:'white',plot_bgcolor:'white',hovermode:'x unified',xaxis:{type:'date',nticks:w<500?3:6,tickformat:'%y-%m-%d',tickfont:{size:12},gridcolor:'#eef2f8'},yaxis:{ticksuffix:'%',tickfont:{size:12},rangemode:'tozero',gridcolor:'#e2e7ef',zerolinecolor:'#94a3b8'}},
 {responsive:true,displaylogo:false,modeBarButtonsToRemove:['lasso2d','select2d']});
 legend.replaceChildren();
 d.series.forEach(s=>{let item=document.createElement('span');item.style.setProperty('--color',s.color);item.textContent=s.label+' '+s.values.at(-1).toFixed(2)+'%';legend.append(item);});
}
function filter(){const q=search.value.trim().toLocaleLowerCase();document.querySelectorAll('.stock-table tbody tr').forEach(tr=>tr.hidden=!tr.cells[0].textContent.toLocaleLowerCase().includes(q));}
function show(){document.querySelectorAll('.scenario').forEach(p=>{p.hidden=p.dataset.period!==period.value||p.dataset.cost!==cost.value;if(!p.hidden)draw(p);});filter();}
period.addEventListener('change',show);cost.addEventListener('change',show);search.addEventListener('input',filter);
let resize;window.addEventListener('resize',()=>{cancelAnimationFrame(resize);resize=requestAnimationFrame(show);});
document.querySelectorAll('th').forEach(th=>{th.tabIndex=0;th.setAttribute('aria-sort','none');function sort(){const table=th.closest('table'),index=[...th.parentNode.children].indexOf(th),asc=th.getAttribute('aria-sort')!=='ascending';table.querySelectorAll('th').forEach(h=>h.setAttribute('aria-sort','none'));th.setAttribute('aria-sort',asc?'ascending':'descending');const body=table.tBodies[0];[...body.rows].sort((a,b)=>{let av=a.cells[index].textContent,bv=b.cells[index].textContent,an=Number(av.replace(/[^0-9.+-]/g,'')),bn=Number(bv.replace(/[^0-9.+-]/g,''));let delta=av.trim()&&bv.trim()&&Number.isFinite(an)&&Number.isFinite(bn)?an-bn:av.localeCompare(bv,'ko');return asc?delta:-delta;}).forEach(tr=>body.append(tr));}th.addEventListener('click',sort);th.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();sort();}});});
show();
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    try:
        folder = args.output_dir
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Expected an existing study directory.")
        manifest_file = folder / "manifest.json"
        if manifest_file.is_symlink():
            raise ValueError("Expected a regular manifest.")
        manifest = json.loads(manifest_file.read_text())
        hashes = manifest["outputs_sha256"]
        if set(hashes) != OUTPUT_FILES:
            raise ValueError("Incomplete study artifact list.")
        for name, digest in hashes.items():
            source_file = folder / name
            if source_file.is_symlink() or sha256(source_file.read_bytes()).hexdigest() != digest:
                raise ValueError("Study output hashes do not match.")
        payload = json.loads((folder / "comparison.json").read_text(), parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        source = folder / "source-provenance.json"
        provenance = json.loads(source.read_text()) if source.exists() else None
        report = render_report(payload, provenance)
        with (folder / "comparison.html").open("x", encoding="utf-8") as handle:
            handle.write(report)
    except (ValueError, KeyError, TypeError, OSError, StopIteration):
        parser.exit(2, "Report failed. Check complete study data and a new report file.\n")
    print(folder / "comparison.html")


if __name__ == "__main__":
    main()
