"""Independent synthetic KIS03 regressions; no real Lean/Docker execution."""
import ast
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
import yaml

from invest_bot.backtest import lean_comparison as subject


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch, tmp_path):
    """Keep this file independently safe when integrated without the QA plugin."""
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path/'synthetic-home'))


@pytest.fixture
def prepared(tmp_path):
    definition = yaml.safe_load((Path(__file__).parents[1] / 'config/strategies/golden_cross.kis.yaml').read_text())
    definition['strategy']['params']['fast_period']['default'] = 2
    definition['strategy']['params']['slow_period']['default'] = 3
    strategy = tmp_path / 'synthetic.yaml'
    strategy.write_text(yaml.safe_dump(definition))
    prices = tmp_path / 'prices.csv'
    dates = ['2026-01-02', '2026-01-05', '2026-01-09', '2026-01-12', '2026-01-16', '2026-01-20']
    prices.write_text('date,close\n' + ''.join(f'{d},{p}\n' for d, p in zip(dates, [4, 3, 2, 5, .1, .2])))
    output = tmp_path / 'out'
    manifest = subject.prepare_lean_comparison(strategy, prices, output, symbol='005930', initial_cash=.3)
    result = dict(schema_version=1, engine='QuantConnect.Lean', engine_version='2.5.0.0',
                  input_sha256=manifest['canonical_prices_sha256'], parameters=deepcopy(manifest['parameters']), initial_cash=.3,
                  signals=[dict(date=d, signal=s) for d, s in zip(dates, ['hold'] * 3 + ['buy', 'hold', 'sell'])],
                  equity=[dict(date=d, equity=e) for d, e in zip(dates, [.3] * 5 + [.6])],
                  trades=[dict(entry_signal_date=dates[3], entry_date=dates[4], entry_price=.1,
                               exit_signal_date=dates[5], exit_date=dates[5], exit_price=.2,
                               return_pct=100, exit_reason='sell_signal_final_close')])
    return output, manifest, result


def fake_engine(monkeypatch, prepared, *, run_error=None, cleanup_error=None):
    output, _, result = prepared
    calls = []
    def run(command, **options):
        calls.append((command, options))
        if command[1:3] == ['image', 'inspect']:
            return subprocess.CompletedProcess(command, 0, json.dumps([dict(Id='sha256:' + 'a'*64, Architecture='arm64', RepoDigests=[subject.LEAN_IMAGE])]), '')
        if command[1] == 'run':
            if run_error is not None:
                raise run_error
            (output/'lean'/'comparison.json').write_text(json.dumps(result))
            return subprocess.CompletedProcess(command, 0, 'synthetic engine', '')
        assert command[1:3] == ['rm', '-f']
        if cleanup_error is not None:
            raise cleanup_error
        return subprocess.CompletedProcess(command, 0, '', '')
    monkeypatch.setattr(subject.subprocess, 'run', run)
    return calls


@pytest.mark.parametrize('cash,price,expected', [('0.3','0.1',3), ('0.299999999999','0.1',2), ('0.300000000001','0.1',3), ('0.09','0.1',0), ('2101','7',300)])
def test_decimal_lot_boundaries(cash, price, expected):
    path = Path(subject.__file__).with_name('lean_algorithm.py')
    tree = ast.parse(path.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Algorithm')
    method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_enter')
    ns = {'Decimal': Decimal}
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), 'exec'), ns)
    orders = []
    owner = SimpleNamespace(Portfolio=SimpleNamespace(Cash=Decimal(cash)), Securities={'fake': SimpleNamespace(Price=Decimal(price))},
                            symbol='fake', _order=lambda q: orders.append(q) or float(price))
    ns['_enter'](owner, '2026-01-16', '2026-01-12')
    assert orders == ([expected] if expected else [])
    assert expected * Decimal(price) <= Decimal(cash) < (expected + 1) * Decimal(price)


def test_irregular_dates_warmup_and_final_sell(prepared):
    output, manifest, result = prepared
    report = subject.compare_lean_result(output, manifest, result)
    assert report['signals_match'] and report['trades_match'] and report['equity_match']
    assert report['lean_executed'] is False
    assert report['lean_total_return_pct'] == pytest.approx(100)
    assert not (output/'comparison.complete').exists()


@pytest.mark.parametrize('field,value,message', [
    ('signals', [None], 'cover every input date'), ('equity', [1], 'cover every input date'),
    ('trades', [None], 'trade is incomplete'), ('trades', {}, 'trades must be a list'),
    ('signals', [], 'cover every input date'), ('equity', [], 'cover every input date')])
def test_malformed_rows_are_controlled(prepared, field, value, message):
    output, manifest, result = prepared
    result[field] = value
    with pytest.raises(ValueError, match=message):
        subject.compare_lean_result(output, manifest, result)


@pytest.mark.parametrize('failure', ['csv-stage', 'second-publish', 'manifest-publish', 'marker-publish'])
def test_failed_publication_removes_all_reports(prepared, monkeypatch, failure):
    output, manifest, _ = prepared
    fake_engine(monkeypatch, prepared)
    original = Path.replace
    def replace(path, target):
        target = Path(target)
        blocked = ((failure == 'csv-stage' and path.name == 'equity_comparison.csv') or
                   (failure == 'second-publish' and target == output/'comparison.html') or
                   (failure == 'manifest-publish' and target == output/'manifest.json' and manifest['status'] == 'completed') or
                   (failure == 'marker-publish' and target == output/'comparison.complete'))
        if blocked:
            raise OSError('synthetic publication failure')
        return original(path, target)
    if failure == 'csv-stage':
        monkeypatch.setattr(subject.pd.DataFrame, 'to_csv', lambda *a, **kw: (_ for _ in ()).throw(OSError('synthetic staged CSV failure')))
    else:
        monkeypatch.setattr(Path, 'replace', replace)
    with pytest.raises(RuntimeError):
        subject.run_lean_container(output, manifest)
    saved = json.loads((output/'manifest.json').read_text())
    assert saved['status'] == 'failed'
    for name in ('comparison.complete', 'comparison.json', 'comparison.html', 'equity_comparison.csv'):
        assert not (output/name).exists()
    assert not list(output.glob('.report-*'))


def test_success_marker_is_last_and_hashes_every_public_report(prepared, monkeypatch):
    output, manifest, _ = prepared
    calls = fake_engine(monkeypatch, prepared)
    monkeypatch.setenv('INVEST_BOT_KIS_APP_SECRET', 'SYNTHETIC-SECRET-NOT-REAL')
    original = subject._json
    writes = []
    def record(path, value):
        writes.append(Path(path))
        if Path(path).name == 'comparison.complete':
            assert set(value) == {'manifest.json', 'comparison.json', 'comparison.html', 'equity_comparison.csv'}
            assert all(sha256((output/n).read_bytes()).hexdigest() == h for n, h in value.items())
        original(path, value)
    monkeypatch.setattr(subject, '_json', record)
    subject.run_lean_container(output, manifest)
    assert writes[-1] == output/'comparison.complete'
    assert manifest['lean_engine_version'] == '2.5.0.0'
    command, options = calls[-1]
    assert command[-1] == subject.LEAN_IMAGE and '--pull=never' in command
    assert command[command.index('--network')+1] == 'none'
    assert set(options['env']) == {'PATH', 'DOCKER_CONFIG', 'DOCKER_HOST'}
    assert all('SYNTHETIC-SECRET-NOT-REAL' not in str(v) for c, o in calls for v in [c, o])
    assert '--read-only' in command and '--cap-drop=ALL' in command and '--security-opt=no-new-privileges' in command


@pytest.mark.parametrize('cleanup', ['ok', 'interrupt', 'oserror'])
def test_interrupt_cleans_only_owned_container(prepared, monkeypatch, cleanup):
    output, manifest, _ = prepared
    error = {'ok': None, 'interrupt': KeyboardInterrupt(), 'oserror': OSError('synthetic cleanup failure')}[cleanup]
    calls = fake_engine(monkeypatch, prepared, run_error=KeyboardInterrupt(), cleanup_error=error)
    with pytest.raises(RuntimeError, match='could not be confirmed' if cleanup != 'ok' else 'did not complete'):
        subject.run_lean_container(output, manifest)
    saved = json.loads((output/'manifest.json').read_text())
    assert saved['status'] == 'interrupted' and saved['lean_execution_attempted'] is True
    assert saved['lean_executed'] is None
    assert saved['cleanup']['status'] == ('removed' if cleanup == 'ok' else 'unconfirmed')
    assert calls[-1][0] == ['docker', 'rm', '-f', saved['container_name']]
    assert calls[-2][0][calls[-2][0].index('--name')+1] == saved['container_name']
    assert not (output/'comparison.complete').exists()


def test_wrong_runtime_cannot_publish(prepared, monkeypatch):
    output, manifest, result = prepared
    result['engine_version'] = '9.9.9.9'
    fake_engine(monkeypatch, prepared)
    with pytest.raises(RuntimeError):
        subject.run_lean_container(output, manifest)
    assert manifest['status'] == 'failed'
    assert not (output/'comparison.complete').exists()


@pytest.mark.parametrize('kind', ['replace-with-directory', 'same-hash-symlink', 'empty-client'])
def test_mount_boundary_rejects_before_subprocess(prepared, monkeypatch, kind):
    output, manifest, _ = prepared
    calls = fake_engine(monkeypatch, prepared)
    path = output/'algorithm'/'main.py'
    if kind == 'replace-with-directory':
        path.unlink(); path.mkdir()
    elif kind == 'same-hash-symlink':
        copied = output/'copy.py'; copied.write_bytes(path.read_bytes())
        path.unlink(); path.symlink_to(copied)
    else:
        (output/'docker-client').mkdir()
    with pytest.raises(ValueError):
        subject.run_lean_container(output, manifest)
    assert calls == []
