"""Generate an offline two-index, one-trading-session scenario tool."""
import csv, json, sys
from pathlib import Path
from datetime import date

import model, calibration, research

def build(folder, output):
    with (output/'positions.csv').open(encoding='utf-8-sig') as f:
        legs=list(csv.DictReader(f))
    day=date.fromisoformat(legs[0]['date'])
    days=research.dates_from(folder/'calendar.csv')
    end=days[days.index(day)+1]
    chain=model.load(folder/'processed'/'quotes.csv')
    params,reg,hist,_=calibration.observed_history(chain,research.calendar(folder/'indices.csv'),day,days)
    snap=chain[day]
    for row in legs:
        key=row['root'],float(row['strike']),date.fromisoformat(row['expiry']),row['side']
        s,f,t,r,mid,iv,w=snap[key]
        row.update(f=f,t=t,mid=mid,iv=iv,rate=r)
    domain={}
    for u in ('IO','MO'):
        pts=[[k/f,t*365] for (root,k,e,side),(s,f,t,r,m,v,w) in snap.items()
             if root==u and model.eligible(k,side,f,t)]
        domain[u]=[min(p[i] for p in pts) for i in range(2)]+[max(p[i] for p in pts) for i in range(2)]
    data=dict(legs=legs,p=params,b=reg,domain=domain,days=(end-day).days,start=str(day),end=str(end),n=len(hist))
    page=HTML.replace('DATA_JSON',json.dumps(data,ensure_ascii=True).replace('<',r'\u003c'))
    (output/'matrix.html').write_text(page,encoding='utf8')
    print(day,end,domain,len(hist))

HTML="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Joint index stress test</title>
<style>
*{box-sizing:border-box}body{background:#f3f5f6;color:#183347;font:15px/1.55 system-ui;margin:2% auto;padding:0 3%;max-width:1300px}
article,section{background:white;border:1px solid #dae2e5;padding:16px;border-radius:12px;margin:10px 0}
main{display:grid;grid-template-columns:1fr 1fr;gap:16px}h1,h2,p{margin:4px 0 9px}h2{font-size:19px}
canvas{display:block;width:100%;touch-action:none}button,select,input{font:inherit;border:1px solid #a5b9c3;background:white;padding:5px;border-radius:5px;color:inherit}
button{cursor:pointer}button:hover{background:#def2ee}strong{font-size:26px}small{color:#496077}table{width:100%;text-align:right;border-collapse:collapse}td,th{border-bottom:1px solid #eee;padding:5px}#info{color:#933413}a{color:#14635d}
@media(max-width:760px){main{display:block}section{overflow:auto}}
</style>
<h1>Joint index stress test</h1><div id="dates"></div>
<p>Choose a cell for each index. Circles show model C. Crosses show the selected scenario. Orange indicates losses, teal gains and gray unavailable marks.</p>
<main></main>
<section><small>Portfolio P&L · CNY</small><br><strong id="total"></strong> <span id="parts"></span><div id="info"></div>
<table><thead><tr><th>Option</th><th>Expiry</th><th>Lots</th><th>Opening IV</th><th>Scenario IV</th><th>P&L / CNY</th></tr></thead><tbody></tbody></table></section>
<section id="lab"><h2>Implied volatility surfaces <span id="stamp"></span></h2>
<div class="bar"><select id="mode" aria-label="Slice mode"><option value="full">Whole surface</option><option value="days">Fixed days left</option><option value="ratio">Fixed K/F</option></select>
<label id="slice">Slice location <input type="range" min="0" max="100" value="50" aria-label="Slice location" id="cut"></label>
<button id="sync">Linked cameras · On</button><button id="reset">Reset</button>
<label>View <select id="when"><option>Scenario</option><option>Today</option></select></label></div>
<p><small>Drag to orbit, Shift-drag to roll, scroll to zoom and double-click to reset. Coordinates are strike divided by forward, days and IV.</small></p>
<div id="panes"></div>
<label><input id="shared" type="checkbox"> IO / MO Common color scale</label><div id="legend">Blue to red: low to high IV. Each panel has a local scale by default.</div>
<small>The two panels share a vertical range. Read the numeric color scales before comparing levels. Interpolated regions may extend beyond the quote hull. Select a slice to compare opening and scenario IV.</small>
</section>
<style>
#lab{background:#101f30;color:#eff7fc;padding:22px}#lab small,#stamp{color:#abc1d5;font-weight:400}
.bar,#legend{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:12px 0}
#panes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
#panes>div{background:#152b40;border-radius:10px;padding:12px;min-width:0}
#panes canvas{cursor:grab;aspect-ratio:1.25}#panes canvas:active{cursor:grabbing}
#panes .profile{aspect-ratio:3.5;cursor:default}
#lab input{max-width:100px;vertical-align:middle;accent-color:#65e6d5}#lab button,#lab select{background:#213c55;color:white;border-color:#48627b}
.ramp{height:9px;flex:1;border-radius:6px;background:linear-gradient(90deg,#2541c9,#00bbf4,#28d591,#ffde31,#f53522)}
@media(max-width:860px){#panes{display:block}#panes>div{margin-bottom:10px}}
</style>
<script>
const data=DATA_JSON
const $=s=>document.querySelector(s), roots=['IO','MO'], state={}
const range=n=>Array.from({length:4*n+1},(_,i)=>i/2-n)
const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0)
const iv=(p,k,d)=>{let x=Math.log(k)/.1,y=Math.log(d/30);return dot(p,[1,x,x*x,y,x*y,y*y])}
function normal(x){
 let t=1/(1+.2316419*Math.abs(x))
 let q=.3989422804*Math.exp(-x*x/2)*t*(.31938153+t*(-.356563782+t*(1.781477937+t*(-1.821255978+t*1.330274429))))
 return x>=0?1-q:q
}
function value(l,f,d,v){
 if(v<=0||d<=0)return NaN
 let t=d/365,z=v*Math.sqrt(t),k=+l.strike,a=Math.log(f/k)/z+z/2,b=l.side==='C'?1:-1
 return 100*l.lots*(Math.exp(-l.rate*t)*b*(f*normal(b*a)-k*normal(b*(a-z)))-l.mid)
}
const cash=x=>Number.isFinite(x)?Math.round(x).toLocaleString('en-US'):'Unavailable'
const pct=x=>Number.isFinite(x)?x.toFixed(2)+'%':'—'
$('#dates').textContent=data.start+' → '+data.end+' · '+data.legs[0].book+' · Training '+data.n+' pairs · Static positions, Midpoint marks'
for(let u of roots){
 let io=u==='IO',a=io?[5,6,7,8,9,10]:[7,8,9,10,11,12]
 let x=[...a.map(i=>-i).reverse(),...range(io?4:6),...a]
 let y=io?[-25,-20,-15,-10,-7.5,...range(5),7.5,10,15]:[-30,-25,-20,-15,-10,...range(7),10,15,20]
 state[u]={x,y,r:0,v:null,legs:data.legs.filter(l=>l.root===u)}
 $('main').insertAdjacentHTML('beforeend','<article id="'+u+'"><h2>'+u+' · '+(io?'CSI 300':'CSI 1000')+'</h2>return % <select></select> IV change <select></select> pp <button>Follow C</button><p></p><canvas width="520" height="450"></canvas><small></small></article>')
 let box=$('#'+u),s=state[u],[rx,vy]=box.querySelectorAll('select')
 for(let n of x)rx.add(new Option(n,n))
 vy.add(new Option('Follow C',''))
 for(let n of y)vy.add(new Option(n,n))
 rx.value='0'
 rx.onchange=()=>{s.r=+rx.value;update()}
 vy.onchange=()=>{s.v=vy.value===''?null:+vy.value;update()}
 box.querySelector('button').onclick=()=>{s.v=null;update()}
 let c=box.querySelector('canvas')
 c.onclick=e=>{
 let b=c.getBoundingClientRect(),i=Math.floor(((e.clientX-b.left)*520/b.width-47)*x.length/460),j=Math.floor(((e.clientY-b.top)*450/b.height-10)*y.length/400)
 if(i>=0&&i<x.length&&j>=0&&j<y.length){s.r=x[i];s.v=y[y.length-1-j];update()}
 }
}
function scenario(u,r,other){
 let a=(r+other)/2,b=u==='IO'?other-r:r-other
 let p=data.p[u],q=p.map((n,i)=>n+dot(data.b[u][i],[1,a,Math.min(a,0),b,Math.abs(b)]))
 let days=data.domain[u][1],ref=100*(iv(q,1,days-data.days)-iv(p,1,days))
 let legs=state[u].legs.map(l=>{
 let f=l.f*(1+r/100),d=l.t*365-data.days,v=l.iv+iv(q,l.strike/f,d)-iv(p,l.strike/l.f,l.t*365)
 return {l,f,d,v}
 })
 return {q,ref,legs}
}
function draw(u,other){
 let s=state[u],box=$('#'+u),[rx,vy]=box.querySelectorAll('select')
 rx.value=s.r;vy.value=s.v===null?'':s.v
 let c=box.querySelector('canvas'),g=c.getContext('2d'),w=460/s.x.length,h=400/s.y.length
 let cols=s.x.map(r=>scenario(u,r,other)),m=cols[s.x.indexOf(s.r)]
 let shift=s.v===null?0:(s.v-m.ref)/100
 s.q=m.q.slice();s.q[0]+=shift;s.ref=m.ref
 s.rows=m.legs.map(t=>({...t,v:t.v+shift,pl:value(t.l,t.f,t.d,t.v+shift)}))
 s.pnl=s.rows.reduce((a,t)=>a+t.pl,0)
 let grid=cols.map(o=>s.y.map(n=>o.legs.reduce((a,t)=>a+value(t.l,t.f,t.d,t.v+(n-o.ref)/100),0)))
 let max=Math.max(1,...grid.flat().filter(Number.isFinite).map(Math.abs))
 g.clearRect(0,0,520,450);g.font='12px system-ui';g.textAlign='center'
 let X=i=>47+(i+.5)*w,Y=j=>410-(j+.5)*h
 grid.forEach((col,i)=>col.forEach((n,j)=>{
 g.fillStyle=Number.isFinite(n)?'rgba('+(n<0?'203,77,22':'0,125,115')+','+(.035+.96*Math.sqrt(Math.abs(n)/max))+')':'#c1c9d1'
 g.fillRect(X(i)-w/2,Y(j)-h/2,w-.4,h-.4)
 }))
 g.fillStyle='#17344a'
 for(let [i,n] of s.x.entries())if(i%4===0||!n)g.fillText(n,X(i),426)
 for(let [j,n] of s.y.entries())if(j%3===0||!n)g.fillText(n,23,Y(j)+4)
 g.fillText('Index return %',274,446)
 let x=X(s.x.indexOf(s.r)),y=n=>{
 let j=s.y.findIndex(v=>v>=n)
 if(j<0)return 10
 if(!j)return Y(0)
 return Y(j-1)-h*(n-s.y[j-1])/(s.y[j]-s.y[j-1])
 }
 g.strokeStyle='#092340';g.lineWidth=2;g.beginPath();g.arc(x,y(m.ref),8,0,Math.PI*2);g.stroke()
 let v=y(s.v??m.ref)
 g.beginPath();g.moveTo(x-6,v);g.lineTo(x+6,v);g.moveTo(x,v-6);g.lineTo(x,v+6);g.stroke()
 box.querySelector('p').textContent='Near ATM IV change · C '+m.ref.toFixed(2)+' pp Selected '+(s.v??m.ref).toFixed(2)+' pp'
 box.querySelector('small').textContent='Root P&L '+cash(s.pnl)+' CNY Scale ±'+cash(max)+' CNY · Wider tail steps'
}
function update(){
 draw('IO',state.MO.r);draw('MO',state.IO.r)
 let total=state.IO.pnl+state.MO.pnl
 $('#total').textContent=cash(total)
 $('#parts').textContent=roots.map(u=>u+' '+cash(state[u].pnl)).join(' ')
 $('tbody').innerHTML=roots.flatMap(u=>state[u].rows.map(({l,v,pl})=>'<tr>'+[u+' '+l.strike+l.side,l.expiry,l.lots,pct(100*l.iv),pct(100*v),cash(pl)].map(x=>'<td>'+x+'</td>').join('')+'</tr>')).join('')
 let flags=[]
 for(let u of roots){
 let [lo,t,hi,T]=data.domain[u]
 if(state[u].rows.some(o=>o.l.strike/o.f<lo||o.l.strike/o.f>hi||o.d<t-1e-6||o.d>T+1e-6))flags.push(u+' Extrapolation on active legs')
 }
 if(!Number.isFinite(total))flags.push('Nonpositive IV or expired position, Book unavailable')
 $('#info').textContent=flags.join(' ')
 surface()
}
const panes={},mode=$('#mode'),cut=$('#cut'),when=$('#when')
let linked=true
const mix=(a,b,t)=>a+(b-a)*t
const colors=[[37,65,201],[0,187,244],[40,213,145],[255,222,49],[245,53,34]]
const shared=$('#shared')
let stops
function heatScale(z){
 const ordered=z.slice().sort((a,b)=>a-b)
 const ticks=[0,.25,.5,.75,1].map(q=>ordered[Math.round(q*(ordered.length-1))])
 return ticks.map((n,i)=>mix(n,mix(ticks[0],ticks[4],i/4),.08))
}
function color(v){
 let i=0
 while(i<3&&v>stops[i+1])i++
 let s=i+Math.max(0,Math.min(1,(v-stops[i])/Math.max(1e-10,stops[i+1]-stops[i])))
 return 'rgb('+colors[i].map((n,j)=>Math.round(mix(n,colors[i+1][j],s-i))).join(',')+')'
}
let bottom,topIV
function vector(v,axis,a){
 let i=(axis+1)%3,j=(axis+2)%3,p=v.slice()
 p[i]=v[i]*Math.cos(a)-v[j]*Math.sin(a)
 p[j]=v[j]*Math.cos(a)+v[i]*Math.sin(a)
 return p
}
function resetView(p){
 p.axes=[[1,0,0],[0,1,0],[0,0,1]].map(v=>vector(vector(v,2,-.54),0,.99))
 p.zoom=1
}
function sample(u,x,y,today){
 let [lo,t,hi,T]=data.domain[u]
 let k=mix(lo,hi,x),d=mix(t,T,y)-(today?0:data.days)
 return 100*iv(today?data.p[u]:state[u].q,k,d)
}
function surface(){
 let z=[]
 for(let u of roots)for(let today of [true,false])for(let i=0;i<=36;i++)for(let j=0;j<=24;j++)z.push(sample(u,i/36,j/24,today))
 bottom=Math.floor(Math.min(...z));topIV=Math.max(bottom+1,Math.ceil(Math.max(...z)))
 for(let u of roots)panes[u].common=heatScale(z)
 $('#stamp').textContent=when.selectedIndex?'Opening fit':'Scenario mark'
 $('#slice').hidden=mode.value==='full'
 for(let u of roots)render(u)
}
function ctx(c,w,h){
 let pixel=Math.min(2,window.devicePixelRatio||1)
 c.width=w*pixel;c.height=h*pixel
 let g=c.getContext('2d')
 g.scale(pixel,pixel);g.font='14px system-ui';g.textAlign='center';g.lineJoin='round'
 return g
}
function render(u){
 let p=panes[u],g=ctx(p.plot,600,480),today=!!when.selectedIndex
 let [lo,t,hi,T]=data.domain[u],offset=today?0:data.days
 let section=mode.value!=='full',byDay=mode.value==='days',v=+cut.value/100
 function project(x,y,z){
 let coords=[(x-.5)*334,(y-.5)*246,((z-bottom)/(topIV-bottom)-.5)*190]
 let [a,b,c]=[0,1,2].map(j=>dot(coords,p.axes.map(r=>r[j])))
 return [300+p.zoom*a,237-p.zoom*b,c]
 }
 let at=(x,y)=>project(x,y,sample(u,x,y,today))
 function line(points,ink,width=1){
 g.strokeStyle=ink;g.lineWidth=width;g.beginPath()
 points.forEach(([x,y],j)=>j?g.lineTo(x,y):g.moveTo(x,y));g.stroke()
 }
 function label(str,[x,y],dy=0){
 g.fillStyle='#e2f1ff';g.fillText(str,Math.min(550,Math.max(50,x)),Math.min(472,Math.max(16,y+dy)))
 }
 for(let i=0;i<=4;i++){
 let f=i/4
 line([project(0,f,bottom),project(1,f,bottom)],'#395069')
 line([project(f,0,bottom),project(f,1,bottom)],'#395069')
 }
 line([project(0,1,bottom),project(0,1,topIV)],'#adbdcb')
 let tiles=[]
 for(let i=0;i<36;i++)for(let j=0;j<24;j++){
 let points=[[i,j],[i+1,j],[i+1,j+1],[i,j+1]].map(([a,b])=>at(a/36,b/24))
 tiles.push({points,depth:points.reduce((s,q)=>s+q[2],0),z:sample(u,(i+.5)/36,(j+.5)/24,today)})
 }
 stops=shared.checked?p.common:heatScale(tiles.map(tile=>tile.z))
 p.key.innerHTML=stops.map(n=>'<span>'+pct(n)+'</span>').join('')
 tiles.sort((a,b)=>a.depth-b.depth)
 for(let {points,z} of tiles){
 g.beginPath();points.forEach(q=>g.lineTo(q[0],q[1]));g.closePath()
 g.fillStyle=section?'rgba(180,198,208,.15)':color(z)
 g.fill();g.strokeStyle=section?'rgba(225,240,255,.10)':color(z);g.lineWidth=.85;g.stroke()
 }
 label('IV '+pct(topIV),project(0,1,topIV),-10)
 label('K/F '+pct(lo*100),project(0,0,bottom),20)
 label(pct(hi*100),project(1,0,bottom),20)
 label(Math.round(T-offset)+' d',project(0,1,bottom),14)
 label(Math.round(t-offset)+' d',project(0,0,bottom),-9)
 let point=(r,today)=>byDay?sample(u,r,v,today):sample(u,v,r,today)
 let fixed=byDay?(mix(t,T,v)-offset).toFixed(1)+' d':'K/F '+pct(100*mix(lo,hi,v))
 let values=Array.from({length:101},(_,i)=>i/100)
 if(section){
 let path=values.map(r=>byDay?at(r,v):at(v,r))
 line(path,'#081a2c',8);line(path,'#fff',5)
 for(let j=1;j<path.length;j++)line([path[j-1],path[j]],color(point(j/100,today)),3)
 let h=ctx(p.profile,600,170)
 for(let base of [true,false]){
 h.strokeStyle=base?'#c4d2df':'#56ebd2';h.lineWidth=2.5;h.setLineDash(base?[6,5]:[]);h.beginPath()
 for(let r of values)h.lineTo(70+474*r,125-106*(point(r,base)-bottom)/(topIV-bottom))
 h.stroke()
 }
 h.fillStyle='#d1e6f8';h.fillText(pct(topIV),36,21);h.fillText(pct(bottom),36,125)
 for(let i=0;i<=4;i++)h.fillText(byDay?pct(100*mix(lo,hi,i/4)):Math.round(mix(t,T,i/4)-offset)+'d',70+474*i/4,151)
 }
 p.profile.hidden=!section
 p.caption.textContent=(section?fixed+' · '+(byDay?'by K/F read':'By expiry')+' · ':'')+'Near ATM '+pct(sample(u,(1-lo)/(hi-lo),0,today))+(bottom<0?' · Some regions IV nonpositive, invalid valuation':'')
}
for(let u of roots){
 $('#panes').insertAdjacentHTML('beforeend','<div><h2>'+u+' '+(u==='IO'?'CSI 300':'CSI 1000')+'</h2><small></small><canvas aria-label="'+u+' 3D surface"></canvas><canvas class="profile"></canvas><div class="ramp" style="margin:12px 0 3px"></div><div class="ticks" style="display:flex;justify-content:space-between;font-size:12px"></div></div>')
 let el=$('#panes').lastElementChild,p=panes[u]={plot:el.querySelector('canvas'),caption:el.querySelector('small'),profile:el.querySelector('.profile'),key:el.querySelector('.ticks')}
 resetView(p)
 let change=fn=>{for(let root of linked?roots:[u]){fn(panes[root]);render(root)}}
 let plot=p.plot
 plot.onpointerdown=e=>{
 plot.setPointerCapture(e.pointerId)
 let x=e.clientX,y=e.clientY
 plot.onpointermove=ev=>{
 let dx=(ev.clientX-x)*.012,dy=(ev.clientY-y)*.012;x=ev.clientX;y=ev.clientY
 change(q=>{q.axes=q.axes.map(v=>ev.shiftKey?vector(v,2,dx):vector(vector(v,0,dy),1,dx))})
 }
 }
 plot.onlostpointercapture=()=>plot.onpointermove=null
 plot.ondblclick=()=>change(resetView)
 plot.onwheel=e=>{e.preventDefault();change(q=>q.zoom=Math.max(.55,Math.min(2.5,q.zoom*Math.exp(-e.deltaY*.001))))}
}
$('#sync').onclick=e=>{linked=!linked;e.target.textContent='Linked cameras · '+(linked?'On':'Off');if(linked){panes.MO.axes=panes.IO.axes;panes.MO.zoom=panes.IO.zoom;render('MO')}}
$('#reset').onclick=()=>{roots.forEach(u=>resetView(panes[u]));surface()}
shared.onchange=mode.onchange=when.onchange=cut.oninput=surface
update()
</script></html>"""

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    if (args.output/'matrix.html').exists():raise FileExistsError('choose an unused directory')
    build(args.folder,args.output)
