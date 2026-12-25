"""Independent synthetic-only reader boundaries and real AppTest transitions."""
from copy import deepcopy
import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from invest_bot.dashboard import research_results as reader
from invest_bot.dashboard import streamlit_research as ui
from tests.test_research_results import packets

LABELS={'golden-cross':'골든크로스 5/20','golden-cross-trend':'골든크로스 + 추세 60',
        'buy-and-hold':'매수 후 보유','train-selected':'앞 구간에서 선택'}


@pytest.fixture(scope='module')
def assets(packets,tmp_path_factory):
    from invest_bot.jobs.golden_trend_study import run_study
    root=tmp_path_factory.mktemp('g10-independent-assets');prices=root/'prices';prices.mkdir()
    for path in (packets/'q02/inputs').iterdir():
        frame=pd.read_csv(path);frame['close']=frame.close.iloc[::-1].to_numpy()
        frame.to_csv(prices/path.name,index=False)
    run_study(prices,root/'alternate')
    return {'q02':packets/'q02','q03':packets/'q03','alternate':root/'alternate'}


@pytest.fixture(autouse=True)
def isolate_and_forbid_execution(assets,tmp_path,monkeypatch):
    from invest_bot.jobs import golden_trend_study,golden_trend_walk_forward
    from invest_bot.backtest.runner import DEFAULT_BACKTEST_RUNNER
    monkeypatch.setattr(Path,'home',classmethod(lambda cls:tmp_path/'synthetic-home'))
    monkeypatch.setattr(tempfile,'tempdir',str(tmp_path))
    def forbidden(*a,**kw):pytest.fail('Saved-results viewing attempted producer/runner work')
    monkeypatch.setattr(golden_trend_study,'run_study',forbidden)
    monkeypatch.setattr(golden_trend_walk_forward,'run_walk_forward',forbidden)
    monkeypatch.setattr(DEFAULT_BACKTEST_RUNNER,'run',forbidden)


def copy_assets(assets,tmp_path,both=True):
    root=tmp_path/'research';root.mkdir()
    for kind in (('q02','q03') if both else ('q02',)):
        shutil.copytree(assets[kind],root/kind)
    return root


def render_fixture(root,route=False):
    from pathlib import Path
    import streamlit as st
    from invest_bot.dashboard import streamlit_research,streamlit_dashboard
    st.session_state.update(st.session_state.pop('_qa_restore',{}))
    if route:
        def forbidden(*a,**kw):raise AssertionError('Market read callback invoked during research')
        streamlit_dashboard._render_report_views(None,None,research_root=Path(root),
            read_preview_frame=forbidden,load_indicator_frame_for_symbol=forbidden,load_professional_frame_for_symbol=forbidden)
    else:
        streamlit_research.render_research_tab(Path(root))


def launch(root,*,route=False):
    screen=AppTest.from_function(render_fixture,args=(str(root),route),default_timeout=30).run()
    assert not screen.exception
    return screen


def select(screen,key,value):
    screen.selectbox(key=key).set_value(value).run()
    assert not screen.exception


def rendered_text(screen):
    return '\n'.join(str(element.value) for group in (screen.caption,screen.markdown,screen.info,screen.warning) for element in group)


def hashes(root):
    return {str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}


def rehash_comparison(run):
    manifest=json.loads((run/'manifest.json').read_text())
    manifest['outputs_sha256']['comparison.json']=sha256((run/'comparison.json').read_bytes()).hexdigest()
    (run/'manifest.json').write_text(json.dumps(manifest))


def verify_display(screen,root):
    """Compare every displayed metric and Plotly point to raw saved data."""
    run=root/screen.selectbox(key='research_run').value
    payload=json.loads((run/'comparison.json').read_text())
    q03=payload['metadata'].get('study_type')=='golden-trend-walk-forward'
    fold=screen.selectbox(key='research_fold').value if q03 else ''
    period='validation' if q03 else screen.selectbox(key='research_period').value
    cost=screen.selectbox(key='research_cost').value;symbol=screen.selectbox(key='research_symbol').value
    match=lambda row:row.get('fold_id','')==fold and row['period']==period and float(row['cost_rate'])==cost
    stocks=[row for row in payload['stock_rows'] if match(row) and (symbol=='all' or row['symbol']==symbol)]
    if symbol=='all':
        records=[row for row in payload['portfolio_rows'] if match(row)]
        records.sort(key=lambda row:list(LABELS).index(row['model_id']))
        curves={row['model_id']:sorted((p['date'],p['equity']) for p in payload['portfolio_series'] if match(p) and p['model_id']==row['model_id']) for row in records}
    else:
        records=sorted(stocks,key=lambda row:('golden-cross','golden-cross-trend').index(row['model_id']))
        records=records+[dict(model_id='buy-and-hold',net_return_pct=records[0]['bh_net_return_pct'],net_mdd_pct=records[0]['bh_net_mdd_pct'],trade_count=None)]
        with gzip.open(run/'equity.csv.gz','rt') as stream:
            rows=[row for row in csv.DictReader(stream) if match(row) and row['symbol']==symbol]
        curves={model:sorted((row['date'],float(row['net_equity'])) for row in rows if row['model_id']==model) for model in ('golden-cross','golden-cross-trend')}
        curves['buy-and-hold']=sorted((row['date'],float(row['bh_net_equity'])) for row in rows if row['model_id']=='golden-cross')
    table=screen.dataframe[0].value
    assert table['전략'].tolist()==[LABELS[r['model_id']] for r in records]
    assert table['순수익률(%)'].tolist()==[r['net_return_pct'] for r in records]
    assert table['최대낙폭(%)'].tolist()==[r['net_mdd_pct'] for r in records]
    traces=json.loads(screen.get('plotly_chart')[0].proto.spec)['data']
    assert len(traces)==len(records)
    points=0
    for trace,row in zip(traces,records):
        saved=curves[row['model_id']]
        assert trace['name']==LABELS[row['model_id']]
        assert trace['x']==[day for day,value in saved]
        assert trace['y']==[(value/payload['metadata']['initial_equity']-1)*100 for day,value in saved]
        points+=len(saved)
    stats=[e for e in screen.expander if e.label=='전체 포트폴리오 회차 통계']
    assert bool(stats)==(q03 and symbol=='all')
    detail=next(d.value for d in screen.dataframe if '종목' in d.value.columns and '순수익률(%)' in d.value.columns)
    assert len(detail)==len(stocks)
    if symbol!='all':assert all(str(value).startswith(symbol) for value in detail['종목'])
    return points


def test_malicious_manifest_and_input_directory_swap_never_open_foreign_data(assets,tmp_path,monkeypatch):
    root=copy_assets(assets,tmp_path,both=False);run=root/'q02'
    foreign=tmp_path/'foreign';foreign.mkdir();(foreign/'000660_prices.csv').write_text('QA-PRIVATE-DO-NOT-READ')
    manifest_path=run/'manifest.json';original_manifest=manifest_path.read_bytes();manifest=json.loads(original_manifest)
    manifest['outputs_sha256']['../foreign/000660_prices.csv']='0'*64
    manifest_path.write_text(json.dumps(manifest))
    opened=[];original_open=os.open
    def secure_open(path,flags,*a,**kw):
        opened.append((str(path),flags))
        assert not flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)
        assert 'foreign' not in str(path)
        return original_open(path,flags,*a,**kw)
    with monkeypatch.context() as guard:
        guard.setattr(os,'open',secure_open)
        assert reader.load_research_run(root,'q02').status=='corrupt'
    manifest_path.write_bytes(original_manifest)
    original_hash=reader._hash;swapped=[]
    def swap_before_inputs(parent,name,*a,**kw):
        result=original_hash(parent,name,*a,**kw)
        if name=='trades.csv' and not swapped:
            (run/'inputs').rename(run/'old-inputs');(run/'inputs').symlink_to(foreign,target_is_directory=True);swapped.append(True)
        return result
    with monkeypatch.context() as guard:
        guard.setattr(os,'open',secure_open);guard.setattr(reader,'_hash',swap_before_inputs)
        result=reader.load_research_run(root,'q02')
    assert swapped and result.status=='corrupt' and result.run is None
    assert all(flags & os.O_NOFOLLOW for path,flags in opened if path=='inputs')
    assert 'QA-PRIVATE' not in repr(result)


def test_unknown_credentials_and_hostile_names_stay_out_of_markdown_charts_and_html(assets,tmp_path,monkeypatch):
    root=copy_assets(assets,tmp_path,both=False);run=root/'q02'
    hostile='![track](https://invalid.example/i)';secret='QA-UNKNOWN-CREDENTIAL-SENTINEL'
    (run/'source-provenance.json').write_text(json.dumps({'analysis_date':'2026-12-16','symbol_names':{'000660':hostile},'app_secret':secret,'source_metadata':{'token':secret}}))
    payload=json.loads((run/'comparison.json').read_text());payload['unrecognized_credential']=secret
    (run/'comparison.json').write_text(json.dumps(payload));rehash_comparison(run)
    (run/'comparison.html').write_text('<script>'+secret+'</script>')
    original_file=reader._file
    def no_html(parent,name,*a,**kw):
        assert not str(name).endswith('.html')
        return original_file(parent,name,*a,**kw)
    monkeypatch.setattr(reader,'_file',no_html);before=hashes(root)
    screen=launch(root);select(screen,'research_symbol','000660')
    verify_display(screen,root)
    assert hostile not in rendered_text(screen) and secret not in rendered_text(screen)
    assert hostile in '\n'.join(str(v) for d in screen.dataframe for v in d.value.astype(str).to_numpy().ravel())
    assert secret not in '\n'.join(str(v) for d in screen.dataframe for v in d.value.astype(str).to_numpy().ravel())
    assert hostile not in screen.get('plotly_chart')[0].proto.spec
    assert not screen.get('html') and not screen.get('iframe')
    assert hashes(root)==before


def test_same_run_id_replaced_by_valid_new_content_resets_filters_and_uses_new_values(assets,tmp_path):
    root=copy_assets(assets,tmp_path,both=False);screen=launch(root)
    select(screen,'research_period','full');select(screen,'research_cost',.003);select(screen,'research_symbol','005930')
    verify_display(screen,root);old=screen.dataframe[0].value.copy(deep=True)
    token=deepcopy(screen.session_state['research_bundle_token'])
    shutil.rmtree(root/'q02');shutil.copytree(assets['alternate'],root/'q02')
    screen.run();assert not screen.exception
    assert screen.session_state['research_bundle_token']!=token
    assert screen.selectbox(key='research_run').value=='q02'
    assert screen.selectbox(key='research_period').value=='validation'
    assert screen.selectbox(key='research_cost').value==.001 and screen.selectbox(key='research_symbol').value=='all'
    verify_display(screen,root);assert not screen.dataframe[0].value.equals(old)


def test_rename_corrupt_delete_and_wrong_typed_widget_recovery_never_leave_old_results(assets,tmp_path):
    root=copy_assets(assets,tmp_path);screen=launch(root)
    select(screen,'research_run','q03');select(screen,'research_symbol','005930')
    (root/'q03').rename(root/'renamed')
    screen.session_state['_qa_restore']={'research_run':['missing'],'research_period':17,'research_fold':{},'research_cost':None,'research_symbol':{'bad':'symbol'}}
    screen.run();assert not screen.exception
    assert screen.selectbox(key='research_run').value in ('q02','renamed')
    assert screen.selectbox(key='research_symbol').value=='all';verify_display(screen,root)
    active=screen.selectbox(key='research_run').value
    (root/active/'comparison.json').write_text('untrusted broken content')
    screen.run();assert not screen.exception
    assert screen.selectbox(key='research_run').value!=active and screen.warning
    verify_display(screen,root)
    screen.session_state['qa-unrelated-backtest-state']='preserve'
    for p in tuple(root.iterdir()):shutil.rmtree(p)
    screen.run();assert not screen.exception
    assert not screen.dataframe and not screen.get('plotly_chart')
    assert screen.session_state['qa-unrelated-backtest-state']=='preserve'
    assert not any(key.startswith('research_') for key in screen.session_state.filtered_state)


def test_all_stock_curve_points_match_saved_csv_across_period_cost_symbol_and_last_fold(assets,tmp_path):
    root=copy_assets(assets,tmp_path);before=hashes(root);screen=launch(root)
    select(screen,'research_run','q02');views=points=0
    for period in ('full','train','validation'):
        select(screen,'research_period',period)
        for cost in (0.,.001,.003):
            select(screen,'research_cost',cost)
            for symbol in ('000660','005930'):
                select(screen,'research_symbol',symbol);points+=verify_display(screen,root);views+=1
    select(screen,'research_run','q03')
    payload=json.loads((root/'q03/comparison.json').read_text())
    select(screen,'research_fold',payload['folds'][-1]['fold_id'])
    for cost in (0.,.001,.003):
        select(screen,'research_cost',cost)
        for symbol in ('005930','000660'):
            select(screen,'research_symbol',symbol);points+=verify_display(screen,root);views+=1
    select(screen,'research_symbol','all');points+=verify_display(screen,root);views+=1
    assert views==25 and points>2000 and hashes(root)==before


def test_selected_run_reopen_rejects_discovery_to_render_replacement(assets,tmp_path,monkeypatch):
    root=copy_assets(assets,tmp_path,both=False);screen=launch(root);assert screen.dataframe
    discover=ui.discover_research_runs;changed=[]
    def replace_after_discovery(path):
        index=discover(path)
        if not changed:
            (root/'q02/manifest.json').unlink();changed.append(True)
        return index
    monkeypatch.setattr(ui,'discover_research_runs',replace_after_discovery)
    screen.run();assert not screen.exception
    assert changed and screen.warning and not screen.dataframe and not screen.get('plotly_chart')
    assert 'research_bundle_token' not in screen.session_state
    assert all(key not in screen.session_state for key in ui.CONTROL_KEYS)


def test_real_market_research_radio_switches_keep_callbacks_independent_and_drop_deleted_research(assets,tmp_path,monkeypatch):
    from invest_bot.dashboard import streamlit_dashboard as dashboard
    root=copy_assets(assets,tmp_path,both=False);calls=[]
    def market(snapshot,service,**callbacks):
        calls.append((snapshot,service))
        assert set(callbacks)=={'read_preview_frame','load_indicator_frame_for_symbol','load_professional_frame_for_symbol'}
        dashboard.st.info('QA MARKET VIEW')
    monkeypatch.setattr(dashboard,'_render_reports_tab',market)
    discovery=ui.discover_research_runs;reads=[]
    def discover(path):reads.append(path);return discovery(path)
    monkeypatch.setattr(ui,'discover_research_runs',discover)
    screen=launch(root,route=True);assert calls==[(None,None)] and not reads
    screen.radio(key='report_view_kind_widget').set_value('전략 연구').run()
    assert not screen.exception and screen.dataframe and calls==[(None,None)] and reads
    verify_display(screen,root);count=len(reads)
    screen.radio(key='report_view_kind_widget').set_value('시장 리포트').run()
    assert not screen.exception and len(calls)==2 and len(reads)==count
    assert not screen.dataframe and not screen.get('plotly_chart')
    shutil.rmtree(root/'q02')
    screen.radio(key='report_view_kind_widget').set_value('전략 연구').run()
    assert not screen.exception and len(calls)==2 and not screen.dataframe and not screen.get('plotly_chart')


def test_home_research_handoff_selects_the_symbol_only_when_saved(assets, tmp_path):
    root = copy_assets(assets, tmp_path, both=False)
    screen = launch(root)
    symbol = reader.discover_research_runs(root).runs[0].metadata['symbols'][0]
    screen.session_state['_qa_restore'] = {'research_requested_symbol': symbol}
    screen.run()
    assert not screen.exception
    assert screen.selectbox(key='research_symbol').value == symbol
    assert 'research_requested_symbol' not in screen.session_state
    verify_display(screen, root)

    screen.session_state['_qa_restore'] = {'research_requested_symbol': '999999'}
    screen.run()
    assert not screen.exception
    assert '999999의 저장 비교 결과가 없습니다.' in rendered_text(screen)
    assert screen.selectbox(key='research_symbol').value == symbol
