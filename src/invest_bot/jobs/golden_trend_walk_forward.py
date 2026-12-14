"""Offline repeated historical train/validation comparisons using Q02 helpers."""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from invest_bot.jobs import golden_trend_study as q02

MODEL_IDS = q02.MODEL_IDS
COST_RATES = q02.COST_RATES
PORTFOLIO_MODELS = (*MODEL_IDS, 'buy-and-hold', 'train-selected')
WARMUP = 59
CODE_FILES = ('jobs/golden_trend_walk_forward.py', *q02.CODE_FILES)


def _window_sizes(train_observations, validation_observations):
    if any(type(value) is not int or value<2 for value in (train_observations,validation_observations)):
        raise ValueError('Training and validation windows must be integers of at least two observations.')


def build_folds(dates, *, train_observations=120, validation_observations=60):
    """Raw zero-based index bounds; roll by the complete validation length."""
    _window_sizes(train_observations, validation_observations)
    dates = pd.Series(dates).reset_index(drop=True)
    if dates.isna().any() or dates.duplicated().any() or not dates.is_monotonic_increasing:
        raise ValueError('Fold dates must be unique, valid and chronological.')
    count = (len(dates)-WARMUP-train_observations)//validation_observations
    if count<1:
        raise ValueError('At least one complete train/validation fold is required.')
    def bounds(start, end):
        return dict(start_index=start,end_index_exclusive=end,
                    **q02._period(dates.iloc[start:end]))
    folds = []
    for index in range(count):
        start = WARMUP+index*validation_observations
        middle = start+train_observations
        end = middle+validation_observations
        folds.append(dict(fold_id=f'fold-{index+1:02d}',train=bounds(start,middle),validation=bounds(middle,end)))
    tail_start = folds[-1]['validation']['end_index_exclusive']
    tail = dict(observations=len(dates)-tail_start,
                start_date=q02._day(dates.iloc[tail_start]) if tail_start<len(dates) else None,
                end_date=q02._day(dates.iloc[-1]) if tail_start<len(dates) else None)
    return folds, tail


def _stability_rows(portfolio_rows):
    """Summarize independent fold accounts without linking their returns."""
    groups = {(model,rate):{} for model in PORTFOLIO_MODELS for rate in COST_RATES}
    for row in portfolio_rows:
        key = row['model_id'],row['cost_rate']
        if row['period']!='validation' or key not in groups or row['fold_id'] in groups[key]:
            raise ValueError('Stability needs one validation portfolio per fold/model/cost.')
        if (not q02._finite_number(row['net_return_pct']) or not q02._finite_number(row['net_mdd_pct'])
                or row['net_mdd_pct']<0):
            raise ValueError('Invalid fold metrics.')
        if row['model_id']=='buy-and-hold':
            if row['trade_count'] is not None:
                raise ValueError('Buy-and-hold has no strategy trade-count aggregate.')
        elif type(row['trade_count']) is not int or row['trade_count']<0:
            raise ValueError('Invalid fold trade count.')
        groups[key][row['fold_id']] = row
    fold_ids = set(groups[MODEL_IDS[0],COST_RATES[0]])
    if not fold_ids or any(set(group)!=fold_ids for group in groups.values()):
        raise ValueError('All portfolio models and costs must cover the same folds.')
    result = []
    for model in PORTFOLIO_MODELS:
        for rate in COST_RATES:
            group = groups[model,rate]
            returns = [row['net_return_pct'] for row in group.values()]
            result.append(dict(model_id=model,cost_rate=rate,fold_count=len(group),
                               mean_net_return_pct=float(np.mean(returns)),median_net_return_pct=float(np.median(returns)),
                               min_net_return_pct=float(min(returns)),max_net_return_pct=float(max(returns)),
                               worst_fold_mdd_pct=float(max(row['net_mdd_pct'] for row in group.values())),
                               profitable_folds=sum(value>0 for value in returns),
                               beat_golden_folds=sum(row['net_return_pct']>groups['golden-cross',rate][fid]['net_return_pct'] for fid,row in group.items()),
                               trade_count_sum=None if model=='buy-and-hold' else sum(row['trade_count'] for row in group.values())))
    q02._json_bytes(result)
    return result


def _signal_records(signals):
    for symbol,frames in signals.items():
        for model_id,frame in frames.items():
            for index,row in enumerate(frame.to_dict('records')):
                values = {key:None if pd.isna(row.get(key)) else float(row[key]) for key in q02.SIGNAL_COLUMNS[3:9]}
                yield dict(symbol=symbol,model_id=model_id,date=q02._day(row['date']),**values,
                           signal=row['signal'],signal_reason=row['signal_reason'],eligible=index>=WARMUP)


def _equity_records(runs, benchmarks, period_dates):
    for (fold_id,symbol,period,model_id,rate),run in runs.items():
        benchmark = benchmarks[fold_id,symbol,period,rate]
        for index,day in enumerate(period_dates[fold_id,period]):
            yield dict(fold_id=fold_id,symbol=symbol,period=period,model_id=model_id,cost_rate=rate,date=q02._day(day),
                       gross_equity=float(run.gross[index]),net_equity=float(run.net[index]),
                       invested_fraction=float(run.exposure[index]),bh_gross_equity=float(benchmark.gross[index]),
                       bh_net_equity=float(benchmark.net[index]))


def run_walk_forward(prices_dir, output_dir, *, train_observations=120, validation_observations=60):
    """Compute all independent folds before creating a new result directory."""
    output = Path(output_dir)
    if os.path.lexists(output):
        raise FileExistsError('Choose a new output directory.')
    _window_sizes(train_observations, validation_observations)
    prices,sources,raw_files = q02._load_prices(prices_dir)
    parameters = {mid:q02.resolve_backtest_parameters(mid) for mid in MODEL_IDS}
    expected = {'golden-cross':dict(short_window=5,long_window=20),
                'golden-cross-trend':dict(short_window=5,long_window=20,trend_window=60)}
    if parameters!=expected:
        raise ValueError('This study supports the fixed 5/20 and 5/20/60 defaults only.')
    dates = next(iter(prices.values())).date
    folds,tail = build_folds(dates,train_observations=train_observations,validation_observations=validation_observations)
    signals = {symbol:q02.build_model_signals(frame) for symbol,frame in prices.items()}
    for frames in signals.values():
        for frame in frames.values():
            columns = ['ma_5','ma_20','ma_60','prev_ma_5','prev_ma_20']
            if not np.isfinite(frame.iloc[WARMUP:][columns].to_numpy(dtype=float)).all():
                raise ValueError('SMA evidence must be finite after common warmup.')
    metadata = dict(schema_version=1,status='completed',study_type='golden-trend-walk-forward',
                    symbols=list(prices),raw_rows=len(dates),raw_start=q02._day(dates.iloc[0]),raw_end=q02._day(dates.iloc[-1]),
                    eligible_rows=len(dates)-WARMUP,warmup_observations=WARMUP,initial_equity=q02.INITIAL_EQUITY,
                    train_observations=train_observations,validation_observations=validation_observations,
                    step_observations=validation_observations,fold_count=len(folds),
                    validation_observations_total=len(folds)*validation_observations,unused_tail=tail,
                    generated_at=datetime.now(UTC).isoformat(),runtime=dict(pandas=pd.__version__,numpy=np.__version__))
    stock_rows,portfolio_rows,selections,portfolio_series,trades = [],[],[],[],[]
    runs,benchmarks,period_dates = {},{},{}
    for fold in folds:
        fid = fold['fold_id']
        fold_rows = []
        for period in ('train','validation'):
            a,b = fold[period]['start_index'],fold[period]['end_index_exclusive']
            period_dates[fid,period] = dates.iloc[a:b].reset_index(drop=True)
            for symbol,frames in signals.items():
                for rate in COST_RATES:
                    gross,net = q02.benchmark_curves(prices[symbol].iloc[a:b].close,rate)
                    benchmarks[fid,symbol,period,rate] = q02.Run(gross,net,np.ones(b-a),pd.DataFrame(columns=['exit_reason']))
                for model_id,frame in frames.items():
                    evaluated = q02._evaluate_period(symbol,model_id,period,frame.iloc[a:b].reset_index(drop=True))
                    for rate,(run,row) in evaluated.items():
                        runs[fid,symbol,period,model_id,rate]=run
                        fold_rows.append(dict(fold_id=fid,**row))
                        trades.extend(dict(fold_id=fid,**value) for value in q02._trade_rows(symbol,period,model_id,rate,run.trades))
        stock_rows.extend(fold_rows)
        lookup = {(row['symbol'],row['period'],row['model_id'],row['cost_rate']):row for row in fold_rows}
        choices = {}
        for symbol in prices:
            chosen = q02._select_train([row for row in fold_rows if row['symbol']==symbol])
            model_id = chosen['model_id'];choices[symbol]=model_id
            validation = lookup[symbol,'validation',model_id,q02.SELECTION_COST]
            selections.append(dict(fold_id=fid,symbol=symbol,selected_model_id=model_id,selection_cost_rate=q02.SELECTION_COST,
                                   train_net_return_pct=chosen['net_return_pct'],train_net_mdd_pct=chosen['net_mdd_pct'],
                                   validation_net_return_pct=validation['net_return_pct'],validation_net_mdd_pct=validation['net_mdd_pct'],
                                   validation_trade_count=validation['trade_count']))
        for rate in COST_RATES:
            for model_id in PORTFOLIO_MODELS:
                if model_id=='buy-and-hold':
                    selected = [benchmarks[fid,symbol,'validation',rate] for symbol in prices]
                else:
                    selected = [runs[fid,symbol,'validation',choices[symbol] if model_id=='train-selected' else model_id,rate] for symbol in prices]
                row,series = q02._portfolio('validation',model_id,rate,period_dates[fid,'validation'],selected)
                portfolio_rows.append(dict(fold_id=fid,**row))
                portfolio_series.extend(dict(fold_id=fid,**value) for value in series)
    assumptions = dict(execution='next observed close; final observation liquidation',fractional_full_reinvestment=True,
                       indicator_history='SMA computed once from all supplied past closes, full warmup retained; no future values',
                       independent_cash_reset='every fold, period and symbol restarts at 1000000; no carried positions or pending orders',
                       cost_rates=list(COST_RATES),cost_unit='hypothetical combined one-way proportional deduction on both fills',
                       actual_broker_fees_or_tax=False,fees_change_signals_or_fill_prices=False,dividends=False,cash_interest=False,
                       selection_cost_rate=q02.SELECTION_COST,
                       selection='per symbol and fold: train net return descending, MDD ascending, ID ascending',
                       portfolio='equal initial sleeves; arithmetic mean of same-date equity; no rebalancing',
                       folds='rolling train; immediately following disjoint validation; step equals validation length',
                       fold_statistics='arithmetic summaries of independent fold portfolios; no linked-account return or all-period MDD',
                       worst_fold_mdd='maximum of individual fold portfolio MDDs',
                       research_scope='repeated historical within-dataset selection simulation; no genuine future performance claim')
    payload = dict(metadata=metadata,parameters=parameters,assumptions=assumptions,folds=folds,stock_rows=stock_rows,
                   portfolio_rows=portfolio_rows,selection_rows=selections,portfolio_series=portfolio_series,
                   stability_rows=_stability_rows(portfolio_rows))
    completed = q02._json_bytes(payload)
    q02._json_bytes(trades)
    package = Path(__file__).resolve().parents[1]
    code_hashes = {name:sha256((package/name).read_bytes()).hexdigest() for name in CODE_FILES}

    # As in Q02, all validation precedes reserving the destination. Only the final
    # atomic comparison.json publication marks the result complete.
    output.mkdir(parents=True,exist_ok=False)
    (output/'inputs').mkdir()
    for name,raw in raw_files.items():
        (output/'inputs'/name).write_bytes(raw)
    q02._write_gzip_csv(output/'signals.csv.gz',q02.SIGNAL_COLUMNS,_signal_records(signals))
    q02._write_gzip_csv(output/'equity.csv.gz',('fold_id',*q02.EQUITY_COLUMNS),_equity_records(runs,benchmarks,period_dates))
    pd.DataFrame(trades,columns=('fold_id',*q02.TRADE_COLUMNS)).to_csv(output/'trades.csv',index=False)
    for name,rows in [('summary',stock_rows),('portfolios',portfolio_rows),('selections',selections),('stability',payload['stability_rows'])]:
        pd.DataFrame(rows).to_csv(output/(name+'.csv'),index=False)
    written = ['signals.csv.gz','equity.csv.gz','trades.csv','summary.csv','portfolios.csv','selections.csv','stability.csv']
    manifest = dict(schema_version=1,completion_artifact='comparison.json',inputs=sources,parameters=parameters,
                    conditions={key:value for key,value in metadata.items() if key!='status'},folds=folds,assumptions=assumptions,
                    algorithm_sha256=code_hashes,
                    outputs_sha256={name:sha256((output/name).read_bytes()).hexdigest() for name in written})
    manifest['outputs_sha256']['comparison.json']=sha256(completed).hexdigest()
    (output/'manifest.json').write_bytes(q02._json_bytes(manifest))
    pending = output/'comparison.pending'
    pending.write_bytes(completed)
    pending.replace(output/'comparison.json')
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prices-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--train-observations',type=int,default=120)
    parser.add_argument('--validation-observations',type=int,default=60)
    args = parser.parse_args(argv)
    try:
        result = run_walk_forward(args.prices_dir,args.output_dir,train_observations=args.train_observations,
                                  validation_observations=args.validation_observations)
    except (ValueError,TypeError,OSError,OverflowError):
        parser.exit(2,'Walk-forward study failed. Check explicit price snapshots, complete windows and a new output directory.\n')
    meta = result['metadata']
    print(json.dumps(dict(status='completed',symbols=len(meta['symbols']),fold_count=meta['fold_count'],
                         validation_observations_total=meta['validation_observations_total'],unused_tail=meta['unused_tail']),allow_nan=False))


if __name__=='__main__':
    main()
