"""Risk scenarios, conditional support, grid diagnostics and offline visualisation."""
import argparse, csv, json, re
from bisect import bisect_left
from collections import defaultdict
from datetime import date
from html import escape
from math import exp, hypot, isfinite
from pathlib import Path
from model import fit, invert, load, positions, save, scenario, shock, spot, train
from research import marks


def cross(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])

def hull(points):
    ordered=sorted(set(points))
    if len(ordered)<2:
        return ordered
    def half(sequence):
        path=[]
        for p in sequence:
            while len(path)>=2 and cross(path[-2],path[-1],p)<=0:
                path.pop()
            path.append(p)
        return path[:-1]
    return half(ordered)+half(reversed(ordered))

def distance(a,b,p):
    dx,dy=b[0]-a[0],b[1]-a[1]
    length=dx**2+dy**2
    if length==0:
        return hypot(p[0]-a[0],p[1]-a[1])
    frac=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length))
    return hypot(p[0]-a[0]-frac*dx,p[1]-a[1]-frac*dy)

def support(history,returns):
    # Invert the common and spread coordinates of the fitted historical shocks.
    points=[(x[1]-x[3]/2,x[1]+x[3]/2) for x,_ in history]
    point=tuple(100*v for v in returns)
    vertices=hull(points)
    edges=list(zip(vertices,vertices[1:]+vertices[:1]))
    inside=len(vertices)>=3 and all(cross(a,b,point)>=-1e-10 for a,b in edges)
    gap=0. if inside else min(distance(a,b,point) for a,b in edges)
    return dict(outside_joint_hull=gap>1e-8,hull_distance_pp=gap,
                nearby_sessions=sum(hypot(x-point[0],y-point[1])<=1 for x,y in points))


MULTIPLIERS={'IF':300,'IM':200}

def read_hedges(path,day,books):
    holdings={}
    with open(path,encoding='utf-8-sig') as src:
        for row in csv.DictReader(src):
            if date.fromisoformat(row['date'])!=day:
                continue
            contract=row['contract']
            book=row['book']
            key=(book,contract)
            match=re.fullmatch(r'(IF|IM)(\d{2})(0[1-9]|1[0-2])',contract)
            if not match or key in holdings or book not in books:
                raise ValueError(('check futures position',key))
            if contract[2:]<day.strftime('%y%m'):
                raise ValueError('expired futures month')
            lots=int(row['lots'])
            if not lots:
                raise ValueError('zero futures position')
            holdings[key]=lots
    if not holdings:
        raise ValueError('no futures holdings on snapshot date')
    return holdings

def apply(totals,detail,holdings,quotes,scenarios,spots):
    definitions={s['name']:s for s in scenarios}
    contracts={c for b,c in holdings}
    for spec in scenarios:
        for column,value in spec.items():
            if not column.endswith('_basis_points') or not value:
                continue
            code=column.removesuffix('_basis_points')
            if code not in contracts and code not in MULTIPLIERS:
                raise ValueError(('unknown basis shock',code))
            if not isfinite(float(value)):
                raise ValueError('nonfinite basis shock')
    result=[]
    extra=[]
    for source in totals:
        row=source.copy()
        result.append(row)
        if row['status']!='ok':
            continue
        opt_a,opt_c=row['A_RMB'],row['C_RMB']
        legs=[]
        for (book,contract),lots in holdings.items():
            if book!=row['book']:
                continue
            root=contract[:2]
            underlying='IO' if root=='IF' else 'MO'
            key=row['asof'],contract
            if key not in quotes:
                row.update(status='missing futures mark '+contract,A_RMB=None,C_RMB=None,C_minus_A=None)
                break
            mark=quotes[key]
            spec=definitions[row['scenario']]
            explicit=spec.get(contract+'_basis_points')
            basis_move=float(explicit if explicit not in ('',None) else spec.get(root+'_basis_points') or 0)
            basis_source='contract' if explicit not in ('',None) else 'root'
            point_move=spots[underlying]*row[underlying]
            new=mark+spots[underlying]*row[underlying]+basis_move
            if not isfinite(new) or new<=0:
                raise ValueError(('invalid futures scenario',contract))
            pnl=(new-mark)*lots*MULTIPLIERS[root]
            legs.append(dict(asof=row['asof'],book=book,scenario=row['scenario'],root=root,
                             contract=contract,lots=lots,initial_mid=mark,ending_mid=new,
                             A_RMB=pnl,C_RMB=pnl,basis_points=basis_move,basis_source=basis_source,
                             spot_RMB=point_move*lots*MULTIPLIERS[root],
                             basis_RMB=basis_move*lots*MULTIPLIERS[root]))
        else:
            amount=sum(v['A_RMB'] for v in legs)
            extra.extend(legs)
            row.update(futures_spot_RMB=sum(v['spot_RMB'] for v in legs),
                       futures_basis_RMB=sum(v['basis_RMB'] for v in legs),options_A=opt_a,options_C=opt_c,futures_RMB=amount,
                       A_RMB=opt_a+amount,C_RMB=opt_c+amount)
    valid={(r['book'],r['scenario']) for r in result if r['status']=='ok'}
    return result,[v for v in detail if (v['book'],v['scenario']) in valid]+extra


def calibrate(data, asof):
    dates = sorted(d for d in data if d <= asof)
    if len(dates) < 61 or dates[-1] != asof:
        raise ValueError('require valuation snapshot and 60 or more prior transitions')
    history = []
    prior = fit(data[dates[0]])
    for start, end in zip(dates, dates[1:]):
        current = fit(data[end])
        moves = [spot(data[end], u) / spot(data[start], u) - 1 for u in ('IO', 'MO')]
        delta = {u: [b-a for a,b in zip(prior[u],current[u])] for u in prior}
        history.append((shock(*moves),delta))
        prior = current
    return prior, train(history), history


def analyze(data, books, asof, scenarios):
    if not books:
        raise ValueError('no positions at requested snapshot')
    chain = data[asof]
    params, model, history = calibrate(data, asof)
    detail, totals = [], []
    for row in scenarios:
        moves = [float(row[u]) for u in ('IO','MO')]
        days = int(row['days'])
        if days < 0 or any(not isfinite(v) or v<=-1 for v in moves):
            raise ValueError('invalid shock or horizon')
        x = shock(*moves)
        outside = any(v < min(h[j] for h,_ in history) or v > max(h[j] for h,_ in history)
                      for j,v in enumerate(x))
        changes = dict(scenario(chain,params,model,moves,days))
        for name,legs in books.items():
            context = dict(asof=asof,book=name,scenario=row['name'],days=days,
                           IO=moves[0],MO=moves[1],outside_factor_range=outside,**support(history,moves))
            missing = set(legs)-changes.keys()
            if missing:
                totals.append(dict(**context,status='missing or invalid legs '+str(sorted(missing))))
                continue
            a_total = c_total = 0.
            for key,lots in legs.items():
                u,k,expiry,side=key
                _,f,t,r,mid,iv,width=chain[key]
                a,c=changes[key]
                a_total += 100*lots*a
                c_total += 100*lots*c
                future_f=f*(1+moves[u=='MO'])
                try:
                    new_iv=invert(mid+c,future_f,k,t-days/365,side,r)
                except ValueError:
                    new_iv=None
                detail.append(dict(**context,root=u,strike=k,expiry=expiry,side=side,
                                   lots=lots,initial_mid=mid,initial_iv=iv,scenario_iv_C=new_iv,
                                   A_RMB=a*100*lots,C_RMB=c*100*lots))
            totals.append(dict(**context,status='ok',A_RMB=a_total,C_RMB=c_total,
                               C_minus_A=c_total-a_total))
    return totals,detail


def static_cli():
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ('quotes','positions','scenarios','asof','prefix'):
        parser.add_argument(field)
    parser.add_argument("--hedges")
    parser.add_argument("--marks")
    args=parser.parse_args()
    d=date.fromisoformat(args.asof)
    with open(args.scenarios,encoding='utf-8-sig') as source:
        cases=list(csv.DictReader(source))
    if len({r['name'] for r in cases})!=len(cases) or any(not r['name'].strip() for r in cases):
        raise ValueError("require unique nonempty scenario names")
    data=load(args.quotes)
    books=positions(args.positions).get(d)
    totals,detail=analyze(data,books,d,cases)
    if bool(args.hedges)!=bool(args.marks):
        parser.error("supply both --hedges and --marks")
    if args.hedges:
        holdings=read_hedges(args.hedges,d,books)
        totals,detail=apply(totals,detail,holdings,marks(args.marks),cases,
                            {u:spot(data[d],u) for u in ('IO','MO')})
    elif any(float(r.get(u+"_basis_points") or 0) for r in cases for u in ('IF','IM')):
        parser.error("basis changes require futures holdings and marks")
    checks=list(report(data,d,cases))
    if checks:
        save(args.prefix+'_shape.csv',checks)
    warnings={(r['scenario'],r['root'],r['expiry'],r['model']):r['flag']
              for r in checks if r['flag']!='grid_pass'}
    for item in checks:
        if item['calendar_flag'] in ('grid_pass','first_expiry'):
            continue
        for expiry in (item['earlier_expiry'],item['expiry']):
            key=(item['scenario'],item['root'],expiry,item['model'])
            warnings[key]=' '.join(filter(None,[warnings.get(key),item['calendar_flag']]))
    for row in totals:
        messages=set()
        for root,strike,expiry,side in books[row['book']]:
            for m in 'AC':
                flag=warnings.get((row['scenario'],root,expiry,m))
                if flag:
                    messages.add(f'{root} {expiry} {m} {flag}')
        row['shape_check']=' | '.join(sorted(messages)) or ('grid_pass' if row['status']=='ok' else 'incomplete')
    save(args.prefix+'_books.csv',totals)
    if detail:
        save(args.prefix+'_legs.csv',detail)
    for record in totals:
        print(record['book'],record['scenario'],record['status'],record.get('C_RMB'))


def check(strikes):
    """Nonuniform strike grid. Slopes use undiscounted calls in index points."""
    strikes=sorted(strikes)
    slopes=[(v-u)/(b-a) for (a,u),(b,v) in zip(strikes,strikes[1:])]
    return dict(increasing=sum(s>1e-8 for s in slopes),below_minus_one=sum(s<-1-1e-8 for s in slopes),
                concave=sum(t<s-1e-8 for s,t in zip(slopes,slopes[1:])),
                worst_slope_change=min((t-s for s,t in zip(slopes,slopes[1:])),default=None))

def bounds(points,x):
    """Convex interpolation bounds for a normalized call under deterministic carry."""
    j=bisect_left(points,(x,))
    if j<len(points) and points[j][0]==x:
        return points[j][1],points[j][1]
    if j==0 or j==len(points):
        raise ValueError('extrapolation')
    a,b=points[j-1]
    c,d=points[j]
    left=-1. if j<2 else (b-points[j-2][1])/(a-points[j-2][0])
    right=0. if j+1==len(points) else (points[j+1][1]-d)/(points[j+1][0]-c)
    return max(0.,1-x,b+left*(x-a),d+right*(x-c)),b+(x-a)*(d-b)/(c-a)


def calendar(short,long):
    if min(len(short),len(long))<3:
        return dict(common_nodes=0,calendar_flag='insufficient')
    lower=max(short[0][0],long[0][0])
    upper=min(short[-1][0],long[-1][0])
    nodes=sorted({k for k,v in short+long if lower<=k<=upper})
    if len(nodes)<3:
        return dict(common_nodes=len(nodes),calendar_flag='insufficient')
    differences=[]
    forced=[]
    for x in nodes:
        lo,hi=bounds(short,x)
        _,later=bounds(long,x)
        differences.append(later-hi)
        forced.append(later-lo)
    return dict(common_nodes=len(nodes),min_calendar_gap=min(differences),
                min_bound_gap=min(forced),
                calendar_flag='bound_violation' if min(forced)<-1e-8 else
                'interpolation_sensitive' if min(differences)<-1e-8 else 'grid_pass')


def diagnose(chain,predictions,moves,days):
    slices=defaultdict(dict)
    for key,values in chain.items():
        u,k,e,side=key
        s,f,t,r,mid,iv,spread=values
        horizon=t-days/365
        if horizon<=0:
            continue
        future=f*(1+moves[u])
        # Convert OTM puts into calls by parity at the stressed forward.
        if (side=='C')!=(k>=future) and (u,k,e,'P' if side=='C' else 'C') in chain:
            continue
        group=slices[u,e]
        if key not in predictions:
            group[k]=None
            continue
        group[k]=[exp(r*horizon)*(mid+v)+(future-k if side=='P' else 0.)
                  for v in predictions[key]]
    previous={}
    for (u,e),grid in sorted(slices.items()):
        for idx,m in enumerate('AC'):
            points=[(k,v[idx]) for k,v in grid.items() if v]
            diag=check(points)
            failed=sum(diag[n] for n in ['increasing','below_minus_one','concave'])
            flag='violations' if failed else 'incomplete' if len(points)<3 or len(points)<len(grid) else 'grid_pass'
            forwards={v[1]*(1+moves[u]) for k,v in chain.items() if k[0]==u and k[2]==e}
            if len(forwards)!=1:
                raise ValueError('inconsistent forward')
            forward=forwards.pop()
            normalized=sorted((k/forward,y/forward) for k,y in points)
            prior=previous.get((u,m))
            term=dict(calendar_flag='first_expiry')
            if prior:
                earlier,prev,quality=prior
                term=calendar(prev,normalized) if quality==flag=='grid_pass' else dict(calendar_flag='unreliable_slice')
                term['earlier_expiry']=earlier
            previous[u,m]=(e,normalized,flag)
            yield dict(root=u,expiry=e,model=m,points=len(points),missing=len(grid)-len(points),
                       flag=flag,**diag,**term)
