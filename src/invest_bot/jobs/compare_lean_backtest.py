"""Prepare an offline comparison, optionally executing the pinned Lean container."""

import argparse
import json
from pathlib import Path

from invest_bot.backtest.lean_comparison import prepare_lean_comparison, run_lean_container


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('strategy_file',type=Path)
    parser.add_argument('--prices-csv',type=Path,required=True)
    parser.add_argument('--symbol',required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--initial-cash',type=float,default=1_000_000)
    parser.add_argument('--run-lean',action='store_true',help='Explicitly run a separate offline Lean container.')
    parser.add_argument('--timeout',type=int,default=120)
    args=parser.parse_args()
    try:
        manifest=prepare_lean_comparison(args.strategy_file,args.prices_csv,args.output_dir,
                                         symbol=args.symbol,initial_cash=args.initial_cash)
        result=run_lean_container(args.output_dir,manifest,timeout=args.timeout) if args.run_lean else manifest
    except (ValueError,OSError,RuntimeError):
        parser.exit(2,'Comparison failed. Check supported inputs, a new output directory and the isolated Lean log.\n')
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))


if __name__=='__main__':
    main()
