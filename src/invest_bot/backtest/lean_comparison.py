"""Offline comparison against a pinned Lean image, separate from production history."""

from __future__ import annotations

from hashlib import sha256
from html import escape
from io import BytesIO
import json
from math import isfinite
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from uuid import uuid4

import pandas as pd

from .kis_strategy import load_kis_strategy
from .runner import DEFAULT_BACKTEST_RUNNER, build_daily_mark_to_market_equity_curve


# Official linux/arm64 manifest, resolved 2026-12-06; never silently pull latest.
LEAN_IMAGE = 'quantconnect/lean@sha256:4971ad9b2d46a9c3871b459b52b6f5ca18bb4c7f9cd1fa4dad802ccca4965a05'
LEAN_ENGINE_VERSION = '2.5.0.0'
INPUT_FILES = ('algorithm/main.py', 'algorithm/prices.csv', 'algorithm/parameters.json',
               'algorithm/lean-config.json', 'invest_bot_signals.csv', 'invest_bot_trades.csv',
               'invest_bot_equity.csv')
TRADE_FIELDS = ('entry_signal_date', 'entry_date', 'entry_price', 'exit_signal_date',
                'exit_date', 'exit_price', 'return_pct', 'exit_reason')


def _json(path: Path, value) -> None:
    temporary=path.with_name('.'+path.name+'.'+uuid4().hex+'.tmp')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _finite(value, *, positive=False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or (positive and value <= 0):
        raise ValueError('Expected a finite positive number.' if positive else 'Expected a finite number.')
    return float(value)


def _config() -> dict:
    return {
        'algorithm-type-name':'Algorithm', 'algorithm-language':'Python',
        'algorithm-location':'/Algorithm/main.py', 'data-folder':'/Lean/Data',
        'results-destination-folder':'/Results', 'object-store-root':'/Results/storage',
        'log-handler':'ConsoleLogHandler', 'messaging-handler':'QuantConnect.Messaging.Messaging',
        'job-queue-handler':'QuantConnect.Queues.JobQueue', 'api-handler':'QuantConnect.Api.Api',
        'map-file-provider':'QuantConnect.Data.Auxiliary.LocalDiskMapFileProvider',
        'factor-file-provider':'QuantConnect.Data.Auxiliary.LocalDiskFactorFileProvider',
        'data-provider':'QuantConnect.Lean.Engine.DataFeeds.DefaultDataProvider',
        'object-store':'QuantConnect.Lean.Engine.Storage.LocalObjectStore',
        'data-aggregator':'QuantConnect.Lean.Engine.DataFeeds.AggregationManager',
        'environment':'backtesting', 'environments':{'backtesting':{
            'live-mode':False,
            'setup-handler':'QuantConnect.Lean.Engine.Setup.BacktestingSetupHandler',
            'result-handler':'QuantConnect.Lean.Engine.Results.BacktestingResultHandler',
            'data-feed-handler':'QuantConnect.Lean.Engine.DataFeeds.FileSystemDataFeed',
            'real-time-handler':'QuantConnect.Lean.Engine.RealTime.BacktestingRealTimeHandler',
            'history-provider':'QuantConnect.Lean.Engine.HistoricalData.SubscriptionDataReaderHistoryProvider',
            'transaction-handler':'QuantConnect.Lean.Engine.TransactionHandlers.BacktestingTransactionHandler',
        }},
    }


def prepare_lean_comparison(strategy_file, prices_csv, output_dir, *, symbol: str, initial_cash=1_000_000) -> dict:
    cash = _finite(initial_cash, positive=True)
    if not isinstance(symbol, str) or not re.fullmatch(r'[0-9]{6}', symbol):
        raise ValueError('A six-digit domestic symbol is required.')
    output = Path(output_dir)
    if os.path.lexists(output):
        raise FileExistsError('Choose a new output directory.')
    converted = load_kis_strategy(strategy_file)
    raw_prices = Path(prices_csv).read_bytes()
    signals = converted.build_signal_rows(pd.read_csv(BytesIO(raw_prices), dtype={'date':str}))
    local = DEFAULT_BACKTEST_RUNNER.run(symbol, signals)
    equity = build_daily_mark_to_market_equity_curve(signals, local.trades, initial_equity=cash)
    output.mkdir(parents=True, exist_ok=False)
    algorithm = output/'algorithm'
    algorithm.mkdir()
    (output/'lean').mkdir()
    shutil.copyfile(Path(__file__).with_name('lean_algorithm.py'), algorithm/'main.py')
    signals[['date','close']].to_csv(algorithm/'prices.csv', index=False, date_format='%Y-%m-%d')
    price_hash = sha256((algorithm/'prices.csv').read_bytes()).hexdigest()
    _json(algorithm/'parameters.json', {
        'parameters':dict(converted.parameters), 'initial_cash':cash,
        'dates':signals.date.dt.strftime('%Y-%m-%d').tolist(), 'input_sha256':price_hash,
    })
    _json(algorithm/'lean-config.json', _config())
    signals.to_csv(output/'invest_bot_signals.csv', index=False, date_format='%Y-%m-%d')
    local.trades.to_csv(output/'invest_bot_trades.csv', index=False, date_format='%Y-%m-%d')
    equity.to_csv(output/'invest_bot_equity.csv', index=False, date_format='%Y-%m-%d')
    manifest = {
        **converted.provenance(), 'comparison_version':1,
        'status':'prepared', 'lean_executed':False, 'lean_execution_attempted':False, 'symbol':symbol,
        'initial_cash':cash, 'prices_sha256':sha256(raw_prices).hexdigest(),
        'canonical_prices_sha256':price_hash, 'lean_image':LEAN_IMAGE,
        'supported_lean_engine_version':LEAN_ENGINE_VERSION,
        'local_code_sha256':{name:sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                             for name in ('runner.py','adapters.py','kis_strategy.py','parameters.py','dates.py','lean_comparison.py')},
        'strategy_code_sha256':sha256((Path(__file__).parents[1]/'strategy/golden_cross.py').read_bytes()).hexdigest(),
        'assumptions':{
            'execution':'next_close', 'terminal_liquidation':'final_close',
            'cross_equality':'strict', 'sma_warmup':'full_window',
            'fees':0, 'tax':0, 'slippage':0, 'dividends':False,
            'price_adjustment':'supplied closes, no corporate-action adjustment',
            'calendar':'supplied local dates; custom security always open, no fill-forward',
            'currency':'synthetic cash unit; no FX conversion',
            'invest_bot_quantity':'fractional full reinvestment',
            'lean_quantity':'integer lots, floor(cash/close), residual cash retained',
        },
        'files':{name:sha256((output/name).read_bytes()).hexdigest() for name in INPUT_FILES},
    }
    _json(output/'manifest.json', manifest)
    return manifest


def _verify_bundle(output: Path, manifest: dict) -> None:
    if output.is_symlink() or (output/'algorithm').is_symlink() or (output/'lean').is_symlink():
        raise ValueError('Symbolic-link bundles are not supported.')
    if set(manifest.get('files', {})) != set(INPUT_FILES) or manifest.get('lean_image') != LEAN_IMAGE:
        raise ValueError('Unsupported comparison bundle.')
    algorithm=output/'algorithm'
    expected={Path(name).name for name in INPUT_FILES if name.startswith('algorithm/')}
    if {p.name for p in algorithm.iterdir()} != expected or any(not p.is_file() or p.is_symlink() for p in algorithm.iterdir()):
        raise ValueError('Only the four verified algorithm inputs may be mounted.')
    for name in INPUT_FILES:
        path = output/name
        if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != manifest['files'][name]:
            raise ValueError('Comparison input changed after preparation.')


def compare_lean_result(output_dir, manifest: dict, lean: dict) -> dict:
    output = Path(output_dir)
    _verify_bundle(output, manifest)
    if not isinstance(lean,dict):
        raise ValueError('Lean result must be an object.')
    if (type(lean.get('schema_version')) is not int or lean['schema_version'] != 1 or lean.get('engine') != 'QuantConnect.Lean'
            or not isinstance(lean.get('engine_version'), str) or not lean['engine_version']
            or lean.get('input_sha256') != manifest['canonical_prices_sha256']
            or lean.get('parameters') != manifest['parameters']
            or _finite(lean.get('initial_cash'), positive=True) != manifest['initial_cash']):
        raise ValueError('Lean result provenance does not match this input and strategy.')
    expected_signals = pd.read_csv(output/'invest_bot_signals.csv', dtype={'date':str})
    expected_trades = pd.read_csv(output/'invest_bot_trades.csv', dtype=str)
    expected_equity = pd.read_csv(output/'invest_bot_equity.csv', dtype={'date':str})
    dates = expected_signals.date.tolist()
    for field in ('signals','equity'):
        rows = lean.get(field)
        if not isinstance(rows, list) or not all(isinstance(r,dict) for r in rows) or [r.get('date') for r in rows] != dates:
            raise ValueError('Lean result must cover every input date once and in order.')
    if any(r.get('signal') not in ('buy','sell','hold') for r in lean['signals']):
        raise ValueError('Unsupported Lean signal.')
    values = [_finite(r.get('equity'), positive=True) for r in lean['equity']]
    trades = lean.get('trades')
    if not isinstance(trades, list):
        raise ValueError('Lean trades must be a list.')
    previous_exit = dates[0]
    for row in trades:
        if not isinstance(row, dict) or not set(TRADE_FIELDS).issubset(row):
            raise ValueError('Lean trade is incomplete.')
        for field in ('entry_signal_date','entry_date','exit_signal_date','exit_date'):
            if row[field] not in dates:
                raise ValueError('Lean trade date is outside the input.')
        if not previous_exit <= row['entry_date'] <= row['exit_date'] or row['entry_signal_date'] > row['entry_date'] or row['exit_signal_date'] > row['exit_date']:
            raise ValueError('Lean trades are out of order.')
        previous_exit = row['exit_date']
        entry = _finite(row['entry_price'], positive=True)
        exit_price = _finite(row['exit_price'], positive=True)
        if abs(_finite(row['return_pct']) - (exit_price/entry-1)*100) > 1e-8:
            raise ValueError('Lean trade return is inconsistent with fill prices.')
        if row['exit_reason'] not in ('sell_signal','sell_signal_final_close','final_close'):
            raise ValueError('Unsupported exit reason.')
    differences=[]
    signals_match=True
    for expected, actual in zip(expected_signals.to_dict('records'), lean['signals']):
        if expected['signal'] != actual['signal']:
            signals_match=False
            differences.append({'part':'signals','date':actual['date'], 'field':'signal',
                                'invest_bot':expected['signal'], 'lean':actual['signal']})
    trades_match = len(trades)==len(expected_trades)
    if not trades_match:
        differences.append({'part':'trades','field':'trade_count','invest_bot':len(expected_trades),'lean':len(trades)})
    for index,(expected,actual) in enumerate(zip(expected_trades.to_dict('records'),trades)):
        for field in TRADE_FIELDS:
            numeric = field in ('entry_price','exit_price','return_pct')
            different = abs(float(expected[field])-actual[field]) > 1e-8 if numeric else expected[field]!=actual[field]
            if different:
                trades_match=False
                differences.append({'part':'trades','row':index,'field':field,'invest_bot':expected[field],'lean':actual[field]})
    gap = [abs(float(a)-b) for a,b in zip(expected_equity.equity,values)]
    for index,difference in enumerate(gap):
        if difference > 1e-6:
            differences.append({'part':'equity','date':dates[index],'field':'equity',
                                'invest_bot':float(expected_equity.equity.iloc[index]),'lean':values[index]})
    return {
        'comparison_version':1, 'lean_executed':manifest.get('lean_executed',False),
        'lean_engine_version':lean['engine_version'],
        'signals_match':signals_match, 'trades_match':trades_match,
        'equity_match':max(gap)<=1e-6, 'max_equity_difference':max(gap),
        'invest_bot_total_return_pct':(float(expected_equity.equity.iloc[-1])/manifest['initial_cash']-1)*100,
        'lean_total_return_pct':(values[-1]/manifest['initial_cash']-1)*100,
        'quantity_difference': 'Lean uses integer lots with residual cash; invest_bot reinvests fractional units.',
        'differences':differences,
    }


def _docker_env(output: Path) -> dict:
    config = output/'docker-client'
    if os.path.lexists(config):
        raise ValueError('Docker client configuration must be a fresh empty directory.')
    config.mkdir(exist_ok=False)
    socket = Path.home()/'.docker/run/docker.sock'
    return {'PATH':'/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin',
            'DOCKER_HOST':'unix://'+str(socket if socket.exists() else Path('/var/run/docker.sock')),
            'DOCKER_CONFIG':str(config.resolve())}


def _html(report: dict, manifest: dict, curve: pd.DataFrame) -> str:
    labels={'signals_match':'신호 일치','trades_match':'거래 일치','equity_match':'평가금액 일치',
            'max_equity_difference':'최대 평가금액 차이','invest_bot_total_return_pct':'기존 엔진 수익률 (%)',
            'lean_total_return_pct':'Lean 수익률 (%)','lean_engine_version':'Lean 버전'}
    rows=''.join('<tr><td>'+escape(label)+'</td><td>'+escape('일치' if report[key] is True else
                 '차이 있음' if report[key] is False else str(report[key]))+'</td></tr>' for key,label in labels.items())
    differences=escape(json.dumps(report['differences'],ensure_ascii=False,indent=2))
    assumptions=escape(json.dumps(manifest['assumptions'],ensure_ascii=False,indent=2))
    low=min(curve.invest_bot.min(),curve.lean.min())
    span=max(curve.invest_bot.max(),curve.lean.max())-low or 1
    def points(values):
        return ' '.join(f'{20+i*720/max(len(values)-1,1):.2f},{180-(value-low)*150/span:.2f}' for i,value in enumerate(values))
    chart=('<svg role="img" aria-label="날짜별 두 엔진의 평가금액" viewBox="0 0 760 210">'
           f'<polyline fill="none" stroke="#2456ac" stroke-width="3" points="{points(curve.invest_bot)}"/>'
           f'<polyline fill="none" stroke="#b84b00" stroke-width="2" stroke-dasharray="5 3" points="{points(curve.lean)}"/>'
           f'<text x="20" y="205">{escape(str(curve.date.iloc[0]))}</text>'
           f'<text x="635" y="205">{escape(str(curve.date.iloc[-1]))}</text></svg>')
    return ('<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>KIS03 엔진 비교</title><style>body{font:16px system-ui;max-width:1000px;margin:32px auto;padding:0 20px}td{padding:8px;border-bottom:1px solid #ccc}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>'
            '<h1>KIS03 엔진 비교</h1><p>고정 입력의 오프라인 연구 결과입니다. 실제 계좌·주문 검증이 아닙니다.</p>'
            '<table>'+rows+'</table><h2>평가금액 비교</h2><p>파란 실선: 기존 엔진 · 주황 점선: Lean</p>'+chart+
            '<p>기존 엔진은 소수 수량으로 전액 재투자합니다. Lean은 정수 수량을 매수하고 잔액을 현금으로 보유하므로 평가금액이 달라질 수 있습니다.</p>'
            '<p>동일 폴더의 manifest.json이 completed이고 comparison.complete의 파일 해시가 맞는 결과만 완료본입니다.</p>'
            '<details><summary>계산 가정</summary><pre>'+assumptions+'</pre></details><details><summary>차이 상세</summary><pre>'+differences+'</pre></details></html>')


def run_lean_container(output_dir, manifest: dict, *, timeout=120) -> dict:
    output = Path(output_dir)
    _verify_bundle(output,manifest)
    output=output.resolve()
    if type(timeout) is not int or not 1<=timeout<=600:
        raise ValueError('Timeout must be 1~600 seconds.')
    report_names=('comparison.complete','comparison.json','comparison.html','equity_comparison.csv')
    if manifest['status']!='prepared' or any((output/'lean').iterdir()) or any(os.path.lexists(output/name) for name in report_names):
        raise ValueError('Use a newly prepared bundle; previous results are not reused.')
    env=_docker_env(output)
    name='invest-bot-kis03-'+uuid4().hex
    manifest['container_name']=name
    attempted=False
    try:
        image=subprocess.run(['docker','image','inspect',LEAN_IMAGE],env=env,capture_output=True,text=True,timeout=15,check=True)
        info=json.loads(image.stdout)[0]
        if info['Architecture']!='arm64' or LEAN_IMAGE not in info['RepoDigests']:
            raise ValueError('The pinned arm64 Lean image is required.')
        manifest['lean_image_id']=info['Id']
        command=['docker','run','--rm','--pull=never','--name',name,'--network','none',
                 '--read-only','--cap-drop=ALL','--security-opt=no-new-privileges',
                 '--pids-limit=256','--memory=2g','--cpus=2','--tmpfs','/tmp:rw,nosuid,nodev,size=256m',
                 '--mount',f'type=bind,source={output}/algorithm,target=/Algorithm,readonly',
                 '--mount',f'type=bind,source={output}/lean,target=/Results',
                 '--mount',f'type=bind,source={output}/algorithm/lean-config.json,target=/Lean/Launcher/bin/Debug/config.json,readonly',
                 LEAN_IMAGE]
        manifest['lean_execution_attempted']=True
        manifest['lean_executed']=None  # Unknown until an actual complete engine result is verified.
        _json(output/'manifest.json',manifest)
        attempted=True
        completed=subprocess.run(command,env=env,capture_output=True,text=True,timeout=timeout)
        manifest['container_exit_code']=completed.returncode
        (output/'lean.log').write_text(completed.stdout+'\n'+completed.stderr,encoding='utf-8')
        if completed.returncode:
            raise RuntimeError('Lean container failed; see the isolated lean.log.')
        lean=json.loads((output/'lean'/'comparison.json').read_text())
        report=compare_lean_result(output,manifest,lean)
        if lean['engine_version']!=LEAN_ENGINE_VERSION:
            raise ValueError('Lean runtime version does not match the pinned supported image.')
        report['lean_executed']=True
        manifest.update(status='completed',lean_executed=True,
                        lean_engine_version=lean['engine_version'],lean_result_sha256=sha256((output/'lean'/'comparison.json').read_bytes()).hexdigest())
        # Publish both reports only after every staged report is written.
        # Consumers require the final hash marker as well as completed manifest.
        with tempfile.TemporaryDirectory(prefix='.report-',dir=output) as stage_name:
            stage=Path(stage_name)
            local_equity=pd.read_csv(output/'invest_bot_equity.csv',dtype={'date':str})
            curve=pd.DataFrame({'date':local_equity.date,'invest_bot':local_equity.equity,
                                'lean':[row['equity'] for row in lean['equity']]})
            curve['difference']=curve.lean-curve.invest_bot
            _json(stage/'comparison.json',report)
            curve.to_csv(stage/'equity_comparison.csv',index=False)
            (stage/'comparison.html').write_text(_html(report,manifest,curve),encoding='utf-8')
            for filename in ('comparison.json','comparison.html','equity_comparison.csv'):
                (stage/filename).replace(output/filename)
            _json(output/'manifest.json',manifest)
            _json(output/'comparison.complete',{
                filename:sha256((output/filename).read_bytes()).hexdigest()
                for filename in ('manifest.json','comparison.json','comparison.html','equity_comparison.csv')
            })
        return report
    except (OSError,ValueError,KeyError,IndexError,RuntimeError,subprocess.SubprocessError,KeyboardInterrupt) as error:
        manifest['status']='interrupted' if isinstance(error,KeyboardInterrupt) else 'failed'
        for filename in report_names:
            (output/filename).unlink(missing_ok=True)
        if attempted and (isinstance(error,(subprocess.TimeoutExpired,KeyboardInterrupt)) or 'container_exit_code' not in manifest):
            try:
                cleanup=subprocess.run(['docker','rm','-f',name],env=env,capture_output=True,text=True,timeout=15)
                manifest['cleanup']={'status':'removed' if cleanup.returncode==0 else 'failed','returncode':cleanup.returncode}
            except (OSError,subprocess.SubprocessError,KeyboardInterrupt) as cleanup_error:
                manifest['cleanup']={'status':'timeout' if isinstance(cleanup_error,subprocess.TimeoutExpired) else 'unconfirmed'}
        _json(output/'manifest.json',manifest)
        if manifest.get('cleanup',{}).get('status') in ('failed','timeout','unconfirmed'):
            raise RuntimeError(f'Lean failed and cleanup could not be confirmed for {name}. See manifest.json.') from None
        raise RuntimeError('Lean comparison did not complete. Check the isolated environment and logs.') from None
