import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from invest_bot.dashboard import streamlit_backtest as app
from invest_bot.dashboard.service import DashboardDataService
from invest_bot.jobs.backtest_comparison import REPORT_STRATEGY_IDS
from invest_bot.jobs.rolling_backtest_research import candidate_models
from tests.golden_cross_trend_fixture import price_frame, render_fixture
from tests.test_streamlit_backtest import _FakeStreamlit, _loaded_inputs


def test_new_strategy_keeps_historical_research_at_seven_strategies():
    assert REPORT_STRATEGY_IDS == (
        "golden-cross", "rsi", "trend-filter", "mean-reversion", "disparity", "momentum", "investor-flow-custom",
    )
    models = candidate_models()
    assert tuple(model["id"] for model in models if model["type"] == "single") == REPORT_STRATEGY_IDS
    weighted = next(model for model in models if model["id"] == "mix-unique6-weighted")
    assert len(weighted["components"]) == 6
    assert "golden-cross-trend" not in weighted["components"]


def test_web_parameters_explain_buy_filter_and_reject_reversed_periods(monkeypatch):
    screen = _FakeStreamlit(number_input_values={"backtest_parameter_golden-cross-trend_trend_window": 20})
    monkeypatch.setattr(app, "st", screen)
    settings, errors = app._render_backtest_parameter_panel(
        ["golden-cross-trend"], {"golden-cross-trend": "Golden Cross + Trend Filter"},
    )
    assert "golden-cross-trend" not in settings
    assert errors
    assert any("매수에만" in message and "데드크로스" in message for message in screen.info_messages)
    app._reset_backtest_parameter_settings(["golden-cross-trend"])
    assert screen.session_state[app.BACKTEST_PARAMETERS_KEY]["golden-cross-trend"] == {
        "short_window": 5, "long_window": 20, "trend_window": 60,
    }


def test_same_prices_compare_strategies_and_explicit_save_reloads_parameters(monkeypatch, tmp_path):
    frame = price_frame()
    result = app._execute_backtests(
        [app.ResolvedSymbol("005930", "005930", "가상 종목")],
        ["golden-cross", "golden-cross-trend"], {"005930": _loaded_inputs(indicator=frame)},
        strategy_parameters={"golden-cross-trend": {"short_window": 5, "long_window": 20, "trend_window": 60}},
    )
    rows = result["summary_frame"].set_index("strategy_id")
    baseline, filtered = rows.loc["golden-cross"], rows.loc["golden-cross-trend"]
    assert 0 < filtered.buy_signal_count < baseline.buy_signal_count
    assert filtered.sell_signal_count == baseline.sell_signal_count
    for key in ("input_start_date", "input_end_date", "input_row_count"):
        assert filtered[key] == baseline[key]
    assert filtered.input_row_count == len(frame)
    trades = result["trade_frame"]
    assert set(trades.strategy_id) == {"golden-cross", "golden-cross-trend"}
    curves = result["daily_equity_frame"]
    dates = curves.groupby("strategy_id")["date"].apply(list)
    assert dates["golden-cross"] == dates["golden-cross-trend"]

    screen = _FakeStreamlit()
    monkeypatch.setattr(app, "st", screen)
    service = DashboardDataService(raw_root=tmp_path / "raw", processed_root=tmp_path / "processed")
    app._render_save_results_panel(service, result)
    assert not list(tmp_path.rglob("*.csv"))
    screen.button_values[app.BACKTEST_SAVE_RESULTS_KEY] = True
    app._render_save_results_panel(service, result)
    assert not screen.error_messages
    fresh = DashboardDataService(raw_root=tmp_path / "raw", processed_root=tmp_path / "processed")
    entries, errors = app._load_backtest_history_entries(fresh)
    assert not errors and len(entries) == 2
    entry = next(item for item in entries if item["strategy_id"] == "golden-cross-trend")
    assert entry["source_label"] == "005930_indicators.csv"
    monkeypatch.setattr(app.DEFAULT_BACKTEST_RUNNER, "run", lambda *_: pytest.fail("History must not run a backtest"))
    loaded, errors = app._load_backtest_history_result(fresh, entry)
    assert not errors
    stored = loaded["summary_frame"].iloc[0]
    assert stored.symbol == "005930"
    assert json.loads(stored.strategy_parameters_json) == {"short_window": 5, "long_window": 20, "trend_window": 60}
    for key in ("run_id", "strategy_parameter_summary", "input_start_date", "input_end_date", "input_row_count"):
        assert stored[key] == filtered[key]
    pd.testing.assert_series_equal(
        pd.to_numeric(stored[["total_return_pct", "final_equity", "max_drawdown_pct"]]),
        pd.to_numeric(filtered[["total_return_pct", "final_equity", "max_drawdown_pct"]]),
        check_names=False,
    )


def test_new_strategy_records_only_the_indicator_prices_it_uses():
    frame = price_frame()
    inputs = _loaded_inputs(
        indicator=frame,
        price=frame[["date", "close"]].assign(close=1),
        investor=frame[["date"]].assign(foreign_net_qty=1, institutional_net_qty=1),
        golden_signal=frame[["date", "close"]].assign(signal="buy"),
    )
    sources = app._build_input_sources_for_strategy("golden-cross-trend", inputs, {
        "short_window": 5, "long_window": 20, "trend_window": 60,
    })
    payload = json.loads(sources.as_json())
    assert payload["indicator"] == {"dataset": "daily_prices_indicators", "filename": "005930_indicators.csv"}
    for unused in ("signal", "price", "investor"):
        assert payload[unused] == {"dataset": None, "filename": None}


def test_real_streamlit_selects_new_strategy_and_executes_same_input_comparison(tmp_path):
    screen = AppTest.from_function(render_fixture, kwargs={"data_root": str(tmp_path)}, default_timeout=30).run()
    assert not screen.exception
    assert "golden-cross-trend" in screen.multiselect(key=app.BACKTEST_SELECTED_STRATEGIES_KEY).value
    assert screen.number_input(key="backtest_parameter_golden-cross-trend_trend_window").value == 60
    assert app.BACKTEST_RESULTS_KEY not in screen.session_state
    next(button for button in screen.button if button.label == "백테스트 실행").click().run()
    assert not screen.exception
    result = screen.session_state[app.BACKTEST_RESULTS_KEY]
    assert set(result["summary_frame"].strategy_id) == {"golden-cross", "golden-cross-trend", "combination-and"}
    assert len(screen.get("vega_lite_chart")) >= 2
    assert not list(tmp_path.rglob("*.csv"))


def test_real_streamlit_invalid_periods_block_execution(tmp_path):
    screen = AppTest.from_function(render_fixture, kwargs={"data_root": str(tmp_path)}, default_timeout=30).run()
    assert not screen.exception
    screen.number_input(key="backtest_parameter_golden-cross-trend_trend_window").set_value(20).run()
    assert screen.warning
    next(button for button in screen.button if button.label == "백테스트 실행").click().run()
    assert not screen.exception
    assert app.BACKTEST_RESULTS_KEY not in screen.session_state
    assert screen.session_state[app.BACKTEST_BLOCKED_REASONS_KEY]
    assert screen.session_state["action_message_type"] == "warning"
    assert not list(tmp_path.rglob("*.csv"))
