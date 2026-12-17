"""Native Streamlit interactions against synthetic completed bundles only."""
import json
import shutil

from streamlit.testing.v1 import AppTest

from test_research_results import packets, rewrite  # shared synthetic producer fixture


def app(root):
    from pathlib import Path
    import streamlit as st
    from invest_bot.dashboard.streamlit_research import render_research_tab
    # Emulate a stale restored session before widgets are constructed. Mutating
    # existing widget values externally would fail in AppTest's serializer.
    st.session_state.update(st.session_state.pop('_test_inject', {}))
    render_research_tab(Path(root))


def launch(root):
    return AppTest.from_function(app, args=(str(root),)).run(timeout=20)


def text(app):
    return '\n'.join(str(e.value) for group in [app.caption, app.info, app.warning, app.markdown] for e in group)


def copy_packets(packets, tmp_path):
    root = tmp_path / 'research'
    root.mkdir()
    for kind in ('q02', 'q03'):
        shutil.copytree(packets / kind, root / kind)
    return root


def test_empty_and_incomplete_clear_previous_research_only(tmp_path):
    root = tmp_path / 'empty'
    root.mkdir()
    (root / 'partial').mkdir()
    (root / 'partial' / 'manifest.json').write_text('{}')
    at = AppTest.from_function(app, args=(str(root),))
    at.session_state['research_run'] = 'old'
    at.session_state['research_symbol'] = 'old'
    at.session_state['backtest_marker'] = 'keep'
    at.run()
    assert not at.exception and not at.dataframe and not at.get('plotly_chart')
    assert '미완료' in text(at) and '완료' in text(at)
    assert 'research_run' not in at.session_state and at.session_state['backtest_marker'] == 'keep'


def test_q02_controls_saved_returns_and_curve_percent_units(packets, tmp_path):
    root = copy_packets(packets, tmp_path)
    at = launch(root)
    at.selectbox(key='research_run').set_value('q02').run()
    assert not at.exception
    at.selectbox(key='research_period').set_value('validation').run()
    at.selectbox(key='research_cost').set_value(.003).run()
    payload = json.loads((root / 'q02' / 'comparison.json').read_text())
    saved = [r for r in payload['portfolio_rows'] if r['period'] == 'validation' and r['cost_rate'] == .003]
    frame = at.dataframe[0].value
    assert list(frame['순수익률(%)']) == [r['net_return_pct'] for r in saved]
    spec = json.loads(at.get('plotly_chart')[0].proto.spec)
    assert spec['layout']['height'] == 420 and len(spec['data']) == 4
    first = [r for r in payload['portfolio_series'] if r['period'] == 'validation' and r['cost_rate'] == .003 and r['model_id'] == saved[0]['model_id']]
    assert list(spec['data'][0]['y']) == [(r['equity'] / 1_000_000 - 1) * 100 for r in first]
    assert '독립' in text(at) and '가정' in text(at)


def test_symbol_links_table_and_curve_without_credential_or_html(packets, tmp_path):
    root = copy_packets(packets, tmp_path)
    hostile_name = '![x](https://x.invalid/i) [x](https://x.invalid)'
    (root / 'q02' / 'source-provenance.json').write_text(json.dumps({
        'symbol_names': {'000660': hostile_name}, 'credential': 'DO-NOT-DISPLAY'}))
    (root / 'q02' / 'report.html').write_text('<script>BAD-HTML</script>')
    at = launch(root)
    at.selectbox(key='research_run').set_value('q02').run()
    before = at.dataframe[0].value.copy()
    at.selectbox(key='research_symbol').set_value('000660').run()
    assert not at.exception and not before.equals(at.dataframe[0].value)
    assert set(at.dataframe[1].value['종목']) == {f'000660 · {hostile_name}'}
    spec = json.loads(at.get('plotly_chart')[0].proto.spec)
    assert len(spec['data']) == 3
    payload = json.loads((root / 'q02' / 'comparison.json').read_text())
    saved = [r for r in payload['stock_rows'] if r['period'] == 'validation' and
             r['cost_rate'] == .001 and r['symbol'] == '000660']
    assert list(at.dataframe[0].value['순수익률(%)']) == [r['net_return_pct'] for r in saved] + [saved[0]['bh_net_return_pct']]
    for trace, row in zip(spec['data'][:2], saved, strict=True):
        assert abs(trace['y'][-1] - row['net_return_pct']) < 1e-7
    assert '000660' in text(at)
    assert hostile_name not in text(at) and 'https://' not in text(at)
    assert 'DO-NOT-DISPLAY' not in text(at) and 'BAD-HTML' not in text(at)


def test_switching_bundle_recovers_invalid_widgets_and_explains_fold_statistics(packets, tmp_path):
    root = copy_packets(packets, tmp_path)
    at = launch(root)
    at.selectbox(key='research_run').set_value('q02').run()
    at.selectbox(key='research_period').set_value('full').run()
    at.selectbox(key='research_run').set_value('q03').run()
    at.session_state['_test_inject'] = {'research_fold': 'invalid', 'research_cost': 99,
                                        'research_symbol': 'unknown'}
    at.run()
    assert not at.exception
    assert at.selectbox(key='research_fold').value == 'fold-01'
    assert at.selectbox(key='research_cost').value in [0., .001, .003]
    assert at.selectbox(key='research_symbol').value == 'all'
    assert '연속 계좌 수익률' in text(at) and '제외' in text(at) and '중앙값' in text(at)
    assert 'research_period' not in at.session_state


def test_disappeared_and_corrupt_runs_never_leave_stale_tables(packets, tmp_path):
    root = tmp_path / 'research'
    root.mkdir()
    shutil.copytree(packets / 'q02', root / 'only')
    at = launch(root)
    assert at.dataframe
    rewrite(root / 'only', lambda p: p['portfolio_rows'].pop())
    at.run()
    assert not at.exception and not at.dataframe and not at.get('plotly_chart')
    assert '손상' in text(at)
    shutil.rmtree(root / 'only')
    at.run()
    assert not at.exception and not at.dataframe


def test_browsing_has_no_execution_controls_or_file_writes(packets, tmp_path, monkeypatch):
    root = copy_packets(packets, tmp_path)
    before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    from invest_bot.jobs import golden_trend_study, golden_trend_walk_forward
    def forbidden(*args, **kwargs):
        raise AssertionError('Viewer attempted a research execution')
    monkeypatch.setattr(golden_trend_study, 'run_study', forbidden)
    monkeypatch.setattr(golden_trend_walk_forward, 'run_walk_forward', forbidden)
    at = launch(root)
    for kind in ('q02', 'q03'):
        at.selectbox(key='research_run').set_value(kind).run()
        at.selectbox(key='research_cost').set_value(.003).run()
    assert not at.exception and not at.button and not at.text_input and not at.get('file_uploader')
    assert before == {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_q03_selected_fold_cost_and_symbol_use_only_own_saved_curves(packets, tmp_path):
    root = copy_packets(packets, tmp_path)
    at = launch(root)
    at.selectbox(key='research_run').set_value('q03').run()
    at.selectbox(key='research_fold').set_value('fold-02').run()
    at.selectbox(key='research_cost').set_value(.003).run()
    at.selectbox(key='research_symbol').set_value('005930').run()
    assert not at.exception
    payload = json.loads((root / 'q03' / 'comparison.json').read_text())
    saved = [r for r in payload['stock_rows'] if r['fold_id'] == 'fold-02' and
             r['period'] == 'validation' and r['symbol'] == '005930' and r['cost_rate'] == .003]
    assert list(at.dataframe[0].value['순수익률(%)']) == [r['net_return_pct'] for r in saved] + [saved[0]['bh_net_return_pct']]
    spec = json.loads(at.get('plotly_chart')[0].proto.spec)
    assert len(spec['data']) == 3
    for curve, row in zip(spec['data'][:2], saved, strict=True):
        assert curve['x'][0] == row['start_date'] and curve['x'][-1] == row['end_date']
        assert len(curve['x']) == row['observations']
        assert abs(curve['y'][-1] - row['net_return_pct']) < 1e-7
    assert abs(spec['data'][2]['y'][-1] - saved[0]['bh_net_return_pct']) < 1e-7
    assert '전체 포트폴리오 회차 통계' not in [e.label for e in at.expander]
