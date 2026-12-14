"""Synthetic Q03 regressions and an explicitly invoked market-packet audit."""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import mean, median

import pandas as pd
import pytest

from tests.test_q02_independent_qa import (
    EvidenceHTML, INITIAL, LABELS, MODELS, RATES, drawdown, oracle, read_csv,
)

PORTFOLIOS=(*MODELS,'buy-and-hold','train-selected')


class WalkForwardHTML(EvidenceHTML):
    def __init__(self):
        super().__init__();self.stability_depth=0;self.texts=defaultdict(list)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='div':
            if self.stability_depth:self.stability_depth+=1
            elif a.get('class')=='stability':
                self.panel=('stability',float(a['data-cost']));self.panels[self.panel]=[];self.stability_depth=1
        super().handle_starttag(tag,attrs)
    def handle_data(self,data):
        if self.panel:self.texts[self.panel].append(data)
        super().handle_data(data)
    def handle_endtag(self,tag):
        super().handle_endtag(tag)
        if tag=='div' and self.stability_depth:
            self.stability_depth-=1
            if not self.stability_depth:self.panel=None


def stability_oracle(rows):
    lookup={(r['fold_id'],r['model_id'],r['cost_rate']):r for r in rows}
    result=[]
    for model in PORTFOLIOS:
        for cost in RATES:
            selected=[r for r in rows if r['model_id']==model and r['cost_rate']==cost]
            values=[r['net_return_pct'] for r in selected]
            result.append(dict(model_id=model,cost_rate=cost,fold_count=len(selected),
                               mean_net_return_pct=mean(values),median_net_return_pct=median(values),
                               min_net_return_pct=min(values),max_net_return_pct=max(values),
                               worst_fold_mdd_pct=max(r['net_mdd_pct'] for r in selected),
                               profitable_folds=sum(v>0 for v in values),
                               beat_golden_folds=sum(r['net_return_pct']>lookup[r['fold_id'],MODELS[0],cost]['net_return_pct'] for r in selected),
                               trade_count_sum=None if model=='buy-and-hold' else sum(r['trade_count'] for r in selected)))
    return result


def audit_report(html,payload):
    counts=Counter();parser=WalkForwardHTML();parser.feed(html)
    def ok(name,value):counts[name]+=1;assert value,name
    def rounded(text,value):
        number=float(text.replace(',','').replace('%p','').replace('%','').replace('−','-'))
        ok('html_table_values',abs(number-value)<=.00501)
    ok('offline_html',not parser.external and not parser.handlers)
    ok('html_panel_count',len(parser.curves)==len(payload['folds'])*3 and len(parser.panels)==len(parser.curves)+3)
    for fold in payload['folds']:
        fid=fold['fold_id']
        for cost in RATES:
            tables=parser.panels[fid,cost];curve=parser.curves[f'curve-{fid}-{cost}']
            metrics=[r for r in payload['portfolio_rows'] if r['fold_id']==fid and r['cost_rate']==cost]
            ok('html_model_coverage',len(curve['series'])==len(tables[0])==len(metrics)==4)
            text=''.join(parser.texts[fid,cost])
            for part in ('train','validation'):
                ok('html_period_text',fold[part]['start_date'] in text and fold[part]['end_date'] in text)
            for metric,table in zip(metrics,tables[0]):
                model=metric['model_id'];series=next(r for r in curve['series'] if r['label']==LABELS[model])
                points=sorted((r for r in payload['portfolio_series'] if r['fold_id']==fid and r['model_id']==model and r['cost_rate']==cost),key=lambda r:r['date'])
                ok('html_curve_calendar',curve['dates']==[r['date'] for r in points] and len(series['values'])==len(points)==fold['validation']['observations'])
                for value,row in zip(series['values'],points):ok('html_curve_points',math.isclose(value,(row['equity']/INITIAL-1)*100,abs_tol=1e-8))
                ok('html_model_label',table[0]==LABELS[model]);rounded(table[1],metric['net_return_pct']);rounded(table[3],metric['net_mdd_pct'])
                ok('html_portfolio_trade_count',table[4]==('—' if metric['trade_count'] is None else str(metric['trade_count'])))
            stock=[r for r in payload['stock_rows'] if r['fold_id']==fid and r['period']=='validation' and r['cost_rate']==cost]
            symbols=sorted({r['symbol'] for r in stock})
            ok('html_stock_count',len(tables[1])==len(symbols))
            for symbol,table in zip(symbols,tables[1]):
                a,b=(next(r for r in stock if r['symbol']==symbol and r['model_id']==model) for model in MODELS)
                ok('html_symbol',table[0].endswith(f'({symbol})'))
                for value,expected in zip(table[1:5],(a['net_return_pct'],b['net_return_pct'],b['net_return_pct']-a['net_return_pct'],a['bh_net_return_pct'])):rounded(value,expected)
                for value,expected in zip(table[5].split('/'),(a['net_mdd_pct'],b['net_mdd_pct'])):rounded(value.strip(),expected)
                ok('html_stock_trade_count',table[6]==f"{a['trade_count']} / {b['trade_count']}")
            choices=sorted((r for r in payload['selection_rows'] if r['fold_id']==fid),key=lambda r:r['symbol'])
            ok('html_selection_count',len(tables[2])==len(choices))
            for selection,table in zip(choices,tables[2]):
                symbol=selection['symbol'];model=selection['selected_model_id']
                train=next(r for r in payload['stock_rows'] if r['fold_id']==fid and r['period']=='train' and r['cost_rate']==.001 and r['symbol']==symbol and r['model_id']==model)
                val=next(r for r in stock if r['symbol']==symbol and r['model_id']==model)
                ok('html_train_selection',table[1]==LABELS[model])
                for value,expected in zip(table[2:6],(train['net_return_pct'],train['net_mdd_pct'],val['net_return_pct'],val['net_mdd_pct'])):rounded(value,expected)
                ok('html_selected_trade_count',table[6]==str(val['trade_count']))
    for cost in RATES:
        rows=[r for r in payload['stability_rows'] if r['cost_rate']==cost];tables=parser.panels['stability',cost]
        ok('html_stability_count',len(tables)==1 and len(tables[0])==len(rows)==4)
        for row,table in zip(rows,tables[0]):
            ok('html_stability_label',table[0]==LABELS[row['model_id']])
            rounded(table[1],row['mean_net_return_pct']);rounded(table[2],row['median_net_return_pct'])
            for value,expected in zip(table[3].split('~'),(row['min_net_return_pct'],row['max_net_return_pct'])):rounded(value.strip(),expected)
            rounded(table[4],row['worst_fold_mdd_pct'])
            ok('html_stability_counts',table[5]==f"{row['profitable_folds']} / {row['fold_count']}" and table[6]==f"{row['beat_golden_folds']} / {row['fold_count']}")
            ok('html_stability_trade_sum',table[7]==('—' if row['trade_count_sum'] is None else str(row['trade_count_sum'])))
    return dict(counts)


def audit_packet(folder,*,actual=False):
    """Read-only reconstruction; calls only the prior independent QA ledger."""
    folder=Path(folder);counts=Counter()
    def ok(name,value):counts[name]+=1;assert value,name
    def eq(name,value,expected):
        if expected is None:ok(name,value in (None,''))
        elif isinstance(expected,(int,float)) and not isinstance(expected,bool):
            ok(name,math.isfinite(float(value)) and math.isclose(float(value),expected,rel_tol=1e-9,abs_tol=1e-7))
        else:ok(name,value==expected)
    payload=json.loads((folder/'comparison.json').read_text());meta=payload['metadata']
    manifest=json.loads((folder/'manifest.json').read_text())
    outputs={'comparison.json','signals.csv.gz','equity.csv.gz','trades.csv','summary.csv','portfolios.csv','selections.csv','stability.csv'}
    ok('complete_outputs',meta['status']=='completed' and manifest['completion_artifact']=='comparison.json' and set(manifest['outputs_sha256'])==outputs)
    for name,digest in manifest['outputs_sha256'].items():ok('output_sha',sha256((folder/name).read_bytes()).hexdigest()==digest)
    for name,digest in manifest['algorithm_sha256'].items():ok('code_sha',sha256((Path(__file__).resolve().parents[1]/'src/invest_bot'/name).read_bytes()).hexdigest()==digest)
    inputs={};calendar=None
    for source in manifest['inputs']:
        path=folder/source['snapshot_file'];ok('input_sha',sha256(path.read_bytes()).hexdigest()==source['sha256'])
        pairs=[]
        for row in read_csv(path):
            day=row.get('date') or datetime.strptime(row['stck_bsop_date'],'%Y%m%d').date().isoformat()
            pairs.append((datetime.fromisoformat(day).date().isoformat(),float(row.get('close') or row['stck_clpr'])))
        pairs.sort();days=[d for d,p in pairs]
        ok('raw_calendar',days==sorted(set(days)) and (calendar is None or calendar==days));calendar=days
        ok('raw_rows',len(pairs)==meta['raw_rows']==source['rows']);inputs[source['symbol']]=pairs
    n=len(calendar);train=meta['train_observations'];valid=meta['validation_observations'];fold_count=(n-59-train)//valid
    ok('metadata_windows',meta['warmup_observations']==59 and meta['eligible_rows']==n-59 and meta['step_observations']==valid and meta['fold_count']==fold_count)
    folds=[]
    for i in range(fold_count):
        start=59+i*valid;middle=start+train;end=middle+valid
        parts={part:dict(start_index=a,end_index_exclusive=b,start_date=calendar[a],end_date=calendar[b-1],observations=b-a)
               for part,a,b in [('train',start,middle),('validation',middle,end)]}
        folds.append(dict(fold_id=f'fold-{i+1:02d}',**parts))
    ok('fold_oracle',payload['folds']==manifest['folds']==folds)
    tail_start=59+train+fold_count*valid
    ok('tail_exclusion',meta['unused_tail']==dict(observations=n-tail_start,start_date=calendar[tail_start] if tail_start<n else None,end_date=calendar[-1] if tail_start<n else None))
    ok('validation_total',meta['validation_observations_total']==fold_count*valid)
    signal_rows=read_csv(folder/'signals.csv.gz');signal_lookup={(r['symbol'],r['model_id'],r['date']):r for r in signal_rows}
    ok('signal_coverage',len(signal_lookup)==len(signal_rows)==len(inputs)*n*2)
    signals={}
    for symbol,pairs in inputs.items():
        prices=[p for d,p in pairs];sma={w:[None if i<w-1 else math.fsum(prices[i-w+1:i+1])/w for i in range(n)] for w in (5,20,60)}
        for model in MODELS:
            values=[]
            for i,day in enumerate(calendar):
                signal='hold'
                if i>=20:
                    if sma[5][i-1]<sma[20][i-1] and sma[5][i]>sma[20][i]:signal='buy'
                    elif sma[5][i-1]>sma[20][i-1] and sma[5][i]<sma[20][i]:signal='sell'
                if model==MODELS[1] and signal=='buy' and (sma[60][i] is None or prices[i]<=sma[60][i]):signal='hold'
                values.append(signal);row=signal_lookup[symbol,model,day]
                eq('signal_value',row['signal'],signal);eq('signal_price',row['close'],prices[i]);ok('signal_eligible',row['eligible']==str(i>=59))
                for w in (5,20,60):eq('signal_sma',row[f'ma_{w}'],sma[w][i])
                for w in (5,20):eq('signal_previous_sma',row[f'prev_ma_{w}'],sma[w][i-1] if i else None)
            signals[symbol,model]=values
    equity=read_csv(folder/'equity.csv.gz');equity_groups=defaultdict(list)
    for row in equity:equity_groups[row['fold_id'],row['symbol'],row['period'],row['model_id'],float(row['cost_rate'])].append(row)
    trades=read_csv(folder/'trades.csv');trade_groups=defaultdict(list)
    for row in trades:trade_groups[row['fold_id'],row['symbol'],row['period'],row['model_id'],float(row['cost_rate'])].append(row)
    stocks={(r['fold_id'],r['symbol'],r['period'],r['model_id'],r['cost_rate']):r for r in payload['stock_rows']}
    ok('stock_scenario_coverage',len(stocks)==len(equity_groups)==len(payload['stock_rows'])==fold_count*len(inputs)*12)
    reconstructed={}
    for fold in folds:
        fid=fold['fold_id']
        for period in ('train','validation'):
            a,b=fold[period]['start_index'],fold[period]['end_index_exclusive'];dates=calendar[a:b]
            for symbol,pairs in inputs.items():
                prices=[p for d,p in pairs][a:b]
                for model in MODELS:
                    for cost in RATES:
                        key=(fid,symbol,period,model,cost);run=oracle(dates,prices,signals[symbol,model][a:b],cost);reconstructed[key]=run
                        rows=sorted(equity_groups[key],key=lambda r:r['date']);ok('equity_calendar',[r['date'] for r in rows]==dates)
                        for field,values in [('gross_equity',run['gross']),('net_equity',run['net']),('invested_fraction',run['exposure']),('bh_gross_equity',run['bh']),('bh_net_equity',run['bh_net'])]:
                            for row,value in zip(rows,values):eq('equity_points',row[field],value)
                        ok('trade_count',len(trade_groups[key])==len(run['trades']))
                        for row,expected in zip(trade_groups[key],run['trades']):
                            for field,value in expected.items():eq('trade_fields',row[field],value)
                        for field,value in run['metrics'].items():eq('stock_metrics',stocks[key][field],value)
                        eq('trade_compounding',run['net'][-1],INITIAL*math.prod(1+r['net_return_pct']/100 for r in run['trades']))
    choices={}
    for fold in folds:
        fid=fold['fold_id']
        for symbol in inputs:
            choices[fid,symbol]=min(MODELS,key=lambda model:(-reconstructed[fid,symbol,'train',model,.001]['metrics']['net_return_pct'],reconstructed[fid,symbol,'train',model,.001]['metrics']['net_mdd_pct'],model))
    ok('selection_coverage',len(payload['selection_rows'])==len(choices))
    for row in payload['selection_rows']:
        fid,symbol=row['fold_id'],row['symbol'];model=choices[fid,symbol]
        ok('train_only_selection',row['selected_model_id']==model and row['selection_cost_rate']==.001)
        for period in ('train','validation'):
            for field in ('net_return_pct','net_mdd_pct'):eq('selection_metrics',row[f'{period}_{field}'],reconstructed[fid,symbol,period,model,.001]['metrics'][field])
        eq('selection_trade_count',row['validation_trade_count'],reconstructed[fid,symbol,'validation',model,.001]['metrics']['trade_count'])
    point_groups=defaultdict(list)
    for row in payload['portfolio_series']:point_groups[row['fold_id'],row['model_id'],row['cost_rate']].append(row)
    ok('portfolio_coverage',len(point_groups)==len(payload['portfolio_rows'])==fold_count*12)
    computed_portfolios=[]
    for row in payload['portfolio_rows']:
        fid,model,cost=(row[k] for k in ('fold_id','model_id','cost_rate'))
        fold=next(f for f in folds if f['fold_id']==fid);a,b=fold['validation']['start_index'],fold['validation']['end_index_exclusive']
        sleeves=[reconstructed[fid,symbol,'validation',choices[fid,symbol] if model=='train-selected' else (MODELS[0] if model=='buy-and-hold' else model),cost] for symbol in inputs]
        fields=('bh','bh_net') if model=='buy-and-hold' else ('gross','net')
        gross,net=([math.fsum(run[field][i] for run in sleeves)/len(sleeves) for i in range(b-a)] for field in fields)
        points=sorted(point_groups[fid,model,cost],key=lambda r:r['date']);ok('portfolio_calendar',[r['date'] for r in points]==calendar[a:b])
        for point,g,v in zip(points,gross,net):eq('portfolio_points',point['gross_equity'],g);eq('portfolio_points',point['equity'],v)
        metric=dict(fold_id=fid,period='validation',model_id=model,cost_rate=cost,start_date=calendar[a],end_date=calendar[b-1],observations=b-a,
                    initial_equity=INITIAL,constituents=len(inputs),gross_return_pct=(gross[-1]/INITIAL-1)*100,net_return_pct=(net[-1]/INITIAL-1)*100,
                    gross_mdd_pct=drawdown(gross),net_mdd_pct=drawdown(net),gross_final_equity=gross[-1],net_final_equity=net[-1],
                    trade_count=None if model=='buy-and-hold' else sum(len(run['trades']) for run in sleeves))
        for field,value in metric.items():eq('portfolio_metrics',row[field],value)
        computed_portfolios.append(metric)
    expected_stability=stability_oracle(computed_portfolios)
    ok('stability_coverage',len(payload['stability_rows'])==12)
    for expected in expected_stability:
        row=next(r for r in payload['stability_rows'] if r['model_id']==expected['model_id'] and r['cost_rate']==expected['cost_rate'])
        for field,value in expected.items():eq('stability_metrics',row[field],value)
    for filename,records,keys in [('summary.csv',payload['stock_rows'],('fold_id','symbol','period','model_id','cost_rate')),
                                  ('portfolios.csv',payload['portfolio_rows'],('fold_id','model_id','cost_rate')),
                                  ('selections.csv',payload['selection_rows'],('fold_id','symbol')),
                                  ('stability.csv',payload['stability_rows'],('model_id','cost_rate'))]:
        rows=read_csv(folder/filename);lookup={tuple(str(r[k]) for k in keys):r for r in rows};ok('csv_row_counts',len(lookup)==len(rows)==len(records))
        for record in records:
            row=lookup[tuple(str(record[k]) for k in keys)]
            for field,value in record.items():eq('csv_json_values',row[field],value)
    if (folder/'comparison.html').exists():counts.update(audit_report((folder/'comparison.html').read_text(),payload))
    if actual:
        ok('actual_dimensions',len(inputs)==16 and n==494 and fold_count==5 and train==120 and valid==60 and meta['unused_tail']['observations']==15)
        ok('actual_validation_coverage',folds[0]['validation']['start_date']=='2025-07-09' and folds[-1]['validation']['end_date']=='2026-09-30' and meta['validation_observations_total']==300)
        source=json.loads((folder/'source-provenance.json').read_text());ok('source_coverage',{r['symbol'] for r in source['inputs']}==set(inputs))
        for row in source['inputs']:
            digest=sha256((folder/'inputs'/f"{row['symbol']}_prices.csv").read_bytes()).hexdigest()
            ok('source_input_sha',row['source_sha256']==row['staged_sha256']==digest)
    return dict(checks=dict(counts),total_checks=sum(counts.values()),symbols=len(inputs),folds=fold_count,signal_rows=len(signal_rows),equity_rows=len(equity),trade_rows=len(trades),stock_scenarios=len(stocks),selections=len(choices),portfolio_scenarios=len(point_groups),portfolio_points=len(payload['portfolio_series']),stability_rows=len(expected_stability),actual=actual)


@pytest.fixture(scope='module')
def synthetic(tmp_path_factory):
    from invest_bot.jobs.golden_trend_walk_forward import run_walk_forward
    root=tmp_path_factory.mktemp('q03-independent');inputs=root/'prices';inputs.mkdir()
    dates=pd.bdate_range('2026-01-02',periods=124)
    for symbol,values in [('005930',[100+20*math.sin(i/4)+i*.1 for i in range(124)]),('000660',[180+30*math.cos(i/5)-i*.05 for i in range(124)])]:
        pd.DataFrame(dict(date=dates,close=values)).to_csv(inputs/f'{symbol}_prices.csv',index=False)
    output=root/'result';payload=run_walk_forward(inputs,output,train_observations=24,validation_observations=12)
    return inputs,output,payload


def rerun_with_changes(synthetic,tmp_path,mutate):
    from invest_bot.jobs.golden_trend_walk_forward import run_walk_forward
    inputs,_,_=synthetic;target=tmp_path/'prices';target.mkdir()
    for path in inputs.iterdir():
        frame=pd.read_csv(path);mutate(frame);frame.to_csv(target/path.name,index=False)
    output=tmp_path/'result';return output,run_walk_forward(target,output,train_observations=24,validation_observations=12)


def test_unfinished_tail_changes_cannot_alter_any_completed_fold(synthetic,tmp_path):
    _,_,before=synthetic
    def mutate(frame):frame.loc[len(frame)-5:,'close']=[10_000,.01,20_000,.02,30_000]
    _,after=rerun_with_changes(synthetic,tmp_path,mutate)
    assert before['metadata']['unused_tail']['observations']==5
    for key in ('folds','stock_rows','selection_rows','portfolio_rows','portfolio_series','stability_rows'):
        assert before[key]==after[key]


def test_validation_is_future_for_own_selection_but_legitimate_past_for_next_training(synthetic,tmp_path):
    _,_,before=synthetic;bounds=before['folds'][0]['validation']
    def mutate(frame):frame.loc[bounds['start_index']+1:bounds['start_index']+4,'close']=[10_000,.01,20_000,.02]
    output,after=rerun_with_changes(synthetic,tmp_path,mutate)
    train=lambda p,f:[r for r in p['stock_rows'] if r['fold_id']==f and r['period']=='train']
    selection=lambda p:[{k:r[k] for k in ('symbol','selected_model_id','train_net_return_pct','train_net_mdd_pct')} for r in p['selection_rows'] if r['fold_id']=='fold-01']
    assert train(before,'fold-01')==train(after,'fold-01') and selection(before)==selection(after)
    assert train(before,'fold-02')!=train(after,'fold-02')
    assert audit_packet(output)['selections']==6  # Independently recompute all later windows as well.


def test_irregular_observations_reset_every_fold_and_charge_both_terminal_fills(tmp_path,monkeypatch):
    from invest_bot.jobs import golden_trend_walk_forward as study
    inputs=tmp_path/'prices';inputs.mkdir();dates=pd.date_range('2026-01-02',periods=70,freq='3D')
    values={symbol:[base+(i%7)*step for i in range(70)] for symbol,base,step in [('005930',100,20),('000660',250,-15)]}
    for symbol,prices in values.items():pd.DataFrame(dict(date=dates,close=prices)).to_csv(inputs/f'{symbol}_prices.csv',index=False)
    original=study.q02.build_model_signals
    def controlled(frame):
        result=original(frame)
        for row in result.values():
            row['signal']='hold';row.loc[[59,63,66],'signal']='buy';row.loc[[62,68],'signal']='sell'
        return result
    monkeypatch.setattr(study.q02,'build_model_signals',controlled)
    payload=study.run_walk_forward(inputs,tmp_path/'result',train_observations=4,validation_observations=3)
    for row in payload['stock_rows']:
        fold=next(f for f in payload['folds'] if f['fold_id']==row['fold_id']);a,b=fold[row['period']]['start_index'],fold[row['period']]['end_index_exclusive']
        signals=['buy' if i in (59,63,66) else 'sell' if i in (62,68) else 'hold' for i in range(70)]
        expected=oracle([str(d.date()) for d in dates[a:b]],values[row['symbol']][a:b],signals[a:b],row['cost_rate'])
        assert row['net_final_equity']==pytest.approx(expected['net'][-1])
        assert row['trade_count']==1 and row['forced_exit_count']==1
    trades=read_csv(tmp_path/'result/trades.csv')
    assert all((datetime.fromisoformat(r['entry_date'])-datetime.fromisoformat(r['entry_signal_date'])).days==3 for r in trades)


def test_two_symbol_packet_reconciles_selected_sleeves_and_direct_portfolio_drawdowns(synthetic):
    _,output,_=synthetic;result=audit_packet(output)
    assert result['folds']==3 and result['stock_scenarios']==72 and result['portfolio_scenarios']==36
    assert result['total_checks']>10_000


def test_stability_even_fold_median_losses_ties_and_strict_beats_are_not_linked_returns():
    from invest_bot.jobs.golden_trend_walk_forward import _stability_rows
    values={MODELS[0]:[-60,0,20,30],MODELS[1]:[-60,0,20.00000001,10],
            'buy-and-hold':[0,0,0,0],'train-selected':[-60,-1,21,30]}
    rows=[dict(fold_id=f'fold-{i}',period='validation',model_id=model,cost_rate=cost,
               net_return_pct=value,net_mdd_pct=[10,20,40,30][i],trade_count=None if model=='buy-and-hold' else i+1)
          for model,returns in values.items() for cost in RATES for i,value in enumerate(returns)]
    actual=_stability_rows(list(reversed(rows)));expected=stability_oracle(rows)
    for row,wanted in zip(actual,expected):
        for key,value in wanted.items():
            assert row[key]==pytest.approx(value) if isinstance(value,(float,int)) else row[key]==value
    row=next(r for r in actual if r['model_id']==MODELS[0] and r['cost_rate']==.001)
    assert row['mean_net_return_pct']==-2.5 and row['median_net_return_pct']==10
    assert row['mean_net_return_pct']!=sum(values[MODELS[0]])
    assert row['mean_net_return_pct']!=pytest.approx((math.prod(1+r/100 for r in values[MODELS[0]])-1)*100)
    assert next(r for r in actual if r['model_id']==MODELS[1])['beat_golden_folds']==1
    assert next(r for r in actual if r['model_id']=='buy-and-hold')['profitable_folds']==0


def test_report_real_synthetic_curve_tables_fold_periods_and_stability_units(synthetic):
    from scripts.render_golden_trend_walk_forward import render_report
    _,_,payload=synthetic
    unsafe='</script><img src=https://invalid.example/ onerror=alert(1)>'
    html=render_report(payload,dict(analysis_date=unsafe,symbol_names={'005930':unsafe},unrecognized_secret='QA-SYNTHETIC-SECRET'))
    assert unsafe not in html and 'QA-SYNTHETIC-SECRET' not in html
    result=audit_report(html,payload)
    assert result['html_curve_points']==432 and result['html_stability_counts']==12


def test_report_blocks_train_boundary_and_validation_overlap_even_when_curves_are_unchanged(synthetic):
    from scripts.render_golden_trend_walk_forward import render_report
    _,_,payload=synthetic
    for kind in ('training','validation'):
        bad=deepcopy(payload)
        if kind=='training':bad['folds'][0]['train']['end_date']=bad['folds'][0]['validation']['start_date']
        else:bad['folds'][1]['validation']['start_date']=bad['folds'][0]['validation']['end_date']
        with pytest.raises(ValueError,match='overlap|follow'):render_report(bad)
