"""Bounded, read-only reader for the completed Q02/Q03 research formats.

No producer, broker, database or dashboard state is imported here. Paths inside
manifests are never general-purpose paths; only fixed output names and exact
input snapshot basenames can be opened, relative to no-follow directory FDs.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from contextlib import contextmanager
import csv
from dataclasses import dataclass
from datetime import date, datetime
import gzip
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import stat
from threading import Lock
from types import MappingProxyType
import zlib


MAX_JSON_BYTES = 32 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_PROVENANCE_BYTES = 1024 * 1024
MAX_OUTPUT_BYTES = 512 * 1024 * 1024
MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_EQUITY_BYTES = 64 * 1024 * 1024
MAX_EQUITY_ROWS = 500_000
MAX_CACHED_EQUITY_RUNS = 2
MAX_CACHED_EQUITY_ROWS = 200_000
MODELS = ('golden-cross', 'golden-cross-trend')
PORTFOLIO_MODELS = (*MODELS, 'buy-and-hold', 'train-selected')
COSTS = (0., .001, .003)
PARAMETERS = {'golden-cross': {'short_window': 5, 'long_window': 20},
              'golden-cross-trend': {'short_window': 5, 'long_window': 20, 'trend_window': 60}}
OUTPUTS = frozenset(('signals.csv.gz', 'equity.csv.gz', 'trades.csv', 'summary.csv',
                     'portfolios.csv', 'selections.csv', 'comparison.json'))
METRICS = ('gross_return_pct', 'net_return_pct', 'gross_mdd_pct', 'net_mdd_pct')
STOCK_METRICS = ('forced_exit_count', 'exposure_pct', 'win_rate_net_pct',
                 'buy_signal_count', 'sell_signal_count', 'bh_gross_return_pct',
                 'bh_net_return_pct', 'bh_gross_mdd_pct', 'bh_net_mdd_pct')
STABILITY_METRICS = ('mean_net_return_pct', 'median_net_return_pct', 'min_net_return_pct',
                     'max_net_return_pct', 'worst_fold_mdd_pct', 'profitable_folds',
                     'beat_golden_folds', 'trade_count_sum')
EQUITY_COLUMNS = ('symbol', 'period', 'model_id', 'cost_rate', 'date', 'gross_equity',
                  'net_equity', 'invested_fraction', 'bh_gross_equity', 'bh_net_equity')
StockCurves = Mapping[tuple[str, str, str, float, str], tuple[Mapping[str, str | float], ...]]
_equity_cache: OrderedDict[tuple[str, int, int], tuple[int, StockCurves]] = OrderedDict()
_equity_cache_lock = Lock()


@dataclass(frozen=True)
class ResearchRun:
    run_id: str
    kind: str
    fingerprint: str
    metadata: dict
    bounds: dict
    portfolio_rows: tuple[dict, ...]
    stock_rows: tuple[dict, ...]
    series: tuple[dict, ...]
    stock_series: StockCurves
    selection_rows: tuple[dict, ...]
    stability_rows: tuple[dict, ...]
    symbol_names: dict[str, str]
    analysis_date: str | None


@dataclass(frozen=True)
class ResearchRead:
    status: str
    run: ResearchRun | None = None


@dataclass(frozen=True)
class ResearchIndex:
    runs: tuple[ResearchRun, ...]
    issues: tuple[str, ...]


class _Invalid(ValueError):
    def __init__(self, status='corrupt'):
        self.status = status


def _require(condition, status='corrupt'):
    if not condition:
        raise _Invalid(status)


def _number(value):
    _require(type(value) in (int, float))
    _require(math.isfinite(value))
    return value


def _integer(value, minimum=0, maximum=1_000_000):
    _require(type(value) is int and minimum <= value <= maximum)
    return value


def _day(value):
    _require(type(value) is str and len(value) == 10)
    _require(date.fromisoformat(value).isoformat() == value)
    return value


def _same(left, right):
    _require(math.isclose(_number(left), _number(right), rel_tol=1e-9, abs_tol=1e-7))


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _finite_tree(value):
    if type(value) is float:
        _number(value)
    elif isinstance(value, dict):
        for item in value.values():
            _finite_tree(item)
    elif isinstance(value, list):
        for item in value:
            _finite_tree(item)


def _json(raw):
    def invalid_constant(value):
        raise _Invalid()
    result = json.loads(raw, object_pairs_hook=_pairs, parse_constant=invalid_constant)
    _require(isinstance(result, dict))
    _finite_tree(result)
    return result


@contextmanager
def _directory(path, parent=None):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(path, flags, dir_fd=parent)
    try:
        _require(stat.S_ISDIR(os.fstat(fd).st_mode))
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _root(root):
    path = Path(os.path.abspath(root))
    # Reject symlink ancestors too, rather than silently resolving a root alias.
    for part in (path, *path.parents):
        _require(not part.is_symlink())
    with _directory(path) as fd:
        yield fd


@contextmanager
def _file(parent, name, limit):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                 dir_fd=parent)
    try:
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and info.st_size <= limit)
        yield fd
    finally:
        os.close(fd)


def _read(parent, name, limit):
    with _file(parent, name, limit) as fd:
        chunks, total = [], 0
        while chunk := os.read(fd, min(65536, limit + 1 - total)):
            total += len(chunk)
            _require(total <= limit)
            chunks.append(chunk)
        return b''.join(chunks)


def _hash(parent, name, digest, limit=MAX_OUTPUT_BYTES):
    _require(type(digest) is str and re.fullmatch(r'[a-f0-9]{64}', digest))
    hasher, total = sha256(), 0
    with _file(parent, name, limit) as fd:
        while chunk := os.read(fd, 65536):
            total += len(chunk)
            _require(total <= limit)
            hasher.update(chunk)
    _require(hasher.hexdigest() == digest)


def _span(raw):
    start, end = _day(raw['start_date']), _day(raw['end_date'])
    count = _integer(raw['observations'], 2)
    _require(start < end)
    return {'start_date': start, 'end_date': end, 'observations': count}


def _metadata(payload):
    raw = payload['metadata']
    _require(type(raw['schema_version']) is int and raw['schema_version'] == 1, 'unsupported')
    _require(raw['status'] == 'completed', 'incomplete')
    study = raw.get('study_type')
    _require(study is None or study == 'golden-trend-walk-forward', 'unsupported')
    kind = 'q02' if study is None else 'q03'
    _require('study_type' not in raw if kind == 'q02' else True, 'unsupported')
    symbols = raw['symbols']
    _require(isinstance(symbols, list) and 1 <= len(symbols) <= 1000)
    _require(all(type(s) is str and re.fullmatch(r'\d{6}', s, re.ASCII) for s in symbols))
    _require(len(set(symbols)) == len(symbols))
    stamp = datetime.fromisoformat(raw['generated_at'])
    _require(stamp.tzinfo is not None and stamp.utcoffset() is not None)
    meta = {'symbols': symbols.copy(), 'generated_at': stamp.isoformat(),
            'raw_start': _day(raw['raw_start']), 'raw_end': _day(raw['raw_end']),
            'raw_rows': _integer(raw['raw_rows'], 63),
            'eligible_rows': _integer(raw['eligible_rows'], 4),
            'warmup_observations': _integer(raw['warmup_observations']),
            'initial_equity': _number(raw['initial_equity'])}
    _require(meta['raw_start'] < meta['raw_end'] and meta['warmup_observations'] == 59)
    _require(meta['eligible_rows'] == meta['raw_rows'] - 59 and meta['initial_equity'] == 1_000_000)
    bounds = {}
    if kind == 'q02':
        _require(set(raw['periods']) == {'full', 'train', 'validation'}, 'unsupported')
        _require(raw['train_fraction'] == .7 and raw['selection_cost_rate'] == .001)
        for period, value in raw['periods'].items():
            bounds['', period] = _span(value)
        full, train, validation = (bounds['', p] for p in ('full', 'train', 'validation'))
        _require(full['observations'] == meta['eligible_rows'])
        _require(train['observations'] == meta['eligible_rows'] * 7 // 10)
        _require(full['observations'] == train['observations'] + validation['observations'])
        _require(full['start_date'] == train['start_date'] and full['end_date'] == validation['end_date'])
        _require(train['end_date'] < validation['start_date'])
    else:
        train_count = _integer(raw['train_observations'], 2)
        val_count = _integer(raw['validation_observations'], 2)
        count = _integer(raw['fold_count'], 1, 1000)
        _require(raw['step_observations'] == val_count and raw['validation_observations_total'] == count * val_count)
        _require(count == (meta['eligible_rows'] - train_count) // val_count)
        folds = payload['folds']
        _require(len(folds) == count)
        last_end = None
        for i, fold in enumerate(folds):
            fid = f'fold-{i + 1:02d}'
            _require(fold['fold_id'] == fid)
            for period, start, size in [('train', 59 + i * val_count, train_count),
                                        ('validation', 59 + i * val_count + train_count, val_count)]:
                value = fold[period]
                _require(value['start_index'] == start and value['end_index_exclusive'] == start + size)
                bounds[fid, period] = _span(value)
                _require(value['observations'] == size)
            _require(bounds[fid, 'train']['end_date'] < bounds[fid, 'validation']['start_date'])
            if last_end:
                _require(last_end < bounds[fid, 'validation']['start_date'])
            last_end = bounds[fid, 'validation']['end_date']
        tail = raw['unused_tail']
        tail_count = meta['eligible_rows'] - train_count - count * val_count
        _require(_integer(tail['observations']) == tail_count and tail_count < val_count)
        if tail_count:
            _require(last_end < _day(tail['start_date']) <= _day(tail['end_date']) == meta['raw_end'])
        else:
            _require(tail['start_date'] is None and tail['end_date'] is None and last_end == meta['raw_end'])
        meta.update(fold_count=count, train_observations=train_count, validation_observations=val_count,
                    unused_tail={k: tail[k] for k in ('observations', 'start_date', 'end_date')})
    _require(all(meta['raw_start'] < s['start_date'] < s['end_date'] <= meta['raw_end'] for s in bounds.values()))
    return kind, meta, bounds


def _row_key(row, kind, stock=False):
    fold = row['fold_id'] if kind == 'q03' else ''
    _require(type(fold) is str)
    cost = _number(row['cost_rate'])
    _require(cost in COSTS)
    result = (fold, row['period'], row['model_id'], cost)
    return (*result, row['symbol']) if stock else result


def _rows(raw_rows, kind, meta, bounds, stock):
    symbols = meta['symbols']
    spans = [(fold, period, span) for (fold, period), span in bounds.items()
             if stock or kind != 'q03' or period == 'validation']
    expected_count = sum((2 if stock else 4 if period == 'validation' else 3)
                         * len(COSTS) * (len(symbols) if stock else 1)
                         for _, period, _ in spans)
    _require(isinstance(raw_rows, list) and len(raw_rows) == expected_count <= MAX_EQUITY_ROWS)
    wanted = {}
    for fold, period, span in spans:
        models = MODELS if stock else PORTFOLIO_MODELS if period == 'validation' else PORTFOLIO_MODELS[:3]
        for model in models:
            for cost in COSTS:
                for symbol in symbols if stock else [None]:
                    key = (fold, period, model, cost, symbol) if stock else (fold, period, model, cost)
                    wanted[key] = span
    _require(isinstance(raw_rows, list) and len(raw_rows) == len(wanted) <= MAX_EQUITY_ROWS)
    rows, lookup = [], {}
    for raw in raw_rows:
        key = _row_key(raw, kind, stock)
        _require(key in wanted and key not in lookup)
        span = wanted[key]
        _require(all(raw[k] == v for k, v in span.items()))
        _same(raw['initial_equity'], meta['initial_equity'])
        row = {k: raw[k] for k in ('period', 'model_id', 'cost_rate', *span)}
        row['fold_id'] = key[0]
        row['initial_equity'] = meta['initial_equity']
        if stock:
            row['symbol'] = raw['symbol']
        else:
            _require(raw['constituents'] == len(symbols))
        for metric in METRICS:
            row[metric] = _number(raw[metric])
            if 'mdd' in metric:
                _require(0 <= row[metric] <= 100)
        for unit in ('gross', 'net'):
            equity = _number(raw[f'{unit}_final_equity'])
            _require(equity >= 0)
            _same((equity / meta['initial_equity'] - 1) * 100, row[f'{unit}_return_pct'])
            row[f'{unit}_final_equity'] = equity
        row['trade_count'] = None if raw['trade_count'] is None and not stock and raw['model_id'] == 'buy-and-hold' else _integer(raw['trade_count'])
        if stock:
            for metric in STOCK_METRICS:
                value = raw[metric]
                row[metric] = None if metric == 'win_rate_net_pct' and value is None else _number(value)
            for metric in ('buy_signal_count', 'sell_signal_count', 'forced_exit_count'):
                _integer(row[metric])
            for metric in ('bh_gross_mdd_pct', 'bh_net_mdd_pct', 'exposure_pct', 'win_rate_net_pct'):
                _require(row[metric] is None or 0 <= row[metric] <= 100)
        rows.append(row)
        lookup[key] = row
    return tuple(rows), lookup


def _series(raw_series, kind, rows):
    _require(isinstance(raw_series, list) and len(raw_series) == sum(r['observations'] for r in rows.values()))
    grouped = {k: [] for k in rows}
    cleaned = []
    for raw in raw_series:
        key = _row_key(raw, kind)
        _require(key in rows)
        item = {'fold_id': key[0], 'period': key[1], 'model_id': key[2], 'cost_rate': key[3],
                'date': _day(raw['date']), 'equity': _number(raw['equity']),
                'gross_equity': _number(raw['gross_equity'])}
        _require(item['equity'] >= 0 and item['gross_equity'] >= 0)
        grouped[key].append(item)
        cleaned.append(item)
    dates_by_span = {}
    for key, series in grouped.items():
        row = rows[key]
        dates = [r['date'] for r in series]
        _require(len(dates) == row['observations'] and dates == sorted(set(dates)))
        _require(dates[0] == row['start_date'] and dates[-1] == row['end_date'])
        _same(series[-1]['equity'], row['net_final_equity'])
        _same(series[-1]['gross_equity'], row['gross_final_equity'])
        span = key[:2]
        _require(span not in dates_by_span or dates_by_span[span] == dates)
        dates_by_span[span] = dates
    return tuple(cleaned), dates_by_span


def _selections(raw_rows, kind, meta, bounds, stocks):
    expected = {(fold, symbol) for fold, period in bounds if period == 'validation' for symbol in meta['symbols']}
    _require(len(raw_rows) == len(expected))
    result, seen = [], set()
    fields = ('train_net_return_pct', 'train_net_mdd_pct', 'validation_net_return_pct',
              'validation_net_mdd_pct', 'validation_trade_count')
    for raw in raw_rows:
        fold = raw['fold_id'] if kind == 'q03' else ''
        key = (fold, raw['symbol'])
        _require(key in expected and key not in seen and raw['selected_model_id'] in MODELS)
        _require(raw['selection_cost_rate'] == .001)
        row = {'fold_id': fold, 'symbol': key[1], 'selected_model_id': raw['selected_model_id']}
        for field in fields:
            value = _number(raw[field])
            period, metric = field.split('_', 1)
            saved = stocks[fold, period, raw['selected_model_id'], .001, key[1]][metric]
            _same(value, saved)
            row[field] = value
        seen.add(key)
        result.append(row)
    return tuple(result)


def _stability(raw_rows, count):
    _require(len(raw_rows) == 12)
    seen, rows = set(), []
    for raw in raw_rows:
        key = raw['model_id'], _number(raw['cost_rate'])
        _require(key[0] in PORTFOLIO_MODELS and key[1] in COSTS and key not in seen)
        _require(raw['fold_count'] == count)
        row = {'model_id': key[0], 'cost_rate': key[1], 'fold_count': count}
        for metric in STABILITY_METRICS:
            row[metric] = None if metric == 'trade_count_sum' and key[0] == 'buy-and-hold' and raw[metric] is None else _number(raw[metric])
        _require(row['min_net_return_pct'] <= row['median_net_return_pct'] <= row['max_net_return_pct'])
        _require(row['min_net_return_pct'] <= row['mean_net_return_pct'] <= row['max_net_return_pct'])
        _require(0 <= row['worst_fold_mdd_pct'] <= 100)
        for metric in ('profitable_folds', 'beat_golden_folds'):
            _integer(row[metric], 0, count)
        if row['trade_count_sum'] is not None:
            _integer(row['trade_count_sum'])
        seen.add(key)
        rows.append(row)
    return tuple(rows)


def _equity(parent, kind, stocks, portfolio_dates, digest) -> StockCurves:
    """Stream bounded decompression; validate the full grid, not only a UI slice."""
    expected = sum(r['observations'] for r in stocks.values())
    _require(expected <= MAX_EQUITY_ROWS)
    groups = {key: [] for key in stocks}
    columns = (('fold_id',) if kind == 'q03' else ()) + EQUITY_COLUMNS
    with _file(parent, 'equity.csv.gz', MAX_INPUT_BYTES) as fd:
        # Hash and decompress the same open inode. Renaming a bundle between
        # these steps must not substitute unchecked compressed content.
        hasher, size = sha256(), 0
        while chunk := os.read(fd, 65536):
            size += len(chunk)
            _require(size <= MAX_INPUT_BYTES)
            hasher.update(chunk)
        _require(hasher.hexdigest() == digest)
        os.lseek(fd, 0, os.SEEK_SET)
        with os.fdopen(os.dup(fd), 'rb') as raw, gzip.GzipFile(fileobj=raw, mode='rb') as zipped:
            def lines():
                total = 0
                while line := zipped.readline(8193):
                    total += len(line)
                    _require(total <= MAX_EQUITY_BYTES and len(line) <= 8192)
                    yield line.decode('utf-8')
            reader = csv.DictReader(lines())
            _require(tuple(reader.fieldnames or ()) == columns)
            count = 0
            for raw_row in reader:
                count += 1
                _require(count <= expected and None not in raw_row and None not in raw_row.values())
                row = dict(raw_row)
                row['cost_rate'] = float(row['cost_rate'])
                key = _row_key(row, kind, True)
                _require(key in groups)
                point = {'date': _day(row['date'])}
                for field in ('gross_equity', 'net_equity', 'bh_gross_equity', 'bh_net_equity', 'invested_fraction'):
                    point[field] = _number(float(row[field]))
                    _require(point[field] >= 0)
                _require(point['invested_fraction'] <= 1)
                groups[key].append(MappingProxyType(point))
            _require(count == expected)
    same_dates, benchmarks = dict(portfolio_dates), {}
    for key, points in groups.items():
        row = stocks[key]
        dates = [p['date'] for p in points]
        _require(len(dates) == row['observations'] and dates == sorted(set(dates)))
        _require(dates[0] == row['start_date'] and dates[-1] == row['end_date'])
        span = key[:2]
        _require(span not in same_dates or same_dates[span] == dates)
        same_dates[span] = dates
        for unit in ('net', 'gross'):
            _same(points[-1][f'{unit}_equity'], row[f'{unit}_final_equity'])
            _same((points[-1][f'bh_{unit}_equity'] / row['initial_equity'] - 1) * 100, row[f'bh_{unit}_return_pct'])
        bh_key = (*key[:2], key[3], key[4])
        bh = [(p['bh_net_equity'], p['bh_gross_equity']) for p in points]
        _require(bh_key not in benchmarks or benchmarks[bh_key] == bh)
        benchmarks[bh_key] = bh
    if kind == 'q02':
        _require(same_dates['', 'full'] == same_dates['', 'train'] + same_dates['', 'validation'])
    return MappingProxyType({key: tuple(points) for key, points in groups.items()})


def _verified_curves(parent, kind, stocks, portfolio_dates, digest, fingerprint) -> StockCurves:
    # _load checks the current bytes of every required file before calling here.
    # The fingerprint covers the manifest and comparison used to validate the curves.
    key = fingerprint, MAX_EQUITY_BYTES, MAX_EQUITY_ROWS
    with _equity_cache_lock:
        cached = _equity_cache.get(key)
        if cached is not None:
            _equity_cache.move_to_end(key)
            return cached[1]

    curves = _equity(parent, kind, stocks, portfolio_dates, digest)
    rows = sum(map(len, curves.values()))
    if rows <= MAX_CACHED_EQUITY_ROWS:
        with _equity_cache_lock:
            _equity_cache[key] = rows, curves
            _equity_cache.move_to_end(key)
            while (len(_equity_cache) > MAX_CACHED_EQUITY_RUNS or
                   sum(count for count, _ in _equity_cache.values()) > MAX_CACHED_EQUITY_ROWS):
                _equity_cache.popitem(last=False)
    return curves


def _provenance(parent, symbols):
    try:
        info = os.stat('source-provenance.json', dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return {}, None
    _require(stat.S_ISREG(info.st_mode))
    raw = _json(_read(parent, 'source-provenance.json', MAX_PROVENANCE_BYTES))
    names = raw.get('symbol_names', {})
    _require(isinstance(names, dict))
    clean = {}
    for symbol in symbols:
        name = names.get(symbol)
        if type(name) is str and 0 < len(name) <= 60 and all(ord(c) >= 32 for c in name):
            clean[symbol] = name
    analysis = raw.get('analysis_date')
    return clean, _day(analysis) if analysis is not None else None


def _load(parent, run_id):
    # Completion is published last by the producers.
    try:
        comparison = _read(parent, 'comparison.json', MAX_JSON_BYTES)
        manifest_bytes = _read(parent, 'manifest.json', MAX_MANIFEST_BYTES)
    except FileNotFoundError:
        raise _Invalid('incomplete') from None
    manifest, payload = _json(manifest_bytes), _json(comparison)
    _require(type(manifest['schema_version']) is int and manifest['schema_version'] == 1, 'unsupported')
    _require(manifest['completion_artifact'] == 'comparison.json')
    kind, meta, bounds = _metadata(payload)
    expected = OUTPUTS | ({'stability.csv'} if kind == 'q03' else set())
    hashes = manifest['outputs_sha256']
    _require(isinstance(hashes, dict) and set(hashes) == expected)
    _require(payload['parameters'] == PARAMETERS == manifest['parameters'])
    assumptions = payload['assumptions']
    _require(assumptions == manifest['assumptions'] and assumptions['cost_rates'] == list(COSTS))
    _require(assumptions['actual_broker_fees_or_tax'] is False)
    if kind == 'q03':
        _require(assumptions['selection_cost_rate'] == .001)
    conditions = {k: v for k, v in payload['metadata'].items() if k not in ('status', 'inputs', 'reference')}
    _require(manifest['conditions'] == conditions)
    if kind == 'q03':
        _require(manifest['folds'] == payload['folds'])
    for name in sorted(expected):
        _hash(parent, name, hashes[name], MAX_INPUT_BYTES if name == 'equity.csv.gz' else MAX_OUTPUT_BYTES)
    _require(sha256(comparison).hexdigest() == hashes['comparison.json'])
    inputs = manifest['inputs']
    _require(isinstance(inputs, list) and len(inputs) == len(meta['symbols']))
    seen = set()
    with _directory('inputs', parent) as input_fd:
        for item in inputs:
            symbol = item['symbol']
            _require(symbol in meta['symbols'] and symbol not in seen)
            name = f'{symbol}_prices.csv'
            _require(item['basename'] == name and item['snapshot_file'] == f'inputs/{name}')
            _require(item['rows'] == meta['raw_rows'] and item['start_date'] == meta['raw_start'] and item['end_date'] == meta['raw_end'])
            _hash(input_fd, name, item['sha256'], MAX_INPUT_BYTES)
            seen.add(symbol)
    if kind == 'q02':
        _require(payload['metadata']['inputs'] == inputs)
    stocks, stock_lookup = _rows(payload['stock_rows'], kind, meta, bounds, True)
    portfolios, portfolio_lookup = _rows(payload['portfolio_rows'], kind, meta, bounds, False)
    series, dates = _series(payload['portfolio_series'], kind, portfolio_lookup)
    selections = _selections(payload['selection_rows'], kind, meta, bounds, stock_lookup)
    stability = _stability(payload['stability_rows'], meta['fold_count']) if kind == 'q03' else ()
    names, analysis = _provenance(parent, meta['symbols'])
    fingerprint = sha256(manifest_bytes + comparison).hexdigest()
    stock_series = _verified_curves(parent, kind, stock_lookup, dates, hashes['equity.csv.gz'], fingerprint)
    return ResearchRun(run_id, kind, fingerprint, meta, bounds,
                       portfolios, stocks, series, stock_series, selections, stability, names, analysis)


def load_research_run(root: Path, run_id: str) -> ResearchRead:
    """Read one immediate run. Failures expose only a stable safe status code."""
    try:
        _require(type(run_id) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', run_id))
        with _root(root) as root_fd, _directory(run_id, root_fd) as run_fd:
            return ResearchRead('ready', _load(run_fd, run_id))
    except _Invalid as error:
        return ResearchRead(error.status)
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError, EOFError, csv.Error, zlib.error):
        return ResearchRead('corrupt')


def discover_research_runs(root: Path) -> ResearchIndex:
    """Discover immediate directories and validate current files before reuse."""
    try:
        with _root(root) as root_fd:
            with os.scandir(root_fd) as entries:
                candidates = []
                for entry in entries:
                    if entry.is_symlink():
                        candidates.append((entry.name, True))
                    elif entry.is_dir(follow_symlinks=False):
                        with _directory(entry.name, root_fd) as candidate_fd:
                            markers = []
                            for marker in ('manifest.json', 'comparison.json'):
                                try:
                                    os.stat(marker, dir_fd=candidate_fd, follow_symlinks=False)
                                    markers.append(marker)
                                except FileNotFoundError:
                                    pass
                            if markers:
                                candidates.append((entry.name, False))
        _require(len(candidates) <= 1000)
    except FileNotFoundError:
        return ResearchIndex((), ('missing',))
    except (OSError, ValueError):
        return ResearchIndex((), ('corrupt',))
    runs, issues = [], []
    for name, link in sorted(candidates):
        result = ResearchRead('corrupt') if link else load_research_run(root, name)
        if result.run:
            runs.append(result.run)
        else:
            issues.append(result.status)
    runs.sort(key=lambda r: (r.metadata['generated_at'], r.run_id), reverse=True)
    return ResearchIndex(tuple(runs), tuple(sorted(set(issues))))
