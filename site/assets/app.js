/* Dance Agenda NL: gedeelde UI (menu, taalbalk) en de agenda-app (zoeken, filters, lijst).
   Feest-, club- en artiestpagina's zijn losse HTML-pagina's; deze code verrijkt alleen. */
(function(){
const B=document.body,ROOT=B.dataset.root||'./',LANG=B.dataset.lang||'nl';
const $=id=>document.getElementById(id);
const esc=t=>String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

/* ---------- gedeelde UI: sheets (filters en "Meer"), taalbalk ---------- */
let lastFocus=null;
function sheet(id,open){
  const sh=$(id);if(!sh)return;sh.hidden=!open;document.documentElement.classList.toggle('noscroll',open);
  if(open){lastFocus=document.activeElement;const x=sh.querySelector('.x');x&&x.focus()}else if(lastFocus)lastFocus.focus();
}
const openSheet=()=>[...document.querySelectorAll('.sheet')].find(s=>!s.hidden);
$('moreBtnNav')&&$('moreBtnNav').addEventListener('click',()=>sheet('moreSheet',true));
document.addEventListener('keydown',ev=>{const s=openSheet();if(ev.key==='Escape'&&s)sheet(s.id,false)});
document.addEventListener('click',ev=>{const t=ev.target.closest('[data-close]');if(!t)return;const s=t.closest('.sheet');if(s)sheet(s.id,false);if(t.id==='showBtn'&&$('agenda'))$('agenda').scrollIntoView()});
try{
  if(LANG==='nl'&&!/^nl\b/i.test(navigator.language||'nl')&&!localStorage.getItem('langbar')){$('langbar').hidden=false}
}catch(_){}
$('langClose')&&$('langClose').addEventListener('click',()=>{$('langbar').hidden=true;try{localStorage.setItem('langbar','1')}catch(_){}});
/* taalschakelaar: neem filters mee naar dezelfde pagina in de andere taal */
document.querySelectorAll('.lang a').forEach(a=>a.addEventListener('click',()=>{if(location.search)a.href=a.href.split('?')[0]+location.search}));

if(!$('agenda-bar')||!window.I18N)return;

/* ---------- agenda-app ---------- */
const I=window.I18N,TX=I.t,PATHS=I.paths,G=I.genres,MN=I.months;
const t=(k,o)=>String(TX[k]??k).replace(/\{(\w+)\}/g,(_,v)=>o&&v in o?o[v]:'');
const PRESET=JSON.parse(B.dataset.preset||'{}'),HOME=B.dataset.home==='1';
const PAGE=40;
const pd=s=>{const[y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d)};
const iso=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
const cap=s=>s.charAt(0).toUpperCase()+s.slice(1);
const AGG=/djguide\.nl|technoairlines\.com|podiuminfo\.nl|festivalinfo\.nl|rts\.fm|trance-family\.com|partyflock\.nl|ra\.co\/|residentadvisor/;
const today=new Date();today.setHours(0,0,0,0);const T0=iso(today);
const nF=n=>`${n} ${n===1?t('party'):t('parties')}`;
let E=[];
const st={q:'',place:'',when:'weekend',g:new Set(),type:'',day:'',shown:PAGE,...PRESET,g:new Set(PRESET.g||[])};

/* --- URL <-> filters --- */
function readUrl(){
  const u=new URLSearchParams(location.search);
  if(u.has('q')){st.q=u.get('q');if(!u.has('wanneer'))st.when='all'}
  if(u.has('stad'))st.place='c:'+u.get('stad');
  if(u.has('provincie'))st.place='p:'+u.get('provincie');
  if(u.has('genre'))st.g=new Set(u.get('genre').split(',').filter(g=>G[g]));
  if(u.has('wanneer'))st.when=u.get('wanneer');
  if(u.has('soort'))st.type=u.get('soort');
  if(u.has('dag'))st.day=u.get('dag');
}
function writeUrl(){
  const u=new URLSearchParams();
  if(st.q)u.set('q',st.q);
  if(st.place&&st.place!==(PRESET.place||''))u.set(st.place[0]==='p'?'provincie':'stad',st.place.slice(2));
  const pg=[...(PRESET.g||[])].join(','),g=[...st.g].join(',');if(g!==pg&&g)u.set('genre',g);
  if(!HOME&&st.when!==(PRESET.when||'weekend'))u.set('wanneer',st.when);
  if(st.type&&st.type!==(PRESET.type||''))u.set('soort',st.type);
  if(HOME&&st.day&&st.day!==days()[0])u.set('dag',st.day);
  const s=u.toString();try{history.replaceState(null,'',location.pathname+(s?'?'+s:'')+location.hash)}catch(_){}
}

/* --- periodes --- */
function weekend(off){
  const wd=today.getDay(),s=new Date(today);
  if(wd>=1&&wd<=4)s.setDate(s.getDate()+5-wd);else if(wd===6)s.setDate(s.getDate()-1);else if(wd===0)s.setDate(s.getDate()-2);
  s.setDate(s.getDate()+7*off);const e=new Date(s);e.setDate(s.getDate()+2);
  return[iso(s)<T0?T0:iso(s),iso(e)];
}
function days(){const[a,b]=weekend(0),out=[];for(let d=pd(a);iso(d)<=b;d.setDate(d.getDate()+1))out.push(iso(d));return out}
function range(w){
  if(w==='today')return[T0,T0];
  if(w==='weekend')return weekend(0);
  if(w==='next')return weekend(1);
  if(w==='month'){const e=new Date(today);e.setDate(e.getDate()+30);return[T0,iso(e)]}
  return[T0,'9999'];
}
const inRange=(e,[a,b])=>(e.end||e.start)>=a&&e.start<=b;
function match(e,w){
  if(HOME&&!st.q&&w===undefined){const d=st.day||days()[0];if(!inRange(e,[d,d]))return false}
  else if(!inRange(e,range(st.q&&HOME?'all':(w??st.when))))return false;
  if(st.place){const k=st.place[0],v=st.place.slice(2);if(k==='c'&&e.city!==v)return false;if(k==='p'&&e.region!==v)return false}
  if(st.g.size&&!e.genres.some(g=>st.g.has(g)))return false;
  if(st.type==='club'&&e.festival)return false;
  if(st.type==='fest'&&!e.festival)return false;
  if(st.q){const h=(e.name+' '+(e.venue||'')+' '+(e.city||'')+' '+(e.lineup||[]).join(' ')).toLowerCase();if(!st.q.toLowerCase().split(/\s+/).every(w=>h.includes(w)))return false}
  return true;
}

/* --- rijen en kaarten --- */
const ok=u=>u&&!AGG.test(u)?u:null;
const ticketUrl=e=>ok(e.tickets)||(e.url!==e.website?ok(e.url):null);
const swapUrl=e=>e.ticketswap||'https://www.ticketswap.com/search?query='+encodeURIComponent(e.name);
const page=e=>ROOT+PATHS.event+e.id+'/';
const GC={house:'#e8684a',hardhouse:'#c2418a',trance:'#2f86d6',techno:'#3d8a55'};
function art(e){
  const c=GC[(e.genres||[])[0]]||'#333';let seed=[...e.id].reduce((a,ch,i)=>a+ch.charCodeAt(0)*(i+1),0)||7,bars='';
  for(let i=0;i<40;i++){seed=seed*16807%2147483647;const h=20+seed/2147483647*150;seed=seed*16807%2147483647;bars+=`<rect x="${i*20+4}" y="${(250-h).toFixed(0)}" width="12" height="${h.toFixed(0)}" rx="3" fill="#fff" opacity="${(.15+seed/2147483647*.35).toFixed(2)}"/>`}
  const id='a'+e.id.replace(/[^a-z0-9]/g,'');
  return `<svg viewBox="0 0 800 500" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${c}"/><stop offset="1" stop-color="#1e1f21"/></linearGradient></defs><rect width="800" height="500" fill="url(#${id})"/><g transform="translate(0,170)">${bars}</g></svg>`;
}
const img=e=>e.image?`<img src="${esc(e.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">`:'';
const g0=e=>esc((e.genres||[])[0]||'techno');
function action(e){
  if(e.sold_out)return `<a class="so" href="${esc(swapUrl(e))}" target="_blank" rel="noopener">${t('soldout_short')}</a>`;
  const tk=ticketUrl(e);
  return (e.almost_sold_out?`<span class="alm">${t('almost')}</span>`:'')+(tk?`<a class="tk" href="${esc(tk)}" target="_blank" rel="noopener">${t('tickets_btn')}</a>`:'');
}
function row(e){
  const where=[e.venue,e.city].filter(Boolean).map(esc).join(', ');
  const de=e.end?pd(e.end):null;
  const names=(e.lineup||[]).slice(0,3).map(a=>String(a).replace(/\s*\(.*?\)/g,'')).filter(a=>!e.name.includes(a)).join(', ');
  const bits=[e.time_start?esc(e.time_start):'',where,de?t('until')+' '+de.getDate()+' '+MN[de.getMonth()].slice(0,3):'',esc(names),e.price&&!e.sold_out?`<span class="pricebit">${esc(e.price)}</span>`:''].filter(Boolean).join(' · ');
  const tags=e.genres.map(g=>G[g]?`<span class="tag" style="--c:var(--${g})">${G[g]}</span>`:'').join('');
  return `<div class="lrow"><span class="th" style="--c:var(--${g0(e)})" aria-hidden="true">${img(e)}</span><a class="main" href="${esc(page(e))}"><b><i class="gdot" style="--c:var(--${g0(e)})"></i>${e.featured?`<span class="star" title="${t('featured')}">★ </span>`:''}${esc(e.name)}</b><span class="meta">${bits}</span></a><div class="side">${tags}${e.festival?`<span class="tag f">${t('festival')}</span>`:''}${action(e)}</div></div>`;
}
function card(e){
  const d=pd(e.start),de=e.end?pd(e.end):null;
  const when=d.getDate()+(de&&de.getMonth()!==d.getMonth()?' '+MN[d.getMonth()].slice(0,3):'')+(de?'–'+de.getDate():'')+' '+MN[(de||d).getMonth()].slice(0,3);
  return `<a class="ecard" href="${esc(page(e))}"><span class="eimg">${art(e)}${img(e)}${e.sold_out?`<span class="so">${t('soldout')}</span>`:''}</span><span class="ebody"><small>${esc(when)}</small><b>${esc(e.name)}</b><span class="meta">${[e.venue,e.city].filter(Boolean).map(esc).join(', ')}</span></span></a>`;
}
function dayList(list){
  let out='',cur='';
  for(const e of list){
    if(e.start!==cur){if(cur)out+='</div>';cur=e.start;const d=pd(e.start);const rel=e.start===T0?t('today'):(d-today===864e5?t('tomorrow'):'');
      out+=`<div class="day"><h3 class="dayh">${cap(d.toLocaleDateString(I.locale,{weekday:'long',day:'numeric',month:'long'}))}${rel?` <small>· ${rel}</small>`:''}</h3>`}
    out+=row(e);
  }
  return out?`<div class="days">${out}</div></div>`:'';
}
function monthGrid(list){
  let out='',cur='';
  for(const e of list){const m=e.start.slice(0,7);if(m!==cur){if(cur)out+='</div>';cur=m;const d=pd(e.start);out+=`<h3 class="monthh">${cap(MN[d.getMonth()])} ${d.getFullYear()}</h3><div class="cgrid">`}out+=card(e)}
  return out?out+'</div>':'';
}
const sortFeat=l=>l.slice().sort((a,b)=>a.start.localeCompare(b.start)||(b.featured?1:0)-(a.featured?1:0)||a.name.localeCompare(b.name));

/* --- tekenen --- */
const WH=['today','weekend','next','month','all'];
const TY=[['',t('all')],['club',t('clubnights')],['fest',t('festivals')]];
function render(){
  const list=sortFeat(E.filter(e=>match(e)));
  const place=st.place?st.place.slice(2):'';
  $('resTitle').textContent=(st.type==='fest'?t('festivals'):t('r_'+(HOME?'weekend':st.when)))+(place?t('in_place',{p:place}):'');
  if(!list.length){
    const alt=E.filter(e=>match(e,'all')).length;
    const narrow=st.when!=='all'||HOME;
    $('list').innerHTML=`<p class="empty">${t('empty')}${narrow?t('empty_period'):''}. ${alt&&narrow?`<a class="clear" href="${ROOT+PATHS.agenda}${location.search}">${t('show_all',{n:alt})}</a>`:`<button class="clear" type="button" data-reset>${t('clear')}</button>`}</p>`;
    $('moreBtn').hidden=true;
  }else{
    const shown=list.slice(0,st.shown);
    $('list').innerHTML=st.type==='fest'?monthGrid(shown):dayList(shown);
    $('moreBtn').hidden=list.length<=st.shown;
    $('moreBtn').textContent=t('more',{n:list.length-st.shown});
  }
  if(HOME)renderDays();
  sync(list);writeUrl();
}
function renderDays(){
  const ds=days(),sel=st.day||ds[0];
  $('dayTabs').innerHTML=ds.map(d=>{const x=pd(d);
    return `<button type="button" class="pill day-pill" data-day="${d}" aria-pressed="${!st.q&&d===sel}">${cap(x.toLocaleDateString(I.locale,{weekday:'long'}))} <small>${x.getDate()} ${MN[x.getMonth()].slice(0,3)}</small></button>`}).join('');
}
const pressed=(sel,f)=>document.querySelectorAll(sel).forEach(b=>b.setAttribute('aria-pressed',f(b)));
function sync(list){
  $('q').value=st.q;$('place').value=st.place;$('placeM').value=st.place;
  pressed('#when [data-w]',b=>b.dataset.w===st.when);
  pressed('[data-t]',b=>b.dataset.t===st.type);
  pressed('[data-g]',b=>st.g.has(b.dataset.g));
  pressed('#cityPills [data-p]',b=>b.dataset.p===st.place);
  $('festToggle').setAttribute('aria-pressed',st.type==='fest');
  $('place').closest('.pselect').classList.toggle('on',!!st.place);
  const n=(st.place?1:0)+st.g.size+(st.type?1:0);
  $('mfBtn').querySelector('span').textContent=t('filters')+(n?` · ${n}`:'');
  $('mfBtn').classList.toggle('on',n>0);
  const extra=(st.place&&st.place!==(PRESET.place||''))||[...st.g].join()!==(PRESET.g||[]).join()||(st.type||'')!==(PRESET.type||'')||st.q;
  $('clearBtn').hidden=!extra;
  $('count').textContent=nF(list.length);$('showBtn').textContent=t('show_n',{n:nF(list.length)});
  const pills=[];
  if(st.place)pills.push(`<button type="button" class="pill on" data-x="place">${esc(st.place.slice(2))} <span aria-hidden="true">×</span></button>`);
  st.g.forEach(g=>pills.push(`<button type="button" class="pill" aria-pressed="true" data-x="g:${g}" style="--c:var(--${g})"><i></i>${G[g]} <span aria-hidden="true">×</span></button>`));
  if(st.type)pills.push(`<button type="button" class="pill on" data-x="type">${st.type==='fest'?t('festivals'):t('clubnights')} <span aria-hidden="true">×</span></button>`);
  if(st.q)pills.push(`<button type="button" class="pill on" data-x="q">“${esc(st.q)}” <span aria-hidden="true">×</span></button>`);
  $('activeF').innerHTML=pills.join('');
}
function set(p){Object.assign(st,p,{shown:PAGE});render()}
function reset(){Object.assign(st,{q:'',place:PRESET.place||'',when:PRESET.when||'weekend',type:PRESET.type||'',shown:PAGE});st.g=new Set(PRESET.g||[]);render()}

function boot(){
  E=E.filter(e=>(e.end||e.start)>=T0);
  const cities={},provs={};E.forEach(e=>{if(e.city)cities[e.city]=(cities[e.city]||0)+1;if(e.region&&e.region!=='Onbekend')provs[e.region]=(provs[e.region]||0)+1});
  const opt=(v,l,n)=>`<option value="${esc(v)}">${esc(l)} (${n})</option>`;
  const popts=`<optgroup label="${t('province')}">`+Object.keys(provs).sort().map(p=>opt('p:'+p,p,provs[p])).join('')+`</optgroup><optgroup label="${t('city')}">`+Object.keys(cities).sort((a,b)=>a.localeCompare(b,I.locale)).map(c=>opt('c:'+c,c,cities[c])).join('')+'</optgroup>';
  $('place').innerHTML=`<option value="">${t('all_nl')}</option>`+popts;$('placeM').innerHTML=`<option value="">${t('other_place')}</option>`+popts;
  $('cityPills').innerHTML=Object.entries(cities).sort((a,b)=>b[1]-a[1]).slice(0,6).map(([c])=>`<button type="button" class="pill" data-p="c:${esc(c)}" aria-pressed="false">${esc(c)}</button>`).join('');
  render();
}

/* --- bediening --- */
if($('when'))$('when').innerHTML=WH.map(k=>`<button type="button" class="pill" data-w="${k}" aria-pressed="false">${t('w_'+k)}</button>`).join('');
const gp=Object.entries(G).map(([k,l])=>`<button class="pill g" type="button" data-g="${k}" aria-pressed="false" style="--c:var(--${k})"><i></i>${l}</button>`).join('');
$('genrePills').innerHTML=gp;$('genrePillsM').innerHTML=gp;
$('typePills').innerHTML=TY.map(([k,l])=>`<button type="button" class="pill" data-t="${k}" aria-pressed="false">${l}</button>`).join('');
let qt;$('q').addEventListener('input',e=>{clearTimeout(qt);qt=setTimeout(()=>set({q:e.target.value.trim(),when:e.target.value.trim()&&st.when==='weekend'&&!HOME?'all':st.when}),200)});
document.querySelector('.hsearch').addEventListener('submit',ev=>{ev.preventDefault();$('agenda').scrollIntoView()});
$('place').addEventListener('change',e=>set({place:e.target.value}));
$('placeM').addEventListener('change',e=>set({place:e.target.value}));
$('festToggle').addEventListener('click',()=>set({type:st.type==='fest'?'':'fest'}));
$('mfBtn').addEventListener('click',()=>sheet('sheet',true));
$('moreBtn').addEventListener('click',()=>{st.shown+=PAGE;render()});
document.addEventListener('click',ev=>{
  const b=ev.target.closest('[data-w],[data-g],[data-t],[data-p],[data-x],[data-day],[data-reset]');if(!b)return;
  if(b.dataset.w)set({when:b.dataset.w});
  else if(b.dataset.day)set({day:b.dataset.day,q:''});
  else if(b.dataset.g){const g=b.dataset.g;st.g.has(g)?st.g.delete(g):st.g.add(g);set({})}
  else if(b.dataset.t!==undefined)set({type:b.dataset.t});
  else if(b.dataset.p)set({place:st.place===b.dataset.p?'':b.dataset.p});
  else if(b.dataset.x){const x=b.dataset.x;if(x==='place')set({place:''});else if(x==='type')set({type:''});else if(x==='q')set({q:''});else{st.g.delete(x.slice(2));set({})}}
  else if(b.hasAttribute('data-reset'))reset();
});

readUrl();
fetch(ROOT+'events.json',{cache:'no-cache'}).then(r=>r.json()).then(d=>{
  E=d.events;
  const u=new Date(d.bijgewerkt),el=$('upd');
  if(el&&!isNaN(u))el.textContent=t('updated',{d:u.toLocaleDateString(I.locale,{day:'numeric',month:'long'})});
  boot();
}).catch(()=>{$('list').insertAdjacentHTML('afterbegin',`<p class="empty">${t('load_error')}</p>`)});
})();
