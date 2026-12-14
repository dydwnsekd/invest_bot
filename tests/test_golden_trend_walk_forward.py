"""Synthetic walk-forward orchestration contracts; no actual market data."""
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import json
import runpy
import subprocess

import numpy as np
import pandas as pd
import pytest

from invest_bot.jobs import golden_trend_study as q02


def api():
    return import_module('invest_bot.jobs.golden_trend_walk_forward')


@pytest.fixture
def inputs(tmp_path):
    folder=tmp_path/'prices';folder.mkdir()
    count=494; dates=pd.bdate_range('2024-10-14',periods=count)
    index=np.arange(count)
    frame=pd.DataFrame({'date':dates,'close':100+25*np.sin(index*.16)+index*.02})
    frame.assign(ma_5=-1,signal='buy').to_csv(folder/'005930_prices.csv',index=False)
    pd.DataFrame({'stck_bsop_date':dates.strftime('%Y%m%d'),
                  'stck_clpr':150+30*np.cos(index*.11)+index*.01}).to_csv(folder/'000660_prices.csv',index=False)
    return folder,frame


def test_default_folds_are_rolling_nonoverlapping_validation_with_explicit_tail():
    dates=pd.Series(pd.bdate_range('2024-10-14',periods=494))
    folds,tail=api().build_folds(dates)
    assert len(folds)==5
    assert folds[0]['fold_id']=='fold-01'
    assert folds[0]['train']==dict(start_index=59,end_index_exclusive=179,start_date=str(dates[59].date()),end_date=str(dates[178].date()),observations=120)
    assert folds[0]['validation']['start_index']==179 and folds[-1]['validation']['end_index_exclusive']==479
    seen=set()
    for fold in folds:
        train,validation=fold['train'],fold['validation']
        assert train['observations']==120 and train['end_index_exclusive']-train['start_index']==120
        assert train['end_index_exclusive']==validation['start_index']
        current=set(range(validation['start_index'],validation['end_index_exclusive']))
        assert len(current)==60 and not current&seen
        seen|=current
    assert len(seen)==300
    assert folds[1]['train']['start_index']==119  # rolling, not an expanding training window
    assert tail==dict(observations=15,start_date=str(dates[479].date()),end_date=str(dates[493].date()))


def test_custom_windows_exact_one_fold_and_empty_tail():
    dates=pd.Series(pd.date_range('2026-01-01',periods=65))
    folds,tail=api().build_folds(dates,train_observations=3,validation_observations=3)
    assert len(folds)==1 and folds[0]['train']['start_index']==59
    assert folds[0]['validation']['start_index']==62
    assert tail==dict(observations=0,start_date=None,end_date=None)


def test_bad_window_settings_or_no_complete_fold_create_no_output(inputs,tmp_path):
    for number,arguments in enumerate([dict(train_observations=1),dict(validation_observations=0),
                                       dict(train_observations=True),dict(validation_observations=2.5),
                                       dict(train_observations=500)]):
        output=tmp_path/f'bad-{number}'
        with pytest.raises(ValueError):api().run_walk_forward(inputs[0],output,**arguments)
        assert not output.exists()


def test_end_to_end_schema_counts_hashes_and_raw_signals_once(inputs,tmp_path,monkeypatch):
    folder,frame=inputs; originals={p.name:p.read_bytes() for p in folder.iterdir()}
    original=q02.build_model_signals;calls=[]
    def build(prices):
        calls.append(len(prices));return original(prices)
    monkeypatch.setattr(q02,'build_model_signals',build)
    output=tmp_path/'result';result=api().run_walk_forward(folder,output)
    assert calls==[494,494]
    assert set(result)=={'metadata','parameters','assumptions','folds','stock_rows','portfolio_rows','selection_rows','portfolio_series','stability_rows'}
    meta=result['metadata']
    assert meta['study_type']=='golden-trend-walk-forward' and meta['schema_version']==1 and meta['status']=='completed'
    assert meta['eligible_rows']==435 and meta['warmup_observations']==59
    assert meta['fold_count']==5 and meta['validation_observations_total']==300 and meta['unused_tail']['observations']==15
    assert len(result['stock_rows'])==5*2*2*2*3
    assert len(result['portfolio_rows'])==5*4*3 and len(result['selection_rows'])==5*2
    assert len(result['portfolio_series'])==5*60*4*3 and len(result['stability_rows'])==12
    for field in ('stock_rows','portfolio_rows','selection_rows','portfolio_series'):
        assert all(row['fold_id'] in {fold['fold_id'] for fold in result['folds']} for row in result[field])
    assert all(row['period']=='validation' for row in result['portfolio_rows'])
    assert result['parameters']=={mid:q02.resolve_backtest_parameters(mid) for mid in q02.MODEL_IDS}
    json.dumps(result,allow_nan=False)
    assert json.loads((output/'comparison.json').read_text())==result
    manifest=json.loads((output/'manifest.json').read_text())
    expected={'signals.csv.gz','equity.csv.gz','trades.csv','summary.csv','portfolios.csv','selections.csv','stability.csv','comparison.json'}
    assert set(manifest['outputs_sha256'])==expected
    for name,digest in manifest['outputs_sha256'].items():
        assert sha256((output/name).read_bytes()).hexdigest()==digest
    for source in manifest['inputs']:
        assert (output/source['snapshot_file']).read_bytes()==originals[source['basename']]
        assert sha256(originals[source['basename']]).hexdigest()==source['sha256']
    assert 'jobs/golden_trend_study.py' in manifest['algorithm_sha256'] and 'backtest/runner.py' in manifest['algorithm_sha256']
    signal=pd.read_csv(output/'signals.csv.gz',dtype={'symbol':str})
    assert len(signal)==494*2*2 and set(signal.symbol)=={'000660','005930'}
    assert not signal.iloc[:59].eligible.any()
    assert {p.name:p.read_bytes() for p in folder.iterdir()}==originals
    assert str(tmp_path) not in json.dumps(result) and str(tmp_path) not in json.dumps(manifest)


def test_own_validation_prices_never_change_own_train_selection(inputs,tmp_path):
    folder,_=inputs
    first=api().run_walk_forward(folder,tmp_path/'first')
    bounds=first['folds'][0]['validation']
    for path in folder.iterdir():
        data=pd.read_csv(path,dtype=str)
        column='close' if 'close' in data else 'stck_clpr'
        data.loc[bounds['start_index']:bounds['end_index_exclusive']-1,column]='10000'
        data.to_csv(path,index=False)
    second=api().run_walk_forward(folder,tmp_path/'second')
    def train(payload,fold):return [r for r in payload['stock_rows'] if r['fold_id']==fold and r['period']=='train']
    assert train(first,'fold-01')==train(second,'fold-01')
    assert train(first,'fold-02')!=train(second,'fold-02')  # earlier validation is now legitimate past
    columns=['symbol','selected_model_id','train_net_return_pct','train_net_mdd_pct']
    selected=lambda payload:[{key:r[key] for key in columns} for r in payload['selection_rows'] if r['fold_id']=='fold-01']
    assert selected(first)==selected(second)
    assert [r for r in first['stock_rows'] if r['fold_id']=='fold-01' and r['period']=='validation']!=[r for r in second['stock_rows'] if r['fold_id']=='fold-01' and r['period']=='validation']


def test_fold_reset_next_observation_and_terminal_fill_costs(tmp_path,monkeypatch):
    folder=tmp_path/'prices';folder.mkdir()
    dates=pd.bdate_range('2025-01-01',periods=65)
    pd.DataFrame({'date':dates,'close':100.}).to_csv(folder/'005930_prices.csv',index=False)
    original=q02.build_model_signals
    def controlled(prices):
        frames=original(prices)
        for frame in frames.values():
            frame['signal']='hold';frame.loc[59,'signal']='buy'
        return frames
    monkeypatch.setattr(q02,'build_model_signals',controlled)
    output=tmp_path/'result'
    result=api().run_walk_forward(folder,output,train_observations=3,validation_observations=3)
    train=next(r for r in result['stock_rows'] if r['period']=='train' and r['model_id']=='golden-cross' and r['cost_rate']==.001)
    assert train['trade_count']==train['forced_exit_count']==1
    assert train['net_final_equity']==pytest.approx(1e6*.999**2)
    validation=next(r for r in result['stock_rows'] if r['period']=='validation' and r['model_id']=='golden-cross' and r['cost_rate']==.001)
    assert validation['trade_count']==0 and validation['net_return_pct']==0 and validation['win_rate_net_pct'] is None
    trade=pd.read_csv(output/'trades.csv')
    chosen=trade[(trade.model_id=='golden-cross') & (trade.cost_rate==.001)].iloc[0]
    assert chosen.entry_date==str(dates[60].date()) and chosen.exit_date==str(dates[61].date())
    assert chosen.net_return_pct==pytest.approx((.999**2-1)*100)
    benchmark=next(r for r in result['portfolio_rows'] if r['model_id']=='buy-and-hold' and r['cost_rate']==.001)
    assert benchmark['net_return_pct']==pytest.approx((.999**2-1)*100)


def test_selected_validation_portfolio_is_mean_and_mdd_of_chosen_sleeves(inputs,tmp_path):
    output=tmp_path/'result';result=api().run_walk_forward(inputs[0],output)
    equity=pd.read_csv(output/'equity.csv.gz',dtype={'symbol':str})
    for fold in result['folds']:
        fid=fold['fold_id'];rate=.001
        choice={r['symbol']:r['selected_model_id'] for r in result['selection_rows'] if r['fold_id']==fid}
        selected=equity[(equity.fold_id==fid) & (equity.period=='validation') & (equity.cost_rate==rate)]
        selected=selected[selected.apply(lambda row:choice[row.symbol]==row.model_id,axis=1)]
        expected=selected.groupby('date').net_equity.mean()
        series=[r for r in result['portfolio_series'] if r['fold_id']==fid and r['model_id']=='train-selected' and r['cost_rate']==rate]
        row=next(r for r in result['portfolio_rows'] if r['fold_id']==fid and r['model_id']=='train-selected' and r['cost_rate']==rate)
        assert [r['equity'] for r in series]==pytest.approx(expected.tolist())
        assert row['net_mdd_pct']==pytest.approx(q02.mdd(expected))


def test_stability_is_fold_statistics_with_strict_beats_not_compounded():
    returns={'golden-cross':[10,-20],'golden-cross-trend':[10,-10],'buy-and-hold':[20,-30],'train-selected':[15,0]}
    rows=[]
    for model,values in returns.items():
        for rate in q02.COST_RATES:
            for index,value in enumerate(values):
                rows.append(dict(fold_id=f'fold-0{index+1}',period='validation',model_id=model,cost_rate=rate,
                                 net_return_pct=value,net_mdd_pct=20+index*10,
                                 trade_count=None if model=='buy-and-hold' else 5+index*2))
    result=api()._stability_rows(rows)
    assert len(result)==12
    lookup={(r['model_id'],r['cost_rate']):r for r in result}
    golden=lookup['golden-cross',.001]
    assert golden==dict(model_id='golden-cross',cost_rate=.001,fold_count=2,mean_net_return_pct=-5.,median_net_return_pct=-5.,min_net_return_pct=-20.,max_net_return_pct=10.,worst_fold_mdd_pct=30.,profitable_folds=1,beat_golden_folds=0,trade_count_sum=12)
    assert lookup['golden-cross-trend',.001]['beat_golden_folds']==1
    assert lookup['train-selected',.001]['beat_golden_folds']==2
    assert lookup['train-selected',.001]['profitable_folds']==1
    assert lookup['buy-and-hold',.001]['trade_count_sum'] is None


def test_fold_portfolios_restart_in_cash_without_linked_account(tmp_path):
    folder=tmp_path/'prices';folder.mkdir()
    pd.DataFrame({'date':pd.bdate_range('2025-01-01',periods=299),'close':100.}).to_csv(folder/'005930_prices.csv',index=False)
    result=api().run_walk_forward(folder,tmp_path/'result')
    assert result['metadata']['fold_count']==2
    for row in result['portfolio_rows']:
        expected=0 if row['model_id']!='buy-and-hold' else ((1-row['cost_rate'])**2-1)*100
        assert row['net_return_pct']==pytest.approx(expected)
    assert all(r['initial_equity']==1e6 for r in result['stock_rows'])
    assert 'cumulative_return_pct' not in result['metadata']


def test_invalid_prices_dates_or_calendars_fail_before_output(inputs,tmp_path):
    folder,frame=inputs;target=folder/'005930_prices.csv'
    for number,kind in enumerate(['duplicate','nan','inf','zero','date','calendar']):
        changed=frame.copy()
        if kind=='duplicate':changed.loc[1,'date']=changed.loc[0,'date']
        elif kind=='date':changed['date']=changed.date.astype(str);changed.loc[1,'date']='invalid'
        elif kind=='calendar':changed=changed.iloc[:-1]
        else:changed.loc[1,'close']={'nan':np.nan,'inf':np.inf,'zero':0}[kind]
        changed.to_csv(target,index=False)
        output=tmp_path/f'bad-{number}'
        with pytest.raises(ValueError):api().run_walk_forward(folder,output)
        assert not output.exists()


def test_input_links_and_existing_output_are_rejected(inputs,tmp_path):
    folder,_=inputs
    directory_link=tmp_path/'linked';directory_link.symlink_to(folder,target_is_directory=True)
    with pytest.raises(ValueError):api().run_walk_forward(directory_link,tmp_path/'unused')
    existing=tmp_path/'existing';existing.mkdir();(existing/'keep').write_text('keep')
    dangling=tmp_path/'dangling';dangling.symlink_to(tmp_path/'absent')
    for output in [existing,existing/'keep',dangling]:
        with pytest.raises(FileExistsError):api().run_walk_forward(folder,output)
    (folder/'000001_prices.csv').symlink_to(folder/'005930_prices.csv')
    with pytest.raises(ValueError):api().run_walk_forward(folder,tmp_path/'file-link')
    assert (existing/'keep').read_text()=='keep'


def test_partial_write_does_not_publish_comparison(inputs,tmp_path,monkeypatch):
    original=Path.write_bytes
    def write(path,value):
        if path.name=='manifest.json':raise OSError('synthetic manifest write failure')
        return original(path,value)
    monkeypatch.setattr(Path,'write_bytes',write)
    output=tmp_path/'failed'
    with pytest.raises(OSError):api().run_walk_forward(inputs[0],output)
    assert not (output/'comparison.json').exists()


def test_cli_is_offline_with_explicit_window_settings(inputs,tmp_path,monkeypatch,capsys):
    from invest_bot.db.frame_storage import DbFrameStorage
    import requests
    def forbidden(*args,**kwargs):pytest.fail('unexpected external I/O')
    monkeypatch.setattr(DbFrameStorage,'from_settings',forbidden)
    monkeypatch.setattr(requests.Session,'request',forbidden)
    monkeypatch.setattr(subprocess,'run',forbidden)
    output=tmp_path/'cli'
    monkeypatch.setattr('sys.argv',['run_golden_trend_walk_forward.py','--prices-dir',str(inputs[0]),'--output-dir',str(output),
                                  '--train-observations','200','--validation-observations','100'])
    runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/run_golden_trend_walk_forward.py'),run_name='__main__')
    printed=capsys.readouterr().out
    assert json.loads(printed)['status']=='completed' and str(tmp_path) not in printed
    metadata=json.loads((output/'comparison.json').read_text())['metadata']
    assert metadata['train_observations']==200 and metadata['step_observations']==100 and metadata['fold_count']==2
