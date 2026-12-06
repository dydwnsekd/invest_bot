"""Static Lean-only algorithm. Copied verbatim; YAML never becomes executable code."""

from AlgorithmImports import *
from datetime import datetime, timedelta
from hashlib import sha256
from decimal import Decimal
import json


class ComparisonPrice(PythonData):
    def GetSource(self, config, date, isLive):
        return SubscriptionDataSource('/Algorithm/prices.csv', SubscriptionTransportMedium.LocalFile, FileFormat.Csv)

    def Reader(self, config, line, date, isLive):
        if not line or line.startswith('date,'):
            return None
        day,close=line.strip().split(',')
        bar=ComparisonPrice()
        bar.Symbol=config.Symbol
        bar.Time=datetime.strptime(day,'%Y-%m-%d')
        bar.EndTime=bar.Time+timedelta(days=1)
        bar.Value=float(close)
        return bar


class Algorithm(QCAlgorithm):
    def Initialize(self):
        with open('/Algorithm/parameters.json') as stream:
            self.spec=json.load(stream)
        self.SetTimeZone(TimeZones.Utc)
        self.SetStartDate(datetime.strptime(self.spec['dates'][0],'%Y-%m-%d'))
        self.SetEndDate(datetime.strptime(self.spec['dates'][-1],'%Y-%m-%d')+timedelta(days=1))
        self.SetCash(self.spec['initial_cash'])
        self.Settings.FreePortfolioValuePercentage=0
        self.Settings.MinimumOrderMarginPortfolioPercentage=0
        security=self.AddData(ComparisonPrice,'KIS03',Resolution.Daily,TimeZones.Utc,False,1)
        self.symbol=security.Symbol
        self.SetBenchmark(self.symbol)
        security.SetFeeModel(ConstantFeeModel(0))
        security.SetSlippageModel(ConstantSlippageModel(0))
        security.SetSettlementModel(ImmediateSettlementModel())
        self.fast=SimpleMovingAverage(int(self.spec['parameters']['short_window']))
        self.slow=SimpleMovingAverage(int(self.spec['parameters']['long_window']))
        self.previous=None
        self.pending=None
        self.open_trade=None
        self.signals=[]
        self.trades=[]
        self.equity=[]

    def _order(self, quantity):
        ticket=self.MarketOrder(self.symbol,quantity)
        if ticket.Status!=OrderStatus.Filled:
            raise RuntimeError('Expected synchronous full fill.')
        return float(ticket.AverageFillPrice)

    def _enter(self, day, signal_day):
        cash=Decimal(str(self.Portfolio.Cash))
        price=Decimal(str(self.Securities[self.symbol].Price))
        quantity=int(cash // price)
        if not quantity*price <= cash < (quantity+1)*price:
            raise RuntimeError('Integer lot calculation is inconsistent with cash.')
        if quantity<=0:
            return
        price=self._order(quantity)
        self.open_trade={'entry_signal_date':signal_day,'entry_date':day,'entry_price':price}

    def _exit(self, day, signal_day, reason):
        price=self._order(-self.Portfolio[self.symbol].Quantity)
        trade={**self.open_trade,'exit_signal_date':signal_day,'exit_date':day,
               'exit_price':price,'exit_reason':reason}
        trade['return_pct']=(price/trade['entry_price']-1)*100
        self.trades.append(trade)
        self.open_trade=None

    def OnData(self, data):
        if not data.ContainsKey(self.symbol):
            return
        bar=data[self.symbol]
        day=bar.Time.strftime('%Y-%m-%d')
        if day not in self.spec['dates']:
            return
        if self.pending is not None:
            action,signal_day=self.pending
            self.pending=None
            if action=='buy': self._enter(day,signal_day)
            else: self._exit(day,signal_day,'sell_signal')
        self.fast.Update(bar.EndTime,bar.Value)
        self.slow.Update(bar.EndTime,bar.Value)
        signal='hold'
        if self.fast.IsReady and self.slow.IsReady:
            current=(float(self.fast.Current.Value),float(self.slow.Current.Value))
            if self.previous is not None:
                if self.previous[0]<self.previous[1] and current[0]>current[1]: signal='buy'
                elif self.previous[0]>self.previous[1] and current[0]<current[1]: signal='sell'
            self.previous=current
        self.signals.append({'date':day,'signal':signal})
        final=day==self.spec['dates'][-1]
        if signal=='buy' and self.open_trade is None and not final:
            self.pending=('buy',day)
        elif signal=='sell' and self.open_trade is not None:
            if final: self._exit(day,day,'sell_signal_final_close')
            else: self.pending=('sell',day)
        if final and self.open_trade is not None:
            self._exit(day,day,'final_close')
        self.equity.append({'date':day,'equity':float(self.Portfolio.TotalPortfolioValue),
                            'cash':float(self.Portfolio.Cash),
                            'quantity':float(self.Portfolio[self.symbol].Quantity)})

    def OnEndOfAlgorithm(self):
        with open('/Algorithm/prices.csv','rb') as stream:
            digest=sha256(stream.read()).hexdigest()
        result={'schema_version':1,'engine':'QuantConnect.Lean','engine_version':str(Globals.Version),
                'input_sha256':digest,'parameters':self.spec['parameters'],
                'initial_cash':self.spec['initial_cash'], 'signals':self.signals,
                'trades':self.trades,'equity':self.equity}
        with open('/Results/comparison.json','w') as stream:
            json.dump(result,stream,allow_nan=False)
