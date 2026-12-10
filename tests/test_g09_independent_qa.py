"""Independent G09 state-transition and persisted-execution checks."""
from copy import deepcopy
from dataclasses import replace
import json
from math import sin
from pathlib import Path
import tempfile
from types import SimpleNamespace

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from invest_bot.dashboard import backtest_guide as guide
from invest_bot.dashboard import streamlit_backtest as app
from invest_bot.dashboard.service import DashboardDataService
from invest_bot.backtest.strategy_registry import list_backtest_strategy_specs
from tests import golden_cross_trend_fixture as fixture
from tests.test_streamlit_backtest import _FakeStreamlit


def state_seed():
    return {app.BACKTEST_SELECTED_SYMBOLS_KEY:['005930'],
            app.BACKTEST_COLLECTION_PERIOD_KEY:('2026-01-01','2026-08-31'),
            app.BACKTEST_SELECTED_STRATEGIES_KEY:['momentum','rsi'],
            app.BACKTEST_PARAMETERS_KEY:{'momentum':{'buy_above':37,'sell_below':-20},'rsi':{'buy_threshold':40,'sell_threshold':80}},
            app.BACKTEST_COMBINATION_MODE_KEY:'weighted',
            app.BACKTEST_COMBINATION_WEIGHTS_KEY:{'momentum':2.5,'rsi':.5},
            'backtest_parameter_momentum_buy_above':37,
            'backtest_combination_weight_rsi':.5,
            app.BACKTEST_RESULTS_KEY:{'run_id':'old-execution','settings':{'golden-cross':{'short_window':7}}},
            app.BACKTEST_HISTORY_SELECTION_KEY:'old-history'}


def labels():
    return {spec.strategy_id:spec.strategy_name for spec in list_backtest_strategy_specs()}


def forbid_work(monkeypatch):
    def forbidden(*a,**kw):
        pytest.fail('Preview/apply performed operational work')
    for name in ('_load_backtest_inputs','_execute_backtests','collect_market_data_for_symbols',
                 'generate_indicators_for_symbol','generate_golden_cross_signals_for_symbol','save_backtest_batch'):
        monkeypatch.setattr(app,name,forbidden)
    monkeypatch.setattr(app.DEFAULT_BACKTEST_RUNNER,'run',forbidden)


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch,tmp_path):
    monkeypatch.setattr(Path,'home',classmethod(lambda cls:tmp_path/'synthetic-home'))
    monkeypatch.setattr(tempfile,'tempdir',str(tmp_path))


def test_corrupted_preview_selection_recovers_without_applying_any_setting(monkeypatch):
    forbid_work(monkeypatch)
    for damaged in ('removed-preset',None,[],{'preset':'golden-single'},42):
        screen=_FakeStreamlit();screen.session_state.update(deepcopy(state_seed()))
        before=deepcopy(screen.session_state)
        screen.session_state[app.BACKTEST_GUIDE_PRESET_KEY]=damaged
        monkeypatch.setattr(app,'st',screen)
        app._render_backtest_guide_panel(labels())
        assert screen.session_state[app.BACKTEST_GUIDE_PRESET_KEY]=='golden-single'
        assert {key:screen.session_state[key] for key in before}==before
        assert not screen.error_messages and not screen.success_messages


def test_unregistered_preset_is_atomic_even_with_stale_widgets_and_old_results(monkeypatch):
    state=deepcopy(state_seed());before=deepcopy(state)
    monkeypatch.setattr(app,'st',SimpleNamespace(session_state=state));forbid_work(monkeypatch)
    with pytest.raises(ValueError):
        app._apply_backtest_preset('not-registered')
    assert state==before


def test_invalid_payload_and_late_combination_validation_leave_state_untouched(monkeypatch):
    forbid_work(monkeypatch)
    preset=guide.get_preset('momentum-rsi-weighted')
    state=deepcopy(state_seed());before=deepcopy(state)
    monkeypatch.setattr(app,'st',SimpleNamespace(session_state=state))
    for bad in (replace(preset,strategy_ids=('momentum','momentum')),
                replace(preset,strategy_ids=('momentum','unregistered')),
                replace(preset,mode='invalid')):
        monkeypatch.setattr(app,'get_preset',lambda _,bad=bad:bad)
        with pytest.raises(ValueError):
            app._apply_backtest_preset(preset.preset_id)
        assert state==before
    monkeypatch.setattr(app,'get_preset',lambda _:preset)
    def late_failure(*a,**kw):
        raise ValueError('Synthetic failure after all strategy parameters resolved')
    monkeypatch.setattr(guide,'resolve_backtest_combination_settings',late_failure)
    with pytest.raises(ValueError,match='Synthetic failure'):
        app._apply_backtest_preset(preset.preset_id)
    assert state==before


def synthetic_prices():
    close=[100+.3*i+15*sin(i/4) for i in range(96)]
    frame=pd.DataFrame({'date':pd.bdate_range('2026-01-02',periods=96),'close':close})
    for window in (5,20,60):
        frame[f'ma_{window}']=frame.close.rolling(window,min_periods=window).mean()
    frame['momentum_20']=[20*sin(i/6) for i in range(96)]
    frame['rsi_14']=[45+35*sin(i/7) for i in range(96)]
    return frame


@pytest.fixture
def live(monkeypatch,tmp_path):
    monkeypatch.setattr(fixture,'price_frame',synthetic_prices)
    counts={'runner':0,'collect':0,'indicators':0,'signals':0,'save':0}
    saved=[]
    original_run=app.DEFAULT_BACKTEST_RUNNER.run
    original_save=app.save_backtest_batch
    def run(*a,**kw):
        counts['runner']+=1
        return original_run(*a,**kw)
    def save(storage,summary,trades):
        counts['save']+=1
        saved.append((summary.copy(deep=True),trades.copy(deep=True)))
        return original_save(storage,summary,trades)
    def blocked(name):
        def fail(*a,**kw):
            counts[name]+=1
            raise AssertionError('No collection or indicator generation in QA')
        return fail
    monkeypatch.setattr(app.DEFAULT_BACKTEST_RUNNER,'run',run)
    monkeypatch.setattr(app,'save_backtest_batch',save)
    for name,function in (('collect','collect_market_data_for_symbols'),('indicators','generate_indicators_for_symbol'),
                          ('signals','generate_golden_cross_signals_for_symbol')):
        monkeypatch.setattr(app,function,blocked(name))
    screen=AppTest.from_function(fixture.render_fixture,kwargs={'data_root':str(tmp_path)},default_timeout=30).run()
    assert not screen.exception
    return SimpleNamespace(screen=screen,counts=counts,saved=saved,root=tmp_path)


def execution_settings(screen):
    keys=(app.BACKTEST_SELECTED_SYMBOLS_KEY,app.BACKTEST_COLLECTION_PERIOD_KEY,
          app.BACKTEST_SELECTED_STRATEGIES_KEY,app.BACKTEST_PARAMETERS_KEY,
          app.BACKTEST_COMBINATION_MODE_KEY,app.BACKTEST_COMBINATION_WEIGHTS_KEY)
    return {key:deepcopy(screen.session_state[key]) for key in keys if key in screen.session_state}


def apply(screen,preset):
    screen.selectbox(key=app.BACKTEST_GUIDE_PRESET_KEY).select(preset).run()
    assert not screen.exception
    screen.button(key=app.BACKTEST_GUIDE_APPLY_KEY).click().run()
    assert not screen.exception


def execute(screen):
    next(button for button in screen.button if button.label=='백테스트 실행').click().run()
    screen.run()
    assert not screen.exception


def save_result(screen):
    screen.button(key=app.BACKTEST_SAVE_RESULTS_KEY).click().run()
    screen.run()
    assert not screen.exception


def fresh_entries(live):
    service=DashboardDataService(raw_root=live.root/'raw',processed_root=live.root/'processed')
    entries,errors=app._load_backtest_history_entries(service)
    assert not errors
    return service,entries


def verify_history(service,entries,expected):
    original=expected.set_index('run_id')
    assert {entry['run_id'] for entry in entries}==set(original.index)
    for entry in entries:
        loaded,errors=app._load_backtest_history_result(service,entry)
        assert not errors
        row=loaded['summary_frame'].iloc[0];before=original.loc[row.run_id]
        assert row.symbol==entry['symbol']=='005930'
        for key in ('strategy_parameters_json','combination_settings_json','input_sources_json'):
            assert json.loads(row[key])==json.loads(before[key])
        for key in ('strategy_id','input_start_date','input_end_date','input_row_count'):
            assert row[key]==before[key]


def test_real_preview_preserves_edited_settings_symbol_period_history_and_previous_result(live):
    screen=live.screen
    screen.number_input(key='backtest_parameter_golden-cross_short_window').set_value(7.).run()
    execute(screen)
    old=screen.session_state[app.BACKTEST_RESULTS_KEY]['summary_frame'].copy(deep=True)
    screen.session_state[app.BACKTEST_HISTORY_SELECTION_KEY]='prior-history'
    before=execution_settings(screen);calls=deepcopy(live.counts)
    for preset in ('momentum-rsi-weighted','golden-single','momentum-trend-or','golden-trend-compare','momentum-trend-and'):
        screen.selectbox(key=app.BACKTEST_GUIDE_PRESET_KEY).select(preset).run()
        assert not screen.exception
        assert execution_settings(screen)==before
        assert screen.session_state[app.BACKTEST_HISTORY_SELECTION_KEY]=='prior-history'
        pd.testing.assert_frame_equal(screen.session_state[app.BACKTEST_RESULTS_KEY]['summary_frame'],old)
    assert live.counts==calls and not list(live.root.rglob('*.csv'))


def test_real_weighted_or_single_cycle_removes_old_widgets_and_restores_defaults(live):
    screen=live.screen;preserved=execution_settings(screen)
    apply(screen,'momentum-rsi-weighted')
    screen.number_input(key='backtest_parameter_momentum_buy_above').set_value(15.).run()
    screen.number_input(key='backtest_combination_weight_rsi').set_value(2.5).run()
    apply(screen,'momentum-rsi-weighted')
    assert screen.number_input(key='backtest_parameter_momentum_buy_above').value==10
    assert screen.number_input(key='backtest_combination_weight_rsi').value==1
    apply(screen,'momentum-trend-or')
    assert screen.session_state[app.BACKTEST_SELECTED_STRATEGIES_KEY]==['momentum','trend-filter']
    assert screen.session_state[app.BACKTEST_COMBINATION_MODE_KEY]=='or'
    assert screen.session_state[app.BACKTEST_COMBINATION_WEIGHTS_KEY]=={'momentum':1.,'trend-filter':1.}
    assert 'backtest_combination_weight_rsi' not in screen.session_state
    assert 'backtest_parameter_rsi_buy_threshold' not in screen.session_state
    apply(screen,'golden-single')
    assert screen.session_state[app.BACKTEST_SELECTED_STRATEGIES_KEY]==['golden-cross']
    assert screen.session_state[app.BACKTEST_PARAMETERS_KEY]=={'golden-cross':{'short_window':5.,'long_window':20.}}
    assert screen.session_state[app.BACKTEST_COMBINATION_MODE_KEY]=='and'
    assert screen.session_state[app.BACKTEST_COMBINATION_WEIGHTS_KEY]=={'golden-cross':1.}
    assert screen.number_input(key='backtest_parameter_golden-cross_short_window').value==5
    for key in ('backtest_parameter_momentum_buy_above','backtest_combination_weight_momentum','backtest_combination_weight_trend-filter'):
        assert key not in screen.session_state
    for key in (app.BACKTEST_SELECTED_SYMBOLS_KEY,app.BACKTEST_COLLECTION_PERIOD_KEY):
        assert screen.session_state[key]==preserved[key]
    assert live.counts=={'runner':0,'collect':0,'indicators':0,'signals':0,'save':0}
    assert not list(live.root.rglob('*.csv'))


def test_save_old_result_after_apply_then_explicit_new_execution_records_each_actual_configuration(live):
    screen=live.screen
    screen.number_input(key='backtest_parameter_golden-cross_short_window').set_value(7.).run()
    execute(screen)
    old=screen.session_state[app.BACKTEST_RESULTS_KEY]['summary_frame'].copy(deep=True)
    assert json.loads(old.set_index('strategy_id').loc['golden-cross','strategy_parameters_json'])['short_window']==7
    assert live.counts['runner']==3
    apply(screen,'momentum-rsi-weighted')
    save_result(screen)
    assert live.counts['runner']==3 and live.counts['save']==1
    pd.testing.assert_frame_equal(live.saved[0][0],old)
    service,entries=fresh_entries(live);verify_history(service,entries,old)
    assert set(entry['strategy_id'] for entry in entries)=={'golden-cross','golden-cross-trend','combination-and'}
    execute(screen)
    new=screen.session_state[app.BACKTEST_RESULTS_KEY]['summary_frame'].copy(deep=True)
    rows=new.set_index('strategy_id')
    assert set(rows.index)=={'momentum','rsi','combination-weighted'}
    assert json.loads(rows.loc['momentum','strategy_parameters_json'])=={'buy_above':10.,'sell_below':-10.}
    assert json.loads(rows.loc['rsi','strategy_parameters_json'])=={'buy_threshold':30.,'sell_threshold':70.}
    combination=json.loads(rows.loc['combination-weighted','combination_settings_json'])
    assert combination['mode']=='weighted' and combination['weights']=={'momentum':1.,'rsi':1.}
    for strategy in ('momentum','rsi'):
        assert combination['components'][strategy]['strategy_parameters']==json.loads(rows.loc[strategy,'strategy_parameters_json'])
        assert combination['components'][strategy]['input_sources']['indicator']=={'dataset':'daily_prices_indicators','filename':'005930_indicators.csv'}
        assert combination['components'][strategy]['uses_saved_signal'] is False
    assert live.counts['runner']==6 and live.counts['save']==1
    save_result(screen)
    assert live.counts['runner']==6 and live.counts['save']==2
    service,entries=fresh_entries(live)
    assert len(entries)==6
    verify_history(service,entries,pd.concat([old,new],ignore_index=True))
    assert live.counts=={'runner':6,'collect':0,'indicators':0,'signals':0,'save':2}


def test_real_history_selection_reads_saved_execution_without_overwriting_new_selection_or_running(live):
    screen=live.screen
    apply(screen,'momentum-rsi-weighted');execute(screen);save_result(screen)
    old=screen.session_state[app.BACKTEST_RESULTS_KEY]['summary_frame'].copy(deep=True)
    service,entries=fresh_entries(live)
    apply(screen,'golden-single')
    screen.run()  # Settle Streamlit's deferred cleanup of the now-hidden mode widget.
    assert not screen.exception
    before=execution_settings(screen);calls=deepcopy(live.counts)
    entry=next(e for e in entries if e['strategy_id']=='combination-weighted')
    screen.selectbox(key=app.BACKTEST_HISTORY_SELECTION_KEY).select(entry['entry_id']).run()
    assert not screen.exception
    assert execution_settings(screen)==before and live.counts==calls
    assert screen.session_state[app.BACKTEST_HISTORY_SELECTION_KEY]==entry['entry_id']
    pd.testing.assert_frame_equal(screen.session_state[app.BACKTEST_RESULTS_KEY]['summary_frame'],old)
    verify_history(service,entries,old)
    assert live.counts==calls


def test_apply_error_after_valid_preview_is_reported_without_partial_state_change(monkeypatch):
    screen=_FakeStreamlit(button_values={app.BACKTEST_GUIDE_APPLY_KEY:True})
    screen.session_state.update(deepcopy(state_seed()));before=deepcopy(screen.session_state)
    monkeypatch.setattr(app,'st',screen);forbid_work(monkeypatch)
    original=app.resolve_preset_settings;calls=[]
    def resolve(preset):
        calls.append(preset.preset_id)
        if len(calls)==2:
            raise ValueError('Synthetic invalidated payload')
        return original(preset)
    monkeypatch.setattr(app,'resolve_preset_settings',resolve)
    app._render_backtest_guide_panel(labels())
    assert len(calls)==2
    assert {key:screen.session_state[key] for key in before}==before
    assert any('Synthetic invalidated payload' in message for message in screen.error_messages)
    assert not screen.success_messages
