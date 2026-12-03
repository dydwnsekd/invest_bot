"""Validate KIS strategy YAML or backtest explicit local CSV inputs offline."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

import pandas as pd

from invest_bot.backtest import DEFAULT_BACKTEST_RUNNER
from invest_bot.backtest.kis_strategy import KisStrategyError, load_kis_strategy


def run_kis_backtest(
    strategy_file: str | Path,
    *,
    prices_csv: str | Path | None = None,
    symbol: str | None = None,
    output_dir: str | Path | None = None,
) -> dict:
    converted = load_kis_strategy(strategy_file)
    payload = {"mode": "validate", **converted.provenance()}
    if prices_csv is None and symbol is None and output_dir is None:
        return payload
    if prices_csv is None or output_dir is None or symbol is None or not re.fullmatch(r"[0-9]{6}", symbol):
        raise ValueError("Backtesting requires --prices-csv, a six-digit --symbol and a new --output-dir.")
    destination = Path(output_dir)
    if destination.exists():
        raise FileExistsError("Output directory already exists; choose a new directory.")
    raw_prices = Path(prices_csv).read_bytes()
    prices = pd.read_csv(BytesIO(raw_prices), dtype={"date": str})
    signals = converted.build_signal_rows(prices)
    result = DEFAULT_BACKTEST_RUNNER.run(symbol, signals)
    payload.update({
        "mode": "backtest", "symbol": symbol,
        "prices_sha256": sha256(raw_prices).hexdigest(),
        "input_rows": len(signals),
        "input_start_date": signals.date.min().strftime("%Y-%m-%d"),
        "input_end_date": signals.date.max().strftime("%Y-%m-%d"),
        "assumptions": {
            "engine": "invest_bot.NormalizedSignalBacktestRunner",
            "execution": "next_close", "terminal_liquidation": "final_close",
            "cross_equality": "strict", "sma_warmup": "full_window",
            "fees": 0, "tax": 0, "slippage": 0, "dividends": False,
            "external_engine_equivalence_verified": False,
        },
    })
    destination.mkdir(parents=True, exist_ok=False)
    signals.to_csv(destination / "signals.csv", index=False)
    result.trades.to_csv(destination / "trades.csv", index=False)
    result.summary.to_csv(destination / "summary.csv", index=False)
    (destination / "manifest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy_file", type=Path, help="Credential-free .kis.yaml strategy definition.")
    parser.add_argument("--prices-csv", type=Path, help="Existing local CSV with YYYY-MM-DD date and positive close.")
    parser.add_argument("--symbol", help="Six-digit domestic stock symbol; required for a backtest.")
    parser.add_argument("--output-dir", type=Path, help="New output directory; never overwrites existing results.")
    args = parser.parse_args()
    try:
        payload = run_kis_backtest(args.strategy_file, prices_csv=args.prices_csv, symbol=args.symbol, output_dir=args.output_dir)
    except KisStrategyError as error:
        parser.exit(2, f"Invalid strategy: {error}\n")
    except (ValueError, OSError):
        # Parsing/CSV/OS exceptions can contain file contents or private paths.
        parser.exit(2, "Invalid strategy, price input or output options. Check the supported format and use a new output directory.\n")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
