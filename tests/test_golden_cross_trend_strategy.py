from importlib import import_module
from math import inf, nan

import pandas as pd
import pytest

from invest_bot.backtest import (
    BacktestDataReadinessError, build_strategy_signal_rows,
    default_backtest_parameters, resolve_backtest_parameters,
)
from invest_bot.backtest.adapters import GOLDEN_CROSS_SIGNALS
from invest_bot.backtest.strategy_registry import DAILY_PRICES_INDICATORS
from invest_bot.strategy import GoldenCrossStrategy, Signal, TrendFilterStrategy

STRATEGY_ID = "golden-cross-trend"
CUSTOM = {"short_window": 2, "long_window": 3, "trend_window": 8}


def strategy(**kwargs):
    return import_module("invest_bot.strategy").GoldenCrossTrendStrategy(**kwargs)


def cross(signal="buy", **changes):
    values = dict(prev_ma_5=1, prev_ma_20=2, ma_5=3, ma_20=2,
                  close=8, ma_60=7, prev_close=9)
    if signal == "sell":
        values.update(prev_ma_5=3, prev_ma_20=2, ma_5=1, ma_20=2)
    values.update(changes)
    return values


def prices(values=None):
    if values is None:
        values = [100]*8 + [3, 2, 1, 4, 5, .5, .1, 6, 7, 2, 1, 8, 9, 1, .5, 9, 10]
    return pd.DataFrame({"date": pd.date_range("2026-01-01", periods=len(values)), "close": values})


def build(frame, parameters=None, **datasets):
    return build_strategy_signal_rows(STRATEGY_ID, {DAILY_PRICES_INDICATORS: frame, **datasets}, parameters=parameters)


def test_buy_adds_only_trend_test_and_reuses_existing_cross(monkeypatch):
    calls = []
    original = GoldenCrossStrategy.evaluate
    def evaluate(self, values):
        calls.append(values)
        return original(self, values)
    monkeypatch.setattr(GoldenCrossStrategy, "evaluate", evaluate)
    result = strategy().evaluate(cross())
    assert result.signal is Signal.BUY and len(calls) == 1
    assert "crossed above" in result.reason and "ma_60" in result.reason
    assert TrendFilterStrategy().evaluate(cross()).signal is Signal.HOLD  # price fell
    assert result.indicators["close"] == 8 and result.indicators["ma_60"] == 7


@pytest.mark.parametrize("value", [7, 6])
def test_buy_requires_close_strictly_above_trend(value):
    assert strategy().evaluate(cross(close=value)).signal is Signal.HOLD


@pytest.mark.parametrize("field,value", [("prev_ma_5", 2), ("ma_5", 2)])
def test_equal_cross_values_are_hold(field, value):
    assert strategy().evaluate(cross(**{field: value})).signal is Signal.HOLD
    assert strategy().evaluate(cross("sell", **{field: value})).signal is Signal.HOLD


@pytest.mark.parametrize("field", ["prev_ma_5", "prev_ma_20", "ma_5", "ma_20"])
@pytest.mark.parametrize("value", [nan, inf, -inf, None, "bad"])
def test_nonfinite_or_missing_cross_inputs_never_emit_signals(field, value):
    for direction in ("buy", "sell"):
        assert strategy().evaluate(cross(direction, **{field: value})).signal is Signal.HOLD


@pytest.mark.parametrize("field", ["close", "ma_60"])
@pytest.mark.parametrize("value", [nan, inf, -inf, None, 0, -1, "bad"])
def test_invalid_buy_price_or_trend_blocks_only_buy(field, value):
    assert strategy().evaluate(cross(**{field: value})).signal is Signal.HOLD
    assert strategy().evaluate(cross("sell", **{field: value})).signal is Signal.SELL


def test_missing_trend_and_price_do_not_block_dead_cross():
    snapshot = cross("sell")
    for key in ("close", "ma_60", "prev_close"):
        snapshot.pop(key)
    assert strategy().evaluate(snapshot).signal is Signal.SELL
    bullish = cross("sell", close=8, ma_60=7, prev_close=6)
    assert TrendFilterStrategy().evaluate(bullish).signal is Signal.BUY
    assert strategy().evaluate(bullish).signal is Signal.SELL


def test_custom_columns_and_sorted_frame_follow_the_same_rules():
    frame = pd.DataFrame([
        dict(date="2026-01-02", close=8, ma_2=3, ma_3=2, ma_8=7),
        dict(date="2026-01-01", close=9, ma_2=1, ma_3=2, ma_8=7),
    ])
    owner = strategy(short_column="ma_2", long_column="ma_3", trend_column="ma_8")
    assert owner.evaluate_frame(frame).signal is Signal.BUY
    assert owner.evaluate_frame(frame.iloc[:1]).signal is Signal.HOLD


def test_defaults_and_valid_integer_extremes():
    assert default_backtest_parameters(STRATEGY_ID) == dict(short_window=5, long_window=20, trend_window=60)
    assert resolve_backtest_parameters(STRATEGY_ID) == default_backtest_parameters(STRATEGY_ID)
    for values in [dict(short_window=2, long_window=3, trend_window=4),
                   dict(short_window=30, long_window=120, trend_window=250),
                   dict(short_window="5", long_window=20., trend_window="60")]:
        assert resolve_backtest_parameters(STRATEGY_ID, values) == {key:float(value) for key,value in values.items()}


@pytest.mark.parametrize("values", [
    {"short_window":1}, {"short_window":31}, {"long_window":2}, {"long_window":121},
    {"trend_window":3}, {"trend_window":251}, {"short_window":5.5}, {"long_window":20.5},
    {"trend_window":60.5}, {"short_window":20,"long_window":10}, {"short_window":5,"long_window":5},
    {"trend_window":20}, {"long_window":70,"trend_window":60}, {"trend_window":nan},
    {"trend_window":inf}, {"trend_window":None}, {"trend_window":True}, {"extra":1}, {"trend_period":60},
])
def test_invalid_parameters_are_rejected(values):
    with pytest.raises(ValueError): resolve_backtest_parameters(STRATEGY_ID, values)


def test_adapter_recomputes_smas_and_ignores_saved_indicators_and_signals():
    frame = prices()
    original = frame.copy(deep=True)
    clean = build(frame, CUSTOM)
    poisoned = frame.assign(ma_2=-inf, ma_3=inf, ma_8=-100, prev_ma_2=100, prev_ma_3=-100)
    saved = pd.DataFrame(dict(date=frame.date, close=-1, signal="buy"))
    changed = build(poisoned, CUSTOM, **{GOLDEN_CROSS_SIGNALS: saved})
    columns = ["date","close","ma_2","ma_3","ma_8","prev_ma_2","prev_ma_3","signal"]
    pd.testing.assert_frame_equal(changed[columns], clean[columns])
    pd.testing.assert_frame_equal(frame, original)
    for period in (2,3,8):
        pd.testing.assert_series_equal(clean[f"ma_{period}"], frame.close.rolling(period, min_periods=period).mean(), check_names=False)
    assert clean.strategy_id.unique().tolist() == [STRATEGY_ID]
    assert clean.strategy_name.unique().tolist() == ["Golden Cross + Trend Filter"]


def test_comparison_with_golden_uses_same_close_derived_crosses():
    frame = prices()
    baseline = frame.copy()
    for period in (2,3,5,20):
        baseline[f"ma_{period}"] = frame.close.rolling(period, min_periods=period).mean()
    golden = build_strategy_signal_rows("golden-cross", {DAILY_PRICES_INDICATORS: baseline},
                                        parameters={key:CUSTOM[key] for key in ("short_window","long_window")})
    filtered = build(frame, CUSTOM)
    expected = golden.signal.copy()
    blocked = expected.eq("buy") & ~(frame.close > filtered.ma_8)
    expected.loc[blocked] = "hold"
    assert blocked.any() and expected.eq("buy").any() and expected.eq("sell").any()
    assert filtered.signal.tolist() == expected.tolist()
    assert filtered.loc[golden.signal.eq("sell"), "signal"].eq("sell").all()


def test_warmup_is_kept_and_default_missing_trend_does_not_block_sell():
    frame = prices([3,2,1,4,5,.5,.1,6,7])
    rows = build(frame)
    assert len(rows) == len(frame) and rows.ma_60.isna().all()
    custom = build(frame, dict(short_window=2,long_window=3,trend_window=60))
    assert custom.signal.tolist() == ["hold","hold","hold","hold","hold","sell","hold","hold","hold"]
    assert custom.ma_3.iloc[:2].isna().all()


def test_future_extension_does_not_change_any_prefix_signal_or_indicator():
    frame = prices()
    whole = build(frame, CUSTOM)
    for end in (1,2,3,7,8,12,18,len(frame)-1):
        prefix = build(frame.iloc[:end], CUSTOM)
        pd.testing.assert_frame_equal(prefix, whole.iloc[:end].reset_index(drop=True))


def test_unsorted_string_prices_are_sorted_and_normalized_without_mutation():
    frame = prices().iloc[::-1].copy()
    frame["date"] = frame.date.dt.strftime("%Y-%m-%d")
    frame["close"] = frame.close.astype(str)
    before = frame.copy(deep=True)
    rows = build(frame, CUSTOM)
    assert rows.date.is_monotonic_increasing
    assert rows.close.tolist() == prices().close.tolist()
    pd.testing.assert_frame_equal(frame, before)


@pytest.mark.parametrize("second", ["2026-01-01", "2026-01-01 12:00:00"])
def test_duplicate_calendar_dates_are_rejected(second):
    frame = pd.DataFrame(dict(date=["2026-01-01",second],close=[1,2]))
    with pytest.raises(BacktestDataReadinessError, match="duplicate trading dates"):
        build(frame)


@pytest.mark.parametrize("frame", [pd.DataFrame(), pd.DataFrame(dict(date=["2026-01-01"])),
                                    pd.DataFrame(dict(close=[1]))])
def test_required_prices_cannot_be_replaced_by_saved_signals(frame):
    with pytest.raises(BacktestDataReadinessError):
        build(frame, **{GOLDEN_CROSS_SIGNALS: prices().assign(signal="buy")})


def test_missing_price_dataset_never_uses_saved_golden_signals():
    with pytest.raises(BacktestDataReadinessError):
        build_strategy_signal_rows(STRATEGY_ID, {GOLDEN_CROSS_SIGNALS: prices().assign(signal="buy")})


@pytest.mark.parametrize("value", [nan, inf, -inf, "invalid"])
def test_invalid_close_keeps_rows_but_cannot_supply_cross_or_buy_evidence(value):
    frame = prices()
    frame["close"] = frame.close.astype(object)
    frame.loc[12, "close"] = value
    rows = build(frame, CUSTOM)
    assert len(rows) == len(frame)
    assert rows.loc[12:14, "signal"].eq("hold").all()
    assert rows.loc[12:14, "ma_3"].isna().all()
