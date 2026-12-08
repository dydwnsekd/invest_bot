"""Q01 independent synthetic oracle and UI/persistence boundary checks."""
from fractions import Fraction
import json
from math import inf, nan
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from invest_bot.backtest import build_strategy_signal_rows, resolve_backtest_parameters
from invest_bot.backtest.combination import resolve_backtest_combination_settings
from invest_bot.backtest.runner import DEFAULT_BACKTEST_RUNNER
from invest_bot.dashboard import streamlit_backtest as app
from invest_bot.dashboard.service import DashboardDataService
from invest_bot.market.symbol_lookup import SymbolEntry
from invest_bot.strategy import GoldenCrossTrendStrategy, Signal
from tests.test_streamlit_backtest import _FakeStreamlit, _loaded_inputs

SID = 'golden-cross-trend'
PARAMS = dict(short_window=2, long_window=3, trend_window=4)
VALUES = [10, 9, 8, 11, 12, 4, 3, 13, 14, 2, 1, 15]
DATES = ['2026-01-02','2026-01-05','2026-01-09','2026-01-12',
         '2026-01-16','2026-01-20','2026-01-23','2026-01-26',
         '2026-01-30','2026-02-03','2026-02-06','2026-02-10']


def prices(values=None):
    values = VALUES if values is None else values
    return pd.DataFrame(dict(date=pd.to_datetime(DATES[:len(values)]), close=[float(v) for v in values]))


def build(frame=None, params=None, **other):
    return build_strategy_signal_rows(SID, {'daily_prices_indicators': prices() if frame is None else frame, **other},
                                      parameters=PARAMS if params is None else params)


@pytest.fixture(autouse=True)
def synthetic_home(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path/'synthetic-home'))


def test_hand_oracle_sma_crosses_and_next_observed_date_fills():
    rows = build()
    expected = ['hold','hold','hold','buy','hold','sell','hold','buy','hold','sell','hold','buy']
    assert rows.signal.tolist() == expected
    for window in (2,3,4):
        for index, actual in enumerate(rows[f'ma_{window}']):
            if index < window-1:
                assert pd.isna(actual)
            else:
                assert actual == pytest.approx(float(sum(Fraction(x) for x in VALUES[index-window+1:index+1])/window))
    result = DEFAULT_BACKTEST_RUNNER.run('005930', rows)
    trades = result.trades
    assert trades.entry_signal_date.dt.strftime('%Y-%m-%d').tolist() == [DATES[3], DATES[7]]
    assert trades.entry_date.dt.strftime('%Y-%m-%d').tolist() == [DATES[4], DATES[8]]
    assert trades.exit_date.dt.strftime('%Y-%m-%d').tolist() == [DATES[6], DATES[10]]
    assert trades.entry_price.tolist() == [12,14]
    assert trades.exit_price.tolist() == [3,1]
    assert trades.return_pct.tolist() == pytest.approx([-75, (1/14-1)*100])
    # Final buy signal is retained but cannot execute beyond the last supplied observation.
    assert len(rows) == 12 and len(trades) == 2


def test_filtered_buy_is_not_retried_after_price_recovers():
    frame = prices([100,100,100,100,3,2,1,4,5,6,7,8])
    rows = build(frame, dict(short_window=2,long_window=3,trend_window=8))
    assert rows.ma_2.iloc[6] < rows.ma_3.iloc[6]
    assert rows.ma_2.iloc[7] > rows.ma_3.iloc[7]
    assert rows.close.iloc[7] < rows.ma_8.iloc[7]
    assert rows.close.iloc[-1] > rows.ma_8.iloc[-1]
    assert rows.signal.eq('hold').all()


def test_dead_cross_survives_entirely_unready_trend_window():
    rows = build(prices([3,2,1,4,5,.5,.1,6,7]), dict(short_window=2,long_window=3,trend_window=60))
    assert rows.ma_60.isna().all()
    assert rows.signal.tolist() == ['hold']*5 + ['sell'] + ['hold']*3
    assert len(rows) == 9


def test_buy_only_finite_filter_never_suppresses_a_valid_sell():
    buy = dict(prev_ma_5=1,prev_ma_20=2,ma_5=3,ma_20=2,close=8,ma_60=7)
    sell = dict(buy,prev_ma_5=3,ma_5=1)
    strategy = GoldenCrossTrendStrategy()
    for value in (None,nan,inf,-inf,True,0,-1,'not-a-number'):
        for field in ('close','ma_60'):
            assert strategy.evaluate(dict(buy,**{field:value})).signal is Signal.HOLD
            assert strategy.evaluate(dict(sell,**{field:value})).signal is Signal.SELL
    assert strategy.evaluate({k:v for k,v in sell.items() if k not in ('close','ma_60')}).signal is Signal.SELL
    for key in ('prev_ma_5','prev_ma_20','ma_5','ma_20'):
        for value in (nan,inf,-inf,True,None):
            assert strategy.evaluate(dict(sell,**{key:value})).signal is Signal.HOLD


def test_equal_cross_or_trend_is_hold_but_daily_price_rise_is_not_required():
    strategy = GoldenCrossTrendStrategy()
    buy = dict(prev_ma_5=1,prev_ma_20=2,ma_5=3,ma_20=2,close=8,ma_60=7,prev_close=10)
    assert strategy.evaluate(buy).signal is Signal.BUY
    for changes in (dict(prev_ma_5=2),dict(ma_5=2),dict(close=7),dict(close=6)):
        assert strategy.evaluate(dict(buy,**changes)).signal is Signal.HOLD


def test_only_date_close_required_and_saved_values_cannot_override_recalculation():
    clean = prices()
    poisoned = clean.assign(ma_2=-999,ma_3=999,ma_4=inf,prev_ma_2=999,prev_ma_3=-999,signal='sell')
    saved = clean.assign(signal='buy',close=1)
    rows = build(poisoned.iloc[::-1], golden_cross_signals=saved)
    wanted = build(clean)
    columns = ['date','close','ma_2','ma_3','ma_4','prev_ma_2','prev_ma_3','signal']
    pd.testing.assert_frame_equal(rows[columns],wanted[columns])
    assert poisoned.ma_2.eq(-999).all() and poisoned.signal.eq('sell').all()


def test_future_replacement_and_extension_leave_every_prefix_value_unchanged():
    prefix = prices().iloc[:8].copy()
    changed_future = prices().copy()
    changed_future.loc[8:,'close'] = [1000,.01,2000,.02]
    columns = ['date','close','ma_2','ma_3','ma_4','prev_ma_2','prev_ma_3','signal','signal_reason']
    pd.testing.assert_frame_equal(build(prefix)[columns],build(changed_future).iloc[:8][columns])


def test_duplicate_dates_are_rejected_before_signals_can_be_used():
    duplicate = pd.concat([prices(),prices().iloc[[3]]],ignore_index=True)
    with pytest.raises(ValueError,match='[Dd]uplicate|중복'):
        build(duplicate)


def test_parameters_defaults_extremes_and_bad_settings_are_explicit():
    assert resolve_backtest_parameters(SID) == dict(short_window=5,long_window=20,trend_window=60)
    assert resolve_backtest_parameters(SID,dict(short_window=30,long_window=120,trend_window=250)) == dict(short_window=30,long_window=120,trend_window=250)
    for changes in (dict(short_window=1),dict(long_window=121),dict(trend_window=251),
                    dict(short_window=3),dict(trend_window=3),dict(short_window=2.5),
                    dict(trend_window=nan),dict(trend_window=inf),dict(trend_window=None),
                    dict(trend_window=True),dict(extra=4)):
        with pytest.raises(ValueError):
            resolve_backtest_parameters(SID,dict(PARAMS,**changes))


def test_historical_research_stays_at_original_seven_while_web_registry_adds_new_id():
    from invest_bot.backtest.strategy_registry import BACKTEST_STRATEGY_IDS, get_backtest_strategy_spec
    from invest_bot.jobs.backtest_comparison import REPORT_STRATEGY_IDS
    from invest_bot.jobs.rolling_backtest_research import candidate_models
    expected = ('golden-cross','rsi','trend-filter','mean-reversion','disparity','momentum','investor-flow-custom')
    assert REPORT_STRATEGY_IDS == expected
    assert SID in BACKTEST_STRATEGY_IDS and len(BACKTEST_STRATEGY_IDS) == 8
    assert tuple(m['id'] for m in candidate_models() if m['type']=='single') == expected
    assert all(SID not in m.get('components',[]) for m in candidate_models())
    assert get_backtest_strategy_spec(SID).required_columns == {'daily_prices_indicators':('date','close')}


def render_screen(monkeypatch,tmp_path,screen):
    monkeypatch.setattr(app,'st',screen)
    # Existing golden-cross still requires these saved columns at its readiness gate.
    indicator=prices().assign(ma_5=10.,ma_20=10.)
    monkeypatch.setattr(app,'_load_backtest_inputs',lambda *_:_loaded_inputs(indicator=indicator))
    monkeypatch.setattr(app,'_run_prepare_action',lambda *_:pytest.fail('No collection authorized'))
    monkeypatch.setattr(app,'_render_backtest_history_panel',lambda *_:None)
    monkeypatch.setattr(app,'_render_results_panel',lambda *_:None)
    monkeypatch.setattr(app,'_render_save_results_panel',lambda *_:None)
    app.render_backtest_tab(SimpleNamespace(raw_previews=[],processed_previews=[]),
        DashboardDataService(raw_root=tmp_path/'raw',processed_root=tmp_path/'processed'),
        symbol_lookup=SimpleNamespace(list_entries=lambda:[SymbolEntry('005930','QA 가상종목')]))


def widget_settings():
    return {f'backtest_parameter_{strategy}_{key}':value for strategy,params in
            [('golden-cross',dict(short_window=2,long_window=3)),(SID,PARAMS)] for key,value in params.items()}


def test_valid_web_selection_forwards_custom_parameters_and_default_and(monkeypatch,tmp_path):
    screen = _FakeStreamlit(multiselect_queue=[['005930'],['golden-cross',SID]],
                            button_values={'백테스트 실행':True},number_input_values=widget_settings())
    calls=[]
    monkeypatch.setattr(app,'_run_backtest_action',lambda **kwargs:calls.append(kwargs))
    render_screen(monkeypatch,tmp_path,screen)
    assert len(calls)==1 and calls[0]['selected_strategy_ids']==['golden-cross',SID]
    assert calls[0]['strategy_parameters'][SID]==PARAMS
    assert calls[0]['combination_settings'].mode=='and'
    assert not list(tmp_path.rglob('*.csv'))


def test_invalid_web_periods_clear_old_result_without_default_fallback(monkeypatch,tmp_path):
    settings=widget_settings();settings[f'backtest_parameter_{SID}_trend_window']=3
    screen=_FakeStreamlit(multiselect_queue=[['005930'],[SID]],button_values={'백테스트 실행':True},number_input_values=settings)
    screen.session_state[app.BACKTEST_RESULTS_KEY]={'stale-result':True}
    monkeypatch.setattr(app,'_run_backtest_action',lambda **_:pytest.fail('Invalid settings fell back to default execution'))
    render_screen(monkeypatch,tmp_path,screen)
    assert app.BACKTEST_RESULTS_KEY not in screen.session_state
    assert screen.session_state[app.BACKTEST_BLOCKED_REASONS_KEY]
    assert SID not in screen.session_state[app.BACKTEST_PARAMETERS_KEY]
    assert screen.session_state['action_message_type']=='warning'


def test_invalid_combination_clears_previous_result_and_never_runs_singles(monkeypatch,tmp_path):
    settings=widget_settings();settings[f'backtest_combination_weight_{SID}']=0
    screen=_FakeStreamlit(multiselect_queue=[['005930'],['golden-cross',SID]],button_values={'백테스트 실행':True},
                          number_input_values=settings,selectbox_values={app.BACKTEST_COMBINATION_MODE_KEY:'weighted'})
    screen.session_state[app.BACKTEST_RESULTS_KEY]={'stale-result':True}
    monkeypatch.setattr(app,'_run_backtest_action',lambda **_:pytest.fail('Invalid combination partially executed'))
    render_screen(monkeypatch,tmp_path,screen)
    assert app.BACKTEST_RESULTS_KEY not in screen.session_state
    assert screen.session_state[app.BACKTEST_BLOCKED_REASONS_KEY]
    assert screen.session_state['action_message_type']=='warning'


def test_single_and_and_csv_history_preserve_nondefault_parameters_sources_and_zero_symbol(monkeypatch,tmp_path):
    ids=['golden-cross',SID]
    params={'golden-cross':dict(short_window=2,long_window=3),SID:dict(PARAMS)}
    result=app._execute_backtests([app.ResolvedSymbol('005930','005930','QA 가상종목')],ids,
        {'005930':_loaded_inputs(indicator=prices().assign(ma_5=10.,ma_20=10.))},strategy_parameters=params,
        combination_settings=resolve_backtest_combination_settings(ids))
    summary=result['summary_frame'].set_index('strategy_id')
    assert set(summary.index)==set(ids+['combination-and'])
    assert summary.input_row_count.eq(12).all()
    assert summary.loc[SID,'input_start_date']==DATES[0] and summary.loc[SID,'input_end_date']==DATES[-1]
    assert json.loads(summary.loc[SID,'strategy_parameters_json'])==PARAMS
    sources=json.loads(summary.loc[SID,'input_sources_json'])
    assert sources['indicator']==dict(dataset='daily_prices_indicators',filename='005930_indicators.csv')
    for unused in ('signal','price','investor'):
        assert sources[unused]==dict(dataset=None,filename=None)
    golden_sources=json.loads(summary.loc['golden-cross','input_sources_json'])
    assert golden_sources['price']==dict(dataset='daily_prices',filename='005930_prices.csv')
    assert golden_sources['investor']==dict(dataset='investor_daily',filename='005930_investor.csv')
    metadata=json.loads(summary.loc['combination-and','combination_settings_json'])
    assert metadata['components'][SID]['strategy_parameters']==PARAMS
    assert metadata['components'][SID]['input_sources']==sources
    assert metadata['components'][SID]['uses_saved_signal'] is False
    assert metadata['mode']=='and'
    for strategy in ids:
        assert metadata['components'][strategy]['strategy_parameters']==params[strategy]
    screen=_FakeStreamlit();monkeypatch.setattr(app,'st',screen)
    service=DashboardDataService(raw_root=tmp_path/'raw',processed_root=tmp_path/'processed')
    app._render_save_results_panel(service,result)
    assert not list(tmp_path.rglob('*.csv'))
    screen.button_values[app.BACKTEST_SAVE_RESULTS_KEY]=True
    app._render_save_results_panel(service,result)
    assert not screen.error_messages
    fresh=DashboardDataService(raw_root=tmp_path/'raw',processed_root=tmp_path/'processed')
    entries,errors=app._load_backtest_history_entries(fresh)
    assert not errors and len(entries)==3
    monkeypatch.setattr(app.DEFAULT_BACKTEST_RUNNER,'run',lambda *_:pytest.fail('History replay ran a new backtest'))
    for entry in entries:
        if entry['strategy_id']==SID:
            assert entry['source_label']=='005930_indicators.csv'
        loaded,errors=app._load_backtest_history_result(fresh,entry)
        assert not errors
        row=loaded['summary_frame'].iloc[0]; original=summary.loc[row.strategy_id]
        assert row.symbol=='005930'
        for key in ('strategy_parameters_json','input_sources_json','combination_settings_json'):
            assert json.loads(row[key])==json.loads(original[key])
        for key in ('run_id','input_start_date','input_end_date','input_row_count'):
            assert row[key]==original[key]
