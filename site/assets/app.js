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
  if(st.when!==(PRESET.when||'weekend'))u.set('wanneer',st.when);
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
  if(HOME&&!st.q&&w===undefined&&st.when==='weekend'){const d=st.day||days()[0];if(!inRange(e,[d,d]))return false}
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
const g0=e=>esc((e.genres||[])[0]||'techno');
/* gegenereerde posterkaart (zelfde opmaak als build_site.poster): genrekleur, patroon per genre, variant per feest */
const variant=e=>[...(e.id||'')].reduce((s,c)=>s+c.charCodeAt(0),0)%3;
const dayName=d=>cap(d.toLocaleDateString(I.locale,{weekday:'long'}));
function poster(e,small){
  const cls=`poster pg-${g0(e)} pv${variant(e)}`;
  if(small){const ini=(e.name.match(/[A-Za-z0-9\u00C0-\u00FF]+/g)||['•']).slice(0,2).map(w=>w[0]).join('').toUpperCase();return `<span class="${cls} sm" aria-hidden="true"><b>${esc(ini)}</b></span>`}
  const d=pd(e.start),where=e.venue||e.city||'';
  return `<span class="${cls}" role="img" aria-label="${esc(e.name)}"><span class="pbox"><b class="pn">${esc(e.name)}</b><small class="pm">${esc(dayName(d)+' '+d.getDate()+' '+MN[d.getMonth()])}${where?'<br>'+esc(where):''}</small></span></span>`;
}
const OE='';  // kapotte afbeelding: de foutvanger in <head> toont de poster
const tall=e=>(e.image_h||0)>(e.image_w||1)*1.08;
const img=e=>!e.image?poster(e):(tall(e)||e.image_type==='flyer'||e.image_type==='festival')?`<span class="fit"><img class="fbg" src="${esc(ROOT+(e.card||e.image))}" alt="" aria-hidden="true" loading="lazy" decoding="async"${OE}><img class="ffg" src="${esc(ROOT+e.image)}" alt="" width="${e.image_w||800}" height="${e.image_h||1000}" loading="lazy" decoding="async"${OE}></span>`
  :`<img src="${esc(ROOT+(e.card||e.image))}" alt="" width="${e.card?640:e.image_w||800}" height="${e.card?400:e.image_h||500}" loading="lazy" decoding="async"${OE}>`;
const thumbImg=e=>e.thumb||e.image?`<img src="${esc(ROOT+(e.thumb||e.image))}" alt="" width="56" height="56" loading="lazy" decoding="async"${OE}>`:poster(e,true);
const ini=e=>((e.name.match(/[A-Za-z0-9À-ÿ]+/g)||[]).slice(0,2).map(w=>w[0]).join('').toUpperCase()||'•');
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
  return `<div class="lrow"><span class="th pg-${g0(e)} pv${variant(e)}" style="--c:var(--${g0(e)})" data-i="${esc(ini(e))}" aria-hidden="true">${thumbImg(e)}</span><a class="main" href="${esc(page(e))}"><b>${e.featured?`<span class="star" title="${t('featured')}">★ </span>`:''}${esc(e.name)}</b><span class="meta">${bits}</span><span class="rtags">${tags}${e.festival?`<span class="tag f">${t('festival')}</span>`:''}</span></a><div class="side">${tags}${e.festival?`<span class="tag f">${t('festival')}</span>`:''}${action(e)}</div></div>`;
}
function card(e){
  const d=pd(e.start),de=e.end?pd(e.end):null;
  const when=d.getDate()+(de&&de.getMonth()!==d.getMonth()?' '+MN[d.getMonth()].slice(0,3):'')+(de?'–'+de.getDate():'')+' '+MN[(de||d).getMonth()].slice(0,3);
  return `<a class="ecard" href="${esc(page(e))}"><span class="eimg pg-${g0(e)} pv${variant(e)}" style="--c:var(--${g0(e)})" data-n="${esc(e.name)}">${img(e)}${e.sold_out?`<span class="so">${t('soldout')}</span>`:''}</span><span class="ebody"><small>${esc(when)}</small><b>${esc(e.name)}</b><span class="meta">${[e.venue,e.city].filter(Boolean).map(esc).join(', ')}</span></span></a>`;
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
  $('resTitle').textContent=(st.type==='fest'?t('festivals'):t('r_'+st.when))+(place?t('in_place',{p:place}):'');
  const dayMode=HOME&&!st.q&&st.when==='weekend';
  const selDay=dayMode?pd(st.day||days()[0]):null;
  if(!list.length&&dayMode){
    $('list').innerHTML=`<p class="empty">${t('empty_day',{day:dayName(selDay).toLowerCase()})} <a class="clear" href="${ROOT+PATHS.agenda}?wanneer=next">${t('see_next_weekend')}</a></p>`;
    $('moreBtn').hidden=true;
  }else if(!list.length){
    const alt=E.filter(e=>match(e,'all')).length;
    const narrow=st.when!=='all';
    $('list').innerHTML=`<p class="empty">${t('empty')}${narrow?t('empty_period'):''}. ${alt&&narrow?`<a class="clear" href="${ROOT+PATHS.agenda}${location.search}">${t('show_all',{n:alt})}</a>`:`<button class="clear" type="button" data-reset>${t('clear')}</button>`}</p>`;
    $('moreBtn').hidden=true;
  }else{
    const shown=list.slice(0,st.shown);
    $('list').innerHTML=st.type==='fest'?monthGrid(shown):dayList(shown);
    const rest=Math.max(0,list.length-shown.length);
    $('moreBtn').hidden=rest<=0;
    $('moreBtn').textContent=rest>0?t('more',{n:rest}):'';
  }
  if(HOME)renderDays();
  sync(list,selDay);writeUrl();
}
function renderDays(){
  const ds=days(),sel=st.day||ds[0];
  $('dayTabs').innerHTML=ds.map(d=>{const x=pd(d);
    return `<button type="button" class="pill day-pill" data-day="${d}" aria-pressed="${!st.q&&d===sel}">${cap(x.toLocaleDateString(I.locale,{weekday:'long'}))} <small>${x.getDate()} ${MN[x.getMonth()].slice(0,3)}</small></button>`}).join('');
}
const pressed=(sel,f)=>document.querySelectorAll(sel).forEach(b=>b.setAttribute('aria-pressed',f(b)));
let CITIES={},PROVS={},TOP=[];
const placeLabel=p=>p?p.slice(2):'';
function renderPlaces(){
  /* de 6 steden met de meeste feesten, plus een gekozen stad of provincie uit "Meer" */
  const keys=TOP.map(c=>'c:'+c);if(st.place&&!keys.includes(st.place))keys.push(st.place);
  $('cityPills').innerHTML=keys.map(k=>`<button type="button" class="pill" data-p="${esc(k)}" aria-pressed="${k===st.place}">${esc(placeLabel(k))}</button>`).join('')+
    `<div class="ddwrap"><button type="button" class="pill" id="placeMore" aria-expanded="false" aria-controls="placeDD">${t('more_opts')} <span class="chev" aria-hidden="true">⌄</span></button>
     <div class="dd" id="placeDD" hidden><input type="search" id="placeQ" placeholder="${esc(t('search_place'))}" aria-label="${esc(t('search_place'))}" autocomplete="off"><div class="ddlist" id="placeList" role="listbox"></div></div></div>`;
}
function renderPlaceList(q){
  q=(q||'').toLowerCase().trim();
  const f=o=>!q||o.toLowerCase().includes(q);
  const pv=Object.keys(PROVS).sort((a,b)=>a.localeCompare(b,I.locale)).filter(f);
  const ct=Object.keys(CITIES).sort((a,b)=>a.localeCompare(b,I.locale)).filter(f);
  const it=(k,l,n)=>`<button type="button" class="ddopt" role="option" data-p="${esc(k)}" aria-selected="${k===st.place}">${esc(l)}<small>${n}</small></button>`;
  $('placeList').innerHTML=(pv.length?`<p class="ddh">${t('provinces')}</p>`+pv.map(p=>it('p:'+p,p,PROVS[p])).join(''):'')+
    (ct.length?`<p class="ddh">${t('cities')}</p>`+ct.map(c=>it('c:'+c,c,CITIES[c])).join(''):'')+
    (!pv.length&&!ct.length?`<p class="ddh">${t('no_match')}</p>`:'');
}
function dd(open){
  const d=$('placeDD');if(!d)return;d.hidden=!open;$('placeMore').setAttribute('aria-expanded',open);
  if(open){renderPlaceList('');$('placeQ').value='';$('placeQ').focus()}
}
function panel(open){
  $('fpanel').hidden=!open;$('fBtn').setAttribute('aria-expanded',open);if(!open)dd(false);
  /* mobiel: zet de filterbalk bovenaan zodat het hele menu en de knop "Toon" in beeld zijn */
  if(open&&matchMedia('(max-width:860px)').matches){const bar=$('agenda-bar');const y=bar.getBoundingClientRect().top+scrollY;if(Math.abs(scrollY-y)>2)scrollTo({top:y})}
}
function sync(list,selDay){
  $('q').value=st.q;
  renderPlaces();
  pressed('#when [data-w]',b=>b.dataset.w===st.when);
  pressed('[data-t]',b=>b.dataset.t===st.type);
  pressed('[data-g]',b=>st.g.has(b.dataset.g));
  const n=(st.place?1:0)+st.g.size+(st.type?1:0)+(st.when!==(PRESET.when||'weekend')?1:0);
  $('fBtn').querySelector('span').textContent=t('filters')+(n?` · ${n}`:'');
  $('fBtn').classList.toggle('on',n>0);
  const extra=(st.place&&st.place!==(PRESET.place||''))||[...st.g].join()!==(PRESET.g||[]).join()||(st.type||'')!==(PRESET.type||'')||st.q||st.when!==(PRESET.when||'weekend');
  $('clearBtn').hidden=!extra;
  $('count').textContent=selDay?t('n_on_day',{n:nF(list.length),day:dayName(selDay).toLowerCase()}):nF(list.length);
  $('showBtn').textContent=t('show_n',{n:nF(list.length)});
  const x='<span class="x" aria-hidden="true">×</span>';
  /* op de weekendpagina kiezen de dagtabs de periode: dan geen aparte periodepil */
  const pills=HOME&&st.when==='weekend'?[]:[`<button type="button" class="pill on" data-open>${t('w_'+st.when)}</button>`];
  if(st.place)pills.push(`<button type="button" class="pill on" data-x="place">${esc(placeLabel(st.place))} ${x}</button>`);
  st.g.forEach(g=>pills.push(`<button type="button" class="pill g" aria-pressed="true" data-x="g:${g}" style="--c:var(--${g})">${G[g]} ${x}</button>`));
  if(st.type)pills.push(`<button type="button" class="pill on" data-x="type">${st.type==='fest'?t('festivals'):t('clubnights')} ${x}</button>`);
  if(st.q)pills.push(`<button type="button" class="pill on" data-x="q">“${esc(st.q)}” ${x}</button>`);
  $('activeF').innerHTML=pills.join('');
  if($('dayTabs'))$('dayTabs').hidden=!(st.when==='weekend'&&!st.q);
}
function set(p){Object.assign(st,p,{shown:PAGE});render()}
function reset(){Object.assign(st,{q:'',place:PRESET.place||'',when:PRESET.when||'weekend',type:PRESET.type||'',shown:PAGE});st.g=new Set(PRESET.g||[]);render()}

function boot(){
  E=E.filter(e=>(e.end||e.start)>=T0);
  E.forEach(e=>{if(e.city)CITIES[e.city]=(CITIES[e.city]||0)+1;if(e.region&&e.region!=='Onbekend')PROVS[e.region]=(PROVS[e.region]||0)+1});
  TOP=Object.entries(CITIES).sort((a,b)=>b[1]-a[1]).slice(0,6).map(([c])=>c);
  render();
}

/* --- bediening --- */
$('when').innerHTML=WH.map(k=>`<button type="button" class="pill" data-w="${k}" aria-pressed="false">${t('w_'+k)}</button>`).join('');
$('genrePills').innerHTML=Object.entries(G).map(([k,l])=>`<button class="pill g" type="button" data-g="${k}" aria-pressed="false" style="--c:var(--${k})">${l}</button>`).join('');
$('typePills').innerHTML=TY.map(([k,l])=>`<button type="button" class="pill" data-t="${k}" aria-pressed="false">${l}</button>`).join('');
let qt;$('q').addEventListener('input',e=>{clearTimeout(qt);qt=setTimeout(()=>set({q:e.target.value.trim(),when:e.target.value.trim()&&st.when==='weekend'&&!HOME?'all':st.when}),200)});
document.querySelector('.hsearch').addEventListener('submit',ev=>{ev.preventDefault();$('agenda').scrollIntoView()});
$('fBtn').addEventListener('click',()=>panel($('fpanel').hidden));
$('showBtn').addEventListener('click',()=>{panel(false);$('agenda').scrollIntoView({block:'start'})});
$('moreBtn').addEventListener('click',()=>{st.shown+=PAGE;render()});
document.addEventListener('input',ev=>{if(ev.target.id==='placeQ')renderPlaceList(ev.target.value)});
document.addEventListener('keydown',ev=>{
  if(ev.key!=='Escape')return;
  if($('placeDD')&&!$('placeDD').hidden){dd(false);$('placeMore').focus()}
  else if(!$('fpanel').hidden){panel(false);$('fBtn').focus()}
});
document.addEventListener('click',ev=>{
  if(ev.target.closest('#placeMore')){dd($('placeDD').hidden);return}
  if($('placeDD')&&!$('placeDD').hidden&&!ev.target.closest('.ddwrap'))dd(false);
  const b=ev.target.closest('[data-w],[data-g],[data-t],[data-p],[data-x],[data-day],[data-reset],[data-open]');if(!b)return;
  if(b.hasAttribute('data-open')){panel(true);return}
  if(b.dataset.w)set({when:b.dataset.w});
  else if(b.dataset.day)set({day:b.dataset.day,q:''});
  else if(b.dataset.g){const g=b.dataset.g;st.g.has(g)?st.g.delete(g):st.g.add(g);set({})}
  else if(b.dataset.t!==undefined)set({type:b.dataset.t});
  else if(b.dataset.p){set({place:st.place===b.dataset.p?'':b.dataset.p});dd(false)}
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
