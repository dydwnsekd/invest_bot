from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import ast
from decimal import Decimal
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

from invest_bot.backtest.lean_comparison import (
    LEAN_IMAGE, compare_lean_result, prepare_lean_comparison, run_lean_container,
)


@pytest.fixture
def bundle(tmp_path):
    root = Path(__file__).resolve().parents[1]
    definition = yaml.safe_load((root / 'config/strategies/golden_cross.kis.yaml').read_text())
    definition['strategy']['params']['fast_period']['default'] = 2
    definition['strategy']['params']['slow_period']['default'] = 3
    strategy = tmp_path / 'strategy.kis.yaml'
    strategy.write_text(yaml.safe_dump(definition))
    prices = tmp_path / 'prices.csv'
    pd.DataFrame({'date': pd.date_range('2026-01-01', periods=9).strftime('%Y-%m-%d'),
                  'close': [3, 2, 1, 4, 5, .5, .1, 6, 7]}).to_csv(prices, index=False)
    output = tmp_path / 'comparison'
    manifest = prepare_lean_comparison(strategy, prices, output, symbol='005930', initial_cash=2100)
    return output, manifest


def lean_fixture(bundle):
    """Hand-calculated result fixture, not evidence of an actual Lean execution."""
    output, manifest = bundle
    return {
        'schema_version': 1, 'engine': 'QuantConnect.Lean', 'engine_version': 'test-fixture',
        'input_sha256': manifest['canonical_prices_sha256'],
        'parameters': deepcopy(manifest['parameters']), 'initial_cash': 2100,
        'signals': [dict(date=f'2026-01-0{i+1}', signal=s) for i,s in enumerate(
            ['hold','hold','hold','buy','hold','sell','hold','buy','hold'])],
        'trades': [
            {'entry_signal_date':'2026-01-04','entry_date':'2026-01-05','entry_price':5,
             'exit_signal_date':'2026-01-06','exit_date':'2026-01-07','exit_price':.1,
             'return_pct':-98,'exit_reason':'sell_signal'},
            {'entry_signal_date':'2026-01-08','entry_date':'2026-01-09','entry_price':7,
             'exit_signal_date':'2026-01-09','exit_date':'2026-01-09','exit_price':7,
             'return_pct':0,'exit_reason':'final_close'},
        ],
        'equity': [dict(date=f'2026-01-0{i+1}', equity=e) for i,e in enumerate(
            [2100,2100,2100,2100,2100,210,42,42,42])],
    }


def test_preparation_matches_hand_calculated_trades_and_equity_without_docker(bundle):
    output, manifest = bundle
    assert manifest['status'] == 'prepared'
    assert manifest['lean_executed'] is False
    assert manifest['parameters'] == {'short_window':2.0, 'long_window':3.0}
    trades = pd.read_csv(output/'invest_bot_trades.csv')
    assert trades.entry_date.tolist() == ['2026-01-05','2026-01-09']
    assert trades.exit_date.tolist() == ['2026-01-07','2026-01-09']
    assert trades.entry_price.tolist() == [5,7]
    assert trades.exit_price.tolist() == [.1,7]
    assert pd.read_csv(output/'invest_bot_equity.csv').equity.tolist() == pytest.approx(
        [2100,2100,2100,2100,2100,210,42,42,42])
    inputs = {p.name for p in (output/'algorithm').iterdir()}
    assert inputs == {'main.py','prices.csv','parameters.json','lean-config.json'}
    assert not (output/'lean'/'comparison.json').exists()
    assert 'token' not in (output/'algorithm'/'parameters.json').read_text().lower()


def test_comparator_matches_fixture_but_does_not_claim_engine_execution(bundle):
    comparison = compare_lean_result(*bundle, lean_fixture(bundle))
    assert comparison['signals_match'] is True
    assert comparison['trades_match'] is True
    assert comparison['equity_match'] is True
    assert comparison['lean_executed'] is False
    assert comparison['lean_total_return_pct'] == pytest.approx(-98)
    assert comparison['max_equity_difference'] == pytest.approx(0)
    assert comparison['quantity_difference']  # integer lots vs fractional reinvestment


@pytest.mark.parametrize('part', ['signals','trades','equity'])
def test_comparator_reports_mismatch_without_silently_intersecting_dates(bundle, part):
    fixture = lean_fixture(bundle)
    if part == 'signals': fixture[part][3]['signal'] = 'hold'
    elif part == 'trades': fixture[part][0]['exit_price'] = .2; fixture[part][0]['return_pct'] = -96
    else: fixture[part][5]['equity'] = 211
    report = compare_lean_result(*bundle, fixture)
    assert report[f'{part}_match'] is False
    assert report['differences']


@pytest.mark.parametrize('mutation', ['hash','period','cash','engine','version','missing_date','duplicate_date','nan','negative','reordered','missing_trade_field'])
def test_incompatible_or_incomplete_lean_result_rejected(bundle, mutation):
    fixture = lean_fixture(bundle)
    if mutation=='hash': fixture['input_sha256']='0'*64
    elif mutation=='period': fixture['parameters']['short_window']=5
    elif mutation=='cash': fixture['initial_cash']=1000
    elif mutation=='engine': fixture['engine']='simulator'
    elif mutation=='version': fixture['schema_version']=2
    elif mutation=='missing_date': fixture['equity'].pop()
    elif mutation=='duplicate_date': fixture['equity'][1]['date']=fixture['equity'][0]['date']
    elif mutation=='nan': fixture['equity'][0]['equity']=float('nan')
    elif mutation=='negative': fixture['trades'][0]['entry_price']=-1
    elif mutation=='reordered': fixture['equity'].reverse()
    else: fixture['trades'][0].pop('exit_date')
    with pytest.raises(ValueError): compare_lean_result(*bundle, fixture)


def test_modified_canonical_input_or_algorithm_fails_before_docker(bundle, monkeypatch):
    output, manifest = bundle
    (output/'algorithm'/'prices.csv').write_text('tampered')
    monkeypatch.setattr(subprocess, 'run', lambda *a,**k: pytest.fail('must not call Docker'))
    with pytest.raises(ValueError): run_lean_container(output, manifest)


def test_docker_contract_pins_image_and_passes_no_credentials_or_network(bundle, monkeypatch):
    output, manifest = bundle
    calls=[]
    def fake_run(command, **options):
        calls.append((command,options))
        if command[1:3]==['image','inspect']:
            return subprocess.CompletedProcess(command,0,json.dumps([{'Id':'sha256:'+'1'*64,'Architecture':'arm64','RepoDigests':[LEAN_IMAGE]}]),'')
        value=lean_fixture(bundle); value['engine_version']='2.5.0.0'
        (output/'lean'/'comparison.json').write_text(json.dumps(value))
        return subprocess.CompletedProcess(command,0,'Lean fixture output','')
    monkeypatch.setenv('INVEST_BOT_KIS_APP_KEY','synthetic-private-key')
    monkeypatch.setenv('DATABASE_URL','synthetic-private-database')
    monkeypatch.setattr(subprocess,'run',fake_run)
    result=run_lean_container(output,manifest)
    command, options=calls[-1]
    assert '--network' in command and command[command.index('--network')+1]=='none'
    assert '--pull=never' in command and command[-1]==LEAN_IMAGE
    assert '--read-only' in command and '--cap-drop=ALL' in command
    assert not any('docker.sock' in value or '.env' in value or '--env' in value for value in command)
    assert 'INVEST_BOT_KIS_APP_KEY' not in options['env'] and 'DATABASE_URL' not in options['env']
    assert result['lean_executed'] is True  # mocked unit boundary only
    assert (output/'comparison.json').exists() and (output/'comparison.html').exists()


def test_timeout_cleans_up_only_own_container_and_never_publishes_success(bundle, monkeypatch):
    output,manifest=bundle
    calls=[]
    def fake_run(command,**options):
        calls.append(command)
        if command[1:3]==['image','inspect']:
            return subprocess.CompletedProcess(command,0,json.dumps([{'Id':'sha256:'+'1'*64,'Architecture':'arm64','RepoDigests':[LEAN_IMAGE]}]),'')
        if command[1]=='run': raise subprocess.TimeoutExpired(command,1)
        return subprocess.CompletedProcess(command,0,'','')
    monkeypatch.setattr(subprocess,'run',fake_run)
    with pytest.raises(RuntimeError): run_lean_container(output,manifest,timeout=1)
    assert calls[-1][1:3]==['rm','-f']
    assert calls[-1][-1].startswith('invest-bot-kis03-')
    assert json.loads((output/'manifest.json').read_text())['status']=='failed'
    assert not (output/'comparison.html').exists()


@pytest.mark.parametrize('cash',[0,-1,float('nan'),float('inf'),True])
def test_invalid_initial_cash_creates_no_bundle(tmp_path,cash):
    with pytest.raises(ValueError):
        prepare_lean_comparison('absent','absent',tmp_path/'out',symbol='005930',initial_cash=cash)
    assert not (tmp_path/'out').exists()


@pytest.mark.parametrize('value',[[],None,{'signals':[1]}, {'equity':[None]}])
def test_malformed_result_has_a_controlled_validation_error(bundle,value):
    result=lean_fixture(bundle)
    if isinstance(value,dict): result.update(value)
    else: result=value
    with pytest.raises(ValueError): compare_lean_result(*bundle,result)


@pytest.mark.parametrize('kind',['file','directory','symlink','docker_config'])
def test_no_unlisted_files_or_private_docker_config_can_be_mounted(bundle,monkeypatch,kind):
    output,manifest=bundle
    if kind=='file': (output/'algorithm'/'unlisted.env').write_text('synthetic-private-key')
    elif kind=='directory': (output/'algorithm'/'extra').mkdir()
    elif kind=='symlink': (output/'algorithm'/'extra').symlink_to(output/'manifest.json')
    else: (output/'docker-client').mkdir()
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:pytest.fail('must fail before Docker'))
    with pytest.raises(ValueError): run_lean_container(output,manifest)


def test_exact_decimal_integer_lot_boundary_uses_three_units():
    # Execute the actual Lean method with synthetic decimal cash and an order spy.
    path=Path(__file__).resolve().parents[1]/'src/invest_bot/backtest/lean_algorithm.py'
    tree=ast.parse(path.read_text())
    algorithm=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='Algorithm')
    method=next(node for node in algorithm.body if isinstance(node,ast.FunctionDef) and node.name=='_enter')
    namespace={'math':__import__('math'),'Decimal':Decimal}
    exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),namespace)
    orders=[]
    owner=SimpleNamespace(Portfolio=SimpleNamespace(Cash=Decimal('0.3')),
        Securities={'synthetic':SimpleNamespace(Price=Decimal('0.1'))},symbol='synthetic',
        _order=lambda quantity:orders.append(quantity) or .1)
    namespace['_enter'](owner,'2026-01-05','2026-01-04')
    assert orders==[3]


def test_failure_to_publish_html_never_leaves_a_success_json(bundle,monkeypatch):
    output,manifest=bundle
    original=Path.write_text
    def fail_html(path,*a,**kw):
        if path.name=='comparison.html': raise OSError('synthetic disk failure')
        return original(path,*a,**kw)
    def fake_run(command,**options):
        if command[1:3]==['image','inspect']:
            return subprocess.CompletedProcess(command,0,json.dumps([{'Id':'sha256:'+'1'*64,'Architecture':'arm64','RepoDigests':[LEAN_IMAGE]}]),'')
        value=lean_fixture(bundle); value['engine_version']='2.5.0.0'
        (output/'lean'/'comparison.json').write_text(json.dumps(value))
        return subprocess.CompletedProcess(command,0,'','')
    monkeypatch.setattr(subprocess,'run',fake_run)
    monkeypatch.setattr(Path,'write_text',fail_html)
    with pytest.raises(RuntimeError): run_lean_container(output,manifest)
    assert json.loads((output/'manifest.json').read_text())['status']=='failed'
    assert not (output/'comparison.json').exists()
    assert not (output/'comparison.complete').exists()


@pytest.mark.parametrize('cleanup',['returncode','timeout'])
def test_timeout_cleanup_failure_is_preserved_and_reported(bundle,monkeypatch,cleanup):
    output,manifest=bundle
    def fake_run(command,**options):
        if command[1:3]==['image','inspect']:
            return subprocess.CompletedProcess(command,0,json.dumps([{'Id':'sha256:'+'1'*64,'Architecture':'arm64','RepoDigests':[LEAN_IMAGE]}]),'')
        if command[1]=='run' or cleanup=='timeout': raise subprocess.TimeoutExpired(command,1)
        return subprocess.CompletedProcess(command,1,'','synthetic cleanup failed')
    monkeypatch.setattr(subprocess,'run',fake_run)
    with pytest.raises(RuntimeError): run_lean_container(output,manifest,timeout=1)
    recorded=json.loads((output/'manifest.json').read_text())
    assert recorded['cleanup']['status'] in ('failed','timeout')
    assert recorded['container_name'].startswith('invest-bot-kis03-')
    assert recorded['lean_execution_attempted'] is True
