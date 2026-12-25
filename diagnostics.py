"""Opening information and discrete strike diagnostics on both historical chains."""
from pathlib import Path
from collections import Counter
from datetime import datetime,timedelta
import sys,csv,math

import model,stress,research

def rows(path):
    with path.open(encoding='utf-8-sig') as f:
        yield from csv.DictReader(f)

def check(root):
    days=research.dates_from(root/'calendar.csv')
    levels=research.calendar(root/'indices.csv')
    chain=model.load(root/'processed/quotes.csv')
    count=Counter()
    for row in rows(root/'processed/quotes.csv'):
        stamp=datetime.fromisoformat(row['quote_time'])
        cutoff=datetime.fromisoformat(row['date']+' 14:55:00')
        assert timedelta(0)<=cutoff-stamp.replace(tzinfo=None)<=timedelta(seconds=15)
        assert 0<float(row['bid'])<=float(row['ask'])
        count['quotes']+=1
    valid={}
    for d,marks in chain.items():
        for (u,k,e,side),(s,f,t,r,mid,v,w) in marks.items():
            assert abs(s-levels[d][int(u=='MO')])<=.01
            assert abs(t*365-(e-d).days)<1e-7
            assert abs(mid-model.black(f,k,t,v,side,r))<1e-6
            assert abs(model.black(f,k,t,v,'C',r)-model.black(f,k,t,v,'P',r)-math.exp(-r*t)*(f-k))<1e-6
            count['inverted']+=1
        try:valid[d]=model.fit(marks)
        except ValueError:continue
    starts={d:e for d,e in zip(days,days[1:])}
    flags={}
    hist=[]
    n_prior={}
    for d,e in starts.items():
        n_prior[d]=len(hist)
        a,b=[y/x-1 for x,y in zip(levels[d],levels[e])]
        if d in valid and len(hist)>=60 and e in research.boundaries(days)['test']:
            # Read the opening chain only. Future spot moves enter as conditioning values.
            moves={'IO':a,'MO':b}
            pred=dict(model.scenario(chain[d],valid[d],model.train(hist),(a,b),(e-d).days))
            for diag in stress.diagnose(chain[d],pred,moves,(e-d).days):
                m=diag['model']
                flags.setdefault(d,[]).append(diag)
                count[m+'_'+diag['flag']]+=1
                count[m+'_'+diag['calendar_flag']]+=1
        if d in valid and e in valid:
            delta={u:[j-i for i,j in zip(valid[d][u],valid[e][u])] for u in ('IO','MO')}
            hist.append((model.shock(a,b),delta))
    print(root,len(hist),count)
    for split in ('development','validation','test'):
        for r in rows(root/split/'daily.csv'):
            if r['book']!='cross_straddle':continue
            d=datetime.fromisoformat(r['start']).date()
            e=starts[d]
            assert e.isoformat()==r['end']
            assert int(r['training_pairs'])==n_prior[d]
    out=Path('private/paper')/(root.name+'-checks.csv')
    with out.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['start','root','expiry','model','strike_flag','calendar_flag'])
        for d,checks in flags.items():
            for item in checks:
                w.writerow([d,item['root'],item['expiry'],item['model'],item['flag'],item['calendar_flag']])
    from statistics import mean
    sample=[r for r in rows(root/'test/daily.csv') if r['book']=='cross_straddle' and r['status']=='ok']
    for stress_only in (True,False):
        group=[r for r in sample if not stress_only or r['stress']=='True']
        keep=[r for r in group if all(it['flag']=='grid_pass' and it['calendar_flag'] in ('first_expiry','grid_pass') for it in flags[datetime.fromisoformat(r['start']).date()])]
        print(root.name,stress_only,len(group),len(keep),mean(float(r['gap']) for r in keep) if keep else 'NA')
    return count

if __name__=='__main__':
    for name in ('primary','third'):
        check(Path('private')/name)
