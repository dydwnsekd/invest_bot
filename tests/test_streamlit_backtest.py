from __future__ import annotations

import json

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import invest_bot.dashboard.streamlit_backtest as streamlit_backtest_module
import invest_bot.dashboard.streamlit_dashboard as streamlit_dashboard_module
from invest_bot.dashboard.service import DashboardDataService, DatasetPreview
from invest_bot.dashboard.streamlit_backtest import (
    BACKTEST_RESULTS_KEY,
    LoadedBacktestInputs,
    LoadedDataset,
)
from invest_bot.dashboard.streamlit_layout import TAB_NAMES
from invest_bot.market.symbol_lookup import SymbolEntry


class _FakeMetricColumn:
    def __init__(self, owner):
        self.owner = owner

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def multiselect(self, *args, **kwargs):
        return self.owner.multiselect(*args, **kwargs)

    def number_input(self, *args, **kwargs):
        return self.owner.number_input(*args, **kwargs)

    def date_input(self, *args, **kwargs):
        return self.owner.date_input(*args, **kwargs)

    def button(self, *args, **kwargs):
        return self.owner.button(*args, **kwargs)

    def metric(self, *args, **kwargs):
        return self.owner.metric(*args, **kwargs)


class _FakeContext:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class _FakeSessionState(dict):
    def __getattr__(self, name: str):
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error

    def __setattr__(self, name: str, value) -> None:
        self[name] = value


class _FakeStreamlit:
    def __init__(
        self,
        *,
        multiselect_queue: list[list[str]] | None = None,
        button_values: dict[str, bool] | None = None,
        selectbox_values: dict[str, str] | None = None,
        number_input_values: dict[str, float] | None = None,
    ):
        self.multiselect_queue = list(multiselect_queue or [])
        self.button_values = button_values or {}
        self.selectbox_values = selectbox_values or {}
        self.number_input_values = number_input_values or {}
        self.session_state = _FakeSessionState()
        self.warning_messages: list[str] = []
        self.info_messages: list[str] = []
        self.success_messages: list[str] = []
        self.error_messages: list[str] = []
        self.markdown_calls: list[str] = []
        self.caption_calls: list[str] = []
        self.metric_calls: list[tuple[str, object]] = []
        self.multiselect_labels: list[str] = []
        self.button_labels: list[str] = []
        self.number_input_labels: list[str] = []
        self.date_input_labels: list[str] = []
        self.selectbox_labels: list[str] = []
        self.dataframe_calls = 0
        self.altair_chart_calls: list[object] = []

    def markdown(self, body: str, *args, **kwargs) -> None:
        self.markdown_calls.append(body)

    def caption(self, body: str, *args, **kwargs) -> None:
        self.caption_calls.append(body)

    def warning(self, message: str) -> None:
        self.warning_messages.append(message)

    def info(self, message: str) -> None:
        self.info_messages.append(message)

    def success(self, message: str) -> None:
        self.success_messages.append(message)

    def error(self, message: str) -> None:
        self.error_messages.append(message)

    def container(self, **kwargs):
        return _FakeContext()

    def expander(self, label, **kwargs):
        return _FakeContext()

    def columns(self, spec, **kwargs):
        count = spec if isinstance(spec, int) else len(spec)
        return [_FakeMetricColumn(self) for _ in range(count)]

    def multiselect(self, label: str, options: list[str], default=None, key: str | None = None, **kwargs):
        self.multiselect_labels.append(label)
        value = self.multiselect_queue.pop(0) if self.multiselect_queue else (default or [])
        if key is not None:
            self.session_state[key] = value
        return value

    def number_input(self, label: str, value=0, key: str | None = None, **kwargs):
        self.number_input_labels.append(label)
        value = self.number_input_values.get(key or label, value)
        if key is not None:
            self.session_state[key] = value
        return value

    def selectbox(self, label: str, options: list[str], index: int = 0, key: str | None = None, **kwargs):
        self.selectbox_labels.append(label)
        value = self.selectbox_values.get(key or label, options[index])
        if key is not None:
            self.session_state[key] = value
        return value

    def date_input(self, label: str, value, key: str | None = None, **kwargs):
        self.date_input_labels.append(label)
        resolved = self.session_state.get(key, value) if key is not None else value
        if key is not None:
            self.session_state[key] = resolved
        return resolved

    def button(self, label: str, key: str | None = None, **kwargs):
        self.button_labels.append(label)
        return self.button_values.get(key or label, False)

    def metric(self, label: str, value=None, *args, **kwargs) -> None:
        self.metric_calls.append((label, value))

    def dataframe(self, *args, **kwargs) -> None:
        self.dataframe_calls += 1

    def altair_chart(self, chart, *args, **kwargs) -> None:
        self.altair_chart_calls.append(chart)

    def rerun(self) -> None:
        return None


def _loaded_inputs(
    *,
    indicator: pd.DataFrame | None = None,
    investor: pd.DataFrame | None = None,
    price: pd.DataFrame | None = None,
    golden_signal: pd.DataFrame | None = None,
) -> LoadedBacktestInputs:
    return LoadedBacktestInputs(
        symbol="005930",
        indicator=LoadedDataset("daily_prices_indicators", "005930_indicators.csv", indicator),
        investor=LoadedDataset("investor_daily", "005930_investor.csv", investor),
        price=LoadedDataset("daily_prices", "005930_prices.csv", price),
        golden_cross_signal=LoadedDataset("golden_cross_signals", "005930_signals.csv", golden_signal),
    )


def test_backtest_tab_is_registered_in_sidebar_contract() -> None:
    assert "백테스트" in TAB_NAMES


def test_render_backtest_tab_shows_blocked_feedback_for_unready_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_st = _FakeStreamlit(
        multiselect_queue=[["005930"], ["golden-cross", "investor-flow-custom"]],
        button_values={"백테스트 실행": True},
    )
    fake_st.session_state[BACKTEST_RESULTS_KEY] = {"summary_frame": pd.DataFrame([{"strategy_id": "stale"}])}
    indicator_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "close": 100, "ma_5": 98, "ma_20": 99, "ma_60": 97, "rsi_14": 50, "momentum_20": 0},
            {"date": "2026-04-02", "close": 101, "ma_5": 100, "ma_20": 99, "ma_60": 97, "rsi_14": 45, "momentum_20": 1},
        ]
    )

    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)
    monkeypatch.setattr(
        streamlit_backtest_module,
        "_load_backtest_inputs",
        lambda service, symbol: _loaded_inputs(indicator=indicator_frame, investor=None),
    )

    streamlit_backtest_module.render_backtest_tab(
        SimpleNamespace(raw_previews=[], processed_previews=[]),
        DashboardDataService(),
        symbol_lookup=SimpleNamespace(list_entries=lambda: [SymbolEntry(symbol="005930", symbol_name="삼성전자")]),
    )

    assert fake_st.multiselect_labels[:2] == ["종목 선택", "전략 선택"]
    assert fake_st.session_state["action_message_type"] == "warning"
    assert "백테스트 실행 차단" in str(fake_st.session_state["action_message"])
    assert BACKTEST_RESULTS_KEY not in fake_st.session_state
    assert fake_st.dataframe_calls >= 1
    assert any("investor-flow-custom" in message for message in fake_st.warning_messages)


def test_render_backtest_tab_runs_and_renders_result_sections(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_st = _FakeStreamlit(
        multiselect_queue=[["005930"], ["golden-cross", "rsi"]],
        button_values={"백테스트 실행": True},
    )
    indicator_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "close": 100, "ma_5": 98, "ma_20": 99, "ma_60": 97, "rsi_14": 50, "momentum_20": 0},
            {"date": "2026-04-02", "close": 101, "ma_5": 100, "ma_20": 99, "ma_60": 97, "rsi_14": 25, "momentum_20": 2},
            {"date": "2026-04-03", "close": 103, "ma_5": 101, "ma_20": 100, "ma_60": 98, "rsi_14": 55, "momentum_20": 4},
            {"date": "2026-04-04", "close": 107, "ma_5": 99, "ma_20": 100, "ma_60": 98, "rsi_14": 75, "momentum_20": -2},
            {"date": "2026-04-05", "close": 110, "ma_5": 98, "ma_20": 100, "ma_60": 98, "rsi_14": 50, "momentum_20": -1},
        ]
    )
    golden_signal_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "close": 100, "signal": "hold", "signal_reason": "hold"},
            {"date": "2026-04-02", "close": 101, "signal": "buy", "signal_reason": "buy"},
            {"date": "2026-04-03", "close": 103, "signal": "hold", "signal_reason": "hold"},
            {"date": "2026-04-04", "close": 107, "signal": "sell", "signal_reason": "sell"},
            {"date": "2026-04-05", "close": 110, "signal": "hold", "signal_reason": "hold"},
        ]
    )
    investor_frame = pd.DataFrame(
        [
            {"trade_date": "2026-04-01", "foreign_net_qty": 10, "institutional_net_qty": 5},
            {"trade_date": "2026-04-02", "foreign_net_qty": 11, "institutional_net_qty": 6},
            {"trade_date": "2026-04-03", "foreign_net_qty": 12, "institutional_net_qty": 7},
            {"trade_date": "2026-04-04", "foreign_net_qty": 9, "institutional_net_qty": 4},
            {"trade_date": "2026-04-05", "foreign_net_qty": 8, "institutional_net_qty": 3},
        ]
    )

    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)
    monkeypatch.setattr(
        streamlit_backtest_module,
        "_load_backtest_inputs",
        lambda service, symbol: _loaded_inputs(
            indicator=indicator_frame,
            investor=investor_frame,
            price=indicator_frame[["date", "close"]].copy(),
            golden_signal=golden_signal_frame,
        ),
    )

    streamlit_backtest_module.render_backtest_tab(
        SimpleNamespace(raw_previews=[], processed_previews=[]),
        DashboardDataService(),
        symbol_lookup=SimpleNamespace(list_entries=lambda: [SymbolEntry(symbol="005930", symbol_name="삼성전자")]),
    )

    result_bundle = fake_st.session_state[BACKTEST_RESULTS_KEY]
    assert fake_st.session_state["action_message_type"] == "success"
    assert isinstance(result_bundle["summary_frame"], pd.DataFrame)
    assert len(result_bundle["summary_frame"]) == 3
    assert set(result_bundle["summary_frame"]["strategy_id"]) == {"golden-cross", "rsi", "combination-and"}
    assert result_bundle["combination_settings"] == '{"mode": "and", "weights": {"golden-cross": 1.0, "rsi": 1.0}}'
    combined_summary = result_bundle["summary_frame"].query("strategy_id == 'combination-and'").iloc[0]
    expected_components = {}
    for strategy_id, parameters in [
        ("golden-cross", {"short_window": 5.0, "long_window": 20.0}),
        ("rsi", {"buy_threshold": 30.0, "sell_threshold": 70.0}),
    ]:
        expected_components[strategy_id] = {
            "strategy_parameters": parameters,
            "input_sources": {
                "indicator": {"dataset": "daily_prices_indicators", "filename": "005930_indicators.csv"},
                "signal": {"dataset": "golden_cross_signals", "filename": "005930_signals.csv"} if strategy_id == "golden-cross" else {"dataset": None, "filename": None},
                "investor": {"dataset": None, "filename": None},
                "price": {"dataset": None, "filename": None},
            },
            "uses_saved_signal": strategy_id == "golden-cross",
        }
    assert json.loads(combined_summary["combination_settings_json"]) == {
        "metadata_version": 1, "component_strategy_ids": ["golden-cross", "rsi"],
        "mode": "and", "weights": {"golden-cross": 1.0, "rsi": 1.0}, "components": expected_components,
    }
    assert not result_bundle["comparison_frame"].empty
    assert not result_bundle["trade_frame"].empty
    assert not result_bundle["chart_frame"].empty
    assert not result_bundle["daily_equity_frame"].empty
    assert fake_st.dataframe_calls >= 3
    assert len(fake_st.altair_chart_calls) == 2
    assert any("전략 요약 카드" in body for body in fake_st.markdown_calls)
    assert any("backtest-result-interpretation" in body for body in fake_st.markdown_calls)
    assert any("전략 비교표" in body for body in fake_st.markdown_calls)
    assert any("거래 순서 누적 수익률" in body for body in fake_st.markdown_calls)
    assert any("일별 평가금액" in body for body in fake_st.markdown_calls)
    assert any("거래 로그" in body for body in fake_st.markdown_calls)
    assert any("조합 규칙" in body for body in fake_st.markdown_calls)
    assert any("수수료·세금·슬리피지 미반영" in body for body in fake_st.caption_calls)


def test_build_backtest_result_interpretation_explains_sample_and_risk() -> None:
    low_sample = pd.Series(
        {
            "trade_count": 2,
            "total_return_pct": 8.5,
            "win_rate_pct": 50.0,
            "average_return_pct": 4.2,
            "max_drawdown_pct": -3.0,
        }
    )
    risky = pd.Series(
        {
            "trade_count": 12,
            "total_return_pct": 14.0,
            "win_rate_pct": 42.0,
            "average_return_pct": 2.4,
            "max_drawdown_pct": -18.0,
        }
    )
    losing = pd.Series(
        {
            "trade_count": 6,
            "total_return_pct": -4.0,
            "win_rate_pct": 33.0,
            "average_return_pct": -0.7,
            "max_drawdown_pct": -9.0,
        }
    )

    assert "거래 수가 적어" in streamlit_backtest_module.build_backtest_result_interpretation(low_sample)
    risky_text = streamlit_backtest_module.build_backtest_result_interpretation(risky)
    assert "승률은 낮지만" in risky_text
    assert "최대낙폭이 커서" in risky_text
    losing_text = streamlit_backtest_module.build_backtest_result_interpretation(losing)
    assert "총수익률이 마이너스" in losing_text
    assert "손실 구간" in losing_text


def test_render_backtest_tab_prepare_button_wires_collect_analyze_and_signal(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_st = _FakeStreamlit(
        multiselect_queue=[["005930"], ["golden-cross"]],
        button_values={"준비 실행": True},
    )
    calls: list[tuple[str, str | int | tuple[str, ...]]] = []

    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)
    monkeypatch.setattr(
        streamlit_backtest_module,
        "_load_backtest_inputs",
        lambda service, symbol: _loaded_inputs(indicator=None, investor=None),
    )
    monkeypatch.setattr(
        streamlit_backtest_module,
        "collect_market_data_for_symbols",
        lambda *, symbols, days: calls.append(("collect", tuple(symbols), days)) or {"successful_symbols": ["005930"], "failed_count": 0},
    )
    monkeypatch.setattr(
        streamlit_backtest_module,
        "generate_indicators_for_symbol",
        lambda symbol: calls.append(("indicators", symbol)),
    )
    monkeypatch.setattr(
        streamlit_backtest_module,
        "generate_golden_cross_signals_for_symbol",
        lambda symbol: calls.append(("signals", symbol)),
    )

    streamlit_backtest_module.render_backtest_tab(
        SimpleNamespace(raw_previews=[], processed_previews=[]),
        DashboardDataService(),
        symbol_lookup=SimpleNamespace(list_entries=lambda: [SymbolEntry(symbol="005930", symbol_name="삼성전자")]),
    )

    assert "준비용 수집 조회 기간" in fake_st.date_input_labels
    assert calls == [
        ("collect", ("005930",), streamlit_backtest_module.DEFAULT_COLLECTION_LOOKBACK_DAYS),
        ("indicators", "005930"),
        ("signals", "005930"),
    ]
    assert fake_st.session_state["action_message_type"] == "success"
    assert "백테스트 준비 완료" in str(fake_st.session_state["action_message"])


def test_execute_backtests_reuses_one_batch_run_group_id(monkeypatch: pytest.MonkeyPatch) -> None:
    real_datetime = streamlit_backtest_module.datetime

    class _SteppedDateTime:
        calls = 0

        @classmethod
        def now(cls, tz=None):
            values = [
                real_datetime(2026, 7, 20, 1, 2, 3, tzinfo=streamlit_backtest_module.UTC),
                real_datetime(2026, 7, 20, 1, 2, 4, tzinfo=streamlit_backtest_module.UTC),
                real_datetime(2026, 7, 20, 1, 2, 5, tzinfo=streamlit_backtest_module.UTC),
            ]
            value = values[min(cls.calls, len(values) - 1)]
            cls.calls += 1
            return value

    indicator_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "close": 100, "ma_5": 98, "ma_20": 99, "ma_60": 97, "rsi_14": 50, "momentum_20": 0},
            {"date": "2026-04-02", "close": 101, "ma_5": 100, "ma_20": 99, "ma_60": 97, "rsi_14": 25, "momentum_20": 2},
            {"date": "2026-04-03", "close": 103, "ma_5": 101, "ma_20": 100, "ma_60": 98, "rsi_14": 55, "momentum_20": 4},
            {"date": "2026-04-04", "close": 107, "ma_5": 99, "ma_20": 100, "ma_60": 98, "rsi_14": 75, "momentum_20": -2},
            {"date": "2026-04-05", "close": 110, "ma_5": 98, "ma_20": 100, "ma_60": 98, "rsi_14": 50, "momentum_20": -1},
        ]
    )
    golden_signal_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "close": 100, "signal": "hold", "signal_reason": "hold"},
            {"date": "2026-04-02", "close": 101, "signal": "buy", "signal_reason": "buy"},
            {"date": "2026-04-03", "close": 103, "signal": "hold", "signal_reason": "hold"},
            {"date": "2026-04-04", "close": 107, "signal": "sell", "signal_reason": "sell"},
            {"date": "2026-04-05", "close": 110, "signal": "hold", "signal_reason": "hold"},
        ]
    )
    investor_frame = pd.DataFrame(
        [
            {"trade_date": "2026-04-01", "foreign_net_qty": 10, "institutional_net_qty": 5},
            {"trade_date": "2026-04-02", "foreign_net_qty": 11, "institutional_net_qty": 6},
            {"trade_date": "2026-04-03", "foreign_net_qty": 12, "institutional_net_qty": 7},
            {"trade_date": "2026-04-04", "foreign_net_qty": 9, "institutional_net_qty": 4},
            {"trade_date": "2026-04-05", "foreign_net_qty": 8, "institutional_net_qty": 3},
        ]
    )

    monkeypatch.setattr(streamlit_backtest_module, "datetime", _SteppedDateTime)

    result = streamlit_backtest_module._execute_backtests(
        [SimpleNamespace(symbol="005930", symbol_name="삼성전자")],
        ["golden-cross", "rsi"],
        {
            "005930": _loaded_inputs(
                indicator=indicator_frame,
                investor=investor_frame,
                price=indicator_frame[["date", "close"]].copy(),
                golden_signal=golden_signal_frame,
            )
        },
    )

    summary_frame = result["summary_frame"]
    assert list(summary_frame["run_group_id"].unique()) == ["backtest_group_20260720T010203Z"]
    assert set(summary_frame["run_id"].unique()) == {
        "005930_golden-cross_20260720T010203Z",
        "005930_rsi_20260720T010203Z",
    }
    assert result["generated_at"] == "2026-07-20T01:02:03+00:00"
    assert _SteppedDateTime.calls == 1


def test_execute_backtests_records_custom_parameter_settings() -> None:
    indicator_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "close": 100, "ma_5": 98, "ma_20": 99, "ma_60": 97, "rsi_14": 35, "momentum_20": 0},
            {"date": "2026-04-02", "close": 101, "ma_5": 100, "ma_20": 99, "ma_60": 97, "rsi_14": 50, "momentum_20": 0},
            {"date": "2026-04-03", "close": 103, "ma_5": 101, "ma_20": 100, "ma_60": 98, "rsi_14": 65, "momentum_20": 0},
        ]
    )

    result = streamlit_backtest_module._execute_backtests(
        [SimpleNamespace(symbol="005930", symbol_name="삼성전자")],
        ["rsi"],
        {"005930": _loaded_inputs(indicator=indicator_frame, price=indicator_frame[["date", "close"]].copy())},
        strategy_parameters={"rsi": {"buy_threshold": 40, "sell_threshold": 60}},
    )

    summary = result["summary_frame"].iloc[0]
    assert summary["strategy_parameters_json"] == '{"buy_threshold": 40.0, "sell_threshold": 60.0}'
    assert "실험 설정" in summary["strategy_parameter_summary"]
    assert result["strategy_parameters"] == {"rsi": {"buy_threshold": 40.0, "sell_threshold": 60.0}}


def test_execute_backtests_builds_equal_weight_portfolio_for_multiple_symbols() -> None:
    first_indicator = pd.DataFrame(
        [
            {"date": "2026-04-01", "close": 100, "ma_5": 98, "ma_20": 99, "ma_60": 97, "rsi_14": 50, "momentum_20": 0},
            {"date": "2026-04-02", "close": 101, "ma_5": 100, "ma_20": 99, "ma_60": 97, "rsi_14": 25, "momentum_20": 0},
            {"date": "2026-04-03", "close": 103, "ma_5": 101, "ma_20": 100, "ma_60": 98, "rsi_14": 50, "momentum_20": 0},
            {"date": "2026-04-04", "close": 107, "ma_5": 99, "ma_20": 100, "ma_60": 98, "rsi_14": 75, "momentum_20": 0},
            {"date": "2026-04-05", "close": 110, "ma_5": 98, "ma_20": 100, "ma_60": 98, "rsi_14": 50, "momentum_20": 0},
        ]
    )
    second_indicator = first_indicator.assign(close=[200, 198, 202, 205, 210])
    second_inputs = LoadedBacktestInputs(
        symbol="000660",
        indicator=LoadedDataset("daily_prices_indicators", "000660_indicators.csv", second_indicator),
        investor=LoadedDataset("investor_daily", "000660_investor.csv", None),
        price=LoadedDataset("daily_prices", "000660_prices.csv", second_indicator[["date", "close"]].copy()),
        golden_cross_signal=LoadedDataset("golden_cross_signals", "000660_signals.csv", None),
    )

    result = streamlit_backtest_module._execute_backtests(
        [
            SimpleNamespace(symbol="005930", symbol_name="삼성전자"),
            SimpleNamespace(symbol="000660", symbol_name="SK하이닉스"),
        ],
        ["rsi"],
        {
            "005930": _loaded_inputs(indicator=first_indicator, price=first_indicator[["date", "close"]].copy()),
            "000660": second_inputs,
        },
    )

    portfolio_summary = result["portfolio_summary_frame"].iloc[0]
    portfolio_constituents = result["portfolio_constituent_frame"]
    assert portfolio_summary["strategy_id"] == "rsi"
    assert portfolio_summary["included_symbol_count"] == 2
    assert set(portfolio_constituents["symbol"]) == {"005930", "000660"}
    assert portfolio_constituents["weight_pct"].sum() == pytest.approx(100.0)
    assert not result["portfolio_equity_frame"].empty
    assert result["portfolio_notices"] == ()


def test_portfolio_panel_renders_assumptions_curve_and_constituent_table(monkeypatch: pytest.MonkeyPatch) -> None:
    daily_equity_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "equity": 1_000_000, "symbol": "A", "symbol_name": "종목 A", "strategy_id": "rsi", "strategy_name": "RSI"},
            {"date": "2026-04-02", "equity": 1_100_000, "symbol": "A", "symbol_name": "종목 A", "strategy_id": "rsi", "strategy_name": "RSI"},
            {"date": "2026-04-01", "equity": 1_000_000, "symbol": "B", "symbol_name": "종목 B", "strategy_id": "rsi", "strategy_name": "RSI"},
            {"date": "2026-04-02", "equity": 900_000, "symbol": "B", "symbol_name": "종목 B", "strategy_id": "rsi", "strategy_name": "RSI"},
        ]
    )
    portfolio = streamlit_backtest_module.build_equal_weight_portfolios(
        daily_equity_frame,
        selected_symbols=["A", "B"],
    )
    fake_st = _FakeStreamlit()
    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)

    streamlit_backtest_module._render_portfolio_aggregation_panel(
        DashboardDataService(),
        {
            "portfolio_equity_frame": portfolio.equity_frame,
            "portfolio_summary_frame": portfolio.summary_frame,
            "portfolio_constituent_frame": portfolio.constituent_frame,
            "portfolio_notices": portfolio.notices,
        },
    )

    assert "포트폴리오 집계 대상 전략" in fake_st.selectbox_labels
    assert any("동일 비중 · 리밸런싱 없음 · 공통 거래일" in caption for caption in fake_st.caption_calls)
    assert any(label == "포트폴리오 수익률" for label, _ in fake_st.metric_calls)
    assert len(fake_st.altair_chart_calls) == 1
    assert fake_st.dataframe_calls == 1


def test_portfolio_panel_shows_exclusion_reasons_when_common_period_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    daily_equity_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "equity": 1_000_000, "symbol": "A", "symbol_name": "종목 A", "strategy_id": "rsi", "strategy_name": "RSI"},
            {"date": "2026-04-02", "equity": 1_100_000, "symbol": "A", "symbol_name": "종목 A", "strategy_id": "rsi", "strategy_name": "RSI"},
            {"date": "2026-04-03", "equity": 1_000_000, "symbol": "B", "symbol_name": "종목 B", "strategy_id": "rsi", "strategy_name": "RSI"},
            {"date": "2026-04-04", "equity": 1_100_000, "symbol": "B", "symbol_name": "종목 B", "strategy_id": "rsi", "strategy_name": "RSI"},
        ]
    )
    portfolio = streamlit_backtest_module.build_equal_weight_portfolios(
        daily_equity_frame,
        selected_symbols=["A", "B"],
    )
    fake_st = _FakeStreamlit()
    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)

    streamlit_backtest_module._render_portfolio_aggregation_panel(
        DashboardDataService(),
        {
            "portfolio_equity_frame": portfolio.equity_frame,
            "portfolio_summary_frame": portfolio.summary_frame,
            "portfolio_constituent_frame": portfolio.constituent_frame,
            "portfolio_notices": portfolio.notices,
        },
    )

    assert any("공통 거래일이 2일 미만" in message for message in fake_st.info_messages)
    assert any("제외 또는 미계산 사유" in body for body in fake_st.markdown_calls)
    assert fake_st.dataframe_calls == 1


def test_parameter_panel_explains_defaults_and_rejects_reversed_golden_cross(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_st = _FakeStreamlit(
        number_input_values={
            "backtest_parameter_golden-cross_short_window": 20,
            "backtest_parameter_golden-cross_long_window": 10,
        }
    )
    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)

    settings, errors = streamlit_backtest_module._render_backtest_parameter_panel(
        ["golden-cross", "trend-filter"],
        {"golden-cross": "Golden Cross", "trend-filter": "Trend Filter"},
    )

    assert settings["trend-filter"] == {}
    assert "단기 이동평균 기간" in fake_st.number_input_labels
    assert "장기 이동평균 기간" in fake_st.number_input_labels
    assert any("단기 이동평균 기간은 장기 이동평균 기간보다 짧아야" in error for error in errors)
    assert any("조절 가능한 실험 설정이 없습니다" in message for message in fake_st.info_messages)


def test_reset_backtest_parameter_settings_restores_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_st = _FakeStreamlit()
    fake_st.session_state["backtest_parameter_rsi_buy_threshold"] = 40
    fake_st.session_state["backtest_parameter_rsi_sell_threshold"] = 60
    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)

    streamlit_backtest_module._reset_backtest_parameter_settings(["rsi", "trend-filter"])

    assert fake_st.session_state["backtest_parameter_rsi_buy_threshold"] == 30
    assert fake_st.session_state["backtest_parameter_rsi_sell_threshold"] == 70
    assert fake_st.session_state[streamlit_backtest_module.BACKTEST_PARAMETERS_KEY] == {
        "rsi": {"buy_threshold": 30, "sell_threshold": 70},
        "trend-filter": {},
    }


def test_combination_panel_uses_and_by_default_and_exposes_neutral_weight_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_st = _FakeStreamlit(
        selectbox_values={streamlit_backtest_module.BACKTEST_COMBINATION_MODE_KEY: "weighted"},
        number_input_values={
            "backtest_combination_weight_rsi": 1.5,
            "backtest_combination_weight_momentum": 0.5,
        },
    )
    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)

    weighted_settings, errors = streamlit_backtest_module._render_backtest_combination_panel(
        ["rsi", "momentum"],
        {"rsi": "RSI", "momentum": "Momentum"},
    )

    assert errors == ()
    assert weighted_settings is not None
    assert weighted_settings.mode == "weighted"
    assert dict(weighted_settings.weights) == {"rsi": 1.5, "momentum": 0.5}
    assert fake_st.number_input_labels[-2:] == ["RSI 가중치", "Momentum 가중치"]
    assert any("성과 예측이 아닌 중립 비교 기준" in caption for caption in fake_st.caption_calls)


def test_combination_summary_is_restored_from_persisted_metadata() -> None:
    summary = streamlit_backtest_module._combination_summary_from_row(
        pd.Series(
            {
                "combination_settings_json": (
                    '{"component_strategy_ids": ["rsi", "momentum"], "mode": "weighted", '
                    '"weights": {"momentum": 0.5, "rsi": 1.5}}'
                )
            }
        )
    )

    assert summary == "가중치: 매수는 +, 매도는 -로 합산하며 0점은 관망 · momentum 0.5 · rsi 1.5"


class _FakeHistoryStorage:
    def __init__(self, frames: dict[tuple[str, str], pd.DataFrame]) -> None:
        self.frames = frames
        self.root_dir = Path("/virtual/history")

    def load(self, dataset: str, filename: str) -> pd.DataFrame:
        try:
            return self.frames[(dataset, filename)].copy()
        except KeyError as error:
            raise FileNotFoundError(filename) from error


def _history_preview(dataset: str, filename: str, *, created_at: datetime) -> DatasetPreview:
    return DatasetPreview(
        name=dataset,
        display_name=dataset,
        path=Path("/virtual/history") / dataset / filename,
        row_count=1,
        columns=[],
        summary="",
        purpose="",
        first_look="",
        symbol="005930",
        symbol_name="삼성전자",
        recommended_columns=[],
        created_at=created_at,
    )


def test_saved_backtest_history_loads_same_summary_trades_and_daily_equity(monkeypatch: pytest.MonkeyPatch) -> None:
    older_run_id = "005930_golden-cross_20260720T010203Z"
    latest_run_id = "005930_golden-cross_20260721T020304Z"
    summaries_filename = "005930_backtest_summaries.csv"
    trades_filename = f"{latest_run_id}_backtest_trades.csv"
    signal_filename = "005930_signal.csv"
    summary_frame = pd.DataFrame(
        [
            {
                "run_id": older_run_id,
                "run_group_id": "backtest_group_20260720T010203Z",
                "symbol": "005930",
                "strategy_id": "golden-cross",
                "strategy_name": "Golden Cross",
                "total_return_pct": 3.0,
                "trade_count": 1,
                "win_rate_pct": 100.0,
                "signal_source_dataset": "golden_cross_signals",
                "signal_source_filename": signal_filename,
            },
            {
                "run_id": latest_run_id,
                "run_group_id": "backtest_group_20260721T020304Z",
                "symbol": "005930",
                "strategy_id": "golden-cross",
                "strategy_name": "Golden Cross",
                "total_return_pct": 5.9,
                "trade_count": 1,
                "win_rate_pct": 100.0,
                "signal_source_dataset": "golden_cross_signals",
                "signal_source_filename": signal_filename,
            },
        ]
    )
    trade_frame = pd.DataFrame(
        [
            {
                "run_id": latest_run_id,
                "symbol": "005930",
                "strategy_id": "golden-cross",
                "strategy_name": "Golden Cross",
                "entry_signal_date": "2026-04-02",
                "entry_date": "2026-04-03",
                "entry_price": 102.0,
                "exit_signal_date": "2026-04-04",
                "exit_date": "2026-04-05",
                "exit_price": 108.0,
                "return_pct": 5.8823529412,
                "holding_days": 2,
                "exit_reason": "sell_signal",
            }
        ]
    )
    signal_frame = pd.DataFrame(
        [
            {"date": "2026-04-01", "close": 100, "signal": "hold"},
            {"date": "2026-04-02", "close": 101, "signal": "buy"},
            {"date": "2026-04-03", "close": 102, "signal": "hold"},
            {"date": "2026-04-04", "close": 106, "signal": "sell"},
            {"date": "2026-04-05", "close": 108, "signal": "hold"},
        ]
    )
    storage = _FakeHistoryStorage(
        {
            ("backtest_summaries", summaries_filename): summary_frame,
            ("backtest_trades", trades_filename): trade_frame,
            ("golden_cross_signals", signal_filename): signal_frame,
        }
    )
    service = DashboardDataService(dataset_storage=storage)
    previews = {
        "backtest_summaries": [_history_preview("backtest_summaries", summaries_filename, created_at=datetime(2026, 7, 21, 2, 3, 4, tzinfo=UTC))],
        "backtest_trades": [_history_preview("backtest_trades", trades_filename, created_at=datetime(2026, 7, 21, 2, 3, 4, tzinfo=UTC))],
    }
    monkeypatch.setattr(service, "list_backtest_history_previews", lambda dataset: previews[dataset])

    entries, messages = streamlit_backtest_module._load_backtest_history_entries(service)
    assert messages == ()
    assert [entry["run_id"] for entry in entries] == [latest_run_id, older_run_id]
    assert [entry["run_id"] for entry in streamlit_backtest_module._filter_backtest_history_entries(entries, ["005930"], ["golden-cross"])] == [
        latest_run_id,
        older_run_id,
    ]
    assert streamlit_backtest_module._filter_backtest_history_entries(entries, ["000660"], []) == []

    bundle, load_messages = streamlit_backtest_module._load_backtest_history_result(service, entries[0])
    assert load_messages == ()
    assert bundle is not None
    assert bundle["summary_frame"].iloc[0]["total_return_pct"] == 5.9
    assert bundle["trade_frame"].iloc[0]["entry_date"] == "2026-04-03"
    assert bundle["daily_equity_frame"]["date"].tolist() == list(pd.to_datetime(signal_frame["date"]))
    assert bundle["daily_equity_frame"].iloc[-1]["equity"] == pytest.approx(1_058_823.529412)


def test_selecting_saved_backtest_history_does_not_run_backtest(monkeypatch: pytest.MonkeyPatch) -> None:
    run_id = "005930_golden-cross_20260721T020304Z"
    summary_filename = f"{run_id}_backtest_summary.csv"
    trade_filename = f"{run_id}_backtest_trades.csv"
    signal_filename = "005930_signal.csv"
    summary_frame = pd.DataFrame(
        [
            {
                "run_id": run_id,
                "symbol": "005930",
                "strategy_id": "golden-cross",
                "strategy_name": "Golden Cross",
                "total_return_pct": 5.9,
                "trade_count": 1,
                "win_rate_pct": 100.0,
                "signal_source_dataset": "golden_cross_signals",
                "signal_source_filename": signal_filename,
            }
        ]
    )
    storage = _FakeHistoryStorage(
        {
            ("backtest_summaries", summary_filename): summary_frame,
            ("backtest_trades", trade_filename): pd.DataFrame(),
            ("golden_cross_signals", signal_filename): pd.DataFrame(
                [
                    {"date": "2026-04-01", "close": 100, "signal": "hold"},
                    {"date": "2026-04-02", "close": 101, "signal": "hold"},
                ]
            ),
        }
    )
    service = DashboardDataService(dataset_storage=storage)
    preview_map = {
        "backtest_summaries": [_history_preview("backtest_summaries", summary_filename, created_at=datetime(2026, 7, 21, 2, 3, 4, tzinfo=UTC))],
        "backtest_trades": [_history_preview("backtest_trades", trade_filename, created_at=datetime(2026, 7, 21, 2, 3, 4, tzinfo=UTC))],
    }
    monkeypatch.setattr(service, "list_backtest_history_previews", lambda dataset: preview_map[dataset])
    entries, _ = streamlit_backtest_module._load_backtest_history_entries(service)
    fake_st = _FakeStreamlit(
        multiselect_queue=[["005930"], ["golden-cross"]],
        selectbox_values={streamlit_backtest_module.BACKTEST_HISTORY_SELECTION_KEY: entries[0]["entry_id"]},
    )
    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)
    monkeypatch.setattr(
        streamlit_backtest_module,
        "_load_backtest_inputs",
        lambda service, symbol: _loaded_inputs(indicator=None, investor=None),
    )
    monkeypatch.setattr(
        streamlit_backtest_module,
        "_execute_backtests",
        lambda *args, **kwargs: pytest.fail("저장 이력 선택은 백테스트를 실행하면 안 됩니다."),
    )

    streamlit_backtest_module.render_backtest_tab(
        SimpleNamespace(raw_previews=[], processed_previews=[]),
        service,
        symbol_lookup=SimpleNamespace(list_entries=lambda: [SymbolEntry(symbol="005930", symbol_name="삼성전자")]),
    )

    assert fake_st.selectbox_labels == ["비교용 프리셋", "확인할 저장 이력"]
    assert any("선택한 저장 이력 결과" in body for body in fake_st.markdown_calls)
    assert fake_st.session_state.get(BACKTEST_RESULTS_KEY) is None



def test_streamlit_dashboard_main_routes_backtest_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_st = SimpleNamespace(
        session_state=_FakeSessionState(selected_tab="백테스트", action_message=None, action_message_type="info"),
        set_page_config=lambda **kwargs: None,
    )
    captured: dict[str, object] = {}
    settings = SimpleNamespace()
    snapshot = SimpleNamespace()

    monkeypatch.setattr(streamlit_dashboard_module, "st", fake_st)
    monkeypatch.setattr(streamlit_dashboard_module, "_apply_custom_style", lambda: None)
    monkeypatch.setattr(streamlit_dashboard_module, "_render_sidebar", lambda *args, **kwargs: None)
    monkeypatch.setattr(streamlit_dashboard_module, "_render_header", lambda *args, **kwargs: None)
    monkeypatch.setattr(streamlit_dashboard_module, "_render_action_feedback", lambda: None)
    monkeypatch.setattr(streamlit_dashboard_module, "_load_optional_schedule_status", lambda: None)
    monkeypatch.setattr(streamlit_dashboard_module, "_read_preview_frame", lambda service, preview: None)
    monkeypatch.setattr(streamlit_dashboard_module, "_load_indicator_frame_for_symbol", lambda service, symbol: None)
    monkeypatch.setattr(streamlit_dashboard_module, "SymbolLookup", lambda: "lookup")
    monkeypatch.setattr(
        streamlit_dashboard_module.AppSettings,
        "from_file",
        classmethod(lambda cls: settings),
    )

    class _FakeService:
        def __init__(self, *, settings):
            captured["settings"] = settings

        def build_snapshot(self):
            return snapshot

        def load_test_report(self):
            return None

    monkeypatch.setattr(streamlit_dashboard_module, "DashboardDataService", _FakeService)
    monkeypatch.setattr(
        streamlit_dashboard_module,
        "_render_backtest_tab",
        lambda passed_snapshot, service, *, symbol_lookup: captured.update(
            {"snapshot": passed_snapshot, "service": service, "symbol_lookup": symbol_lookup}
        ),
    )

    streamlit_dashboard_module.main()

    assert captured["settings"] is settings
    assert captured["snapshot"] is snapshot
    assert captured["symbol_lookup"] == "lookup"


@pytest.mark.parametrize("case", ["stale", "extra", "close"])
def test_saved_signal_alignment_failure_clears_previous_result(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    indicator = pd.DataFrame({
        "date": ["2026-04-01", "2026-04-02", "2026-04-03"],
        "close": [100.0, 101.0, 102.0], "ma_5": [98.0, 100.0, 101.0], "ma_20": [99.0, 99.0, 100.0],
    })
    saved = indicator.loc[:, ["date", "close"]].assign(signal=["buy", "hold", "sell"])
    if case == "stale":
        saved = saved.iloc[:2].copy()
    elif case == "extra":
        saved = pd.concat([saved, pd.DataFrame({"date": ["2026-04-04"], "close": [110.0], "signal": ["hold"]})], ignore_index=True)
    else:
        saved.loc[1, "close"] = 999.0
    fake_st = _FakeStreamlit()
    fake_st.session_state[BACKTEST_RESULTS_KEY] = {"previous_result": True}
    monkeypatch.setattr(streamlit_backtest_module, "st", fake_st)
    monkeypatch.setattr(
        streamlit_backtest_module.DEFAULT_BACKTEST_RUNNER, "run",
        lambda *args, **kwargs: pytest.fail("불일치 신호는 runner에 전달하면 안 됩니다."),
    )
    streamlit_backtest_module._run_backtest_action(
        selected_items=[streamlit_backtest_module.ResolvedSymbol("005930", "005930", "삼성전자")],
        selected_strategy_ids=["golden-cross"],
        loaded_inputs={"005930": _loaded_inputs(indicator=indicator, golden_signal=saved)},
        strategy_parameters={}, combination_settings=None,
    )
    assert BACKTEST_RESULTS_KEY not in fake_st.session_state
    assert fake_st.session_state["action_message_type"] == "error"
    assert "golden_cross_signals" in fake_st.session_state["action_message"]
    assert "daily_prices_indicators" in fake_st.session_state["action_message"]
    reasons = fake_st.session_state[streamlit_backtest_module.BACKTEST_BLOCKED_REASONS_KEY]
    assert len(reasons) == 1
    assert ("close mismatch" if case == "close" else "trading dates") in reasons[0]


@pytest.mark.parametrize(("kind", "custom", "uses_saved"), [
    ("valid", False, True), ("malformed", False, False),
    ("absent", False, False), ("valid", True, False),
])
def test_signal_provenance_matches_actual_adapter_selection(kind: str, custom: bool, uses_saved: bool) -> None:
    saved = None if kind == "absent" else pd.DataFrame({"unrelated": [1]})
    if kind == "valid":
        saved = pd.DataFrame({"date": ["2026-04-01"], "close": [100.0], "signal": ["hold"]})
    inputs = _loaded_inputs(golden_signal=saved)
    parameters = {"short_window": 3.0, "long_window": 7.0} if custom else streamlit_backtest_module.default_backtest_parameters("golden-cross")
    sources = streamlit_backtest_module._build_input_sources_for_strategy("golden-cross", inputs, parameters)
    assert sources.signal_source_dataset == ("golden_cross_signals" if uses_saved else None)
    assert sources.signal_source_filename == (inputs.golden_cross_signal.filename if uses_saved else None)
