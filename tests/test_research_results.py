"""Saved research is untrusted input; all packets here are synthetic."""
from collections import OrderedDict
from hashlib import sha256
from importlib import import_module
import json
import gzip
import os
import shutil

import numpy as np
import pandas as pd
import pytest


def api():
    return import_module('invest_bot.dashboard.research_results')


@pytest.fixture(scope='module')
def packets(tmp_path_factory):
    from invest_bot.jobs import golden_trend_study, golden_trend_walk_forward

    base = tmp_path_factory.mktemp('packets')
    prices = base / 'prices'
    prices.mkdir()
    x = np.arange(110)
    for code, phase in [('000660', 0), ('005930', 1)]:
        pd.DataFrame({'date': pd.bdate_range('2025-01-01', periods=len(x)),
                      'close': 100 + 20 * np.sin(x * .17 + phase) + x * .03}).to_csv(
                          prices / f'{code}_prices.csv', index=False)
    golden_trend_study.run_study(prices, base / 'q02')
    golden_trend_walk_forward.run_walk_forward(
        prices, base / 'q03', train_observations=20, validation_observations=10)
    return base


@pytest.fixture
def bundle(packets, tmp_path):
    root = tmp_path / 'research'
    root.mkdir()
    shutil.copytree(packets / 'q02', root / 'once')
    return root, root / 'once'


def rewrite(run, change):
    path = run / 'comparison.json'
    payload = json.loads(path.read_text())
    change(payload)
    path.write_text(json.dumps(payload, allow_nan=True))
    rehash(run)


def rehash(run):
    path = run / 'manifest.json'
    manifest = json.loads(path.read_text())
    manifest['outputs_sha256']['comparison.json'] = sha256((run / 'comparison.json').read_bytes()).hexdigest()
    path.write_text(json.dumps(manifest))


@pytest.mark.parametrize('kind', ['q02', 'q03'])
def test_completed_packets_preserve_saved_units_and_leading_zeros(packets, kind):
    result = api().load_research_run(packets, kind)
    assert result.status == 'ready'
    run = result.run
    assert run.kind == kind and run.metadata['symbols'] == ['000660', '005930']
    original = json.loads((packets / kind / 'comparison.json').read_text())
    assert run.portfolio_rows[0]['net_return_pct'] == original['portfolio_rows'][0]['net_return_pct']
    assert run.series[0]['equity'] == original['portfolio_series'][0]['equity']
    assert len(run.stability_rows) == (12 if kind == 'q03' else 0)


def test_discovery_ignores_nested_runs_and_keeps_safe_issues(bundle, packets):
    root, run = bundle
    (root / 'partial').mkdir()
    (root / 'partial' / 'manifest.json').write_text('{}')
    nested = root / 'nested'
    nested.mkdir()
    shutil.copytree(packets / 'q03', nested / 'hidden')
    index = api().discover_research_runs(root)
    assert [r.run_id for r in index.runs] == ['once']
    assert 'incomplete' in index.issues
    shutil.rmtree(root / 'partial')
    assert api().discover_research_runs(root).issues == ()


@pytest.mark.parametrize('change,status', [
    (lambda p: p['metadata'].update(schema_version=2), 'unsupported'),
    (lambda p: p['metadata'].update(study_type='future'), 'unsupported'),
    (lambda p: p['metadata'].update(status='running'), 'incomplete'),
])
def test_unsupported_and_unfinished_are_not_performance(bundle, change, status):
    root, run = bundle
    rewrite(run, change)
    assert api().load_research_run(root, 'once').status == status


@pytest.mark.parametrize('name', ['../private.json', '/private/secret.json', 'extra.csv'])
def test_manifest_output_whitelist_rejects_paths_before_open(bundle, name):
    root, run = bundle
    path = run / 'manifest.json'
    manifest = json.loads(path.read_text())
    manifest['outputs_sha256'][name] = '0' * 64
    path.write_text(json.dumps(manifest))
    assert api().load_research_run(root, 'once').status == 'corrupt'


@pytest.mark.parametrize('damage', ['missing', 'hash'])
def test_required_artifact_integrity(bundle, damage):
    root, run = bundle
    path = run / 'equity.csv.gz'
    if damage == 'missing':
        path.unlink()
    else:
        path.write_bytes(b'changed')
    assert api().load_research_run(root, 'once').run is None


@pytest.mark.parametrize('artifact', ['equity.csv.gz', 'summary.csv', 'inputs/000660_prices.csv'])
def test_repeated_load_reuses_parsed_curves_but_rejects_same_size_tampering(bundle, monkeypatch, artifact):
    root, run = bundle
    reader = api()
    manifest_path = run / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['algorithm_sha256'] = {'cache-regression': sha256(artifact.encode()).hexdigest()}
    manifest_path.write_text(json.dumps(manifest))
    parse = reader._equity
    parse_count = 0

    def count_parses(*args, **kwargs):
        nonlocal parse_count
        parse_count += 1
        return parse(*args, **kwargs)

    monkeypatch.setattr(reader, '_equity', count_parses)
    first = reader.load_research_run(root, 'once').run
    assert first is not None
    second = reader.load_research_run(root, 'once').run
    assert second is not None and second.stock_series == first.stock_series
    assert parse_count == 1

    point = next(iter(second.stock_series.values()))[0]
    with pytest.raises(TypeError):
        point['net_equity'] = 0.0

    path = run / artifact
    original = path.read_bytes()
    info = path.stat()
    path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    result = reader.load_research_run(root, 'once')
    assert result.status == 'corrupt' and result.run is None
    assert parse_count == 1

    path.write_bytes(original)
    restored = reader.load_research_run(root, 'once').run
    assert restored is not None and restored.stock_series == first.stock_series
    assert parse_count == 1


@pytest.mark.parametrize('limit', ['runs', 'rows'])
def test_equity_cache_evicts_oldest_result_at_either_limit(bundle, monkeypatch, limit):
    root, run = bundle
    reader = api()
    sample = reader.load_research_run(root, 'once').run
    assert sample is not None
    rows = sum(map(len, sample.stock_series.values()))
    monkeypatch.setattr(reader, '_equity_cache', OrderedDict())
    monkeypatch.setattr(reader, 'MAX_CACHED_EQUITY_RUNS', 1 if limit == 'runs' else 2)
    monkeypatch.setattr(reader, 'MAX_CACHED_EQUITY_ROWS', rows if limit == 'rows' else rows * 2)

    new_run = root / 'other'
    shutil.copytree(run, new_run)
    manifest_path = new_run / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['algorithm_sha256'] = {'other-run': '0' * 64}
    manifest_path.write_text(json.dumps(manifest))

    first = reader.load_research_run(root, 'once').run.stock_series
    other = reader.load_research_run(root, 'other').run.stock_series
    assert reader.load_research_run(root, 'other').run.stock_series is other
    reloaded = reader.load_research_run(root, 'once').run.stock_series
    assert reloaded == first and reloaded is not first


@pytest.mark.parametrize('target', ['root', 'run', 'output', 'inputs'])
def test_symlinks_are_never_followed(bundle, tmp_path, target):
    root, run = bundle
    if target == 'root':
        link = tmp_path / 'linked'
        link.symlink_to(root, target_is_directory=True)
        assert not api().discover_research_runs(link).runs
        return
    path = run if target == 'run' else run / ('inputs' if target == 'inputs' else 'comparison.json')
    moved = tmp_path / 'moved'
    path.rename(moved)
    path.symlink_to(moved, target_is_directory=target != 'output')
    assert api().load_research_run(root, 'once').run is None


def test_input_path_and_input_hash_are_validated(bundle):
    root, run = bundle
    path = run / 'manifest.json'
    original = path.read_text()
    manifest = json.loads(original)
    manifest['inputs'][0]['snapshot_file'] = '../secret.csv'
    path.write_text(json.dumps(manifest))
    assert api().load_research_run(root, 'once').run is None
    path.write_text(original)
    (run / 'inputs' / '000660_prices.csv').write_bytes(b'wrong')
    assert api().load_research_run(root, 'once').run is None


def test_strict_json_rejects_nonfinite_and_duplicate_keys(bundle):
    root, run = bundle
    path = run / 'comparison.json'
    original = path.read_bytes()
    for raw in [original.replace(b'1000000.0', b'NaN', 1), b'{"metadata":{},"metadata":{}}',
                original.replace(b'1000000.0', b'1e9999', 1)]:
        assert raw != original
        path.write_bytes(raw)
        rehash(run)
        assert api().load_research_run(root, 'once').run is None


@pytest.mark.parametrize('mutation', ['duplicate', 'missing', 'symbol', 'cost', 'curve'])
def test_semantic_grid_and_curve_consistency_after_valid_hash(bundle, mutation):
    root, run = bundle
    def change(p):
        if mutation == 'duplicate':
            p['stock_rows'].append(p['stock_rows'][0].copy())
        elif mutation == 'missing':
            p['portfolio_rows'].pop()
        elif mutation == 'symbol':
            p['stock_rows'][0]['symbol'] = 660
        elif mutation == 'cost':
            p['portfolio_rows'][0]['cost_rate'] = .01
        else:
            p['portfolio_series'][-1]['equity'] *= 2
    rewrite(run, change)
    assert api().load_research_run(root, 'once').status == 'corrupt'


def test_bounded_reads_and_sanitized_optional_provenance(bundle, monkeypatch):
    root, run = bundle
    (run / 'source-provenance.json').write_text(json.dumps({
        'analysis_date': '2025-07-01', 'symbol_names': {'000660': '예시 종목'},
        'credential': 'PRIVATE-TOKEN', 'path': '/private/secret'}))
    loaded = api().load_research_run(root, 'once').run
    assert loaded.symbol_names == {'000660': '예시 종목'}
    assert loaded.analysis_date == '2025-07-01'
    assert 'PRIVATE-TOKEN' not in repr(loaded)
    monkeypatch.setattr(api(), 'MAX_JSON_BYTES', 100)
    assert api().load_research_run(root, 'once').run is None


def test_loading_is_read_only_and_does_not_follow_code_references(bundle, monkeypatch):
    root, run = bundle
    path = run / 'manifest.json'
    manifest = json.loads(path.read_text())
    manifest['algorithm_sha256'] = {'/private/credential': '0' * 64}
    path.write_text(json.dumps(manifest))
    before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    import os
    original = os.open
    opened = []
    def record(path, flags, *args, **kwargs):
        opened.append(str(path))
        assert not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        return original(path, flags, *args, **kwargs)
    monkeypatch.setattr(os, 'open', record)
    assert api().load_research_run(root, 'once').status == 'ready'
    assert not any('credential' in p for p in opened)
    assert before == {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('damage', ['bomb', 'symbol', 'value'])
def test_equity_decompression_and_selected_stock_curve_integrity(bundle, monkeypatch, damage):
    root, run = bundle
    path = run / 'equity.csv.gz'
    raw = gzip.decompress(path.read_bytes())
    if damage == 'bomb':
        monkeypatch.setattr(api(), 'MAX_EQUITY_BYTES', 1000)
    elif damage == 'symbol':
        raw = raw.replace(b'000660', b'999999', 1)
    else:
        lines = raw.decode().splitlines()
        fields = lines[-1].split(',')
        fields[6] = str(float(fields[6]) * 2)
        lines[-1] = ','.join(fields)
        raw = ('\n'.join(lines) + '\n').encode()
    path.write_bytes(gzip.compress(raw))
    manifest_path = run / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['outputs_sha256']['equity.csv.gz'] = sha256(path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    assert api().load_research_run(root, 'once').status == 'corrupt'
