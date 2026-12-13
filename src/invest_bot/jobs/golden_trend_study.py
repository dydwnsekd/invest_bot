"""Offline fixed-default golden-cross study from explicit local price snapshots."""
from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime
import gzip
from hashlib import sha256
from io import BytesIO, StringIO, TextIOWrapper
import json
from math import isclose, isfinite, prod
import os
from pathlib import Path
import re

import numpy as np
import pandas as pd

from invest_bot.backtest.adapters import build_strategy_signal_rows
from invest_bot.backtest.parameters import resolve_backtest_parameters
from invest_bot.backtest.strategy_registry import DAILY_PRICES_INDICATORS
from invest_bot.jobs.rolling_backtest_research import (
    INITIAL_EQUITY, Run, apply_costs, benchmark_curves, mdd, run_metrics, run_signal,
)

MODEL_IDS = ('golden-cross', 'golden-cross-trend')
COST_RATES = (0., .001, .003)
SELECTION_COST = .001
REPLAY_FIELDS = ('gross_return_pct', 'net_return_pct', 'gross_mdd_pct', 'net_mdd_pct', 'trade_count')
SIGNAL_COLUMNS = ('symbol', 'model_id', 'date', 'close', 'ma_5', 'ma_20', 'ma_60',
                  'prev_ma_5', 'prev_ma_20', 'signal', 'signal_reason', 'eligible')
EQUITY_COLUMNS = ('symbol', 'period', 'model_id', 'cost_rate', 'date', 'gross_equity',
                  'net_equity', 'invested_fraction', 'bh_gross_equity', 'bh_net_equity')
TRADE_COLUMNS = ('symbol', 'period', 'model_id', 'cost_rate', 'entry_signal_date',
                 'entry_date', 'entry_price', 'exit_signal_date', 'exit_date', 'exit_price',
                 'gross_return_pct', 'net_return_pct', 'holding_days', 'exit_reason')
CODE_FILES = ('jobs/golden_trend_study.py', 'jobs/rolling_backtest_research.py',
              'jobs/backtest_comparison.py', 'backtest/runner.py', 'backtest/adapters.py',
              'backtest/parameters.py', 'backtest/strategy_registry.py', 'backtest/dates.py',
              'strategy/base.py', 'strategy/golden_cross.py', 'strategy/golden_cross_trend.py')


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode('utf-8')


def _day(value):
    return pd.Timestamp(value).date().isoformat()


def _price_columns(data, day_column, close_column):
    days = data[day_column]
    if day_column == 'stck_bsop_date':
        if not days.str.fullmatch(r'[0-9]{8}').all():
            raise ValueError('Invalid daily price dates.')
        dates = pd.to_datetime(days, format='%Y%m%d', errors='raise')
    else:
        # Explicit ISO dates/timestamps only. Preserve their local calendar date.
        pattern = r'[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})?)?'
        if not days.str.fullmatch(pattern).all():
            raise ValueError('Invalid daily price dates.')
        dates = pd.to_datetime(days.map(lambda value: pd.Timestamp(value).date()))
    close = pd.to_numeric(data[close_column], errors='raise').astype(float)
    if dates.isna().any() or dates.duplicated().any() or not np.isfinite(close).all() or close.le(0).any():
        raise ValueError('Daily prices need unique dates and positive finite closes.')
    return pd.DataFrame({'date':dates, 'close':close}).sort_values('date').reset_index(drop=True)


def _load_prices(directory):
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('An explicit regular price directory is required.')
    frames, sources, raw_files = {}, [], {}
    calendar = None
    for path in sorted(directory.iterdir()):
        match = re.fullmatch(r'([0-9]{6})_prices\.csv', path.name)
        if match is None:
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError('Price inputs must be regular files.')
        symbol = match[1]
        raw = path.read_bytes()
        try:
            header = next(csv.reader(StringIO(raw.decode('utf-8-sig'))))
            if len(set(header)) != len(header):
                raise ValueError('Duplicate CSV columns.')
            data = pd.read_csv(BytesIO(raw), dtype=str, keep_default_na=False)
            if data.empty:
                raise ValueError('Empty prices.')
            alternatives = [('date', 'close'), ('stck_bsop_date', 'stck_clpr')]
            present = [pair for pair in alternatives if set(pair).issubset(data.columns)]
            if not present:
                raise ValueError('Missing price columns.')
            frame = _price_columns(data, *present[0])
            if any(not frame.equals(_price_columns(data, *pair)) for pair in present[1:]):
                raise ValueError('Conflicting price aliases.')
        except (ValueError, TypeError, OverflowError, UnicodeError, StopIteration):
            raise ValueError('Invalid daily price CSV; check dates, closes and columns.') from None
        if calendar is not None and not frame.date.equals(calendar):
            raise ValueError('Constituent calendars must match exactly.')
        calendar = frame.date
        frames[symbol] = frame
        raw_files[path.name] = raw
        sample = frame.iloc[sorted(set([0, min(1,len(frame)-1), len(frame)-1]))]
        sources.append(dict(symbol=symbol, basename=path.name, sha256=sha256(raw).hexdigest(),
                            snapshot_file='inputs/'+path.name, rows=len(frame),
                            start_date=_day(frame.date.iloc[0]), end_date=_day(frame.date.iloc[-1]),
                            sample=[dict(date=_day(row.date), close=float(row.close)) for row in sample.itertuples()]))
    if not frames:
        raise ValueError('No six-digit symbol price CSVs were found.')
    return frames, sources, raw_files


def build_model_signals(prices):
    """Always calculate both models from closes; retain the full warmup history."""
    base = prices[['date', 'close']].copy()
    for period in (5, 20, 60):
        base[f'ma_{period}'] = base.close.rolling(period, min_periods=period).mean()
    frames = {}
    for model_id in MODEL_IDS:
        parameters = resolve_backtest_parameters(model_id)
        source = base if model_id == 'golden-cross' else base[['date', 'close']]
        frames[model_id] = build_strategy_signal_rows(model_id, {DAILY_PRICES_INDICATORS:source}, parameters=parameters)
    for column in ('ma_5', 'ma_20'):
        if not frames[MODEL_IDS[0]][column].equals(frames[MODEL_IDS[1]][column]):
            raise ValueError('The two models must use identical close-derived SMAs.')
    for frame in frames.values():
        if np.isinf(frame[['ma_5','ma_20','ma_60','prev_ma_5','prev_ma_20']].to_numpy(dtype=float)).any():
            raise ValueError('Close-derived SMA values cannot be infinite.')
    return frames


def _period(dates):
    return dict(start_date=_day(dates.iloc[0]), end_date=_day(dates.iloc[-1]), observations=len(dates))


def _curve_metrics(gross, net):
    return dict(gross_return_pct=float((gross[-1]/INITIAL_EQUITY-1)*100),
                net_return_pct=float((net[-1]/INITIAL_EQUITY-1)*100),
                gross_mdd_pct=mdd(gross), net_mdd_pct=mdd(net),
                gross_final_equity=float(gross[-1]), net_final_equity=float(net[-1]))


def _check_curve(values, length):
    if len(values) != length or not np.isfinite(values).all() or (np.asarray(values)<0).any():
        raise ValueError('Invalid or incomplete equity curve.')


def _evaluate_period(symbol, model_id, period, signals):
    """Run once from cash; reuse the existing cost model for each fixed scenario."""
    baseline = run_signal(symbol, signals, 0.)
    result = {}
    for rate in COST_RATES:
        net = apply_costs(baseline.gross, signals.date, baseline.trades, rate)
        run = Run(baseline.gross, net, baseline.exposure, baseline.trades)
        _check_curve(run.gross, len(signals)); _check_curve(net, len(signals))
        expected = INITIAL_EQUITY*prod((1+float(value)/100)*(1-rate)**2 for value in run.trades.return_pct)
        if not isclose(float(net[-1]), expected, rel_tol=1e-10, abs_tol=1e-7):
            raise ValueError('Net trade compounding does not reconcile with equity.')
        bg, bn = benchmark_curves(signals.close, rate)
        _check_curve(bg,len(signals)); _check_curve(bn,len(signals))
        row = dict(symbol=symbol, period=period, model_id=model_id, cost_rate=rate,
                   **_period(signals.date), initial_equity=INITIAL_EQUITY,
                   **run_metrics(run,rate), gross_final_equity=float(run.gross[-1]), net_final_equity=float(net[-1]),
                   buy_signal_count=int(signals.signal.eq('buy').sum()), sell_signal_count=int(signals.signal.eq('sell').sum()),
                   bh_gross_return_pct=float((bg[-1]/INITIAL_EQUITY-1)*100),
                   bh_net_return_pct=float((bn[-1]/INITIAL_EQUITY-1)*100), bh_gross_mdd_pct=mdd(bg), bh_net_mdd_pct=mdd(bn))
        _json_bytes(row)
        result[rate] = run, row
    return result


def _select_train(rows):
    candidates = [r for r in rows if r['period']=='train' and r['cost_rate']==SELECTION_COST and r['model_id'] in MODEL_IDS]
    if len(candidates)!=2 or {r['model_id'] for r in candidates}!=set(MODEL_IDS):
        raise ValueError('Selection needs both fixed models at the training reference cost.')
    return min(candidates, key=lambda r:(-r['net_return_pct'], r['net_mdd_pct'], r['model_id']))


def _portfolio(period, model_id, rate, dates, runs):
    if not runs:
        raise ValueError('A portfolio needs constituents.')
    for run in runs:
        _check_curve(run.gross,len(dates)); _check_curve(run.net,len(dates))
    gross = np.mean([run.gross for run in runs], axis=0)
    net = np.mean([run.net for run in runs], axis=0)
    row = dict(period=period, model_id=model_id, cost_rate=rate, **_period(pd.Series(dates)),
               constituents=len(runs), initial_equity=INITIAL_EQUITY, **_curve_metrics(gross,net),
               trade_count=sum(len(run.trades) for run in runs) if model_id!='buy-and-hold' else None)
    series = [dict(period=period, model_id=model_id, cost_rate=rate, date=_day(day),
                   equity=float(n), gross_equity=float(g)) for day,g,n in zip(dates,gross,net,strict=True)]
    _json_bytes(row)
    return row, series


def _finite_number(value):
    try:
        return type(value) in (int,float) and isfinite(value)
    except OverflowError:
        return False


def _reference_replay(reference, metadata, stock_rows):
    if reference is None:
        return []
    full = metadata['periods']['full']
    ref_meta = reference.get('metadata', {})
    windows = reference.get('windows', [])
    records = reference.get('stock_results', [])
    reason = None
    rate = ref_meta.get('cost_rate') if type(ref_meta) is dict else None
    if not _finite_number(rate) or rate not in COST_RATES:
        reason = 'reference_cost_not_in_scenarios'
    full_windows = [w for w in windows if type(w) is dict and w.get('id')=='full' and w.get('kind')=='full'] if type(windows) is list else []
    if reason is None and (len(full_windows)!=1 or any(full_windows[0].get(key)!=full[expected]
            for key,expected in [('start_date','start_date'),('end_date','end_date'),('length','observations')])):
        reason = 'reference_full_period_incompatible'
    if reason is None and (ref_meta.get('eligible_start')!=full['start_date']
            or ref_meta.get('as_of')!=full['end_date'] or type(ref_meta.get('eligible_rows')) is not int
            or ref_meta['eligible_rows']!=full['observations']
            or ('raw_rows' in ref_meta and ref_meta['raw_rows']!=metadata['raw_rows'])
            or ('raw_start' in ref_meta and ref_meta['raw_start']!=metadata['raw_start'])):
        reason = 'reference_metadata_incompatible'
    if type(records) is not list:
        reason = 'reference_stock_results_missing'
    replay = []
    for symbol in metadata['symbols']:
        entry = dict(symbol=symbol, status='not_comparable', reason=reason, cost_rate=rate if _finite_number(rate) else None, deltas={})
        matches = [r for r in records if type(r) is dict and r.get('symbol')==symbol and r.get('model_id')=='golden-cross' and r.get('window_id')=='full'] if type(records) is list else []
        if reason is not None:
            replay.append(entry); continue
        if len(matches)!=1:
            entry['reason']='reference_stock_missing_or_ambiguous'
        else:
            old = matches[0]
            if old.get('kind')!='full' or any(old.get(key)!=full[expected] for key,expected in [('start_date','start_date'),('end_date','end_date'),('length','observations')]):
                entry['reason']='reference_stock_period_incompatible'
            elif (any(not _finite_number(old.get(key)) for key in REPLAY_FIELDS)
                  or type(old['trade_count']) is not int or old['trade_count']<0):
                entry['reason']='reference_metrics_invalid'
            else:
                current = next(r for r in stock_rows if r['symbol']==symbol and r['period']=='full' and r['model_id']=='golden-cross' and r['cost_rate']==rate)
                delta = {key:current[key]-old[key] for key in REPLAY_FIELDS}
                equal = all(delta[key]==0 if key=='trade_count' else abs(delta[key])<=1e-8 for key in REPLAY_FIELDS)
                entry.update(status='match' if equal else 'mismatch', reason=None, deltas=delta,
                             reference={key:old[key] for key in REPLAY_FIELDS}, current={key:current[key] for key in REPLAY_FIELDS})
        replay.append(entry)
    return replay


def _load_reference(path):
    if path is None:
        return None, None
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Reference results must be an explicit regular JSON file.')
    raw = path.read_bytes()
    def invalid_constant(_):
        raise ValueError('Nonfinite reference JSON.')
    try:
        data = json.loads(raw, parse_constant=invalid_constant)
        if type(data) is not dict:
            raise ValueError('Reference root must be an object.')
    except (ValueError, UnicodeError):
        raise ValueError('Invalid reference results JSON.') from None
    return data, dict(basename=path.name, sha256=sha256(raw).hexdigest())


def _trade_rows(symbol, period, model_id, rate, trades):
    for trade in trades.itertuples():
        yield dict(symbol=symbol, period=period, model_id=model_id, cost_rate=rate,
                   entry_signal_date=_day(trade.entry_signal_date), entry_date=_day(trade.entry_date),
                   entry_price=float(trade.entry_price), exit_signal_date=_day(trade.exit_signal_date),
                   exit_date=_day(trade.exit_date), exit_price=float(trade.exit_price),
                   gross_return_pct=float(trade.return_pct), net_return_pct=((1+float(trade.return_pct)/100)*(1-rate)**2-1)*100,
                   holding_days=int(trade.holding_days), exit_reason=trade.exit_reason)


def _write_gzip_csv(path, columns, rows):
    with path.open('wb') as raw, gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0) as zipped:
        with TextIOWrapper(zipped,encoding='utf-8',newline='') as text:
            writer = csv.DictWriter(text,fieldnames=columns)
            writer.writeheader(); writer.writerows(rows)


def run_study(prices_dir, output_dir, *, reference_results=None):
    """Validate/compute first, reserve a new directory, publish completion last."""
    output = Path(output_dir)
    if os.path.lexists(output):
        raise FileExistsError('Choose a new output directory.')
    prices, sources, raw_files = _load_prices(prices_dir)
    reference, reference_source = _load_reference(reference_results)
    parameters = {mid:resolve_backtest_parameters(mid) for mid in MODEL_IDS}
    signals = {symbol:build_model_signals(frame) for symbol,frame in prices.items()}
    dates = next(iter(prices.values())).date
    # Current trend mean and previous long mean must both be available.
    ready_index = max(int(parameters['golden-cross-trend']['trend_window'])-1,
                      int(parameters['golden-cross']['long_window']))
    eligible = len(dates)-ready_index
    split = eligible*7//10
    if split<2 or eligible-split<2:
        raise ValueError('Training and validation each need at least two ready observations.')
    spans = {'full':(ready_index,len(dates)), 'train':(ready_index,ready_index+split),
             'validation':(ready_index+split,len(dates))}
    period_dates = {key:dates.iloc[a:b].reset_index(drop=True) for key,(a,b) in spans.items()}
    for frames in signals.values():
        for frame in frames.values():
            required = ['ma_5','ma_20','ma_60','prev_ma_5','prev_ma_20']
            if not np.isfinite(frame.iloc[ready_index:][required].to_numpy(dtype=float)).all():
                raise ValueError('Close-derived SMA evidence must be finite after common warmup.')
    metadata = dict(schema_version=1, status='completed', generated_at=datetime.now(UTC).isoformat(),
                    symbols=list(prices), raw_rows=len(dates), raw_start=_day(dates.iloc[0]), raw_end=_day(dates.iloc[-1]),
                    eligible_rows=eligible, warmup_observations=ready_index, initial_equity=INITIAL_EQUITY,
                    train_fraction=.7, selection_cost_rate=SELECTION_COST,
                    periods={key:_period(value) for key,value in period_dates.items()}, inputs=sources,
                    reference=reference_source, runtime=dict(pandas=pd.__version__,numpy=np.__version__))
    runs, benchmarks, stock_rows, trades = {}, {}, [], []
    for symbol,frames in signals.items():
        for period,(a,b) in spans.items():
            for rate in COST_RATES:
                gross,net = benchmark_curves(prices[symbol].iloc[a:b].close,rate)
                benchmarks[symbol,period,rate] = Run(gross,net,np.ones(b-a),pd.DataFrame(columns=['exit_reason']))
            for model_id,frame in frames.items():
                for rate,(run,row) in _evaluate_period(symbol,model_id,period,frame.iloc[a:b].reset_index(drop=True)).items():
                    runs[symbol,period,model_id,rate]=run
                    stock_rows.append(row)
                    trades.extend(_trade_rows(symbol,period,model_id,rate,run.trades))
    lookup = {(r['symbol'],r['period'],r['model_id'],r['cost_rate']):r for r in stock_rows}
    selections, choices = [], {}
    for symbol in prices:
        chosen = _select_train([r for r in stock_rows if r['symbol']==symbol])
        choices[symbol]=chosen['model_id']
        validation = lookup[symbol,'validation',chosen['model_id'],SELECTION_COST]
        selections.append(dict(symbol=symbol,selected_model_id=chosen['model_id'],selection_cost_rate=SELECTION_COST,
                               train_net_return_pct=chosen['net_return_pct'],train_net_mdd_pct=chosen['net_mdd_pct'],
                               validation_net_return_pct=validation['net_return_pct'],validation_net_mdd_pct=validation['net_mdd_pct'],
                               validation_trade_count=validation['trade_count']))
    portfolio_rows, portfolio_series = [], []
    for period in spans:
        for rate in COST_RATES:
            models = [*MODEL_IDS,'buy-and-hold'] + (['train-selected'] if period=='validation' else [])
            for model_id in models:
                if model_id=='buy-and-hold':
                    selected = [benchmarks[symbol,period,rate] for symbol in prices]
                else:
                    selected = [runs[symbol,period,choices[symbol] if model_id=='train-selected' else model_id,rate] for symbol in prices]
                row,series = _portfolio(period,model_id,rate,period_dates[period],selected)
                portfolio_rows.append(row); portfolio_series.extend(series)
    assumptions = dict(execution='next observed close; final observation liquidation', fractional_full_reinvestment=True,
                       independent_cash_reset=['full','train','validation'], indicator_history='full supplied past closes; no future values',
                       cost_rates=list(COST_RATES),cost_unit='combined one-way hypothetical proportional deduction per fill',
                       actual_broker_fees_or_tax=False, fees_change_signals_or_fill_prices=False,
                       portfolio='equal initial capital; arithmetic mean of constituent equity; no rebalancing',
                       selection='per symbol: train net return descending, MDD ascending, ID ascending at cost 0.001',
                       research_scope='historical within-dataset strategy selection simulation; no live/future OOS success claim',
                       reference_replay='aggregate metrics only; saved-signal and original-price revision audits are separate')
    payload = dict(metadata=metadata,assumptions=assumptions,parameters=parameters,stock_rows=stock_rows,
                   portfolio_rows=portfolio_rows,selection_rows=selections,
                   reference_replay=_reference_replay(reference,metadata,stock_rows),portfolio_series=portfolio_series)
    completed = _json_bytes(payload)
    _json_bytes(trades)
    package = Path(__file__).resolve().parents[1]
    code_hashes = {name:sha256((package/name).read_bytes()).hexdigest() for name in CODE_FILES}

    def signal_records():
        for symbol,frames in signals.items():
            for model_id,frame in frames.items():
                for index,row in enumerate(frame.to_dict('records')):
                    values = {key:None if pd.isna(row.get(key)) else float(row[key]) for key in SIGNAL_COLUMNS[3:9]}
                    yield dict(symbol=symbol,model_id=model_id,date=_day(row['date']),**values,
                               signal=row['signal'],signal_reason=row['signal_reason'],eligible=index>=ready_index)

    def equity_records():
        for (symbol,period,model_id,rate),run in runs.items():
            benchmark = benchmarks[symbol,period,rate]
            for index,day in enumerate(period_dates[period]):
                yield dict(symbol=symbol,period=period,model_id=model_id,cost_rate=rate,date=_day(day),
                           gross_equity=float(run.gross[index]),net_equity=float(run.net[index]),
                           invested_fraction=float(run.exposure[index]),bh_gross_equity=float(benchmark.gross[index]),
                           bh_net_equity=float(benchmark.net[index]))

    # No destination is created until all input, period, metric and JSON checks pass.
    output.mkdir(parents=True,exist_ok=False)
    (output/'inputs').mkdir()
    for name,raw in raw_files.items():
        (output/'inputs'/name).write_bytes(raw)
    _write_gzip_csv(output/'signals.csv.gz',SIGNAL_COLUMNS,signal_records())
    _write_gzip_csv(output/'equity.csv.gz',EQUITY_COLUMNS,equity_records())
    pd.DataFrame(trades,columns=TRADE_COLUMNS).to_csv(output/'trades.csv',index=False)
    for name,rows in [('summary',stock_rows),('portfolios',portfolio_rows),('selections',selections)]:
        pd.DataFrame(rows).to_csv(output/(name+'.csv'),index=False)
    written = ['signals.csv.gz','equity.csv.gz','trades.csv','summary.csv','portfolios.csv','selections.csv']
    manifest = dict(schema_version=1,completion_artifact='comparison.json',inputs=sources,
                    parameters=parameters,conditions={key:value for key,value in metadata.items() if key not in ('status','inputs','reference')},
                    assumptions=assumptions,reference=reference_source,algorithm_sha256=code_hashes,
                    outputs_sha256={name:sha256((output/name).read_bytes()).hexdigest() for name in written})
    manifest['outputs_sha256']['comparison.json']=sha256(completed).hexdigest()
    (output/'manifest.json').write_bytes(_json_bytes(manifest))
    # The sole completion marker is published atomically after every other artifact.
    pending = output/'comparison.pending'
    pending.write_bytes(completed)
    pending.replace(output/'comparison.json')
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prices-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--reference-results',type=Path)
    args = parser.parse_args(argv)
    try:
        result = run_study(args.prices_dir,args.output_dir,reference_results=args.reference_results)
    except (ValueError,TypeError,OSError,OverflowError):
        parser.exit(2,'Study failed. Check explicit price snapshots, compatible reference data and a new output directory.\n')
    print(json.dumps(dict(status='completed',symbols=len(result['metadata']['symbols']),
                         eligible_rows=result['metadata']['eligible_rows'],
                         periods=result['metadata']['periods'],stock_rows=len(result['stock_rows'])),allow_nan=False))


if __name__=='__main__':
    main()
