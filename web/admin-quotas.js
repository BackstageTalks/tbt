// Loaded only when the authenticated admin opens API.
const format = value => value == null ? '—' : value.toLocaleString('sk-SK');
function stamp(iso, zone='UTC'){
  return new Date(iso).toLocaleString('sk-SK',{timeZone:zone,day:'numeric',month:'numeric',hour:'2-digit',minute:'2-digit'});
}
const clocks = iso => stamp(iso,'Europe/Bratislava')+' Bratislava · '+stamp(iso)+' UTC';
const layout = `
<style>
blinq-quotas{display:block;min-width:0;outline:none;font-size:13px;line-height:1.55;overflow-wrap:anywhere}
blinq-quotas .q-top,blinq-quotas .q-line{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px}
blinq-quotas article{margin-top:12px;padding:18px;border:1px solid #87d69338;border-radius:18px;background:#10261e40;min-width:0}
blinq-quotas .q-keys{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:10px}
blinq-quotas .q-keys h3{margin-right:8px}
blinq-quotas .q-keys button{min-width:40px;padding:7px 12px;border:1px solid #87d69355;border-radius:10px;font:inherit;font-weight:700;color:inherit;background:#10251c;cursor:pointer}
blinq-quotas .q-keys button:hover{border-color:#42e5bb}
blinq-quotas .q-keys button[aria-pressed=true]{background:#42e5bb;color:#051b16}
blinq-quotas .q-keys button:focus-visible{outline:2px solid white;outline-offset:2px}
blinq-quotas h3{margin:0;font-size:17px}
blinq-quotas small,blinq-quotas label{font-size:12px;opacity:.82}
blinq-quotas .q-stats{display:grid;grid-template-columns:repeat(4,1fr);margin:14px 0 6px;gap:8px}
blinq-quotas b{display:block;font-variant-numeric:tabular-nums;font-size:17px}
blinq-quotas .track{height:5px;border-radius:9px;background:#ffffff21;overflow:hidden;margin-bottom:10px}
blinq-quotas .track div{height:100%;background:var(--tone)}
blinq-quotas .q-fields{display:flex;gap:10px;align-items:end;flex-wrap:wrap;margin:8px 0}
blinq-quotas label{flex:1 1 124px;min-width:0}
blinq-quotas :is(select,input){display:block;width:100%;height:39px;border:1px solid #ffffff30;color:inherit;background:#10251c;border-radius:9px;padding:6px;box-sizing:border-box;color-scheme:dark;font:inherit}
blinq-quotas form{padding-top:8px}
blinq-quotas .q-reset{margin-top:10px;border-top:1px solid #ffffff19}
blinq-quotas .q-reset summary{min-height:44px;display:flex;align-items:center;cursor:pointer}
blinq-quotas [hidden]{display:none!important}
blinq-quotas .q-audit{margin:12px 0;padding:10px 12px;border-radius:12px;background:#80e7a00d;border-left:3px solid #87d69360}
blinq-quotas .q-note{color:#ffd084}
blinq-quotas time{font-weight:700;color:#9be9ac;font-variant-numeric:tabular-nums}
@media(max-width:620px){blinq-quotas article{padding:12px}blinq-quotas .q-stats{grid-template-columns:1fr 1fr}blinq-quotas .q-fields button{width:100%}}
</style>
<div class="q-top"><strong>API · Čerpanie kvót</strong><button class="btn" type="button">Obnoviť údaje</button></div>
<small>Aktualizácia každých 60 s · Nastavenie obnovy slúži iba na prehľad. Počítadlá a limity ostávajú bez zmeny.</small>
<details><summary>Ako čítať kvalitu za 24 hodín</summary>Audit beží raz denne po obnove TennisAPI a hodnotí práve skončený deň kvóty pre všetky API. Známka hovorí, koľko volaní vrátilo údaje: A od 90 %, B od 75 %, C od 50 %, D nad 0 %, F pri nule. Nové hodnoty v CDB sú overené spätným čítaním po zápise. Nové zápasy pre model sú tie, ktoré po doplnení majú všetky potrebné štatistiky. Kým audit nepríde, vidíte známku za posledný uzavretý deň UTC; tam sa pri TennisAPI známkuje počet nových hodnôt na volanie (A od 1, B od 0,5, C od 0,1).</details>
<div role="status">Načítavam údaje…</div><div class="q-list"></div>`;
const formHtml = `
<div class="q-summary"></div>
<div class="q-preview"></div>
<details class="q-reset"><summary>Nastaviť obnovu limitu · len pre prehľad</summary>
<form>
<div class="q-fields">
<label>Interval<select name="kind"><option value="">Nenastavené</option><option value="daily">Denne</option><option value="monthly">Mesačne</option><option value="rolling">Kĺzavé okno</option></select></label>
<label>Deň v mesiaci<input name="day" type="number" min="1" max="31" required></label>
<label>Čas<input name="time" type="time" required></label>
<label>Časové pásmo<input name="zone" placeholder="Europe/Bratislava" required maxlength="64"></label>
<button class="btn btn-primary" type="submit">Uložiť</button>
</div>
<div role="status" class="q-note"></div>
</form></details>
<div class="q-quality"></div>`;

function fields(form){
  const {kind,day,time,zone}=form.elements;
  day.disabled=day.parentElement.hidden=kind.value!=='monthly';
  time.disabled=time.parentElement.hidden=zone.disabled=zone.parentElement.hidden=!['daily','monthly'].includes(kind.value);
  return {kind:kind.value,day:day.disabled?null:Number(day.value),time:time.disabled?'':time.value,zone:zone.disabled?'':zone.value.trim()};
}
function preview(card,period,kind){
  const out=card.querySelector('.q-preview');
  out.textContent=period?'Očakávaná obnova · '+clocks(period.end):kind==='rolling'?'Kĺzavé okno bez pevného času obnovy.':kind?'Doplňte platný čas a pásmo.':'Čas obnovy nie je nastavený.';
  if(!period && card.active && !kind)period={end:card.active};
  if(!period){
    if(card.active && kind==='rolling')out.textContent+=' Nastavená obnova sa líši od aktívnej kvóty';
    return;
  }
  const timer=document.createElement('time');
  timer.dateTime=period.end;
  out.append(' · ',timer);
  if(card.active && Date.parse(card.active)!==Date.parse(period.end)){
    const warn=document.createElement('div');
    warn.className='q-note';
    warn.textContent='Nastavená obnova sa líši od aktívnej kvóty';
    out.append(warn);
  }
}

function renderAudit(box,a){
  const area=document.createElement('section');
  area.className='q-audit';
  const heading=document.createElement('strong');
  const line=document.createElement('div');
  const period=document.createElement('small');
  area.append(heading,line,period);
  box.replaceChildren(area);
  const daily=a?.basis==='daily';
  heading.textContent='Kvalita čerpania · '+(daily?'24 h':'bez hodnotenia');
  if(!a || !Number.isFinite(Date.parse(a.end))){
    line.textContent='Čakáme na prvý audit.';
    return;
  }
  const cdb=a.basis==='cdb', http=a.basis==='http';
  const label=daily?'Kvalita čerpania · 24 h':cdb?'Prínos pre CDB':http?'Úspešnosť HTTP':'Neprázdne odpovede';
  if(a.grade){
    heading.textContent=label+' · '+a.grade;
    heading.style.color=['A','B'].includes(a.grade)?'#9be9ac':'#ffd084';
  }
  const parts=[];
  if(a.calls!=null)parts.push(format(a.calls)+' volaní');
  if(a.fields!=null)parts.push(format(a.fields)+' nových hodnôt v CDB');
  if(a.nonempty!=null)parts.push(format(a.nonempty)+' neprázdnych odpovedí');
  if(http)parts.push('Úspešné vzorky HTTP '+format(a.success)+' z '+format(a.samples));
  if(a.ready!=null)parts.push(format(a.ready)+' nových zápasov pre model');
  if(a.shared_fields!=null)parts.push('všetky kľúče spolu '+format(a.shared_fields)+' nových hodnôt v CDB');
  if(!cdb && a.fields==null && a.shared_fields==null && parts.length)parts.push('prínos pre CDB neoverený');
  line.textContent=parts.join(' · ') || 'Za toto obdobie chýbajú merania.';
  period.textContent=stamp(a.start,'Europe/Bratislava')+' – '+stamp(a.end,'Europe/Bratislava')+' · Bratislava';
}
function summary(card,p){
  const expanded=card.querySelector('.q-summary details')?.open;
  if (['Zastarané','Pred obnovou · neoverené','Neúplné údaje'].includes(p.state) || /^HTTP /.test(p.state)) {
    p={...p,used:null,left:null};
  }
  const g=p.guard, percent=p.plan && p.used!=null ? p.used*100/p.plan:null;
  const tone=percent==null?'#bbc8c3':percent>=90?'#ff8b89':percent>=75?'#ffd084':'#95eda9';
  const values=[['Limit',format(p.plan)],['Vyčerpané',format(p.used)],['Zostáva',format(p.left)],['Čerpanie',percent==null?'—':format(+percent.toFixed(1))+' %']];
  const box=card.querySelector('.q-summary');
  box.innerHTML=`<div class="q-line"><h3></h3><span></span></div>
    <div class="q-stats">${values.map(([k,v])=>`<div><small>${k}</small><b>${v}</b></div>`).join('')}</div>
    <div class="track" style="--tone:${tone}"><div style="width:${percent||0}%"></div></div>
    <small></small><div class="q-period"></div><div class="q-guard"></div>`;
  const heading=box.querySelector('h3');
  heading.textContent=p.name;
  heading.hidden=!!p.provider;
  if(p.provider)box.querySelector('.q-line').style.justifyContent='flex-end';
  const badge=box.querySelector('span');
  badge.style.color=p.state==='Posledné meranie'?tone:'#ffd084';
  badge.textContent=(percent==null?'':percent>=90?'Kritické · ':percent>=75?'Vysoké · ':'Nízke · ')+p.state;
  box.querySelector(':scope > small').textContent=p.observed?(p.state.startsWith('Timeout')?'Posledné meranie · ':p.id.startsWith('pulse')?'Počítadlo BlinQ · ':'Hlavička providera · ')+clocks(p.observed):'Čerpanie zatiaľ neoverené';
  if(g){
    box.querySelector('.q-guard').textContent='BlinQ · rezervované '+format(g.global_spent)+' z '+format(g.global_limit)+' · zostáva '+format(g.global_remaining)+' · rezerva '+format(g.reserved_provider_headroom)+' · podlimit ITF '+format(g.itf_spent)+' / '+format(g.itf_daily_limit);
    box.querySelector('.q-period').textContent='Aktívny deň od '+stamp(Date.parse(g.next_reset_utc)-86400000)+' UTC · obnova '+clocks(g.next_reset_utc);
  }else if(p.id==='pro')box.querySelector('.q-guard').textContent='Interný register je nedostupný.';
  else if(p.reset)box.querySelector('.q-period').textContent=(p.id.startsWith('pulse')?'Obnova · ':'Obnova podľa hlavičky · ')+clocks(p.reset);
  else if(p.period)box.querySelector('.q-period').textContent='Nastavené obdobie · '+stamp(p.period.start)+' – '+stamp(p.period.end)+' UTC';
  if(p.policy)box.querySelector('.q-guard').textContent=p.policy;
  renderAudit(card.querySelector('.q-quality'),p.audit);
  if(p.efficiency){
    const detail=document.createElement('details'), title=document.createElement('summary');
    title.textContent='Efektivita API';
    detail.open=!!expanded;
    detail.append(title,document.createTextNode(p.efficiency));
    box.append(detail);
  }
}
class QuotaPanel extends HTMLElement{
  connectedCallback(){
    this.innerHTML=layout;
    this.cards=new Map();
    this.groups=new Map();
    this.querySelector('button').onclick=()=>this.refresh();
    this.visibility=()=>{
      this.stop();
      if(document.hidden)return;
      this.controller=new AbortController();
      this.refresh();
      this.poll=setInterval(()=>this.refresh(),60000);
      this.clock=setInterval(()=>this.tick(),1000);
    };
    document.addEventListener('visibilitychange',this.visibility);
    this.visibility();
  }
  disconnectedCallback(){
    document.removeEventListener('visibilitychange',this.visibility);
    this.stop();
  }
  stop(){
    this.controller?.abort();
    clearInterval(this.poll);
    clearInterval(this.clock);
    this.cards.forEach(card=>clearTimeout(card.delay));
    this.pending=null;
  }
  tick(){
    this.querySelectorAll('time').forEach(t=>{
      const s=Math.ceil((Date.parse(t.dateTime)-Date.now()-this.offset)/1000);
      t.textContent=s<=0?'Čaká sa na overenie':[Math.floor(s/3600),Math.floor(s/60)%60,s%60].map(x=>String(x).padStart(2,'0')).join(':');
    });
  }
  async refresh(){
    if(this.pending || document.hidden || this.controller.signal.aborted)return;
    const signal=this.controller.signal, note=this.querySelector('[role=status]');
    const generation=this.generation;
    this.pending=signal;
    try{
      const data=await BlinqAuth.adminQuotas(signal);
      if(signal.aborted)return;
      if(this.generation!==generation)return;
      this.offset=Date.parse(data.now)-Date.now();
      data.pools.forEach(p=>{
        const card=this.cards.get(p.id)||this.createCard(p);
        card.active=p.guard?.next_reset_utc||p.reset;
        summary(card,p);
        if(!card.dirty && !card.saving){
          card.version=p.version;
          const form=card.querySelector('form');
          for(const [key,value] of Object.entries(p.config))form.elements[key].value=value??'';
          fields(form);
          preview(card,p.period,p.config.kind);
        }
      });
      note.textContent='Kontrola registra · '+stamp(data.now)+' UTC';
      this.tick();
    }catch(error){
      if(signal.aborted)return;
      if([401,403].includes(error.status)){
        this.stop();
        this.querySelector('.q-list').replaceChildren();
        this.cards.clear();
        this.groups.clear();
      }
      note.textContent='Údaje sa nepodarilo obnoviť. Predchádzajúce hodnoty môžu byť zastarané.';
    }finally{
      if(this.pending===signal){
        this.pending=null;
        if(generation!==this.generation)this.refresh();
      }
    }
  }
  createCard({id,provider,account,name}){
    const list=this.querySelector('.q-list');
    const card=document.createElement(provider?'div':'article');
    card.innerHTML=formHtml;
    this.cards.set(id,card);
    if(provider){
      let group=this.groups.get(provider);
      if(!group){
        const article=document.createElement('article');
        const keys=document.createElement('div');
        keys.className='q-keys';
        keys.setAttribute('role','group');
        keys.setAttribute('aria-label',provider+' · kľúče');
        const title=document.createElement('h3');
        title.textContent=provider;
        keys.append(title);
        article.append(keys);
        list.append(article);
        group={article,keys,panels:new Map()};
        this.groups.set(provider,group);
      }
      const button=document.createElement('button');
      button.type='button';
      button.textContent=account;
      button.title=name;
      card.hidden=group.panels.size>0;
      card.setAttribute('aria-label',name);
      card.setAttribute('role','group');
      button.setAttribute('aria-pressed',String(!card.hidden));
      button.onclick=()=>{
        for(const [key,panel] of group.panels){
          panel.hidden=key!==button;
          key.setAttribute('aria-pressed',String(key===button));
        }
      };
      group.panels.set(button,card);
      group.keys.append(button);
      group.article.append(card);
    }else list.append(card);
    const form=card.querySelector('form'), msg=form.querySelector('[role=status]');
    const request=async save=>{
      clearTimeout(card.delay);
      const config=fields(form), signal=this.controller.signal;
      const serial=card.serial=Symbol();
      card.saving=save;
      if(save)Array.from(form.elements).forEach(el=>el.disabled=true);
      try{
        const data=await BlinqAuth.adminQuotas(signal,id,{config,version:card.version},save);
        if(signal.aborted||card.serial!==serial)return;
        preview(card,data.period,config.kind);
        this.tick();
        if(save){
          this.generation=Symbol();
          card.version=data.version;
          card.dirty=false;
          msg.textContent='Uložené';
          this.refresh();
        }
      }catch(error){
        if(!signal.aborted && card.serial===serial)msg.textContent=error.status===409?'Nastavenie sa zmenilo inde. Znova otvorte záložku.':error.status===400?'Skontrolujte čas, deň a názov pásma.':'Požiadavka zlyhala.';
      }finally{
        if(save){card.saving=false;Array.from(form.elements).forEach(el=>el.disabled=false);fields(form);}
      }
    };
    form.oninput=()=>{
      card.dirty=true;
      card.serial=null;
      msg.textContent='';
      clearTimeout(card.delay);
      const config=fields(form);
      preview(card,null,config.kind);
      if(form.checkValidity())card.delay=setTimeout(()=>request(false),350);
    };
    form.onsubmit=e=>{e.preventDefault();request(true);};
    return card;
  }
}
customElements.define('blinq-quotas',QuotaPanel);
