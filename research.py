"""Paired chronological IO and MO stress revaluation. Static opening books only."""
import argparse, csv, hashlib, json, random
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from html import escape
from math import exp, isfinite, log
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from model import evaluate, fit, load, metrics, point_delta, positions, save, spot


def interval(rows,stress,block=5,reps=2000):
    # Retain non-event dates in the sampling frame to preserve event clustering.
    gaps=[]
    for row in sorted(rows,key=lambda r:r['start']):
        if row['status']!='ok' or (stress and not row['stress']):
            gaps.append(None)
        else:
            gaps.append(abs(row['C']-row['observed'])-abs(row['A']-row['observed']))
    values=[v for v in gaps if v is not None]
    if not values:
        return dict(n=0)
    stats=dict(n=len(values),mae_C_minus_A=mean(values),wins_C=sum(v<0 for v in values))
    if len(values)<20 or len(gaps)<2*block:
        return stats
    rng=random.Random(3001000)
    estimates=[]
    for _ in range(reps):
        sample=[]
        while len(sample)<len(gaps):
            start=rng.randrange(len(gaps))
            sample.extend(gaps[(start+j)%len(gaps)] for j in range(block))
        selected=[v for v in sample[:len(gaps)] if v is not None]
        if selected:
            estimates.append(mean(selected))
    estimates.sort()
    stats.update(valid_resamples=len(estimates),low=estimates[int(.025*len(estimates))],
                 high=estimates[int(.975*len(estimates))])
    return stats

def compare(rows,calendar=None):
    for name in sorted(set(r['book'] for r in rows)):
        part=[r for r in rows if r['book']==name]
        if len({r['start'] for r in part})!=len(part):
            raise ValueError('duplicate book date')
        if calendar is not None:
            by_day={r['start']:r for r in part}
            if not by_day.keys()<=set(calendar):
                raise ValueError('book date outside evaluation window')
            part=[by_day.get(d,dict(start=d,status='unrecorded')) for d in calendar]
        for stress in (False,True):
            for block in (5,10):
                yield dict(book=name,sample='stress' if stress else 'all',block=block,
                           sessions=len(part),unrecorded=sum(r['status']=='unrecorded' for r in part),
                           **interval(part,stress,block))


def bounds(a,c,y,width):
    if not all(map(isfinite,(a,c,y,width))) or width<0:
        raise ValueError('invalid P&L or quote band')
    def gap(mark):
        return abs(c-mark)-abs(a-mark)
    ends=[gap(y-width),gap(y+width)]
    return min(ends),max(ends)

def summarize(rows):
    groups=defaultdict(list)
    for row in rows:
        if row['status']!='ok':
            continue
        low,high=bounds(*[float(row[f]) for f in ('A','C','observed','halfwidth')])
        for sample in ['all']+(['stress'] if str(row['stress'])=='True' else []):
            groups[row['book'],sample].append((low,high))
    for (book,sample),pairs in sorted(groups.items()):
        low=mean(a for a,b in pairs)
        high=mean(b for a,b in pairs)
        yield dict(book=book,sample=sample,n=len(pairs),lower=low,upper=high,
                   robust_A=sum(a>1e-6 for a,b in pairs),
                   robust_C=sum(b<-1e-6 for a,b in pairs),
                   unresolved=sum(a<=1e-6 and b>=-1e-6 for a,b in pairs),
                   ranking='C' if high<-1e-6 else 'A' if low>1e-6 else 'uncertain')


def audit(path,calendar,holdings):
    data=load(path)
    books=positions(holdings)
    if sorted(set(calendar))!=calendar:
        raise ValueError('calendar must contain unique ordered dates')
    counts=defaultdict(int)
    with open(path,encoding='utf-8-sig') as stream:
        for row in csv.DictReader(stream):
            counts[date.fromisoformat(row['date']),row['root'],date.fromisoformat(row['expiry'])]+=1
    schedule=set(calendar)
    issues=[]
    for d in sorted(({d for d,u,e in counts}|set(books))-schedule):
        issues.append(dict(date=d,reason='outside supplied calendar'))
    details=[]
    for i,d in enumerate(calendar):
        chain=data[d]
        try:
            fit(chain)
        except ValueError as exc:
            issues.append(dict(date=d,reason=str(exc)))
        for u in ('IO','MO'):
            try:
                spot(chain,u)
            except ValueError:
                issues.append(dict(date=d,root=u,reason='missing or inconsistent spot'))
            expiries=sorted(e for day,root,e in counts if day==d and root==u)
            for e in expiries:
                selected={k:v for k,v in chain.items() if k[0]==u and k[2]==e}
                if len({(v[1],v[3]) for v in selected.values()})>1:
                    issues.append(dict(date=d,root=u,expiry=e,reason='inconsistent forward or rate'))
                spreads=[]
                usable=[]
                parity=[]
                for (_,k,_,side),(s,f,t,r,mid,iv,width) in selected.items():
                    spreads.append(width/mid)
                    if (side=='C')==(k>=f) and abs(log(k/f))<=.2 and t>=5/365:
                        usable.append(k)
                    put=(u,k,e,'P')
                    if side=='C' and put in selected:
                        residual=abs(mid-selected[put][4]-exp(-r*t)*(f-k))
                        parity.append(residual>(width+selected[put][6])/2+1e-7)
                details.append(dict(date=d,root=u,expiry=e,raw=counts[d,u,e],accepted=len(selected),
                                    rejected=counts[d,u,e]-len(selected),fit_points=len(usable),
                                    relative_spread=median(spreads) if spreads else None,
                                    pairs=len(parity),parity_outside=sum(parity)))
        for name,legs in books[d].items():
            for key in legs:
                if key not in chain:
                    issues.append(dict(date=d,book=name,contract=str(key),reason='missing initial leg'))
                if i+1<len(calendar) and key not in data[calendar[i+1]]:
                    issues.append(dict(date=d,book=name,contract=str(key),reason='missing next leg'))
    return details,issues


def calendar(path):
    days={}
    with open(path,encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            d=date.fromisoformat(row['date'])
            if days and d<=max(days):
                raise ValueError('unordered or duplicate index session')
            prices=tuple(float(row[x]) for x in ('IO','MO'))
            if not all(isfinite(x) and x>0 for x in prices):
                raise ValueError('invalid benchmark level')
            days[d]=prices
    if len(days)<2:
        raise ValueError('empty transition set')
    return days


def attrition(data,marks,books=None):
    days=list(marks)
    flags={}
    for d in days:
        chain=data.get(d,{})
        try:
            fit(chain)
        except ValueError:
            flags[d]='inadequate_chain'
            continue
        flags[d]='ok'
        for i,u in enumerate(('IO','MO')):
            spots={v[0] for k,v in chain.items() if k[0]==u}
            if len(spots)!=1 or abs(spots.pop()-marks[d][i])>.01+1e-9:
                flags[d]='spot_mismatch'
    for d,e in zip(days,days[1:]):
        a,b=[y/x-1 for x,y in zip(marks[d],marks[e])]
        info=dict(start=d,end=e,io_return=a,mo_return=b,
                  sample='stress' if min(a,b)<=-.02 else 'other',
                  start_state=flags[d],end_state=flags[e])
        good=flags[d]==flags[e]=='ok'
        yield dict(**info,book='*chain*',status='ok' if good else 'unusable_snapshot')
        if books is not None:
            for name,legs in books.get(d,{}).items():
                if not good:
                    flag='unusable_snapshot'
                elif not legs.keys()<=data[d].keys():
                    flag='missing_entry'
                elif not legs.keys()<=data[e].keys():
                    flag='missing_exit'
                else:
                    flag='ok'
                yield dict(**info,book=name,status=flag)


def report(rows):
    for book in sorted({r['book'] for r in rows}):
        for sample in ('other','stress'):
            counts=Counter(r['status'] for r in rows if r['book']==book and r['sample']==sample)
            n=sum(counts.values())
            yield dict(book=book,sample=sample,sessions=n,matched=counts['ok'],
                       missing_fraction=(n-counts['ok'])/n if n else None,
                       snapshot_errors=counts['unusable_snapshot'],
                       missing_entry=counts['missing_entry'],missing_exit=counts['missing_exit'])


def group_events(days,rows,levels=None):
    rank={d:i for i,d in enumerate(days)}
    if len(rank)!=len(days) or sorted(days)!=days:
        raise ValueError('invalid calendar')
    shocks={}
    if levels is not None:
        if list(levels)!=days:
            raise ValueError('unaligned benchmark calendar')
        for a,b in zip(days,days[1:]):
            shocks[b]=tuple(v/u-1 for u,v in zip(levels[a],levels[b]))
    observations={}
    for row in rows:
        end=date.fromisoformat(str(row['end']))
        start=date.fromisoformat(str(row['start']))
        if rank[end]!=rank[start]+1:
            raise ValueError('transition spans missing date')
        moves=float(row['io_return']),float(row['mo_return'])
        if end in shocks and max(abs(a-b) for a,b in zip(shocks[end],moves))>1e-10:
            raise ValueError('inconsistent index moves')
        shocks.setdefault(end,moves)
        key=row['book'],end
        if key in observations:
            raise ValueError('duplicate observation')
        observations[key]=row
    events=[]
    for d,(a,b) in sorted(shocks.items()):
        if min(a,b)>-.02:
            continue
        if not events or rank[d]!=rank[events[-1][-1]]+1:
            events.append([])
        events[-1].append(d)
    for name in sorted({b for b,d in observations}):
        sample=[]
        for event in events:
            valid=[observations[name,d] for d in event if (name,d) in observations and observations[name,d]['status']=='ok']
            gaps=[abs(float(r['C'])-float(r['observed']))-abs(float(r['A'])-float(r['observed'])) for r in valid]
            absent=sum((name,d) not in observations for d in event)
            sample.append(dict(book=name,first=event[0],last=event[-1],sessions=len(event),
                paired=len(gaps),missing=len(event)-len(gaps),no_record=absent,unmatched=len(event)-len(gaps)-absent,
                both_down=sum(max(shocks[d])<0 for d in event),
                spread_ge_1pp=sum(abs(shocks[d][0]-shocks[d][1])>=.01-1e-12 for d in event),
                mean_gap=mean(gaps) if gaps else None,total_gap=sum(gaps)))
        total=sum(s['total_gap'] for s in sample)
        count=sum(s['paired'] for s in sample)
        for item in sample:
            other=count-item['paired']
            item['mae_gap_excluding_event']=(total-item['total_gap'])/other if other else None
            item['sign_reversal']=bool(other and item['paired'] and total*(total-item['total_gap'])<0)
            yield item

def divergence(rows):
    groups=defaultdict(list)
    for item in rows:
        if item['status']!='ok':
            continue
        a,b=float(item['io_return']),float(item['mo_return'])
        if min(a,b)>-.02:
            continue
        label='MO_lags' if b-a<=-.01+1e-12 else 'IO_lags' if a-b<=-.01+1e-12 else 'within_1pp'
        groups[item['book'],label].append(item)
    for (book,label),items in sorted(groups.items()):
        errors={m:[abs(float(r[m])-float(r['observed'])) for r in items] for m in 'AC'}
        yield dict(book=book,regime=label,n=len(items),mae_A=mean(errors['A']),mae_C=mean(errors['C']),
                   difference=mean(errors['C'])-mean(errors['A']))


def marks(path):
    quotes={}
    with open(path,encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            key=(date.fromisoformat(row['date']),row['contract'])
            mark=float(row['mid'])
            if key in quotes or not isfinite(mark) or mark<=0:
                raise ValueError(key)
            quotes[key]=mark
    return quotes

def hedge(rows,data,books,quotes):
    for item in rows:
        row=dict(item)
        start,end,name=(row[k] for k in ('start','end','book'))
        row['book']=name+'_initial_hedge'
        if row['status']!='ok':
            yield row
            continue
        legs=books[start][name]
        projected=actual=0.
        for root,fut,mult,move in [('IO','IF',300,'io_return'),('MO','IM',200,'mo_return')]:
            subset={k:n for k,n in legs.items() if k[0]==root}
            if not subset:
                continue
            expiries={k[2] for k in subset}
            if len(expiries)!=1:
                raise ValueError('require a single hedge month per root')
            contract=fut+next(iter(expiries)).strftime('%y%m')
            if (start,contract) not in quotes or (end,contract) not in quotes:
                row.update(status='missing '+contract,A=None,C=None,observed=None)
                break
            f0=quotes[start,contract]
            f1=quotes[end,contract]
            exposure=sum(point_delta(k,data[start][k])*n for k,n in subset.items())
            spot=next(data[start][k][0] for k in subset)
            lots=round(-exposure*spot/(mult*f0))
            row[fut+'_lots']=lots
            row[fut+'_residual_rmb_per_pct']=(exposure*spot+lots*mult*f0)/100
            projected+=lots*mult*f0*row[move]
            actual+=lots*mult*(f1-f0)
        if row['status']=='ok':
            row['A']+=projected
            row['C']+=projected
            row['observed']+=actual
            row.update(hedge_estimate=projected,hedge_observed=actual)
        yield row


SOURCE=Path(__file__).resolve().parent

def boundaries(dates,warmup=60):
    if dates!=sorted(set(dates)):
        raise ValueError('require unique sorted snapshots')
    # Split by the date at which the target is observed.
    development=len(dates)*3//5
    validation=len(dates)*4//5
    if development<=warmup+1 or validation<=development or validation>=len(dates):
        raise ValueError('development block requires at least one scored pair following warmup')
    return {'development':dates[warmup+1:development],
            'validation':dates[development:validation],'test':dates[validation:]}

def dates_from(path):
    with open(path,encoding='utf-8-sig') as f:
        return [date.fromisoformat(r['date']) for r in csv.DictReader(f)]
