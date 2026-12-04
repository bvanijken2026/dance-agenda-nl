/* Dance Agenda NL: agenda-app (zoeken, filters, lijst). Detailpagina's zijn losse HTML-pagina's. */
{
const B=document.body,ROOT=B.dataset.root||'./',PRESET=JSON.parse(B.dataset.preset||'{}'),HOME=B.dataset.home==='1';
const G={house:['House','Warme grooves, disco en deep house tot tech house.'],hardhouse:['Hard house','Snelle, harde bounce en hard groove.'],trance:['Trance','Euforische melodieën, van uplifting tot psytrance.'],techno:['Techno','Donker, hypnotiserend en rauw, van club tot loods.']};
const MN=['januari','februari','maart','april','mei','juni','juli','augustus','september','oktober','november','december'];
const PAGE=40;
const $=id=>document.getElementById(id);
const esc=t=>String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pd=s=>{const[y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d)};
const iso=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
const slug=t=>String(t||'').replace(/ø/gi,'o').normalize('NFKD').replace(/[̀-ͯ]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
const AGG=/djguide\.nl|technoairlines\.com|podiuminfo\.nl|festivalinfo\.nl|rts\.fm|trance-family\.com|partyflock\.nl/;
const today=new Date();today.setHours(0,0,0,0);const T=iso(today);
let E=[];
const st={q:'',place:'',when:'weekend',g:new Set(),type:'',shown:PAGE,...PRESET,g:new Set(PRESET.g||[])};

/* --- URL <-> filters --- */
function readUrl(){
  const u=new URLSearchParams(location.search);
  if(u.has('q'))st.q=u.get('q');
  if(u.has('stad'))st.place='c:'+u.get('stad');
  if(u.has('provincie'))st.place='p:'+u.get('provincie');
  if(u.has('genre'))st.g=new Set(u.get('genre').split(',').filter(g=>G[g]));
  if(u.has('wanneer'))st.when=u.get('wanneer');
  if(u.has('soort'))st.type=u.get('soort');
}
function writeUrl(){
  const u=new URLSearchParams();
  if(st.q)u.set('q',st.q);
  if(st.place&&st.place!==(PRESET.place||''))u.set(st.place[0]==='p'?'provincie':'stad',st.place.slice(2));
  const pg=[...(PRESET.g||[])].join(',');const g=[...st.g].join(',');if(g&&g!==pg)u.set('genre',g);
  if(st.when!==(PRESET.when||'weekend'))u.set('wanneer',st.when);
  if(st.type)u.set('soort',st.type);
  const s=u.toString();try{history.replaceState(null,'',location.pathname+(s?'?'+s:'')+location.hash)}catch(_){}
}

/* --- periods --- */
function weekend(offsetWeeks){
  const wd=today.getDay(),s=new Date(today);
  if(wd>=1&&wd<=4)s.setDate(s.getDate()+5-wd);           // ma-do: komende vrijdag
  else if(wd===6)s.setDate(s.getDate()-1);                  // za: vrijdag erbij (al voorbij, telt niet)
  else if(wd===0)s.setDate(s.getDate()-2);
  s.setDate(s.getDate()+7*offsetWeeks);
  const e=new Date(s);e.setDate(s.getDate()+2);
  const a=iso(s)<T?T:iso(s);return[a,iso(e)];
}
function range(w){
  if(w==='today')return[T,T];
  if(w==='weekend')return weekend(0);
  if(w==='next')return weekend(1);
  if(w==='month'){const e=new Date(today);e.setDate(e.getDate()+30);return[T,iso(e)]}
  return[T,'9999'];
}
const inRange=(e,[a,b])=>(e.end||e.start)>=a&&e.start<=b;
function match(e,w){
  if(!inRange(e,range(w??st.when)))return false;
  if(st.place){const[k,v]=[st.place[0],st.place.slice(2)];if(k==='c'&&e.city!==v)return false;if(k==='p'&&e.region!==v)return false}
  if(st.g.size&&!e.genres.some(g=>st.g.has(g)))return false;
  if(st.type==='club'&&e.festival)return false;
  if(st.type==='fest'&&!e.festival)return false;
  if(st.q){const h=(e.name+' '+(e.venue||'')+' '+(e.city||'')+' '+(e.lineup||[]).join(' ')).toLowerCase();if(!st.q.toLowerCase().split(/\s+/).every(w=>h.includes(w)))return false}
  return true;
}

/* --- rows --- */
const rich=e=>(e.lineup&&e.lineup.length)||e.time_start||e.price;
const ticketUrl=e=>e.tickets||(e.url&&!AGG.test(e.url)?e.url:null)||e.website||null;
function row(e){
  const page=ROOT+'feest/'+e.id+'/';
  const tk=ticketUrl(e);
  const main=rich(e)||!tk?page:tk;
  const ext=main!==page;
  const where=[e.venue,e.city].filter(Boolean).map(esc).join(', ');
  const de=e.end?pd(e.end):null;
  const names=(e.lineup||[]).slice(0,3).map(a=>String(a).replace(/\s*\(.*?\)/g,'')).filter(a=>!e.name.includes(a)).join(', ');
  const bits=[where,de?'t/m '+de.getDate()+' '+MN[de.getMonth()].slice(0,3):'',names,e.price&&!e.sold_out?`<span class="pricebit">${esc(e.price)}</span>`:''].filter(Boolean).join(' · ');
  const tags=e.genres.map(g=>G[g]?`<span class="tag" style="--c:var(--${g})">${G[g][0]}</span>`:'').join('');
  return `<div class="lrow${e.time_start?' has-t':''}">${e.time_start?`<span class="t">${esc(e.time_start)}</span>`:''}<a class="main" href="${esc(main)}"${ext?' target="_blank" rel="noopener"':''}><b>${e.featured?'<span class="star" title="Uitgelicht">★ </span>':''}${esc(e.name)}${ext?' <span aria-hidden="true" style="color:var(--mute);font-weight:400">↗</span>':''}</b><span class="meta">${bits}</span></a><div class="side">${tags}${e.festival?'<span class="tag f">Festival</span>':''}${e.sold_out?'<span class="so">Uitverkocht</span>':e.almost_sold_out?'<span class="alm">Bijna uitverkocht</span>':''}${tk&&!e.sold_out?`<a class="tk" href="${esc(tk)}" target="_blank" rel="noopener">Tickets →</a>`:''}</div></div>`;
}
function dayList(list){
  let out='',cur='';
  for(const e of list){
    if(e.start!==cur){if(cur)out+='</div>';cur=e.start;const d=pd(e.start);const rel=e.start===T?'Vandaag':(d-today===864e5?'Morgen':'');out+=`<div class="day"><div class="dayh">${d.toLocaleDateString('nl-NL',{weekday:'long',day:'numeric',month:'long'})}${rel?`<small>${rel}</small>`:''}</div>`}
    out+=row(e);
  }
  return out?`<div class="days">${out}</div></div>`:'';
}
const sortFeat=l=>l.slice().sort((a,b)=>a.start.localeCompare(b.start)||(b.featured?1:0)-(a.featured?1:0)||a.name.localeCompare(b.name));

/* --- render --- */
const WL={weekend:'Dit weekend',next:'Volgend weekend',today:'Vandaag',month:'Komende 30 dagen',all:'Hele agenda'};
function render(){
  const list=sortFeat(E.filter(e=>match(e)));
  const place=st.place?st.place.slice(2):'';
  $('resTitle').textContent=(st.type==='fest'?'Festivals':WL[st.when]||'Agenda')+(place?' in '+place:'');
  const gs=[...st.g].map(g=>G[g][0]).join(', ');
  $('resSub').textContent=`${list.length} ${list.length===1?'feest':'feesten'}${gs?' · '+gs:''}`;
  if(!list.length){
    const alt=E.filter(e=>match(e,'all')).length;
    $('list').innerHTML=`<p class="empty">Geen feesten gevonden${st.when!=='all'?' in deze periode':''}.${alt&&st.when!=='all'?` <button class="clear" type="button" data-w="all">Toon de hele agenda (${alt})</button>`:' <button class="clear" type="button" data-reset>Wis filters</button>'}</p>`;
    $('moreBtn').hidden=true;
  }else{
    $('list').innerHTML=dayList(list.slice(0,st.shown));
    $('moreBtn').hidden=list.length<=st.shown;
    $('moreBtn').textContent=`Meer feesten laden (${list.length-st.shown} over)`;
  }
  if(HOME&&$('nextList')){const n=sortFeat(E.filter(e=>match(e,'next')));$('nextList').innerHTML=dayList(n.slice(0,12))||'<p class="empty">Nog geen feesten bekend.</p>';$('nextSub').textContent=`${n.length} ${n.length===1?'feest':'feesten'}`;$('nextMore').hidden=n.length<=12}
  sync();writeUrl();
}
function sync(){
  $('q').value=st.q;$('place').value=st.place;$('type').value=st.type;$('mwhen').value=st.when;
  document.querySelectorAll('#when button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.w===st.when));
  document.querySelectorAll('#genreChips .chip[data-g]').forEach(b=>b.setAttribute('aria-pressed',st.g.has(b.dataset.g)));
  const n=(st.place?1:0)+st.g.size+(st.type?1:0);$('mfBtn').textContent='Filters'+(n?` (${n})`:'');
}
function set(p){Object.assign(st,p,{shown:PAGE});render()}
function reset(){Object.assign(st,{q:'',place:PRESET.place||'',when:PRESET.when||'weekend',type:'',shown:PAGE});st.g=new Set(PRESET.g||[]);render()}

function boot(){
  E=E.filter(e=>(e.end||e.start)>=T);
  const cities={},provs={};E.forEach(e=>{if(e.city)cities[e.city]=(cities[e.city]||0)+1;if(e.region&&e.region!=='Onbekend')provs[e.region]=(provs[e.region]||0)+1});
  const opt=(v,l,n)=>`<option value="${esc(v)}">${esc(l)} (${n})</option>`;
  $('place').innerHTML='<option value="">Heel Nederland</option><optgroup label="Provincie">'+Object.keys(provs).sort().map(p=>opt('p:'+p,p,provs[p])).join('')+'</optgroup><optgroup label="Stad">'+Object.keys(cities).sort((a,b)=>a.localeCompare(b,'nl')).map(c=>opt('c:'+c,c,cities[c])).join('')+'</optgroup>';
  if(HOME){
    const wk=E.filter(e=>inRange(e,range('weekend')));
    const wc=new Set(wk.map(e=>e.city).filter(Boolean)).size;
    $('stats').innerHTML=`<b>${wk.length}</b> ${wk.length===1?'feest':'feesten'} dit weekend · <b>${wc}</b> ${wc===1?'stad':'steden'}`;
    const byCount=Object.entries(cities).sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]));
    $('cityTiles').innerHTML=byCount.slice(0,12).map(([c,n])=>`<a class="tile" href="${ROOT}stad/${slug(c)}/">${esc(c)}<small>${n} ${n===1?'feest':'feesten'}</small></a>`).join('');
    const fest=E.filter(e=>e.festival).slice(0,8);
    $('festList').innerHTML=dayList(fest)||'<p class="empty">Nog geen festivals bekend.</p>';
  }
  render();
}

/* --- controls --- */
$('when').innerHTML=[['weekend','Dit weekend'],['next','Volgend weekend'],['today','Vandaag'],['month','30 dagen'],['all','Alles']].map(([k,l])=>`<button type="button" data-w="${k}">${l}</button>`).join('');
$('mwhen').innerHTML=[['weekend','Dit weekend'],['next','Volgend weekend'],['today','Vandaag'],['month','30 dagen'],['all','Alles']].map(([k,l])=>`<option value="${k}">${l}</option>`).join('');
$('genreChips').innerHTML=Object.entries(G).map(([k,[l]])=>`<button class="chip" type="button" data-g="${k}" aria-pressed="false" style="--c:var(--${k})"><i></i>${l}</button>`).join('')+'<button class="clear" type="button" data-reset>Wis filters</button>';
let qt;$('q').addEventListener('input',e=>{clearTimeout(qt);qt=setTimeout(()=>set({q:e.target.value.trim(),when:e.target.value.trim()&&st.when==='weekend'?'all':st.when}),200)});
$('place').addEventListener('change',e=>set({place:e.target.value}));
$('type').addEventListener('change',e=>set({type:e.target.value}));
$('mwhen').addEventListener('change',e=>set({when:e.target.value}));
$('mfBtn').addEventListener('click',()=>{const b=$('agenda-bar');b.classList.toggle('open');$('mfBtn').setAttribute('aria-expanded',b.classList.contains('open'))});
$('moreBtn').addEventListener('click',()=>{st.shown+=PAGE;render()});
document.addEventListener('click',ev=>{
  const t=ev.target.closest('[data-w],[data-g],[data-reset]');if(!t)return;
  if(t.dataset.w){set({when:t.dataset.w});if(t.closest('.ctas,#nextMoreWrap'))document.getElementById('agenda').scrollIntoView()}
  else if(t.dataset.g){const g=t.dataset.g;st.g.has(g)?st.g.delete(g):st.g.add(g);set({})}
  else if(t.hasAttribute('data-reset'))reset();
});

readUrl();
fetch(ROOT+'events.json',{cache:'no-cache'}).then(r=>r.json()).then(d=>{
  E=d.events;
  const u=new Date(d.bijgewerkt);const el=$('upd');if(el&&!isNaN(u))el.textContent='Elke week bijgewerkt. Laatst bijgewerkt op '+u.toLocaleDateString('nl-NL',{day:'numeric',month:'long'})+'.';
  boot();
}).catch(()=>{$('list').innerHTML='<p class="empty">De agenda kon niet geladen worden. Probeer het later opnieuw.</p>'});
}
