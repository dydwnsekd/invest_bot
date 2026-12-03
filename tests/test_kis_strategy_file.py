from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

from invest_bot.backtest import DEFAULT_BACKTEST_RUNNER, build_strategy_signal_rows
from invest_bot.backtest.kis_strategy import KisStrategyError, load_kis_strategy
from invest_bot.backtest.strategy_registry import DAILY_PRICES_INDICATORS
from invest_bot.jobs.run_kis_backtest import main, run_kis_backtest


@pytest.fixture
def document():
    return {
        "version": "1.0",
        "metadata": {"name": "Synthetic SMA", "tags": ["test"]},
        "strategy": {
            "id": "sma_crossover", "category": "trend",
            "params": {
                "fast_period": {"default": 2, "min": 2, "max": 50, "type": "int"},
                "slow_period": {"default": 3, "min": 3, "max": 200, "type": "int"},
            },
            "indicators": [
                {"id": "sma", "alias": "fast", "params": {"period": "$fast_period"}},
                {"id": "sma", "alias": "slow", "params": {"period": "$slow_period"}},
            ],
            "entry": {"logic": "AND", "conditions": [
                {"indicator": "fast", "operator": "cross_above", "compare_to": "slow"},
            ]},
            "exit": {"logic": "OR", "conditions": [
                {"indicator": "fast", "operator": "cross_below", "compare_to": "slow"},
            ]},
        },
        "risk": {
            "stop_loss": {"enabled": False},
            "take_profit": {"enabled": False},
            "trailing_stop": {"enabled": False},
        },
    }


@pytest.fixture
def prices():
    return pd.DataFrame({
        "date": pd.date_range("2026-01-01", periods=9).strftime("%Y-%m-%d"),
        "close": [3, 2, 1, 4, 5, 0.5, 0.1, 6, 7],
    })


def write_strategy(tmp_path, document):
    path = tmp_path / "synthetic.kis.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    return path


def test_conversion_matches_existing_adapter_signals_and_next_close_trades(tmp_path, document, prices):
    path = write_strategy(tmp_path, document)
    converted = load_kis_strategy(path)
    assert converted.strategy_id == "golden-cross"
    assert dict(converted.parameters) == {"short_window": 2.0, "long_window": 3.0}
    reference = prices.copy()
    for period in (2, 3, 5, 20):
        reference[f"ma_{period}"] = reference.close.rolling(period, min_periods=period).mean()
    expected = build_strategy_signal_rows(
        "golden-cross", {DAILY_PRICES_INDICATORS: reference}, parameters=converted.parameters,
    )
    actual = converted.build_signal_rows(prices)
    pd.testing.assert_frame_equal(actual, expected)
    assert actual.signal.tolist() == ["hold", "hold", "hold", "buy", "hold", "sell", "hold", "buy", "hold"]
    result = DEFAULT_BACKTEST_RUNNER.run("005930", actual)
    baseline = DEFAULT_BACKTEST_RUNNER.run("005930", expected)
    pd.testing.assert_frame_equal(result.trades, baseline.trades)
    pd.testing.assert_frame_equal(result.summary, baseline.summary)
    assert result.trades.iloc[0].entry_date == pd.Timestamp("2026-01-05")
    assert result.trades.iloc[0].exit_date == pd.Timestamp("2026-01-07")
    assert converted.provenance()["source_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert converted.provenance()["conversion_version"] == 1


def test_default_periods_and_literal_periods_supported_without_saved_signals(tmp_path, document, prices):
    document["strategy"].pop("params")
    for item, period in zip(document["strategy"]["indicators"], (5, 20)):
        item["params"]["period"] = period
    converted = load_kis_strategy(write_strategy(tmp_path, document))
    assert dict(converted.parameters) == {"short_window": 5.0, "long_window": 20.0}
    rows = converted.build_signal_rows(prices)
    assert set(rows.signal) == {"hold"}  # full-window warmup, no invented values


def test_recomputes_moving_averages_from_sorted_closes_without_mutating_input(tmp_path, document, prices):
    converted = load_kis_strategy(write_strategy(tmp_path, document))
    original = prices.assign(ma_2=-999, ma_3=999).iloc[::-1].copy()
    untouched = original.copy(deep=True)
    pd.testing.assert_frame_equal(converted.build_signal_rows(original), converted.build_signal_rows(prices))
    pd.testing.assert_frame_equal(original, untouched)


@pytest.mark.parametrize("change", [
    {"version": "2.0"}, {"version": 1.0}, {"app_key": "synthetic-private-value"},
    {"strategy.id": "rsi"}, {"strategy.category": "momentum"},
    {"strategy.code": "synthetic-private-value"}, {"strategy.candlesticks": []},
    {"metadata.secret": "synthetic-private-value"},
    {"strategy.indicators.0.id": "ema"}, {"strategy.indicators.0.alias": "slow"},
    {"strategy.indicators.0.output": "histogram"},
    {"strategy.indicators.0.params.source": "open"},
    {"strategy.indicators.0.params.period": "$undefined"},
    {"strategy.indicators.0.params.period": True},
    {"strategy.indicators.0.params.period": 2.5},
    {"strategy.indicators.0.params.period": 31},
    {"strategy.params.fast_period.type": "float"},
    {"strategy.params.fast_period.default": 60},
    {"strategy.params.slow_period.default": 2},
    {"strategy.entry.logic": "XOR"},
    {"strategy.entry.conditions.0.operator": "greater_than"},
    {"strategy.entry.conditions.0.indicator": "slow"},
    {"strategy.entry.conditions.0.compare_to": 1},
    {"strategy.entry.conditions.0.compare_scalar": 0.9},
    {"strategy.exit.conditions": []},
    {"risk.stop_loss.enabled": True}, {"risk.take_profit.enabled": True},
    {"risk.trailing_stop.enabled": True}, {"risk.max_position_size": 0.5},
    {"risk.stop_loss.enabled": "false"}, {"risk.stop_loss.percent": 5},
])
def test_unsupported_or_ambiguous_settings_fail_without_echoing_values(tmp_path, document, change):
    altered = deepcopy(document)
    for dotted, value in change.items():
        parts = dotted.split(".")
        target = altered
        for part in parts[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        target[parts[-1]] = value
    with pytest.raises(KisStrategyError) as caught:
        load_kis_strategy(write_strategy(tmp_path, altered))
    assert "synthetic-private-value" not in str(caught.value)


@pytest.mark.parametrize("text", [
    "", "[]", "version: '1.0'\nversion: '1.0'", "app_key: synthetic-private-value",
    "!!python/object/apply:os.system ['touch SHOULD_NOT_EXIST']",
    "x: &anchor [1]\ny: *anchor", "x: {nested: [", "---\n{}\n---\n{}",
    "x: " + "[" * 25 + "0" + "]" * 25, "x: " + "a" * 65536,
])
def test_malformed_unsafe_or_unbounded_yaml_rejected(tmp_path, text):
    path = tmp_path / "private.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(KisStrategyError) as caught:
        load_kis_strategy(path)
    assert "synthetic-private-value" not in str(caught.value)
    assert not (tmp_path / "SHOULD_NOT_EXIST").exists()


@pytest.mark.parametrize("mutation", ["duplicate", "invalid_date", "zero", "nan", "inf", "boolean", "empty", "missing"])
def test_price_data_is_not_silently_dropped_or_deduplicated(tmp_path, document, prices, mutation):
    if mutation == "duplicate":
        prices.loc[1, "date"] = prices.loc[0, "date"]
    elif mutation == "invalid_date":
        prices.loc[0, "date"] = "not-a-date"
    elif mutation in {"zero", "nan", "inf", "boolean"}:
        prices["close"] = prices["close"].astype(object)
        prices.loc[0, "close"] = {"zero": 0, "nan": float("nan"), "inf": float("inf"), "boolean": True}[mutation]
    elif mutation == "empty":
        prices = prices.iloc[:0]
    else:
        prices = prices.drop(columns="close")
    converted = load_kis_strategy(write_strategy(tmp_path, document))
    with pytest.raises(ValueError):
        converted.build_signal_rows(prices)


def test_cli_validation_does_not_read_prices_or_create_outputs(tmp_path, document, monkeypatch, capsys):
    path = write_strategy(tmp_path, document)
    monkeypatch.setattr("sys.argv", ["run_kis_backtest", str(path)])
    main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "validate"
    assert payload["parameters"] == {"short_window": 2.0, "long_window": 3.0}
    assert sorted(p.name for p in tmp_path.iterdir()) == [path.name]


def test_offline_job_exports_traceable_results_and_refuses_overwrite(tmp_path, document, prices):
    path = write_strategy(tmp_path, document)
    csv = tmp_path / "prices.csv"
    prices.to_csv(csv, index=False)
    output = tmp_path / "results"
    payload = run_kis_backtest(path, prices_csv=csv, symbol="005930", output_dir=output)
    assert payload["mode"] == "backtest"
    assert payload["prices_sha256"] == sha256(csv.read_bytes()).hexdigest()
    assert payload["parameters"] == {"short_window": 2.0, "long_window": 3.0}
    assert payload["source_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert payload["assumptions"]["execution"] == "next_close"
    assert payload["assumptions"]["cross_equality"] == "strict"
    assert sorted(p.name for p in output.iterdir()) == ["manifest.json", "signals.csv", "summary.csv", "trades.csv"]
    assert json.loads((output / "manifest.json").read_text()) == payload
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    with pytest.raises(FileExistsError):
        run_kis_backtest(path, prices_csv=csv, symbol="005930", output_dir=output)
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}


def test_invalid_strategy_is_rejected_before_any_price_read(tmp_path, document, monkeypatch):
    document["risk"]["stop_loss"]["enabled"] = True
    path = write_strategy(tmp_path, document)
    with pytest.raises(KisStrategyError):
        run_kis_backtest(path, prices_csv=tmp_path / "absent.csv", symbol="005930", output_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_cli_rejection_explains_supported_boundary_without_private_text(tmp_path, document, monkeypatch, capsys):
    document["strategy"]["entry"]["conditions"][0]["operator"] = "synthetic-private-value"
    path = write_strategy(tmp_path, document)
    monkeypatch.setattr("sys.argv", ["run_kis_backtest", str(path)])
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 2
    output = capsys.readouterr()
    assert "strategy.entry" in output.err
    assert "synthetic-private-value" not in output.err + output.out


def test_metadata_is_never_copied_to_conversion_or_result_bundle(tmp_path, document, prices):
    document["metadata"]["description"] = "synthetic-private-value"
    path = write_strategy(tmp_path, document)
    assert "synthetic-private-value" not in json.dumps(run_kis_backtest(path))
    csv = tmp_path / "prices.csv"
    prices.to_csv(csv, index=False)
    output = tmp_path / "result"
    run_kis_backtest(path, prices_csv=csv, symbol="005930", output_dir=output)
    assert all(b"synthetic-private-value" not in file.read_bytes() for file in output.iterdir())


def test_equality_between_averages_does_not_count_as_a_strict_crossover(tmp_path, document):
    converted = load_kis_strategy(write_strategy(tmp_path, document))
    prices = pd.DataFrame({"date": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"],
                           "close": [1, 1, 1, 3]})
    assert converted.build_signal_rows(prices).signal.tolist() == ["hold"] * 4


@pytest.mark.parametrize("field", ["version", "metadata", "strategy"])
def test_missing_root_fields_do_not_get_silent_defaults(tmp_path, document, field):
    document.pop(field)
    with pytest.raises(KisStrategyError):
        load_kis_strategy(write_strategy(tmp_path, document))


def test_extra_condition_and_unused_parameter_are_not_ignored(tmp_path, document):
    document["strategy"]["entry"]["conditions"] *= 2
    with pytest.raises(KisStrategyError):
        load_kis_strategy(write_strategy(tmp_path, document))
    document["strategy"]["entry"]["conditions"].pop()
    document["strategy"]["indicators"][0]["params"]["period"] = 2
    with pytest.raises(KisStrategyError, match="unused"):
        load_kis_strategy(write_strategy(tmp_path, document))


@pytest.mark.parametrize("arguments", [{"symbol": "005930"}, {"prices_csv": Path("absent")},
    {"prices_csv": Path("absent"), "symbol": "bad", "output_dir": Path("absent")},
])
def test_incomplete_or_invalid_execution_options_rejected(tmp_path, document, arguments):
    with pytest.raises(ValueError):
        run_kis_backtest(write_strategy(tmp_path, document), **arguments)


def test_committed_example_is_supported():
    path = Path(__file__).resolve().parents[1] / "config/strategies/golden_cross.kis.yaml"
    converted = load_kis_strategy(path)
    assert dict(converted.parameters) == {"short_window": 5.0, "long_window": 20.0}
