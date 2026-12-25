"""Black pricing, implied volatility and the conditional IV model for IO/MO."""
import csv
from collections import defaultdict
from datetime import date
from math import erfc, exp, isfinite, log, sqrt
from statistics import mean


def black(f, k, t, iv, side, rate=0.02):
    if side not in ('C', 'P') or min(f,k)<=0 or min(t,iv)<0 or not all(
            map(isfinite,(f,k,t,iv,rate))):
        raise ValueError('invalid option inputs')
    sign = 1 if side=='C' else -1
    vol = iv*sqrt(t)
    discount = exp(-rate*t)
    if vol == 0:
        return discount*max(sign*(f-k),0)
    d = log(f/k)/vol + vol/2
    return discount*sign*(f*erfc(-sign*d/sqrt(2))-k*erfc(-sign*(d-vol)/sqrt(2)))/2


def invert(price,f,k,t,side,rate=0.02):
    lo,hi = 0.,5.
    if not black(f,k,t,lo,side,rate)<price<black(f,k,t,hi,side,rate):
        raise ValueError('IV unidentified or outside bracket')
    for _ in range(45):
        mid=(lo+hi)/2
        if black(f,k,t,mid,side,rate)<price:
            lo=mid
        else:
            hi=mid
    return (lo+hi)/2


def ridge(rows, penalty):
    """Weighted least squares on supplied features, unpenalized intercept."""
    n=len(rows[0][0])
    a=[[0.]*(n+1) for _ in range(n)]
    for x,y,w in rows:
        for i,v in enumerate(x):
            for j,u in enumerate([*x,y]):
                a[i][j]+=w*v*u
    for i in range(1,n):
        a[i][i]+=penalty
    for i in range(n):
        pivot=max(range(i,n),key=lambda j:abs(a[j][i]))
        a[i],a[pivot]=a[pivot],a[i]
        if abs(a[i][i])<1e-12:
            raise ValueError('singular fit')
        a[i]=[v/a[i][i] for v in a[i]]
        for j in range(n):
            if j!=i:
                a[j]=[v-a[j][i]*u for v,u in zip(a[j],a[i])]
    return [row[-1] for row in a]


def basis(f,k,t):
    x=log(k/f)/.1
    y=log(t*365/30)
    return [1,x,x*x,y,x*y,y*y]


def shock(r300,r1000):
    common=50*(r300+r1000)
    spread=100*(r1000-r300)
    return [1,common,min(common,0),spread,abs(spread)]


def dot(a,b):
    return sum(x*y for x,y in zip(a,b,strict=True))


def load(path,*,settlement_mode=False):
    chains=defaultdict(dict)
    with open(path,encoding='utf-8-sig') as src:
        reader=csv.DictReader(src)
        fields=set(reader.fieldnames or [])
        settle='settlement' in fields
        if settle!=settlement_mode:
            raise ValueError('use settlement.py for daily settlement marks and replay.py for quotes')
        if settle and fields.intersection({'bid','ask'}):
            raise ValueError('ambiguous mark convention')
        for row in reader:
            d=date.fromisoformat(row['date'])
            u=row['root']
            k=float(row['strike'])
            expiry=date.fromisoformat(row['expiry'])
            side=row['side']
            if u not in ('IO','MO') or side not in ('C','P'):
                raise ValueError(row)
            key=(u,k,expiry,side)
            if key in chains[d]:
                raise ValueError(('duplicate',d,key))
            f,s,r=map(float,[row[x] for x in ['forward','spot','rate']])
            if settle:
                if row['mark_type']!='settlement':
                    raise ValueError('unexpected mark convention')
                mid=float(row['settlement'])
                width=None
            else:
                b,a=float(row['bid']),float(row['ask'])
                if not 0<b<=a or not isfinite(a):
                    continue
                mid=(a+b)/2
                width=a-b
            if not all(map(isfinite,[f,s,mid,r,k])) or min(f,s,mid,k)<=0:
                continue
            t=(expiry-d).days/365
            if t<=0:
                continue
            try:
                iv=invert(mid,f,k,t,side,r)
            except ValueError:
                continue
            chains[d][key]=(s,f,t,r,mid,iv,width)
    return chains

def eligible(k,side,f,t):
    return (side=='C')==(k>=f) and abs(log(k/f))<=.2 and t>=5/365


def fit(chain):
    rows=defaultdict(list)
    for (u,k,exp,side),(s,f,t,r,mid,iv,width) in chain.items():
        if eligible(k,side,f,t):
            rows[u].append((basis(f,k,t),iv,1. if width is None else 1/(1+(width/mid*10)**2)))
    if any(len(rows[u])<8 or len({x[3] for x,y,w in rows[u]})<2 for u in ('IO','MO')):
        raise ValueError('insufficient chain coverage')
    return {u:ridge(rows[u],.01) for u in rows}

def train(history):
    return {u:[ridge([(x,delta[u][j],1) for x,delta in history],1.)
               for j in range(6)] for u in ('IO','MO')}

def conditional_inputs(chain,params,model,returns,days):
    x=shock(*returns)
    moves=dict(zip(('IO','MO'),returns))
    for key,(s,f,t,r,mid,iv,width) in chain.items():
        u,k,expiry,side=key
        new_t=t-days/365
        if new_t<=0:
            continue
        new_f=f*(1+moves[u])
        if new_f<=0:
            raise ValueError('invalid shock')
        shifted=[a+dot(b,x) for a,b in zip(params[u],model[u])]
        change=dot(shifted,basis(new_f,k,new_t))-dot(params[u],basis(f,k,t))
        if not days and not any(returns):
            change=0.
        if iv+change<=0:
            continue
        yield key,(new_f,new_t,r,iv,iv+change)

def scenario(chain,params,model,returns,days):
    for key,(new_f,new_t,r,iv,iv_c) in conditional_inputs(chain,params,model,returns,days):
        u,k,expiry,side=key
        mid=chain[key][4]
        a=black(new_f,k,new_t,iv,side,r)
        c=black(new_f,k,new_t,iv_c,side,r)
        yield key,(a-mid,c-mid)


def positions(path):
    books=defaultdict(lambda:defaultdict(dict))
    with open(path,encoding='utf-8-sig') as src:
        for row in csv.DictReader(src):
            book=books[date.fromisoformat(row['date'])][row['book']]
            key=(row['root'],float(row['strike']),date.fromisoformat(row['expiry']),row['side'])
            if key in book or not int(row['lots']):
                raise ValueError(('duplicate or zero position',key))
            book[key]=int(row['lots'])
    return books

def spot(chain,u):
    values={v[0] for k,v in chain.items() if k[0]==u}
    if len(values)!=1:
        raise ValueError(('inconsistent spot',u))
    return values.pop()

def aggregate(book,predictions,today,tomorrow):
    if not book or not set(book)<=predictions.keys() & tomorrow.keys():
        raise ValueError('incomplete book')
    pnl=[0.,0.,0.]
    uncertainty=0.
    for key,lots in book.items():
        actual=tomorrow[key][4]-today[key][4]
        for j,v in enumerate((*predictions[key],actual)):
            pnl[j]+=100*lots*v
        if today[key][6] is None or tomorrow[key][6] is None:
            uncertainty=None
        elif uncertainty is not None:
            uncertainty+=50*abs(lots)*(today[key][6]+tomorrow[key][6])
    return (*pnl,uncertainty)

def evaluate(path,holdings,warmup=60,*,settlement_mode=False):
    data=load(path,settlement_mode=settlement_mode)
    books=positions(holdings)
    dates=sorted(data)
    if len(dates)<=warmup+1:
        raise ValueError('not enough snapshots')
    hist=[]
    for d,e in zip(dates,dates[1:]):
        today,tomorrow=data[d],data[e]
        p=fit(today)
        returns=[spot(tomorrow,u)/spot(today,u)-1 for u in ('IO','MO')]
        if len(hist)>=warmup:
            predictions=dict(scenario(today,p,train(hist),returns,(e-d).days))
            for name,legs in books[d].items():
                record=dict(start=d,end=e,book=name,training_pairs=len(hist),
                            io_return=returns[0],mo_return=returns[1],stress=min(returns)<=-.02)
                try:
                    a,c,observed,band=aggregate(legs,predictions,today,tomorrow)
                    record.update(status='ok',A=a,C=c,observed=observed,halfwidth=band)
                except ValueError as exc:
                    record.update(status=str(exc))
                yield record
        q=fit(tomorrow)
        hist.append((shock(*returns),{u:[b-a for a,b in zip(p[u],q[u])] for u in p}))

def metrics(rows):
    for name in sorted({row['book'] for row in rows}):
        for subset in ('all','stress'):
            part=[row for row in rows if row['book']==name and (subset=='all' or row['stress'])]
            valid=[row for row in part if row['status']=='ok']
            if not valid:
                continue
            for m in 'AC':
                errors=[row[m]-row['observed'] for row in valid]
                losses=[row[m]-row['observed'] for row in valid if row['observed']<0]
                yield dict(book=name,sample=subset,method=m,n=len(errors),missing=len(part)-len(valid),
                           mae=mean(map(abs,errors)),rmse=sqrt(mean(v*v for v in errors)),
                           loss_days=len(losses),under_count=sum(v>0 for v in losses),
                           mean_shortfall=mean(max(v,0) for v in losses) if losses else None)

def save(path,rows):
    fields=list(dict.fromkeys(k for row in rows for k in row))
    if not fields:
        raise ValueError('no rows to export')
    with open(path,'w',newline='',encoding='utf-8-sig') as out:
        w=csv.DictWriter(out,fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def point_delta(key,value):
    u,k,expiry,side=key
    s,f,t,r,mid,iv,width=value
    vol=iv*sqrt(t)
    d1=log(f/k)/vol+vol/2
    return 100*exp(-r*t)*f/s*(erfc(-d1/sqrt(2))/2-(side=='P'))

def construct(today):
    result={}
    for root in ('IO','MO'):
        available=defaultdict(set)
        for (u,k,expiry,side),v in today.items():
            if u==root and 14<=v[2]*365<=65 and (v[6] is None or v[6]/v[4]<=.2):
                available[expiry,k].add(side)
        candidates=[(expiry,k) for (expiry,k),sides in available.items() if len(sides)==2]
        if not candidates:
            raise ValueError(('no liquid straddle',root))
        def rank(pair):
            expiry,k=pair
            f,t=today[root,k,expiry,'C'][1:3]
            return abs(t*365-30),abs(log(k/f)),k
        expiry,k=min(candidates,key=rank)
        call,put=[(root,k,expiry,side) for side in 'CP']
        result[root+'_directional']={put:-2}
        result[root+'_straddle']={call:10,put:10}
    for kind in ['directional','straddle']:
        result['cross_'+kind]={**result['IO_'+kind],
                               **{k:-v for k,v in result['MO_'+kind].items()}}
    return result

def make(data):
    for day,chain in sorted(data.items()):
        for name,book in construct(chain).items():
            for (u,k,e,side),n in book.items():
                yield dict(date=day,book=name,root=u,strike=k,expiry=e,side=side,lots=n)


