"""Render real quote surfaces, the complete session grid and paired mark errors."""
from pathlib import Path
import csv, json, math
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch, FancyBboxPatch

out=Path('private/paper/figures')
out.mkdir(exist_ok=True,parents=True)
main=Path('private/primary')
def read(p):
    with p.open(encoding='utf-8-sig') as stream:
        yield from csv.DictReader(stream)
def save(fig,name):
    fig.savefig(out/(name+'.pdf'),bbox_inches='tight',pad_inches=.12,dpi=300)
    plt.close(fig)
ink='#16334a'
green='#00766c'
red='#bc4927'
mpl.rcParams.update({'font.size':10,'axes.spines.right':False,'axes.spines.top':False,'axes.labelcolor':ink,'text.color':ink,'axes.titleweight':'bold','axes.edgecolor':'#99aab5','pdf.fonttype':42})
days=[r for r in read(main/'test/daily.csv') if r['book']=='cross_straddle']
paired=[r for r in days if r['status']=='ok']
assert len(days)==212 and len(paired)==87
def change(r):return abs(float(r['C'])-float(r['observed']))-abs(float(r['A'])-float(r['observed']))
for r in paired:assert abs(change(r)-float(r['gap']))<.01
for sign in [min,max]:
    r=sign(paired,key=change)
    print([r[k] for k in ('start','end','io_return','mo_return','A','C','observed','gap')])
fig,ax=plt.subplots(figsize=(10,2.45))
matrix=np.full((5,43),np.nan)
labels=['Paired','Opening fit unavailable','Missing exit']
for i,r in enumerate(days):
    matrix[i//43,i%43]=['ok','missing opening surface','missing exit'].index(r['status'])
    if r['stress']=='True':ax.plot(i%43,i//43,'o',color='#14273e',ms=3.2)
palette=[green,'#eab87e','#cbd6e3']
ax.imshow(matrix,cmap=ListedColormap(palette),vmin=0,vmax=2,aspect='auto')
ax.set_yticks(range(5),[r['end'][5:] for r in days[::43]])
ax.set_xticks([])
ax.set_title('212 scheduled intervals  /  35 downside events marked by dots',loc='left')
ax.legend(handles=[Patch(color=c,label=l) for c,l in zip(palette,labels)],loc='upper center',bbox_to_anchor=(.5,-.03),ncol=3,frameon=False)
save(fig,'calendar')
fig,(a,b)=plt.subplots(1,2,figsize=(10,3.6),layout='constrained')
for stress,col in [('False',green),('True',red)]:
    part=[r for r in paired if r['stress']==stress]
    a.scatter([float(r['abs_error_A'])/1000 for r in part],[float(r['abs_error_C'])/1000 for r in part],color=col,s=22,alpha=.78,label='Downside' if stress=='True' else 'Other')
a.plot([0,145],[0,145],ls='--',lw=1,color=ink)
a.set(xlabel='Fixed IV |error| (CNY thousands)',ylabel='Dynamic IV |error| (CNY thousands)',title='A   Below the line favors C')
a.legend(frameon=False)
for i,r in enumerate(days):
    if r['status']=='ok':
        b.vlines(i,0,change(r)/1000,color=green if change(r)<0 else red,lw=2)
b.axhline(0,color=ink,lw=.8)
b.set(xlabel='Trading interval in test period',ylabel='C minus A (CNY thousands)',title='B   Paired absolute error difference')
save(fig,'errors')
fig,ax=plt.subplots(figsize=(11,2.5))
ax.set(xlim=(0,11),ylim=(0,2.6))
ax.axis('off')
for j,(a,b) in enumerate([('Opening quotes','14:55 CST'),('Two IV surfaces','6 terms each'),('Prior pairs','Expanding fit'),('Joint shock','Observed returns'),('Reprice A / C','Same legs')]):
    x=.04+2.23*j
    ax.add_patch(FancyBboxPatch((x,.98),1.9,1.28,boxstyle='round,pad=0.03,rounding_size=.09',color=ink if j!=3 else green))
    for y,t in [(1.82,a),(1.39,b)]:ax.text(x+.95,y,t,ha='center',va='center',color='white',fontsize=10)
    if j:ax.annotate('',xy=(x,.0+1.62),xytext=(x-.32,1.62),arrowprops=dict(arrowstyle='->',color=ink))
ax.text(.05,.39,'Information through the opening mark',color=ink)
ax.text(6.73,.39,'Conditioning input',color=green)
ax.text(8.96,.39,'Score at exit',color=ink)
save(fig,'flow')
from collections import defaultdict
slices=defaultdict(list)
for r in read(main/'processed/iv.csv'):
    if r['use_in_fit']=='1':
        slices[r['date'],r['root']].append([float(r[k]) for k in ('log_k_f','days','iv','mid','spread')])
date=next(r['start'] for r in paired if all(len(slices[r['start'],u])>=8 for u in ['IO','MO']))
print('surface date',date)
fig=plt.figure(figsize=(10,4.55),layout='constrained')
for i,u in enumerate(['IO','MO']):
    x,d,z,m,w=np.array(slices[date,u]).T
    def basis(x,d):
        a=x/.1
        b=np.log(d/30)
        return np.stack([np.ones_like(a),a,a*a,b,a*b,b*b],axis=-1)
    X=basis(x,d)
    W=1/(1+(10*w/m)**2)
    theta=np.linalg.solve(X.T@(W[:,None]*X)+np.diag([0]+[.01]*5),X.T@(W*z))
    xx,dd=np.meshgrid(np.linspace(x.min(),x.max(),64),np.linspace(d.min(),d.max(),40))
    zz=100*(basis(xx,dd)@theta)
    ax=fig.add_subplot(1,2,i+1,projection='3d')
    obj=ax.plot_surface(np.exp(xx),dd,zz,cmap='turbo',linewidth=.12,edgecolor='#ffffff42',antialiased=True,rasterized=True)
    ax.scatter(np.exp(x),d,100*z,color=ink,s=12,depthshade=False)
    ax.view_init(25,-54)
    ax.set(xlabel='K / F',ylabel='Days',zlabel='IV (%)',title=u+'   /   '+date)
    ax.tick_params(labelsize=8,pad=1)
    fig.colorbar(obj,ax=ax,shrink=.48,pad=.08,orientation='horizontal',label='Fitted IV (%)')
save(fig,'surfaces')
