"""Synthetic regressions plus an explicit, read-only Q02 packet auditor.

Normal pytest never reads a market packet. Invoke audit_packet explicitly with
INVEST_BOT_Q02_PACKET outside pytest for the owner-supplied evidence audit.
The auditor does not call producer calculation or report helpers.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import csv
from datetime import datetime
import gzip
from hashlib import sha256
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace

import pandas as pd
import pytest

MODELS=('golden-cross','golden-cross-trend')
RATES=(0.,.001,.003)
INITIAL=1_000_000.
LABELS={'golden-cross':'골든크로스 5/20','golden-cross-trend':'매수 추세 필터 5/20/60',
        'buy-and-hold':'매수 후 보유','train-selected':'앞 구간 선택 · 종목별'}


def drawdown(curve):
    peak=INITIAL; worst=0.
    for value in curve:
        peak=max(peak,value); worst=max(worst,(1-value/peak)*100)
    return worst


def oracle(dates,prices,signals,cost):
    """Contract-level event ledger with fractional cash/quantity accounting."""
    trades=[];entry=None
    for i,signal in enumerate(signals):
        if signal=='buy' and entry is None and i+1<len(dates):
            entry=(i,i+1)
        elif signal=='sell' and entry is not None:
            trades.append((*entry,i,min(i+1,len(dates)-1),
                           'sell_signal' if i+1<len(dates) else 'sell_signal_final_close'))
            entry=None
    if entry is not None:
        trades.append((*entry,len(dates)-1,len(dates)-1,'final_close'))
    cash=net_cash=INITIAL;quantity=net_quantity=0.;gross=[];net=[];exposure=[]
    rows=[]
    for a,b,c,d,reason in trades:
        rows.append(dict(entry_signal_date=dates[a],entry_date=dates[b],entry_price=prices[b],
                         exit_signal_date=dates[c],exit_date=dates[d],exit_price=prices[d],
                         gross_return_pct=(prices[d]/prices[b]-1)*100,
                         net_return_pct=(prices[d]/prices[b]*(1-cost)**2-1)*100,
                         holding_days=(datetime.fromisoformat(dates[d])-datetime.fromisoformat(dates[b])).days,
                         exit_reason=reason))
    for i,price in enumerate(prices):
        for a,b,c,d,_ in trades:
            if b==i:
                quantity=cash/price;cash=0.
                net_quantity=net_cash*(1-cost)/price;net_cash=0.
        active=quantity>0
        for a,b,c,d,_ in trades:
            if d==i:
                cash=quantity*price;quantity=0.
                net_cash=net_quantity*price*(1-cost);net_quantity=0.
        gross.append(cash+quantity*price);net.append(net_cash+net_quantity*price)
        exposure.append(float(active))
    bh=[INITIAL*p/prices[0] for p in prices]
    bh_net=[v*(1-cost) for v in bh];bh_net[-1]*=(1-cost)
    metrics=dict(gross_return_pct=(gross[-1]/INITIAL-1)*100,net_return_pct=(net[-1]/INITIAL-1)*100,
                 gross_mdd_pct=drawdown(gross),net_mdd_pct=drawdown(net),
                 gross_final_equity=gross[-1],net_final_equity=net[-1],trade_count=len(rows),
                 forced_exit_count=sum(row['exit_reason']!='sell_signal' for row in rows),
                 exposure_pct=sum(exposure)/len(dates)*100,
                 win_rate_net_pct=sum(row['net_return_pct']>0 for row in rows)/len(rows)*100 if rows else None,
                 buy_signal_count=signals.count('buy'),sell_signal_count=signals.count('sell'),
                 bh_gross_return_pct=(bh[-1]/INITIAL-1)*100,bh_net_return_pct=(bh_net[-1]/INITIAL-1)*100,
                 bh_gross_mdd_pct=drawdown(bh),bh_net_mdd_pct=drawdown(bh_net))
    return dict(gross=gross,net=net,exposure=exposure,bh=bh,bh_net=bh_net,trades=rows,metrics=metrics)


class EvidenceHTML(HTMLParser):
    def __init__(self):
        super().__init__();self.curves={};self.panels={};self.panel=None
        self.table=None;self.row=None;self.cell=None;self.script=None;self.script_text=[]
        self.external=[];self.handlers=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if (tag=='script' and a.get('src')) or (tag in ('iframe','img') and a.get('src','').startswith(('http:','https:','//'))) or (tag=='link' and a.get('rel')=='stylesheet' and a.get('href','').startswith(('http:','https:','//'))):
            self.external.append((tag,a))
        self.handlers.extend(k for k in a if k.lower().startswith('on'))
        if tag=='section' and 'scenario' in a.get('class','').split():
            self.panel=(a['data-period'],float(a['data-cost']));self.panels[self.panel]=[]
        if tag=='table' and self.panel:
            self.table=[]
        if tag=='tr' and self.table is not None:
            self.row=[]
        if tag=='td' and self.row is not None:
            self.cell=[]
        if tag=='script' and a.get('class')=='curve-data':
            self.script=a['id'];self.script_text=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
        if self.script is not None:self.script_text.append(data)
    def handle_endtag(self,tag):
        if tag=='td' and self.cell is not None:
            self.row.append(''.join(self.cell).strip());self.cell=None
        if tag=='tr' and self.row is not None:
            if self.row:self.table.append(self.row)
            self.row=None
        if tag=='table' and self.table is not None:
            self.panels[self.panel].append(self.table);self.table=None
        if tag=='section':self.panel=None
        if tag=='script' and self.script is not None:
            self.curves[self.script]=json.loads(''.join(self.script_text));self.script=None


def audit_report(html,payload):
    parser=EvidenceHTML();parser.feed(html);counts=Counter()
    def ok(name,value):
        counts[name]+=1;assert value,name
    def rounded(text,value):
        number=float(text.replace(',','').replace('%p','').replace('%','').replace('−','-'))
        ok('report_table_values',abs(number-value)<=.00501)
    ok('offline_report',not parser.external and not parser.handlers)
    ok('report_scenarios',len(parser.curves)==len(parser.panels)==9)
    for (period,cost),tables in parser.panels.items():
        metrics=[r for r in payload['portfolio_rows'] if r['period']==period and r['cost_rate']==cost]
        curve=parser.curves[f'curve-{period}-{cost}']
        ok('report_models',len(curve['series'])==len(metrics)==len(tables[0]))
        for metric,table in zip(metrics,tables[0]):
            model=metric['model_id'];series=next(s for s in curve['series'] if s['label']==LABELS[model])
            points=sorted((r for r in payload['portfolio_series'] if r['period']==period and r['cost_rate']==cost and r['model_id']==model),key=lambda r:r['date'])
            ok('report_dates',curve['dates']==[r['date'] for r in points])
            ok('report_curve_lengths',len(series['values'])==len(points))
            for actual,row in zip(series['values'],points):
                ok('report_curve_points',math.isclose(actual,(row['equity']/INITIAL-1)*100,abs_tol=1e-8))
            ok('report_table_label',table[0]==LABELS[model])
            rounded(table[1],metric['net_return_pct']);rounded(table[3],metric['net_mdd_pct'])
        stock=[r for r in payload['stock_rows'] if r['period']==period and r['cost_rate']==cost]
        ok('report_stock_row_counts',len(tables[1])==len({r['symbol'] for r in stock}))
        for symbol,table in zip(sorted({r['symbol'] for r in stock}),tables[1]):
            records={r['model_id']:r for r in stock if r['symbol']==symbol}
            a,b=(records[m] for m in MODELS)
            ok('report_stock_symbols',table[0].endswith(f'({symbol})'))
            for text,value in zip(table[1:5],(a['net_return_pct'],b['net_return_pct'],b['net_return_pct']-a['net_return_pct'],a['bh_net_return_pct'])):
                rounded(text,value)
            for text,value in zip(table[5].split('/'),(a['net_mdd_pct'],b['net_mdd_pct'])):rounded(text.strip(),value)
            ok('report_trade_counts',table[6]==f"{a['trade_count']} / {b['trade_count']}")
        if period=='validation':
            ok('report_selection_row_counts',len(tables[2])==len(payload['selection_rows']))
            for selection,table in zip(sorted(payload['selection_rows'],key=lambda r:r['symbol']),tables[2]):
                symbol=selection['symbol'];model=selection['selected_model_id']
                train=next(r for r in payload['stock_rows'] if r['symbol']==symbol and r['period']=='train' and r['cost_rate']==.001 and r['model_id']==model)
                val=next(r for r in stock if r['symbol']==symbol and r['model_id']==model)
                ok('report_selection_label',table[1]==LABELS[model])
                for text,value in zip(table[2:6],(train['net_return_pct'],train['net_mdd_pct'],val['net_return_pct'],val['net_mdd_pct'])):rounded(text,value)
    return dict(counts)


def read_csv(path):
    opener=gzip.open if path.suffix=='.gz' else open
    with opener(path,'rt',encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))


def audit_packet(folder,*,actual=False):
    """Independent CSV/standard-math reconstruction; no producer calls here."""
    folder=Path(folder);counts=Counter()
    def ok(name,value):
        counts[name]+=1;assert value,name
    def equal(name,a,b):
        if b is None:ok(name,a in (None,''));return
        if isinstance(b,(float,int)) and not isinstance(b,bool):
            ok(name,math.isfinite(float(a)) and math.isclose(float(a),float(b),rel_tol=1e-9,abs_tol=1e-7))
        else:ok(name,a==b)
    payload=json.loads((folder/'comparison.json').read_text())
    manifest=json.loads((folder/'manifest.json').read_text());meta=payload['metadata']
    ok('completed',meta['status']=='completed' and manifest['completion_artifact']=='comparison.json')
    ok('output_manifest_coverage',set(manifest['outputs_sha256'])=={'comparison.json','signals.csv.gz','equity.csv.gz','trades.csv','summary.csv','portfolios.csv','selections.csv'})
    for name,digest in manifest['outputs_sha256'].items():ok('output_sha',sha256((folder/name).read_bytes()).hexdigest()==digest)
    for name,digest in manifest['algorithm_sha256'].items():
        ok('code_sha',sha256((Path(__file__).resolve().parents[1]/'src/invest_bot'/name).read_bytes()).hexdigest()==digest)
    inputs={};calendar=None
    for source in manifest['inputs']:
        file=folder/source['snapshot_file'];ok('input_sha',sha256(file.read_bytes()).hexdigest()==source['sha256'])
        rows=read_csv(file);pairs=[]
        for row in rows:
            day=row.get('date') or datetime.strptime(row['stck_bsop_date'],'%Y%m%d').date().isoformat()
            pairs.append((datetime.fromisoformat(day).date().isoformat(),float(row.get('close') or row['stck_clpr'])))
        pairs.sort();days=[d for d,p in pairs]
        ok('input_calendar',days==sorted(set(days)) and (calendar is None or days==calendar));calendar=days
        ok('input_rows',len(pairs)==source['rows']==meta['raw_rows'])
        inputs[source['symbol']]=pairs
    n=len(calendar);cut=59+(n-59)*7//10
    spans={'full':(59,n),'train':(59,cut),'validation':(cut,n)}
    ok('period_counts',meta['eligible_rows']==n-59 and meta['warmup_observations']==59)
    for period,(a,b) in spans.items():
        ok('chronological_split',meta['periods'][period]==dict(start_date=calendar[a],end_date=calendar[b-1],observations=b-a))
    signals=read_csv(folder/'signals.csv.gz');signal_lookup={(r['symbol'],r['model_id'],r['date']):r for r in signals}
    ok('signal_coverage',len(signal_lookup)==len(signals)==len(inputs)*n*2)
    equity=read_csv(folder/'equity.csv.gz');equity_groups=defaultdict(list)
    for row in equity:equity_groups[row['symbol'],row['period'],row['model_id'],float(row['cost_rate'])].append(row)
    trades=read_csv(folder/'trades.csv');trade_groups=defaultdict(list)
    for row in trades:trade_groups[row['symbol'],row['period'],row['model_id'],float(row['cost_rate'])].append(row)
    summary={(r['symbol'],r['period'],r['model_id'],r['cost_rate']):r for r in payload['stock_rows']}
    ok('stock_group_coverage',len(summary)==len(equity_groups)==len(inputs)*18)
    reconstructed={}
    for symbol,pairs in inputs.items():
        prices=[p for d,p in pairs];averages={w:[None if i<w-1 else math.fsum(prices[i-w+1:i+1])/w for i in range(n)] for w in (5,20,60)}
        model_signals={m:[] for m in MODELS}
        for i,day in enumerate(calendar):
            signal='hold'
            if i>=20:
                before=(averages[5][i-1],averages[20][i-1]);now=(averages[5][i],averages[20][i])
                if before[0]<before[1] and now[0]>now[1]:signal='buy'
                elif before[0]>before[1] and now[0]<now[1]:signal='sell'
            for model in MODELS:
                value=signal
                if model==MODELS[1] and value=='buy' and (averages[60][i] is None or prices[i]<=averages[60][i]):value='hold'
                model_signals[model].append(value);row=signal_lookup[symbol,model,day]
                equal('signal_close',row['close'],prices[i]);equal('signal_oracle',row['signal'],value)
                ok('signal_eligible',row['eligible']==str(i>=59))
                for w in (5,20,60):equal('signal_sma',row[f'ma_{w}'],averages[w][i])
                for w in (5,20):equal('signal_previous_sma',row[f'prev_ma_{w}'],averages[w][i-1] if i else None)
        for period,(a,b) in spans.items():
            dates=calendar[a:b]
            for model in MODELS:
                for cost in RATES:
                    key=(symbol,period,model,cost);run=oracle(dates,prices[a:b],model_signals[model][a:b],cost);reconstructed[key]=run
                    rows=sorted(equity_groups[key],key=lambda r:r['date'])
                    ok('equity_calendar',[r['date'] for r in rows]==dates)
                    for field,values in [('gross_equity',run['gross']),('net_equity',run['net']),('invested_fraction',run['exposure']),('bh_gross_equity',run['bh']),('bh_net_equity',run['bh_net'])]:
                        for row,value in zip(rows,values):equal('equity_points',row[field],value)
                    actual_trades=trade_groups[key];ok('trade_count',len(actual_trades)==len(run['trades']))
                    for row,expected in zip(actual_trades,run['trades']):
                        for field,value in expected.items():equal('trade_fields',row[field],value)
                    for field,value in run['metrics'].items():equal('stock_metrics',summary[key][field],value)
                    equal('trade_compounding',run['net'][-1],INITIAL*math.prod(1+r['net_return_pct']/100 for r in run['trades']))
    choices={symbol:min(MODELS,key=lambda model:(-reconstructed[symbol,'train',model,.001]['metrics']['net_return_pct'],reconstructed[symbol,'train',model,.001]['metrics']['net_mdd_pct'],model)) for symbol in inputs}
    ok('selection_coverage',len(payload['selection_rows'])==len(inputs))
    for row in payload['selection_rows']:
        symbol=row['symbol'];model=choices[symbol];ok('train_only_selection',row['selected_model_id']==model)
        for period in ('train','validation'):
            for field in ('net_return_pct','net_mdd_pct'):equal('selection_values',row[f'{period}_{field}'],reconstructed[symbol,period,model,.001]['metrics'][field])
    portfolio_series=defaultdict(list)
    for row in payload['portfolio_series']:portfolio_series[row['period'],row['model_id'],row['cost_rate']].append(row)
    ok('portfolio_group_coverage',len(payload['portfolio_rows'])==len(portfolio_series)==30)
    for metric in payload['portfolio_rows']:
        period,model,cost=(metric[k] for k in ('period','model_id','cost_rate'));a,b=spans[period]
        sleeves=[reconstructed[symbol,period,choices[symbol] if model=='train-selected' else (MODELS[0] if model=='buy-and-hold' else model),cost] for symbol in inputs]
        fields=('bh','bh_net') if model=='buy-and-hold' else ('gross','net')
        gross,net=([math.fsum(run[field][i] for run in sleeves)/len(sleeves) for i in range(b-a)] for field in fields)
        points=sorted(portfolio_series[period,model,cost],key=lambda r:r['date'])
        ok('portfolio_calendar',[r['date'] for r in points]==calendar[a:b])
        for row,g,v in zip(points,gross,net):equal('portfolio_points',row['gross_equity'],g);equal('portfolio_points',row['equity'],v)
        for field,value in dict(gross_return_pct=(gross[-1]/INITIAL-1)*100,net_return_pct=(net[-1]/INITIAL-1)*100,
                                gross_mdd_pct=drawdown(gross),net_mdd_pct=drawdown(net),gross_final_equity=gross[-1],net_final_equity=net[-1],
                                trade_count=None if model=='buy-and-hold' else sum(len(r['trades']) for r in sleeves),constituents=len(inputs)).items():equal('portfolio_metrics',metric[field],value)
    for filename,records,keys in [('summary.csv',payload['stock_rows'],('symbol','period','model_id','cost_rate')),
                                  ('portfolios.csv',payload['portfolio_rows'],('period','model_id','cost_rate')),
                                  ('selections.csv',payload['selection_rows'],('symbol',))]:
        rows=read_csv(folder/filename);lookup={tuple(str(r[k]) for k in keys):r for r in rows}
        ok('csv_row_counts',len(lookup)==len(rows)==len(records))
        for record in records:
            row=lookup[tuple(str(record[k]) for k in keys)]
            for field,value in record.items():equal('csv_json_values',row[field],value)
    if (folder/'comparison.html').exists():counts.update(audit_report((folder/'comparison.html').read_text(),payload))
    if actual:
        ok('actual_dimensions',len(inputs)==16 and n==494 and len(calendar[59:])==435 and cut-59==304 and n-cut==131)
        source=json.loads((folder/'source-provenance.json').read_text());pre=json.loads((folder/'reference-preflight.json').read_text())
        ok('reference_sha_chain',pre['reference_results_sha256']==source['reference_results_sha256']==meta['reference']['sha256'])
        ok('source_period',source['source_metadata']['eligible_start']==calendar[59] and source['source_metadata']['as_of']==calendar[-1])
        ok('reference_coverage',{r['symbol'] for r in pre['rows']}=={r['symbol'] for r in payload['reference_replay']}==set(inputs) and len(pre['rows'])==len(payload['reference_replay'])==16)
        for row in pre['rows']:
            ok('reference_preflight',row['signal_rows']==494 and row['signal_differences']==0 and all(abs(v)<=1e-8 for v in row['metric_deltas'].values()) and bool(re.fullmatch('[a-f0-9]{64}',row['saved_signal_sha256'])))
        for row in payload['reference_replay']:
            ok('reference_match',row['status']=='match' and row['reason'] is None and all(abs(v)<=1e-8 for v in row['deltas'].values()))
            current=reconstructed[row['symbol'],'full',MODELS[0],.001]['metrics']
            for field,value in row['current'].items():equal('reference_metrics',value,current[field]);equal('reference_metrics',row['reference'][field],current[field])
        ok('source_input_coverage',{r['symbol'] for r in source['inputs']}==set(inputs))
        for row in source['inputs']:
            digest=sha256((folder/'inputs'/f"{row['symbol']}_prices.csv").read_bytes()).hexdigest()
            ok('source_provenance_sha',row['source_sha256']==row['staged_sha256']==digest)
    return dict(checks=dict(counts),total_checks=sum(counts.values()),symbols=len(inputs),signal_rows=len(signals),
                equity_rows=len(equity),trade_rows=len(trades),stock_scenarios=len(summary),portfolio_scenarios=len(portfolio_series),
                portfolio_points=len(payload['portfolio_series']),actual=actual)


@pytest.fixture(scope='module')
def synthetic_packet(tmp_path_factory):
    from invest_bot.jobs import golden_trend_study as study
    root=tmp_path_factory.mktemp('q02-independent');inputs=root/'prices';inputs.mkdir()
    dates=pd.bdate_range('2026-01-02',periods=112)
    for symbol,values in [('005930',[120+20*math.sin(i/5)+.15*i for i in range(112)]),
                          ('000660',[220-35*math.sin(i/6)-.1*i for i in range(112)])]:
        pd.DataFrame(dict(date=dates,close=values,ma_5=-999,ma_20=999,signal='buy')).to_csv(inputs/f'{symbol}_prices.csv',index=False)
    output=root/'result';payload=study.run_study(inputs,output)
    return output,payload


def test_adversarial_gap_fills_reinvestment_and_same_day_terminal_costs():
    from invest_bot.jobs import golden_trend_study as study
    days=['2026-01-02','2026-01-05','2026-01-09','2026-01-12','2026-01-20','2026-01-26','2026-02-02']
    prices=[100,200,50,100,80,40,60];signals=['buy','sell','buy','sell','hold','buy','sell']
    frame=pd.DataFrame(dict(date=pd.to_datetime(days),close=prices,signal=signals))
    for cost,(run,row) in study._evaluate_period('005930',MODELS[0],'full',frame).items():
        expected=oracle(days,prices,signals,cost)
        assert run.gross.tolist()==pytest.approx(expected['gross'])
        assert run.net.tolist()==pytest.approx(expected['net'])
        assert row['net_final_equity']==pytest.approx(INITIAL*.25*.8*(1-cost)**6)
        assert run.trades.entry_price.tolist()==[200,100,60]
        assert run.trades.exit_price.tolist()==[50,80,60]
        assert row['forced_exit_count']==1


def test_split_boundary_discards_pending_buy_and_never_carries_prior_position():
    from invest_bot.jobs import golden_trend_study as study
    frame=pd.DataFrame(dict(date=pd.to_datetime(['2026-01-02','2026-01-05','2026-01-09','2026-01-12','2026-01-20','2026-01-26']),
                            close=[100,100,100,50,500,500],signal=['buy','hold','buy','sell','buy','hold']))
    train,row=study._evaluate_period('005930',MODELS[0],'train',frame.iloc[:3])[.003]
    val,vrow=study._evaluate_period('005930',MODELS[0],'validation',frame.iloc[3:])[.003]
    assert len(train.trades)==len(val.trades)==1
    assert val.trades.entry_date.iloc[0]==frame.date.iloc[5]
    assert val.net[0]==INITIAL and val.net[-1]==pytest.approx(INITIAL*.997**2)
    assert row['net_return_pct']==pytest.approx(vrow['net_return_pct'])


def test_two_stock_saved_packet_matches_independent_full_reconstruction(synthetic_packet):
    output,_=synthetic_packet
    result=audit_packet(output)
    assert result['symbols']==2 and result['stock_scenarios']==36
    assert result['portfolio_scenarios']==30 and result['total_checks']>10_000


def test_portfolio_asymmetric_drawdown_uses_initial_peak_and_average_sleeves():
    from invest_bot.jobs import golden_trend_study as study
    a=[INITIAL,800_000,1_400_000,700_000];b=[INITIAL,1_400_000,800_000,1_300_000]
    runs=[SimpleNamespace(gross=v,net=v,trades=pd.DataFrame(columns=['exit_reason'])) for v in (a,b)]
    row,curve=study._portfolio('validation','train-selected',.001,pd.date_range('2026-01-01',periods=4),runs)
    expected=[INITIAL,1_100_000,1_100_000,INITIAL]
    assert [r['equity'] for r in curve]==expected
    assert row['net_mdd_pct']==pytest.approx(100/11)
    assert row['net_mdd_pct']!=pytest.approx((drawdown(a)+drawdown(b))/2)


def test_training_selection_rejects_missing_or_ambiguous_reference_cost_candidates():
    from invest_bot.jobs import golden_trend_study as study
    rows=[dict(period='train',cost_rate=.001,model_id=m,net_return_pct=1,net_mdd_pct=2) for m in MODELS]
    for bad in (rows[:1],rows+[dict(rows[0])], [dict(rows[0]),dict(rows[1],cost_rate=.003)]):
        with pytest.raises(ValueError):study._select_train(bad)


def test_conflicting_price_aliases_cannot_create_a_completed_output(tmp_path):
    from invest_bot.jobs import golden_trend_study as study
    inputs=tmp_path/'prices';inputs.mkdir()
    days=pd.bdate_range('2026-01-02',periods=80)
    for symbol in ('005930','000660'):
        pd.DataFrame(dict(date=days,close=100,stck_bsop_date=days.strftime('%Y%m%d'),stck_clpr=101)).to_csv(inputs/f'{symbol}_prices.csv',index=False)
    output=tmp_path/'invalid'
    with pytest.raises(ValueError):study.run_study(inputs,output)
    assert not output.exists()


def test_end_to_end_report_tables_curves_units_and_whitelisted_provenance(synthetic_packet):
    from scripts.render_golden_trend_study import render_report
    _,payload=synthetic_packet
    unsafe='</script><img src=https://invalid.example/ onerror=alert(1)>'
    html=render_report(payload,dict(symbol_names={'005930':unsafe},analysis_date=unsafe,
                                  source_metadata={'as_of':unsafe},unrecognized_secret='QA-SYNTHETIC-DO-NOT-RENDER'))
    assert unsafe not in html and 'QA-SYNTHETIC-DO-NOT-RENDER' not in html
    counts=audit_report(html,payload)
    assert counts['report_curve_points']>500 and counts['report_table_values']>100


def test_report_rejects_missing_and_duplicate_interior_calendar_points(synthetic_packet):
    from scripts.render_golden_trend_study import render_report
    _,payload=synthetic_packet
    for duplicate in (False,True):
        bad=deepcopy(payload);series=bad['portfolio_series'];point=[r for r in series if r['period']=='full' and r['cost_rate']==0 and r['model_id']==MODELS[0]][1]
        if duplicate:series.append(dict(point))
        else:series.remove(point)
        with pytest.raises(ValueError,match='calendar'):render_report(bad)
