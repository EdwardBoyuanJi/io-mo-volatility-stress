"""Aggregate exploratory regimes and render an availability tipping frontier."""
from pathlib import Path
import csv
from statistics import mean
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

def compare(path):
    with path.open(encoding='utf-8-sig') as src:
        table=[r for r in csv.DictReader(src) if r['book']=='cross_straddle']
    assert len(table)==212 and len({r['end'] for r in table})==212
    tests={'down2':lambda i,m:min(i,m)<=-.02,'up2':lambda i,m:max(i,m)>=.02,
           'gap1':lambda i,m:abs(i-m)>=.01,'down3':lambda i,m:min(i,m)<=-.03}
    for code,screen in tests.items():
        selected=[r for r in table if screen(float(r['io_return']),float(r['mo_return']))]
        pairs=[r for r in selected if r['status']=='ok']
        err=lambda key:[abs(float(r[key])-float(r['observed'])) for r in pairs]
        a,c=err('A'),err('C')
        yield dict(event=code,total=len(selected),paired=len(pairs),mae_A=mean(a),mae_C=mean(c),
                   wins_C=sum(y<x for x,y in zip(a,c)),gap=mean(c)-mean(a))
if __name__=='__main__':
    out=Path('private/paper')
    out.mkdir(parents=True,exist_ok=True)
    evidence=list(compare(Path('private/primary/test/daily.csv')))
    with (out/'regimes.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,list(evidence[0]))
        writer.writeheader()
        writer.writerows(evidence)
    print([(r['event'],r['total'],r['paired'],round(r['mae_A']),round(r['mae_C'])) for r in evidence])
    p=evidence[0]
    fraction=p['paired']/p['total']
    grid=np.linspace(-30,40,201)
    gap=p['gap']/1000
    responses=fraction*gap+(1-fraction)*grid
    limit=-fraction*gap/(1-fraction)
    fig,ax=plt.subplots(figsize=(8.6,2.8),layout='constrained')
    ax.axhline(0,color='#17334a',lw=1)
    ax.plot(grid,responses,c='#17334a',lw=2)
    for sign,color in ((1,'#ba4625'),(-1,'#008879')):
        ax.fill_between(grid,0,responses,where=responses*sign>=0,interpolate=True,color=color,alpha=.17)
    ax.scatter([limit],[0],c='#17334a',s=40)
    ax.annotate('Break-even: CNY {:,.0f}'.format(limit*1000),(limit,0),xytext=(-128,25),textcoords='offset points',arrowprops={'arrowstyle':'->'})
    ax.set(xlabel='Assumed mean error gap on omitted events (CNY thousands)',ylabel='Full mean gap (CNY thousands)')
    ax.spines[['top','right']].set_visible(False)
    fig.savefig(out/'figures/sensitivity.pdf',bbox_inches='tight')

