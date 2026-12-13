"""Synthetic offline study contracts; no actual market datasets or services."""
from importlib import import_module
from math import prod
from pathlib import Path
import json
import runpy
import subprocess

import numpy as np
import pandas as pd
import pytest

from invest_bot.jobs.rolling_backtest_research import Run


def api():
    return import_module('invest_bot.jobs.golden_trend_study')


@pytest.fixture
def inputs(tmp_path):
    folder = tmp_path/'prices'
    folder.mkdir()
    close = ([100-i*.1 for i in range(60)] + [90-i for i in range(20)]
             + [80+2*i for i in range(20)] + [120-3*i for i in range(20)]
             + [100+4*i for i in range(20)] + [160-3*i for i in range(20)])
    frame = pd.DataFrame({'date':pd.bdate_range('2025-01-01',periods=len(close)), 'close':close})
    frame.assign(ma_5=-1,ma_20=-1,signal='buy').to_csv(folder/'005930_prices.csv',index=False)
    frame.assign(close=frame.close*2).rename(columns={'date':'stck_bsop_date','close':'stck_clpr'}).assign(
        stck_bsop_date=frame.date.dt.strftime('%Y%m%d')).to_csv(folder/'000660_prices.csv',index=False)
    return folder,frame


def signal_frame():
    return pd.DataFrame({'date':pd.date_range('2026-01-01',periods=6),
                         'close':[100,100,110,110,110,121],
                         'signal':['buy','sell','hold','buy','sell','hold'],
                         'strategy_id':'golden-cross','strategy_name':'Golden Cross'})


def test_same_smas_filter_only_buys_and_no_saved_signal_dependency(inputs):
    _,frame = inputs
    frames = api().build_model_signals(frame.assign(ma_5=1e99,ma_20=-1e99,signal='buy'))
    golden,filtered = (frames[mid] for mid in api().MODEL_IDS)
    assert api().MODEL_IDS == ('golden-cross','golden-cross-trend')
    for period in (5,20):
        expected = frame.close.rolling(period,min_periods=period).mean()
        pd.testing.assert_series_equal(golden[f'ma_{period}'],expected,check_names=False)
        pd.testing.assert_series_equal(filtered[f'ma_{period}'],expected,check_names=False)
    expected = golden.signal.where(~golden.signal.eq('buy') | (frame.close>filtered.ma_60),'hold')
    assert filtered.signal.tolist() == expected.tolist()
    assert golden.signal.eq('buy').any() and filtered.signal.eq('buy').any()
    assert (golden.signal.eq('buy') & filtered.signal.eq('hold')).any()
    assert filtered.loc[golden.signal.eq('sell'),'signal'].eq('sell').all()


def test_common_warmup_split_and_independent_cash_resets(inputs,tmp_path):
    folder,frame = inputs
    result = api().run_study(folder,tmp_path/'result')
    meta = result['metadata']; periods = meta['periods']
    assert meta['raw_rows']==160 and meta['eligible_rows']==101
    assert periods['full']['start_date']==str(frame.date.iloc[59].date())
    assert periods['train']['observations']==70 and periods['validation']['observations']==31
    rows = result['stock_rows']
    assert len(rows)==2*2*3*3
    for mid in api().MODEL_IDS:
        train = next(r for r in rows if r['symbol']=='005930' and r['period']=='train' and r['cost_rate']==0 and r['model_id']==mid)
        validation = next(r for r in rows if r['symbol']=='005930' and r['period']=='validation' and r['cost_rate']==.001 and r['model_id']==mid)
        assert train['forced_exit_count']>=1
        assert validation['trade_count']==0 and validation['net_return_pct']==0
        assert validation['win_rate_net_pct'] is None
    signals = pd.read_csv(tmp_path/'result/signals.csv.gz',dtype={'symbol':str})
    assert len(signals)==2*2*160 and not signals[signals.date<periods['full']['start_date']].eligible.any()


def test_next_close_cost_compounding_and_initial_peak_mdd():
    evaluated = api()._evaluate_period('005930','golden-cross','full',signal_frame())
    run,row = evaluated[.001]
    assert run.trades.entry_price.tolist()==[100,110] and run.trades.exit_price.tolist()==[110,121]
    assert run.net[0]==1_000_000 and run.net[1]==999_000
    assert run.net[-1]==pytest.approx(1_210_000*.999**4)
    assert row['net_mdd_pct']>=.1-1e-8
    assert prod((1+v/100)*.999**2 for v in run.trades.return_pct)==pytest.approx(run.net[-1]/1_000_000)
    assert set(evaluated)=={0,.001,.003}


def test_terminal_liquidation_and_benchmark_pay_both_fills():
    frame = signal_frame().iloc[:3].copy()
    frame['close']=100; frame['signal']=['hold','buy','hold']
    run,row = api()._evaluate_period('005930','golden-cross','validation',frame)[.003]
    assert row['forced_exit_count']==1 and row['trade_count']==1
    assert run.net[-1]==pytest.approx(1_000_000*.997**2)
    assert run.trades.iloc[0].entry_date==run.trades.iloc[0].exit_date
    assert row['bh_net_return_pct']==pytest.approx((.997**2-1)*100)


def test_no_trade_metrics_are_cash_and_win_rate_is_none():
    frame = signal_frame().assign(signal='hold')
    for run,row in api()._evaluate_period('005930','golden-cross','full',frame).values():
        assert row['trade_count']==row['buy_signal_count']==row['sell_signal_count']==0
        assert row['net_return_pct']==row['net_mdd_pct']==0 and row['win_rate_net_pct'] is None
        assert np.all(run.net==1_000_000)


def test_selection_tie_breaks_by_return_then_mdd_then_id():
    rows = [dict(period='train',cost_rate=.001,model_id=mid,net_return_pct=10,net_mdd_pct=5) for mid in api().MODEL_IDS]
    assert api()._select_train(rows)['model_id']=='golden-cross'
    rows[1]['net_mdd_pct']=4
    assert api()._select_train(rows)['model_id']=='golden-cross-trend'
    rows[0]['net_return_pct']=11
    assert api()._select_train(rows)['model_id']=='golden-cross'
    rows.append(dict(period='validation',cost_rate=.001,model_id='golden-cross-trend',net_return_pct=1e10,net_mdd_pct=0))
    assert api()._select_train(rows)['model_id']=='golden-cross'


def test_future_changes_cannot_change_train_or_choice(inputs,tmp_path):
    folder,frame = inputs
    first = api().run_study(folder,tmp_path/'first')
    start = first['metadata']['periods']['validation']['start_date']
    for path in folder.glob('*_prices.csv'):
        data = pd.read_csv(path,dtype=str)
        if 'date' in data:
            mask=data.date>=start; data.loc[mask,'close']='9999'
        else:
            mask=data.stck_bsop_date>=start.replace('-',''); data.loc[mask,'stck_clpr']='19998'
        data.to_csv(path,index=False)
    second = api().run_study(folder,tmp_path/'second')
    assert [r for r in first['stock_rows'] if r['period']=='train']==[r for r in second['stock_rows'] if r['period']=='train']
    columns=['symbol','selected_model_id','train_net_return_pct','train_net_mdd_pct']
    assert [{k:r[k] for k in columns} for r in first['selection_rows']]==[{k:r[k] for k in columns} for r in second['selection_rows']]
    assert [r for r in first['stock_rows'] if r['period']=='validation']!=[r for r in second['stock_rows'] if r['period']=='validation']


def test_portfolio_mdd_uses_mean_curve_not_average_mdd():
    empty=pd.DataFrame(columns=['exit_reason'])
    runs=[Run(np.array(v),np.array(v),np.ones(3),empty) for v in ([1e6,.5e6,1e6],[1e6,1.5e6,1e6])]
    row,series=api()._portfolio('full','golden-cross',0,pd.date_range('2026-01-01',periods=3),runs)
    assert row['net_mdd_pct']==row['net_return_pct']==0 and row['constituents']==2
    assert [r['equity'] for r in series]==[1e6]*3


def test_portfolio_selected_validation_is_constituent_choice_mean(inputs,tmp_path):
    result=api().run_study(inputs[0],tmp_path/'result')
    assert len(result['selection_rows'])==2
    equity=pd.read_csv(tmp_path/'result/equity.csv.gz',dtype={'symbol':str})
    choices={r['symbol']:r['selected_model_id'] for r in result['selection_rows']}
    for rate in api().COST_RATES:
        selected=equity[(equity.period=='validation') & (equity.cost_rate==rate)]
        selected=selected[selected.apply(lambda r:r.model_id==choices[r.symbol],axis=1)]
        expected=selected.groupby('date').net_equity.mean()
        actual=[r for r in result['portfolio_series'] if r['period']=='validation' and r['model_id']=='train-selected' and r['cost_rate']==rate]
        assert [r['equity'] for r in actual]==pytest.approx(expected.tolist())
    assert {r['model_id'] for r in result['portfolio_rows']}=={*api().MODEL_IDS,'buy-and-hold','train-selected'}


def reference(result):
    meta=result['metadata']; window=meta['periods']['full']
    rows=[dict(window_id='full',kind='full',length=r['observations'],**{k:v for k,v in r.items() if k not in ('period','observations','cost_rate')})
          for r in result['stock_rows'] if r['period']=='full' and r['model_id']=='golden-cross' and r['cost_rate']==.001]
    return dict(metadata=dict(eligible_start=window['start_date'],eligible_rows=window['observations'],as_of=window['end_date'],cost_rate=.001,private='NEVER-COPY-THIS'),
                windows=[dict(id='full',kind='full',length=window['observations'],start_date=window['start_date'],end_date=window['end_date'])],stock_results=rows)


def test_reference_metrics_match_mismatch_and_privacy(inputs,tmp_path):
    base=api().run_study(inputs[0],tmp_path/'base')
    path=tmp_path/'reference.json'; data=reference(base); path.write_text(json.dumps(data))
    matching=api().run_study(inputs[0],tmp_path/'match',reference_results=path)
    assert {r['status'] for r in matching['reference_replay']}=={'match'}
    data['stock_results'][0]['net_return_pct']+=1;path.write_text(json.dumps(data))
    changed=api().run_study(inputs[0],tmp_path/'mismatch',reference_results=path)
    assert changed['reference_replay'][0]['status']=='mismatch' or changed['reference_replay'][1]['status']=='mismatch'
    assert any(r['deltas'].get('net_return_pct')==-1 for r in changed['reference_replay'])
    assert 'NEVER-COPY-THIS' not in json.dumps(changed) and str(tmp_path) not in json.dumps(changed)


def test_reference_incompatible_cost_dates_count_or_duplicate_is_not_comparable(inputs,tmp_path):
    base=api().run_study(inputs[0],tmp_path/'base')
    for field in ['cost','date','count','duplicate','kind']:
        data=reference(base)
        if field=='cost': data['metadata']['cost_rate']=.002
        elif field=='date': data['windows'][0]['start_date']='1900-01-01'
        elif field=='count': data['metadata']['eligible_rows']+=1
        elif field=='duplicate': data['stock_results']*=2
        else:
            for row in data['stock_results']: row['kind']='rolling'
        replay=api()._reference_replay(data,base['metadata'],base['stock_rows'])
        assert {r['status'] for r in replay}=={'not_comparable'}


def test_duplicate_or_invalid_price_or_date_rejected_before_output(inputs,tmp_path):
    folder,frame=inputs
    target=folder/'005930_prices.csv'
    for number,kind in enumerate(['duplicate','nan','inf','zero','negative','date']):
        data=frame.copy()
        if kind=='duplicate': data.loc[1,'date']=data.loc[0,'date']
        elif kind=='date': data['date']=data.date.astype(str);data.loc[1,'date']='not-a-date'
        else:
            data['close']=data.close.astype(float)
            data.loc[1,'close']={'nan':np.nan,'inf':np.inf,'zero':0,'negative':-1}[kind]
        data.to_csv(target,index=False)
        out=tmp_path/f'bad-{number}'
        with pytest.raises(ValueError):api().run_study(folder,out)
        assert not out.exists()


def test_calendar_mismatch_or_short_evaluation_is_rejected(inputs,tmp_path):
    folder,frame=inputs
    path=folder/'000660_prices.csv'
    frame.iloc[:-1].to_csv(path,index=False)
    with pytest.raises(ValueError):api().run_study(folder,tmp_path/'mismatch')
    for symbol in ['000660','005930']:frame.iloc[:62].to_csv(folder/f'{symbol}_prices.csv',index=False)
    with pytest.raises(ValueError):api().run_study(folder,tmp_path/'short')
    assert not (tmp_path/'mismatch').exists() and not (tmp_path/'short').exists()


def test_empty_directory_filename_filter_and_overwrite_symlink_guard(tmp_path,inputs):
    empty=tmp_path/'empty';empty.mkdir();(empty/'123_prices.csv').write_text('private irrelevant text')
    with pytest.raises(ValueError):api().run_study(empty,tmp_path/'none')
    existing=tmp_path/'existing';existing.mkdir();(existing/'keep').write_text('keep')
    link=tmp_path/'link';link.symlink_to(tmp_path/'absent')
    for output in [existing,existing/'keep',link]:
        with pytest.raises(FileExistsError):api().run_study(inputs[0],output)
    assert (existing/'keep').read_text()=='keep' and not (tmp_path/'absent').exists()


def test_output_formats_hashes_leading_zero_finite_json_and_samples(inputs,tmp_path):
    from hashlib import sha256
    folder,frame=inputs;before={p.name:p.read_bytes() for p in folder.iterdir()}
    output=tmp_path/'result';result=api().run_study(folder,output)
    assert json.loads((output/'comparison.json').read_text())==result
    json.dumps(result,allow_nan=False)
    manifest=json.loads((output/'manifest.json').read_text())
    assert manifest['algorithm_sha256'] and result['parameters']['golden-cross-trend']['trend_window']==60
    for source in manifest['inputs']:
        assert source['sha256']==sha256(before[source['basename']]).hexdigest()
        assert (output/source['snapshot_file']).read_bytes()==before[source['basename']]
        assert source['sample']
    assert set(pd.read_csv(output/'summary.csv',dtype={'symbol':str}).symbol)=={'005930','000660'}
    assert set(p.name for p in output.iterdir())=={'inputs','manifest.json','comparison.json','signals.csv.gz','equity.csv.gz','trades.csv','summary.csv','portfolios.csv','selections.csv'}
    assert {p.name:p.read_bytes() for p in folder.iterdir()}==before


def test_failed_output_write_has_no_completion_artifact(inputs,tmp_path,monkeypatch):
    original=Path.write_bytes
    def fail(path,data):
        if path.name=='manifest.json':raise OSError('synthetic write failure')
        return original(path,data)
    monkeypatch.setattr(Path,'write_bytes',fail)
    out=tmp_path/'failed'
    with pytest.raises(OSError):api().run_study(inputs[0],out)
    assert not (out/'comparison.json').exists()


def test_cli_offline_boundary_and_no_private_paths(inputs,tmp_path,monkeypatch,capsys):
    from invest_bot.db.frame_storage import DbFrameStorage
    import requests
    def forbidden(*args,**kwargs):pytest.fail('forbidden external I/O')
    monkeypatch.setattr(DbFrameStorage,'from_settings',forbidden)
    monkeypatch.setattr(requests.Session,'request',forbidden)
    monkeypatch.setattr(subprocess,'run',forbidden)
    out=tmp_path/'cli'
    monkeypatch.setattr('sys.argv',['run_golden_trend_study.py','--prices-dir',str(inputs[0]),'--output-dir',str(out)])
    runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/run_golden_trend_study.py'),run_name='__main__')
    printed=capsys.readouterr().out
    assert json.loads(printed)['status']=='completed' and str(tmp_path) not in printed
    assert (out/'comparison.json').exists()
