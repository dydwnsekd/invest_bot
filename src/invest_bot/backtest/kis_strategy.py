"""Strict, credential-free subset of KIS strategy files; no generated code."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from math import isfinite
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

import pandas as pd
import yaml

from .adapters import build_strategy_signal_rows
from .dates import require_unique_trading_dates
from .parameters import resolve_backtest_parameters
from .strategy_registry import DAILY_PRICES_INDICATORS


class KisStrategyError(ValueError):
    """Unsupported or invalid strategy, with no input values in diagnostics."""


class _StrategyLoader(yaml.SafeLoader):
    def __init__(self, stream):
        super().__init__(stream)
        self.depth = 0

    def compose_node(self, parent, index):
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
            raise KisStrategyError("YAML anchors and aliases are not supported.")
        self.depth += 1
        try:
            if self.depth > 16:
                raise KisStrategyError("YAML nesting exceeds the supported limit.")
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in result:
                raise KisStrategyError("YAML keys must be unique strings.")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


@dataclass(frozen=True, slots=True)
class ConvertedKisStrategy:
    parameters: Mapping[str, float]
    source_sha256: str
    strategy_id: str = "golden-cross"

    def provenance(self) -> dict:
        # Do not retain names, free-text metadata, paths or the raw YAML.
        return {
            "conversion_version": 1,
            "source_format": "kis_strategy",
            "source_version": "1.0",
            "source_strategy_id": "sma_crossover",
            "source_sha256": self.source_sha256,
            "strategy_id": self.strategy_id,
            "parameters": dict(self.parameters),
        }

    def build_signal_rows(self, prices: pd.DataFrame) -> pd.DataFrame:
        """Recompute full-window SMAs from closes, then use the existing adapter."""
        if prices.empty or not {"date", "close"}.issubset(prices.columns):
            raise ValueError("Prices require nonempty date and close columns.")
        frame = prices[["date", "close"]].copy().reset_index(drop=True)
        # This file interface uses unambiguous local calendar dates, never epochs.
        if not frame.date.map(lambda value: isinstance(value, str) and len(value) == 10).all():
            raise ValueError("Price dates must use YYYY-MM-DD.")
        try:
            frame["date"] = pd.to_datetime(frame.date, format="%Y-%m-%d", errors="raise")
            if frame.close.map(lambda value: isinstance(value, bool)).any():
                raise ValueError
            frame["close"] = pd.to_numeric(frame.close, errors="raise")
            if frame.date.isna().any() or not frame.close.map(lambda value: isfinite(value) and value > 0).all():
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            raise ValueError("Price dates and closes must be valid; closes must be finite and positive.") from None
        require_unique_trading_dates(frame, source="KIS strategy prices")
        frame = frame.sort_values("date").reset_index(drop=True)
        # The registry's base readiness contract includes ma_5 and ma_20.
        for period in sorted({5, 20, *(int(value) for value in self.parameters.values())}):
            frame[f"ma_{period}"] = frame.close.rolling(period, min_periods=period).mean()
        return build_strategy_signal_rows(
            self.strategy_id, {DAILY_PRICES_INDICATORS: frame}, parameters=self.parameters,
        )


def _mapping(value, allowed: set[str], required: set[str], context: str) -> dict:
    if not isinstance(value, dict) or set(value) - allowed or required - set(value):
        raise KisStrategyError(f"{context}: missing or unsupported fields.")
    return value


def _integer(value, context: str) -> int:
    if type(value) is not int:
        raise KisStrategyError(f"{context}: an integer is required.")
    return value


def _metadata(value) -> None:
    fields = {"name", "description", "author", "tags", "created_at", "updated_at"}
    metadata = _mapping(value, fields, {"name"}, "metadata")
    for key in ("name", "description", "author"):
        if key in metadata and not isinstance(metadata[key], str):
            raise KisStrategyError("metadata: text fields must be strings.")
    if not metadata["name"].strip():
        raise KisStrategyError("metadata.name is required.")
    if "tags" in metadata and (
        not isinstance(metadata["tags"], list) or not all(isinstance(tag, str) for tag in metadata["tags"])
    ):
        raise KisStrategyError("metadata.tags must be a list of strings.")
    for key in ("created_at", "updated_at"):
        if metadata.get(key) is not None and not isinstance(metadata[key], (str, date)):
            raise KisStrategyError("metadata timestamps must be text or dates.")


def _parameters(value) -> dict[str, int]:
    params = _mapping(value, {"fast_period", "slow_period"}, set(), "strategy.params")
    defaults = {}
    for name, definition in params.items():
        item = _mapping(definition, {"default", "min", "max", "type", "description"},
                        {"default", "type"}, "strategy.params definition")
        if item["type"] != "int" or ("description" in item and not isinstance(item["description"], str)):
            raise KisStrategyError("strategy.params supports integer definitions only.")
        default = _integer(item["default"], "strategy.params.default")
        low = _integer(item.get("min", default), "strategy.params.min")
        high = _integer(item.get("max", default), "strategy.params.max")
        if not 1 <= low <= default <= high:
            raise KisStrategyError("strategy.params: default must be within positive min/max bounds.")
        defaults[name] = default
    return defaults


def _periods(indicators, defaults: dict[str, int]) -> dict[str, float]:
    if not isinstance(indicators, list) or len(indicators) != 2:
        raise KisStrategyError("Exactly two SMA indicators are supported.")
    periods, used = {}, set()
    for raw in indicators:
        item = _mapping(raw, {"id", "alias", "name", "params", "output"},
                        {"id", "alias", "params"}, "strategy.indicators")
        alias = item["alias"]
        if item["id"] != "sma" or not isinstance(alias, str) or alias not in {"fast", "slow"} or alias in periods:
            raise KisStrategyError("SMA indicators require unique fast and slow aliases.")
        if item.get("output", "value") != "value" or ("name" in item and not isinstance(item["name"], str)):
            raise KisStrategyError("Only the SMA value output is supported.")
        params = _mapping(item["params"], {"period"}, {"period"}, "indicator.params")
        period = params["period"]
        if isinstance(period, str):
            name = period.removeprefix("$")
            if not period.startswith("$") or name not in defaults:
                raise KisStrategyError("indicator.params.period: unknown parameter reference.")
            used.add(name)
            period = defaults[name]
        periods[alias] = _integer(period, "indicator.params.period")
    if used != set(defaults):
        raise KisStrategyError("strategy.params contains unused definitions.")
    try:
        return resolve_backtest_parameters("golden-cross", {
            "short_window": periods["fast"], "long_window": periods["slow"],
        })
    except ValueError:
        raise KisStrategyError("SMA periods require integers: 2<=fast<=30, 3<=slow<=120, fast<slow.") from None


def _condition(value, operator: str, context: str) -> None:
    group = _mapping(value, {"logic", "conditions"}, {"logic", "conditions"}, context)
    if group["logic"] not in ("AND", "OR") or not isinstance(group["conditions"], list) or len(group["conditions"]) != 1:
        raise KisStrategyError(f"{context}: exactly one AND/OR crossover condition is supported.")
    expected = {"indicator": "fast", "operator": operator, "compare_to": "slow"}
    if group["conditions"][0] != expected:
        raise KisStrategyError(f"{context}: requires fast SMA crossing slow SMA with no extra conditions.")


def _risk(value) -> None:
    if value is None:
        return
    risk = _mapping(value, {"stop_loss", "take_profit", "trailing_stop"}, set(), "risk")
    for setting in risk.values():
        if not isinstance(setting, dict) or set(setting) != {"enabled"} or setting["enabled"] is not False:
            raise KisStrategyError("risk: only explicitly disabled rules (enabled: false) are supported.")


def load_kis_strategy(path: str | Path) -> ConvertedKisStrategy:
    """Read at most 64 KiB; reject unsupported settings before any backtest I/O."""
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise KisStrategyError("Strategy YAML exceeds 64 KiB.")
        document = yaml.load(raw.decode("utf-8"), Loader=_StrategyLoader)
    except (OSError, UnicodeError, yaml.YAMLError, RecursionError):
        raise KisStrategyError("Cannot read a valid, safe UTF-8 strategy YAML.") from None
    root = _mapping(document, {"version", "metadata", "strategy", "risk"},
                    {"version", "metadata", "strategy"}, "strategy file")
    if root["version"] != "1.0":
        raise KisStrategyError('Only strategy file version "1.0" is supported.')
    _metadata(root["metadata"])
    strategy = _mapping(root["strategy"], {"id", "category", "params", "indicators", "entry", "exit"},
                        {"id", "indicators", "entry", "exit"}, "strategy")
    if strategy["id"] != "sma_crossover" or strategy.get("category", "trend") != "trend":
        raise KisStrategyError("Only the trend sma_crossover strategy is supported.")
    defaults = _parameters(strategy.get("params", {}))
    periods = _periods(strategy["indicators"], defaults)
    _condition(strategy["entry"], "cross_above", "strategy.entry")
    _condition(strategy["exit"], "cross_below", "strategy.exit")
    _risk(root.get("risk"))
    return ConvertedKisStrategy(MappingProxyType(periods), sha256(raw).hexdigest())
