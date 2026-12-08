"""Strict golden cross with a buy-only long-term price filter."""
from __future__ import annotations

from math import isfinite

import pandas as pd

from .base import Signal, StrategyResult, missing_indicators_result, to_float
from .golden_cross import GoldenCrossStrategy


def _finite_indicator(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = to_float(value)
    except OverflowError:
        return None
    return number if number is not None and isfinite(number) else None


class GoldenCrossTrendStrategy(GoldenCrossStrategy):
    """Filter BUY by close > trend SMA; preserve every valid dead-cross SELL."""

    name = "golden-cross-trend"

    def __init__(self, short_column: str = "ma_5", long_column: str = "ma_20",
                 trend_column: str = "ma_60") -> None:
        super().__init__(short_column=short_column, long_column=long_column)
        self.trend_column = trend_column

    def evaluate(self, market_snapshot: dict[str, float]) -> StrategyResult:
        cross_columns = (f"prev_{self.short_column}", f"prev_{self.long_column}",
                         self.short_column, self.long_column)
        cross_values = {key: _finite_indicator(market_snapshot.get(key)) for key in cross_columns}
        missing = [key for key, value in cross_values.items() if value is None]
        if missing:
            return missing_indicators_result(*missing)
        result = super().evaluate(cross_values)
        if result.signal is not Signal.BUY:
            return result

        buy_values = {key: _finite_indicator(market_snapshot.get(key)) for key in ("close", self.trend_column)}
        missing = [key for key, value in buy_values.items() if value is None or value <= 0]
        if missing:
            return missing_indicators_result(*missing)
        indicators = {**result.indicators, **buy_values}
        if buy_values["close"] > buy_values[self.trend_column]:
            return StrategyResult(Signal.BUY, f"{result.reason} Close is above {self.trend_column}.", indicators)
        return StrategyResult(Signal.HOLD, f"Buy cross filtered: close is not above {self.trend_column}.", indicators)

    def evaluate_frame(self, frame: pd.DataFrame) -> StrategyResult:
        if len(frame) < 2:
            return StrategyResult(Signal.HOLD, "At least two rows are required to detect a crossover.")
        ordered = frame.sort_values("date").reset_index(drop=True) if "date" in frame.columns else frame.reset_index(drop=True)
        previous, current = ordered.iloc[-2], ordered.iloc[-1]
        return self.evaluate({
            f"prev_{self.short_column}": previous.get(self.short_column),
            f"prev_{self.long_column}": previous.get(self.long_column),
            self.short_column: current.get(self.short_column),
            self.long_column: current.get(self.long_column),
            "close": current.get("close"), self.trend_column: current.get(self.trend_column),
        })
