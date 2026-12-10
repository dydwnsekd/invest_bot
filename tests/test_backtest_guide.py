"""G09 contracts: preview has no execution effect; explicit apply resets settings."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import importlib
import json
from types import SimpleNamespace

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from invest_bot.backtest.parameters import default_backtest_parameters, list_backtest_parameter_definitions
from invest_bot.backtest.strategy_registry import list_backtest_strategy_specs
from invest_bot.dashboard import streamlit_backtest as app
from invest_bot.market.analysis import DailyPriceAnalyzer
from tests import golden_cross_trend_fixture as fixture
from tests.test_streamlit_backtest import _FakeStreamlit


@pytest.fixture
def guide():
    return importlib.import_module("invest_bot.dashboard.backtest_guide")


def test_catalog_is_frozen_and_resolves_real_defaults_without_sharing_mutable_settings(guide):
    assert tuple(p.preset_id for p in guide.PRESETS) == (
        "golden-single", "golden-trend-compare", "momentum-trend-and",
        "momentum-trend-or", "momentum-rsi-weighted",
    )
    registered = {spec.strategy_id for spec in list_backtest_strategy_specs()}
    for preset in guide.PRESETS:
        with pytest.raises(FrozenInstanceError):
            preset.mode = "invalid"
        settings, mode, weights = guide.resolve_preset_settings(preset)
        assert set(settings) == set(preset.strategy_ids) <= registered
        assert settings == {strategy_id: default_backtest_parameters(strategy_id) for strategy_id in preset.strategy_ids}
        assert weights == {strategy_id: 1.0 for strategy_id in preset.strategy_ids}
        assert mode == preset.mode
        settings.clear()
        assert guide.resolve_preset_settings(preset)[0]


@pytest.mark.parametrize("bad", ["strategy", "mode", "parameters"])
def test_invalid_catalog_is_rejected_before_any_setting_mutation(monkeypatch, guide, bad):
    preset = guide.get_preset("momentum-trend-and")
    invalid = preset
    if bad == "strategy":
        invalid = replace(preset, strategy_ids=("momentum", "not-registered"))
    elif bad == "mode":
        invalid = replace(preset, mode="invalid")
    else:
        original = guide.default_backtest_parameters
        monkeypatch.setattr(guide, "default_backtest_parameters", lambda strategy_id: (
            {"buy_above": float("nan"), "sell_below": -10} if strategy_id == "momentum" else original(strategy_id)))
    monkeypatch.setattr(guide, "PRESETS", (invalid,))
    state = {app.BACKTEST_SELECTED_STRATEGIES_KEY: ["rsi"], app.BACKTEST_PARAMETERS_KEY: {"rsi": {"buy_threshold": 40}},
             "backtest_parameter_rsi_buy_threshold": 40, app.BACKTEST_RESULTS_KEY: {"sentinel": "old"}}
    before = deepcopy(state)
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state))
    with pytest.raises(ValueError):
        app._apply_backtest_preset(invalid.preset_id)
    assert state == before


def test_guide_read_has_no_operational_reads_and_single_apply_cleans_only_settings(monkeypatch, guide):
    rendered = _FakeStreamlit()
    preserved = {
        app.BACKTEST_SELECTED_SYMBOLS_KEY: ["000660", "005930"],
        app.BACKTEST_COLLECTION_PERIOD_KEY: ("2025-01-02", "2025-11-01"),
        app.BACKTEST_RESULTS_KEY: {"run_id": "previous-execution"},
        app.BACKTEST_HISTORY_SELECTION_KEY: "previous-history",
    }
    rendered.session_state.update(deepcopy(preserved))
    rendered.session_state.update({app.BACKTEST_SELECTED_STRATEGIES_KEY: ["rsi", "momentum"],
                                   app.BACKTEST_COMBINATION_MODE_KEY: "weighted",
                                   app.BACKTEST_COMBINATION_WEIGHTS_KEY: {"rsi": 2.5, "momentum": 0.5},
                                   "backtest_parameter_rsi_buy_threshold": 40,
                                   "backtest_combination_weight_rsi": 2.5})
    before = deepcopy(rendered.session_state)
    monkeypatch.setattr(app, "st", rendered)
    def forbidden(*args, **kwargs):
        pytest.fail("guide read/apply must not load a service/source, run, collect or save")
    for name in ("DashboardDataService", "_load_backtest_inputs", "_execute_backtests", "collect_market_data_for_symbols", "save_backtest_batch"):
        monkeypatch.setattr(app, name, forbidden)
    app._render_backtest_guide_panel({spec.strategy_id: spec.strategy_name for spec in list_backtest_strategy_specs()})
    assert {key: rendered.session_state[key] for key in before} == before
    app._apply_backtest_preset("golden-single")
    assert {key: rendered.session_state[key] for key in preserved} == preserved
    assert rendered.session_state[app.BACKTEST_COMBINATION_MODE_KEY] == "and"
    assert rendered.session_state[app.BACKTEST_COMBINATION_WEIGHTS_KEY] == {"golden-cross": 1.0}
    assert rendered.session_state[app.BACKTEST_PARAMETERS_KEY] == {"golden-cross": default_backtest_parameters("golden-cross")}
    assert "backtest_parameter_rsi_buy_threshold" not in rendered.session_state
    assert "backtest_combination_weight_rsi" not in rendered.session_state


def test_guide_tracks_parameter_api_and_explains_fixed_indicator_periods(monkeypatch, guide):
    original = guide.default_backtest_parameters
    monkeypatch.setattr(guide, "default_backtest_parameters", lambda strategy_id: (
        {"buy_threshold": 40, "sell_threshold": 60} if strategy_id == "rsi" else original(strategy_id)))
    rsi = guide.strategy_guide("rsi")
    assert "40" in rsi.buy and "60" in rsi.sell
    assert "이하" in rsi.buy and "이상" in rsi.sell
    for spec in list_backtest_strategy_specs():
        detail = guide.strategy_guide(spec.strategy_id)
        assert detail.buy and detail.sell and detail.preparation
    assert "60" in guide.strategy_guide("trend-filter").preparation
    assert "20" in guide.strategy_guide("momentum").preparation
    assert "기본값" in guide.strategy_guide("mean-reversion").caution
    assert "같" in guide.strategy_guide("disparity").caution


@pytest.fixture
def screen(tmp_path, monkeypatch):
    original_prices = fixture.price_frame
    def complete_prices():
        frame = original_prices()
        frame["momentum_20"] = frame["close"].pct_change(20) * 100
        frame["rsi_14"] = DailyPriceAnalyzer._calculate_rsi(frame["close"], 14)
        return frame
    monkeypatch.setattr(fixture, "price_frame", complete_prices)
    counts = {"runner": 0, "collect": 0, "indicators": 0, "signals": 0, "save": 0}
    original_run = app.DEFAULT_BACKTEST_RUNNER.run
    def run(*args, **kwargs):
        counts["runner"] += 1
        return original_run(*args, **kwargs)
    monkeypatch.setattr(app.DEFAULT_BACKTEST_RUNNER, "run", run)
    def forbidden(name):
        def fail(*args, **kwargs):
            counts[name] += 1
            raise AssertionError(f"guide unexpectedly called {name}")
        return fail
    for name, function in [("collect", "collect_market_data_for_symbols"), ("indicators", "generate_indicators_for_symbol"),
                           ("signals", "generate_golden_cross_signals_for_symbol"), ("save", "save_backtest_batch")]:
        monkeypatch.setattr(app, function, forbidden(name))
    rendered = AppTest.from_function(fixture.render_fixture, kwargs={"data_root": str(tmp_path)}, default_timeout=30).run()
    assert not rendered.exception
    return rendered, counts, tmp_path


def settings(screen):
    keys = (app.BACKTEST_SELECTED_STRATEGIES_KEY, app.BACKTEST_PARAMETERS_KEY,
            app.BACKTEST_COMBINATION_MODE_KEY, app.BACKTEST_COMBINATION_WEIGHTS_KEY)
    return {key: deepcopy(screen.session_state[key]) for key in keys if key in screen.session_state}


def test_preview_only_exposes_guide_without_overwriting_execution_settings(screen):
    rendered, counts, root = screen
    before = settings(rendered)
    assert any(expander.label == "설정 가이드와 비교용 프리셋" for expander in rendered.expander)
    rendered.selectbox(key="backtest_guide_preset").select("momentum-rsi-weighted").run()
    assert not rendered.exception
    assert settings(rendered) == before
    assert all(value == 0 for value in counts.values())
    assert not list(root.rglob("*.csv"))
    text = "\n".join(item.value for items in (rendered.markdown, rendered.caption, rendered.info) for item in items)
    for phrase in ("기본 실험값", "비교 예제", "종목별 최적값 추천", "시장 추천 검증 전", "자금 배분", "60거래관측", "달력일"):
        assert phrase in text


@pytest.mark.parametrize("preset_id", ["golden-single", "golden-trend-compare", "momentum-trend-and", "momentum-trend-or", "momentum-rsi-weighted"])
def test_real_apply_reapply_manual_edit_and_next_explicit_execution_preserve_old_result(screen, preset_id, guide):
    rendered, counts, root = screen
    next(button for button in rendered.button if button.label == "백테스트 실행").click().run()
    rendered.run()  # drain the existing explicit-execution rerun
    assert not rendered.exception
    old_result = rendered.session_state[app.BACKTEST_RESULTS_KEY]
    old_summary = old_result["summary_frame"].copy(deep=True)
    old_calls = counts["runner"]
    assert old_calls == 3
    symbols = deepcopy(rendered.session_state[app.BACKTEST_SELECTED_SYMBOLS_KEY])
    period = deepcopy(rendered.session_state[app.BACKTEST_COLLECTION_PERIOD_KEY])
    rendered.session_state[app.BACKTEST_HISTORY_SELECTION_KEY] = "preserved-history"
    rendered.selectbox(key=app.BACKTEST_COMBINATION_MODE_KEY).select("weighted").run()
    rendered.number_input(key="backtest_combination_weight_golden-cross").set_value(2.0).run()
    assert not rendered.exception
    # Stale values from former visible/hidden widgets must not win over apply.
    preset = guide.get_preset(preset_id)
    for strategy_id in preset.strategy_ids:
        for definition in list_backtest_parameter_definitions(strategy_id):
            rendered.session_state[f"backtest_parameter_{strategy_id}_{definition.key}"] = definition.maximum
        rendered.session_state[f"backtest_combination_weight_{strategy_id}"] = 2.5
    rendered.selectbox(key="backtest_guide_preset").select(preset_id).run()
    assert not rendered.exception
    rendered.button(key="backtest_guide_apply").click().run()
    assert not rendered.exception
    expected, mode, weights = guide.resolve_preset_settings(preset)
    assert rendered.multiselect(key=app.BACKTEST_SELECTED_STRATEGIES_KEY).value == list(preset.strategy_ids)
    assert rendered.session_state[app.BACKTEST_PARAMETERS_KEY] == expected
    assert rendered.session_state[app.BACKTEST_COMBINATION_MODE_KEY] == mode
    assert rendered.session_state[app.BACKTEST_COMBINATION_WEIGHTS_KEY] == weights
    for strategy_id, values in expected.items():
        for key, value in values.items():
            assert rendered.number_input(key=f"backtest_parameter_{strategy_id}_{key}").value == value
    first = preset.strategy_ids[0]
    definition = list_backtest_parameter_definitions(first)[0]
    widget_key = f"backtest_parameter_{first}_{definition.key}"
    edited = float(definition.default + definition.step)
    rendered.number_input(key=widget_key).set_value(edited).run()
    assert not rendered.exception and rendered.session_state[app.BACKTEST_PARAMETERS_KEY][first][definition.key] == edited
    if mode == "weighted":
        rendered.number_input(key=f"backtest_combination_weight_{first}").set_value(2.0).run()
    rendered.button(key="backtest_guide_apply").click().run()
    assert not rendered.exception
    assert rendered.session_state[app.BACKTEST_PARAMETERS_KEY] == expected
    assert rendered.session_state[app.BACKTEST_COMBINATION_WEIGHTS_KEY] == weights
    assert rendered.session_state[app.BACKTEST_SELECTED_SYMBOLS_KEY] == symbols
    assert rendered.session_state[app.BACKTEST_COLLECTION_PERIOD_KEY] == period
    assert rendered.session_state[app.BACKTEST_HISTORY_SELECTION_KEY] == "preserved-history"
    pd.testing.assert_frame_equal(rendered.session_state[app.BACKTEST_RESULTS_KEY]["summary_frame"], old_summary)
    assert counts["runner"] == old_calls
    assert counts["save"] == counts["collect"] == counts["indicators"] == counts["signals"] == 0
    assert not list(root.rglob("*.csv"))
    assert any("설정만 적용" in item.value and "실행은 별도" in item.value for item in rendered.success)

    rendered.number_input(key=widget_key).set_value(edited).run()
    expected[first][definition.key] = edited
    next(button for button in rendered.button if button.label == "백테스트 실행").click().run()
    rendered.run()
    assert not rendered.exception
    result = rendered.session_state[app.BACKTEST_RESULTS_KEY]
    assert result["strategy_parameters"] == expected
    assert set(result["summary_frame"].strategy_id) == set(preset.strategy_ids) | ({f"combination-{mode}"} if len(preset.strategy_ids) > 1 else set())
    for strategy_id in preset.strategy_ids:
        row = result["summary_frame"].query("strategy_id == @strategy_id").iloc[0]
        assert json.loads(row.strategy_parameters_json) == expected[strategy_id]
    if len(preset.strategy_ids) > 1:
        assert json.loads(result["combination_settings"]) == {"mode": mode, "weights": weights}
    else:
        assert result["combination_settings"] is None
    assert counts["runner"] == old_calls + (1 if len(preset.strategy_ids) == 1 else 3)
    assert counts["save"] == counts["collect"] == counts["indicators"] == counts["signals"] == 0
    assert not list(root.rglob("*.csv"))
