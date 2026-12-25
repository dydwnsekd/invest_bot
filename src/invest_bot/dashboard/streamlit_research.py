"""Native, saved-results-only strategy research viewer."""
from __future__ import annotations

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from invest_bot.dashboard.research_results import (
    COSTS, MODELS, PORTFOLIO_MODELS, discover_research_runs, load_research_run,
)


MODEL_NAMES = {'golden-cross': '골든크로스 5/20', 'golden-cross-trend': '골든크로스 + 추세 60',
               'buy-and-hold': '매수 후 보유', 'train-selected': '앞 구간에서 선택'}
PERIOD_NAMES = {'full': '전체 구간', 'train': '앞 구간', 'validation': '검증 구간'}
ISSUES = {
    'missing': '저장 연구가 아직 없습니다. 완료된 연구 결과를 준비한 뒤 다시 확인해 주세요.',
    'incomplete': '미완료 결과가 있습니다. 연구 완료 후 다시 확인해 주세요.',
    'corrupt': '읽을 수 없거나 손상된 결과가 있습니다. 원본 연구 결과를 확인하거나 복구한 뒤 다시 확인해 주세요.',
    'unsupported': '아직 지원하지 않는 연구 형식이 있습니다. 지원되는 완료 결과를 준비해 주세요.',
}
CONTROL_KEYS = ('research_period', 'research_fold', 'research_cost', 'research_symbol')


def _clear(keys):
    for key in keys:
        st.session_state.pop(key, None)


def _select(label, options, key, *, default=None, format_func=str):
    if st.session_state.get(key) not in options:
        st.session_state[key] = options[0] if default is None else default
    return st.selectbox(label, options, key=key, format_func=format_func)


def _symbol_name(run, symbol):
    name = run.symbol_names.get(symbol)
    return f'{symbol} · {name}' if name else symbol


def _summary_label(run):
    kind = 'Q02 한 번 비교' if run.kind == 'q02' else 'Q03 반복 확인'
    return (f"{kind} · {_run_time(run)} · 가격 {run.metadata['raw_end']}"
            f" · {len(run.metadata['symbols'])}종목")


def _run_time(run):
    return datetime.fromisoformat(run.metadata['generated_at']).astimezone(
        ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d %H:%M KST')


def _table(rows, *, stock=False, run=None):
    values = []
    for row in rows:
        item = {'전략': MODEL_NAMES[row['model_id']], '순수익률(%)': row['net_return_pct'],
                '최대낙폭(%)': row['net_mdd_pct'], '거래 수': row['trade_count']}
        if stock:
            item = {'종목': _symbol_name(run, row['symbol']), **item}
        values.append(item)
    frame = pd.DataFrame(values)
    st.dataframe(frame.style.format({'순수익률(%)': '{:.2f}', '최대낙폭(%)': '{:.2f}',
                                     '거래 수': '{:.0f}'}, na_rep='—'),
                 hide_index=True, width='stretch')


def _chart(curves, initial):
    fig = go.Figure()
    for model, points in curves:
        fig.add_trace(go.Scatter(x=[p[0] for p in points],
                                 y=[(p[1] / initial - 1) * 100 for p in points],
                                 name=MODEL_NAMES[model], mode='lines',
                                 hovertemplate='%{x}<br>순수익률 %{y:.2f}%<extra>%{fullData.name}</extra>'))
    fig.update_layout(height=420, autosize=True, margin=dict(l=12, r=12, t=16, b=32),
                      font=dict(size=13), hovermode='x unified',
                      legend=dict(orientation='h', yanchor='top', y=-.22, x=0, xanchor='left'),
                      xaxis=dict(title=None, automargin=True),
                      yaxis=dict(title='순수익률 (%)', ticksuffix='%', automargin=True))
    st.plotly_chart(fig, width='stretch', config={'responsive': True, 'displaylogo': False})


def _selection_detail(run, fold, symbol):
    rows = [r for r in run.selection_rows if r['fold_id'] == fold and
            (symbol == 'all' or r['symbol'] == symbol)]
    if symbol != 'all' and rows:
        st.caption(f"이 종목의 앞 구간 선택: {MODEL_NAMES[rows[0]['selected_model_id']]}. "
                   '차트의 같은 전략 곡선에서 확인할 수 있습니다.')
    with st.expander('앞 구간 선택 근거'):
        st.caption('앞 구간의 가정 비용 0.1% 기준으로 선택한 저장 결과입니다. '
                   '수익률, 최대낙폭, 전략 ID 순서로 선택하며 현재 조회 비용은 선택을 바꾸지 않습니다.')
        frame = pd.DataFrame([{'종목': _symbol_name(run, r['symbol']),
                               '선택 전략': MODEL_NAMES[r['selected_model_id']],
                               '앞 구간 순수익률(%)': r['train_net_return_pct'],
                               '앞 구간 최대낙폭(%)': r['train_net_mdd_pct']} for r in rows])
        st.dataframe(frame.style.format({'앞 구간 순수익률(%)': '{:.2f}', '앞 구간 최대낙폭(%)': '{:.2f}'}),
                     hide_index=True, width='stretch')


def render_research_tab(root: Path) -> None:
    """Render saved Q02/Q03 results under the caller's fixed research root.

    All controls are presentation filters. No execution, collection or storage
    services are imported or called. Every render revalidates current files.
    """
    st.subheader('저장된 전략 연구')
    st.caption('완료된 과거 비교 결과를 읽습니다. 조회 필터는 전략 선택이나 계산을 바꾸지 않습니다. '
               '새 수집·실험·저장을 시작하지 않습니다.')
    index = discover_research_runs(root)
    requested_symbol = st.session_state.pop('research_requested_symbol', None)
    for issue in index.issues:
        st.warning(ISSUES[issue])
    if not index.runs:
        _clear([key for key in st.session_state if key.startswith('research_')])
        st.info('조회할 완료 연구 결과가 없습니다. 완료된 Q02 또는 Q03 결과를 준비해 주세요.')
        return
    by_id = {r.run_id: r for r in index.runs}
    if requested_symbol:
        matching = [r.run_id for r in index.runs if requested_symbol in r.metadata['symbols']]
        if matching and st.session_state.get('research_run') not in matching:
            st.session_state['research_run'] = matching[0]
        if not matching:
            st.info(f'{requested_symbol}의 저장 비교 결과가 없습니다. 아래에서 다른 종목의 연구를 확인할 수 있습니다.')
    selected = _select('저장 실행', list(by_id), 'research_run',
                       format_func=lambda key: _summary_label(by_id[key]))
    # Reopen the selected bundle so a disappearance/replacement during discovery
    # cannot leave previously validated data on screen.
    current = load_research_run(root, selected)
    if current.run is None:
        _clear(CONTROL_KEYS + ('research_bundle_token',))
        st.warning(ISSUES.get(current.status, ISSUES['corrupt']))
        return
    run = current.run
    token = (run.run_id, run.fingerprint)
    if st.session_state.get('research_bundle_token') != token:
        _clear(CONTROL_KEYS)
        st.session_state['research_bundle_token'] = token
    with st.container(border=True):
        st.markdown('**Q02 한 번 비교**' if run.kind == 'q02' else '**Q03 반복 확인**')
        st.caption(f"연구 생성 시각: {_run_time(run)}")
        if run.analysis_date:
            st.caption(f'자료 분석 기준일: {run.analysis_date}')
        st.caption(f"저장 가격 최종일: {run.metadata['raw_end']} · {len(run.metadata['symbols'])}종목")
        st.caption('데이터 준비: 종가로 5·20·60 거래관측 이동평균을 계산하고 공통 준비 관측 59개를 제외했습니다. '
                   '60일선은 60개 거래관측이 필요하며 달력 60일과 다릅니다.')
        st.caption('각 종목·평가 구간은 독립 현금 1,000,000에서 시작합니다. 전체는 같은 초기 금액의 종목별 계좌를 '
                   '평균한 포트폴리오이며 리밸런싱하지 않습니다. 배당·현금 이자는 반영하지 않습니다.')
    if run.kind == 'q02':
        _clear(('research_fold',))
        period = _select('평가 구간', ['full', 'train', 'validation'], 'research_period',
                         default='validation', format_func=PERIOD_NAMES.__getitem__)
        fold = ''
    else:
        _clear(('research_period',))
        folds = [fid for fid, period in run.bounds if period == 'validation']
        fold = _select('확인 회차', folds, 'research_fold',
                       format_func=lambda fid: f"{int(fid.split('-')[1])}회차")
        period = 'validation'
        tail = run.metadata['unused_tail']
        st.caption(f"불완전한 마지막 구간 {tail['observations']}개 거래관측 제외. "
                   '각 회차는 별도의 초기 현금으로 평가하며 연속 계좌 수익률이 아닙니다.')
        if tail['observations']:
            st.caption(f"제외 기간: {tail['start_date']} ~ {tail['end_date']}")
    cost = _select('가정 비용', list(COSTS), 'research_cost', default=.001,
                   format_func=lambda c: f'편도 {c * 100:g}%')
    if requested_symbol in run.metadata['symbols']:
        st.session_state['research_symbol'] = requested_symbol
    symbol = _select('종목', ['all', *run.metadata['symbols']], 'research_symbol',
                     format_func=lambda code: '전체 종목' if code == 'all' else _symbol_name(run, code))
    span = run.bounds[fold, period]
    st.caption(f"평가 기간: {span['start_date']} ~ {span['end_date']} · {span['observations']}개 거래관측")
    st.caption(f'매수·매도 체결 양쪽에 각각 편도 {cost * 100:g}%를 차감한 가정 비용입니다. '
               '실제 증권사 수수료·세금이 아닙니다. 신호 다음 관측 종가에 체결하고 마지막 관측에서 청산합니다.')
    stocks = [r for r in run.stock_rows if r['fold_id'] == fold and r['period'] == period and
              r['cost_rate'] == cost and (symbol == 'all' or r['symbol'] == symbol)]
    if symbol == 'all':
        rows = [r for r in run.portfolio_rows if r['fold_id'] == fold and r['period'] == period and r['cost_rate'] == cost]
        st.caption('전체 종목 포트폴리오의 저장 지표와 같은 기간 순수익률 곡선입니다.')
        models = [m for m in PORTFOLIO_MODELS if any(r['model_id'] == m for r in rows)]
        rows.sort(key=lambda r: models.index(r['model_id']))
        curves = [(model, [(p['date'], p['equity']) for p in run.series if p['fold_id'] == fold and
                            p['period'] == period and p['cost_rate'] == cost and p['model_id'] == model]) for model in models]
    else:
        st.caption(f'{symbol}의 저장 지표와 순수익률 곡선입니다. 전체 포트폴리오와 구분해 읽어 주세요.')
        rows = sorted(stocks, key=lambda r: MODELS.index(r['model_id']))
        benchmark = rows[0]
        rows = [*rows, {'model_id': 'buy-and-hold', 'net_return_pct': benchmark['bh_net_return_pct'],
                        'net_mdd_pct': benchmark['bh_net_mdd_pct'], 'trade_count': None}]
        curves = []
        for model in MODELS:
            points = run.stock_series[fold, period, model, cost, symbol]
            curves.append((model, [(p['date'], p['net_equity']) for p in points]))
        points = run.stock_series[fold, period, MODELS[0], cost, symbol]
        curves.append(('buy-and-hold', [(p['date'], p['bh_net_equity']) for p in points]))
    with st.container(border=True):
        _table(rows)
        _chart(curves, run.metadata['initial_equity'])
    if run.kind == 'q03' and symbol == 'all':
        with st.expander('전체 포트폴리오 회차 통계'):
            st.caption('회차 평균·중앙값과 최악 회차 최대낙폭은 독립 회차의 요약입니다. '
                       '연속 계좌 수익률이나 전 기간 최대낙폭으로 읽지 않습니다.')
            stability = [r for r in run.stability_rows if r['cost_rate'] == cost]
            frame = pd.DataFrame([{'전략': MODEL_NAMES[r['model_id']],
                                   '평균 순수익률(%)': r['mean_net_return_pct'],
                                   '중앙값 순수익률(%)': r['median_net_return_pct'],
                                   '최악 회차 최대낙폭(%)': r['worst_fold_mdd_pct']} for r in stability])
            st.dataframe(frame.style.format({c: '{:.2f}' for c in frame.columns if '(%)' in c}),
                         hide_index=True, width='stretch')
    with st.expander('종목별 상세 지표'):
        _table(stocks, stock=True, run=run)
    _selection_detail(run, fold, symbol)
    with st.expander('비교 조건과 해석'):
        st.caption('두 고정 전략은 각각 5/20 교차와 5/20/60 추세 조건을 사용합니다. '
                   '앞 구간에서 고른 전략은 같은 종목의 뒤 구간에서 확인합니다. '
                   '과거 자료 안의 선택 비교이며 실제 미래 성과나 종목별 최적값을 검증한 결과는 아닙니다.')
        st.caption('표의 % 지표는 저장된 값을 그대로 읽고, 곡선의 평가금액만 초기 현금 대비 %로 표시합니다. '
                   '조회 중 성과를 다시 계산하지 않습니다.')
