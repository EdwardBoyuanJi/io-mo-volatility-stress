"""Post-hoc walk-forward comparisons. Use the original calendar and unchanged opening books."""
from pathlib import Path
from statistics import mean,pstdev
from collections import Counter
import sys,csv

import model,research

def standard(history,alpha,linear=False):
    # Restore the original units so scenario() and the browser use identical features.
    keep=[1,3] if linear else [1,2,3,4]
    cols=list(zip(*(x for x,_ in history)))
    mu=[mean(c) for c in cols]
    sd=[pstdev(c) or 1 for c in cols]
    inputs=[[1]+[(x[i]-mu[i])/sd[i] for i in keep] for x,_ in history]
    def fit(u,j):
        beta=model.ridge([(x,row[u][j],1.) for x,(_,row) in zip(inputs,history,strict=True)],alpha)
        result=[beta[0],0.,0.,0.,0.]
        for i,v in zip(keep,beta[1:],strict=True):
            result[i]=v/sd[i]
            result[0]-=mu[i]*result[i]
        return result
    return {u:[fit(u,j) for j in range(6)] for u in ('IO','MO')}

def audit(folder):
    days=research.dates_from(folder/'calendar.csv')
    levels=research.calendar(folder/'indices.csv')
    books=model.positions(Path('private/primary/holdings.csv'))
    splits={d:s for s,dates in research.boundaries(days).items() for d in dates}
    chain=model.load(folder/'processed/quotes.csv')
    valid={}
    for d in days:
        try:valid[d]=model.fit(chain.get(d,{}))
        except ValueError:continue
        for i,u in enumerate(('IO','MO')):
            if abs(model.spot(chain[d],u)-levels[d][i])>.01:raise ValueError(d)
    hist=[]
    rows=[]
    for d,e in zip(days,days[1:]):
        moves=[b/a-1 for a,b in zip(levels[d],levels[e])]
        if e in splits and splits[e]!='development':
            row=dict(sample=folder.name,split=splits[e],start=d,end=e,pairs=len(hist),
                     stress=int(min(moves)<=-.02),status='ok')
            book=books[d].get('cross_straddle')
            now=chain.get(d,{})
            after=chain.get(e,{})
            if not book:row['status']='no book'
            elif not set(book)<=now.keys():row['status']='entry'
            elif not set(book)<=after.keys():row['status']='exit'
            else:
                row['actual']=sum(100*n*(after[k][4]-now[k][4]) for k,n in book.items())
                row['A']=sum(100*n*(model.black(now[k][1]*(1+moves[k[0]=='MO']),k[1],now[k][2]-(e-d).days/365,now[k][5],k[3],now[k][3])-now[k][4]) for k,n in book.items())
                if d not in valid or len(hist)<60:row['status']='surface'
                else:
                    configs={'C':model.train(hist),'linear':standard(hist,10,True)}
                    for penalty in [1,10,100]:
                        configs['scaled'+str(penalty)]=standard(hist,penalty)
                    for name,reg in configs.items():
                        pred=dict(model.scenario({k:now[k] for k in book},valid[d],reg,moves,(e-d).days))
                        if set(book)<=pred.keys():
                            row[name]=model.aggregate(book,pred,now,after)[1]
                        else:row['status']='invalid '+name
            rows.append(row)
        if d in valid and e in valid:
            delta={u:[b-a for a,b in zip(valid[d][u],valid[e][u])] for u in ('IO','MO')}
            hist.append((model.shock(*moves),delta))
    return rows

def report():
    rows=[]
    for f in ('primary','third'):
        rows.extend(audit(Path('private')/f))
    output=Path('private/paper')
    save(rows,output)

def save(rows,output):

    fields=['sample','split','start','end','pairs','stress','status','actual','A','C','linear','scaled1','scaled10','scaled100','route','hybrid','under']
    with (output/'ridge.csv').open('w',encoding='utf-8-sig',newline='') as out:
        writer=csv.DictWriter(out,fields)
        writer.writeheader()
        writer.writerows(rows)
    for f in ('primary','third'):
        for split in ('validation','test'):
            for stress in (0,1):
                part=[r for r in rows if r['sample']==f and r['split']==split and r['stress']>=stress]
                common=[r for r in part if r['status']=='ok']
                print(f,split,stress,len(part),Counter(r['status'] for r in part),[round(mean(abs(r[k]-r['actual']) for r in common)) for k in fields[8:14]] if common else [])

if __name__=="__main__":report()
