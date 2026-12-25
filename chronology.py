"""Check the licensed primary chain against the paper and test information timing."""
from datetime import datetime,timedelta
from pathlib import Path
from statistics import mean
import csv
import math
import sys

import model
import replay
import research


def csv_rows(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        yield from csv.DictReader(stream)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def control(folder):
    dates=research.dates_from(folder/'calendar.csv')
    levels=research.calendar(folder/'indices.csv')
    require(len(dates)==1056 and dates==list(levels),'calendar mismatch')
    quotes=folder/'processed/quotes.csv'
    for mark in csv_rows(quotes):
        stamp=datetime.fromisoformat(mark['quote_time'])
        if stamp.tzinfo is not None:
            require(stamp.utcoffset()==timedelta(hours=8),'expected China time')
        lag=datetime.fromisoformat(mark['date']+' 14:55:00')-stamp.replace(tzinfo=None)
        require(timedelta(0)<=lag<=timedelta(seconds=15),('stale or future mark',stamp))
    chain=model.load(quotes)
    books=model.positions(folder/'holdings.csv')
    replay.check_books(chain,books,dates)
    valid=set()
    for day in dates:
        try:
            model.fit(chain.get(day,{}))
        except ValueError:
            continue
        valid.add(day)
    prior={}
    count=0
    for d,e in zip(dates,dates[1:]):
        prior[d]=count
        count+=int(d in valid and e in valid)
    require(count==564,('unexpected number of adjacent pairs',count))
    def core(calendar):
        return [r for r in replay.replay(chain,books,calendar,levels) if r['book']=='cross_straddle']
    full=core(dates)
    require(len(full)==len(dates)-61,'scheduled rows missing')
    for i,r in enumerate(full,60):
        require((r['start'],r['end'])==(dates[i],dates[i+1]),('calendar skip',i))
        require(r['training_pairs']==prior[r['start']],('training set mismatch',i))
    groups=research.boundaries(dates)
    for name,ends in groups.items():
        part=[r for r in full if r['end'] in ends]
        require([r['end'] for r in part]==list(ends),name)
        for case in csv_rows(Path(__file__).with_name(name+'.csv')):
            if case['method'] not in ['A','C'] or case['book']!='cross_straddle':
                continue
            stress=case['sample']=='stress'
            candidates=[r for r in part if not stress or r['stress']]
            scored=[r for r in candidates if r['status']=='ok']
            require((len(scored),len(candidates)-len(scored))==(int(case['n']),int(case['missing'])),name)
            losses=[abs(r[case['method']]-r['observed']) for r in scored]
            require(abs(mean(losses)-float(case['mae']))<1e-5,(name,case))
            require(abs(math.sqrt(mean(x*x for x in losses))-float(case['rmse']))<1e-5,(name,case))
        # Re-run with an actual truncated exchange calendar and truncated input maps.
        stop=next(r['end'] for r in part if r['status']=='ok')
        restricted=dates[:dates.index(stop)+1]
        def truncate(mapping):
            return {d:mapping[d] for d in restricted if d in mapping}
        prefix=[r for r in replay.replay(truncate(chain),truncate(books),restricted,truncate(levels))
                if r['book']=='cross_straddle']
        require(prefix==full[:len(restricted)-61],('post-cutoff data affected earlier values',stop))
        print(name,len(part),'prefix through',stop,'and summary match')
    print('History count, as-of holdings, quote times and release comparisons verified.')


if __name__=='__main__':
    control(Path(sys.argv[1]))

