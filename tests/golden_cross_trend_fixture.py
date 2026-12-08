"""Synthetic prices and a network-free backtest screen for strategy checks."""

from math import sin

import pandas as pd


def price_frame():
    prices = [180 - i * .45 + 5 * sin(i / 3) for i in range(120)]
    prices += [125 + i * .55 + 5 * sin(i / 3) for i in range(120)]
    frame = pd.DataFrame({"date": pd.bdate_range("2025-01-02", periods=len(prices)), "close": prices})
    for window in (5, 20, 60):
        frame[f"ma_{window}"] = frame["close"].rolling(window, min_periods=window).mean()
    return frame


def render_fixture(data_root):
    from types import SimpleNamespace
    from unittest.mock import patch

    import streamlit as st
    from invest_bot.dashboard import streamlit_backtest as app
    from invest_bot.dashboard.service import DashboardDataService
    from invest_bot.market.symbol_lookup import SymbolEntry
    from tests.golden_cross_trend_fixture import price_frame
    from tests.test_streamlit_backtest import _loaded_inputs

    frame = price_frame()
    inputs = _loaded_inputs(indicator=frame)
    st.session_state.setdefault(app.BACKTEST_SELECTED_STRATEGIES_KEY, ["golden-cross", "golden-cross-trend"])
    service = DashboardDataService(raw_root=f"{data_root}/raw", processed_root=f"{data_root}/processed")
    with patch.object(app, "_load_backtest_inputs", lambda *_: inputs), patch.object(
        app, "_run_prepare_action", side_effect=AssertionError("No collection in synthetic fixture")
    ):
        app.render_backtest_tab(
            SimpleNamespace(raw_previews=[], processed_previews=[]), service,
            symbol_lookup=SimpleNamespace(list_entries=lambda: [SymbolEntry("005930", "가상 종목")]),
        )
