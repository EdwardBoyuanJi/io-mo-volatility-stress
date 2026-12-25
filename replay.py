"""Paired conditional repricing on the full exchange calendar with explicit missing legs."""
import argparse
import csv
import hashlib
import json
import math
import sys
import os
from collections import Counter,defaultdict
from datetime import date, datetime,timezone
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

import model, research

def replay(data,books,days,levels,warmup=60):
    """Stream one-step pairs. Do not join across missing calendar dates or trim missed events."""
    valid={}
    states={}
    for d in days:
        chain=data.get(d,{})
        try:
            for i,u in enumerate(('IO','MO')):
                if abs(model.spot(chain,u)-levels[d][i])>.01:raise ValueError('spot mismatch')
            valid[d]=model.fit(chain)
            states[d]='ok'
        except ValueError as exc:
            states[d]=str(exc)
    history=[]
    for i,(d,e) in enumerate(zip(days,days[1:])):
        today=data.get(d,{})
        tomorrow=data.get(e,{})
        moves=[x/y-1 for x,y in zip(levels[e],levels[d],strict=True)]
        shared=dict(start=d,end=e,training_pairs=len(history),io_return=moves[0],mo_return=moves[1],
                    stress=min(moves)<=-.02,open_fit=states[d],exit_fit=states[e])
        if i>=warmup:
            reason=''
            if len(history)<warmup:reason='insufficient prior pairs'
            elif d not in valid:reason='missing opening surface'
            elif not books.get(d):reason='no eligible position'
            forecasts={} if reason else dict(model.scenario(today,valid[d],model.train(history),moves,(e-d).days))
            for name in (u+'_'+kind for u in ('IO','MO','cross') for kind in ('directional','straddle')):
                legs=books.get(d,{}).get(name)
                row=dict(shared,book=name,status=reason or 'ok')
                if not reason:
                    if not legs:row['status']='no eligible position'
                    elif not set(legs)<=today.keys():row['status']='missing entry'
                    elif not set(legs)<=tomorrow.keys():row['status']='missing exit'
                    elif not set(legs)<=forecasts.keys():row['status']='invalid paired prediction'
                    else:
                        a,c,y,w=model.aggregate(legs,forecasts,today,tomorrow)
                        if w is None or not all(math.isfinite(x) for x in (a,c,y,w)):raise ValueError('bad marks')
                        row.update(A=a,C=c,observed=y,halfwidth=w)
                yield row
        if d in valid and e in valid:
            delta={u:[b-a for a,b in zip(valid[d][u],valid[e][u],strict=True)] for u in ('IO','MO')}
            history.append((model.shock(*moves),delta))


def check_books(data,books,days):
    for d in days:
        try:opening=model.construct(data.get(d,{}))
        except ValueError:opening={}
        if opening!=dict(books.get(d,{})):raise ValueError(('holdings not selected as of entry',d))

def evaluate(folder):
    """Revalue chronological opening positions on a local chain."""
    days=research.dates_from(folder/'calendar.csv')
    levels=research.calendar(folder/'indices.csv')
    books=model.positions(folder/'holdings.csv')
    data=model.load(folder/'processed'/'quotes.csv')
    if set(levels)!=set(days):
        raise ValueError("index levels and trading days differ")
    check_books(data,books,days)
    for row in replay(data,books,days,levels):
        yield row

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    records=list(evaluate(args.folder))
    if args.output.exists():raise FileExistsError(args.output)
    model.save(args.output,records)
    print(Counter(r['status'] for r in records if r['book']=='cross_straddle'))
