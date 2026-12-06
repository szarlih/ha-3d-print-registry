class PrintRegistryCard extends HTMLElement {
  setConfig(config) {
    this.config = config; this.page = 0;
    if (!this.shadowRoot) this.attachShadow({mode:'open'});
    this.render(); if(this._hass) this.refresh();
  }
  set hass(hass) { this._hass = hass; if (!this.rows && !this.loading) this.refresh(); }
  connectedCallback() { if (!this.timer) this.timer=setInterval(()=>this.refresh(),15000); }
  disconnectedCallback() { clearInterval(this.timer); this.timer=null; }
  getCardSize(){return 6;}
  getGridOptions(){return {columns:12,rows:'auto',min_columns:6};}
  async refresh(){
    if(!this._hass||!this.config||this.loading)return;
    this.loading=true;
    try{
      const data=await this._hass.callWS({type:'print_registry/jobs'});
      this.printers=data;this.rows=data.filter(p=>!this.config.printer||p.name===this.config.printer).flatMap(p=>p.jobs.map(j=>({...j,printer:p.name,printer_offline:p.online===false})));
      this.error='';
    }catch(e){this.error=String(e.message||e);}
    finally{this.loading=false;this.draw();}
  }
  render(){
    if(!this.shadowRoot)return;
    this.shadowRoot.innerHTML=`<ha-card><style>
      :host{display:block;min-width:0} .wrap{padding:14px;min-width:0} h2{margin:0 0 12px;font-size:19px}
      .controls,.pager{display:flex;align-items:center;gap:8px;flex-wrap:wrap} .controls input{flex:1;min-width:100px;max-width:320px}
      input,select,button{box-sizing:border-box;padding:8px;color:var(--primary-text-color);background:var(--secondary-background-color);border:1px solid var(--divider-color);border-radius:6px} button{cursor:pointer} button:disabled{opacity:.4;cursor:default}
      .scroll{overflow-x:auto;max-width:100%;margin-top:8px} table{width:100%;min-width:790px;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums} td,th{padding:10px 7px;text-align:left;border-bottom:1px solid var(--divider-color);vertical-align:middle} th{white-space:nowrap;font-size:12px} td.num{text-align:right;white-space:nowrap} td.name{min-width:210px;max-width:360px;overflow-wrap:anywhere} td.material{min-width:125px} small,.muted{color:var(--secondary-text-color);font-size:11px} .dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;border:1px solid #8885} .material-line{line-height:1.55} .pager{justify-content:space-between;margin-top:12px} .success{color:var(--success-color,#4caf50)} .fail{color:var(--error-color,#ef4444)} .active{color:var(--info-color,#2196f3)} .error{color:var(--error-color,#ef4444)} .status{white-space:nowrap} .summary{margin-top:10px;font-size:12px;color:var(--secondary-text-color)}
      </style><div class="wrap"><h2>Rejestr wydruków</h2><div class="controls"><input placeholder="Szukaj wydruku lub filamentu"><select aria-label="Status"><option value="">Wszystkie</option><option value="completed">Ukończone</option><option value="in_progress">W toku</option><option value="other">Pozostałe</option></select><button class="csv">CSV</button></div><div class="summary"></div><small>Energia szacunkowa · — brak danych · * koszt częściowy lub szacunkowy.</small><div class="scroll"><table><thead><tr><th>Wydruk</th><th>Filament</th><th>Czas</th><th>kWh</th><th>Materiał (zł)</th><th>Energia (zł)</th><th>Razem (zł)</th><th>Status</th></tr></thead><tbody></tbody></table></div><div class="pager"><button class="prev">‹ Poprzednia</button><small class="page"></small><button class="next">Następna ›</button></div><small class="error"></small></div></ha-card>`;
    const root=this.shadowRoot;
    root.querySelector('input').oninput=root.querySelector('select').onchange=()=>{this.page=0;this.draw();};
    root.querySelector('.prev').onclick=()=>{this.page--;this.draw();};root.querySelector('.next').onclick=()=>{this.page++;this.draw();};root.querySelector('.csv').onclick=()=>this.csv();this.draw();
  }
  filtered(){
    const q=(this.shadowRoot.querySelector('input')?.value||'').toLocaleLowerCase('pl'),f=this.shadowRoot.querySelector('select')?.value||'';
    const active=j=>['in_progress','printing','paused'].includes(j.status);
    return (this.rows||[]).filter(j=>[j.filename,...(j.materials||[]).map(m=>m.name||'')].join(' ').toLocaleLowerCase('pl').includes(q)&&(!f||(f==='other'?!active(j)&&j.status!=='completed':f==='in_progress'?active(j):j.status===f)));
  }
  draw(){
    const active=j=>['in_progress','printing','paused'].includes(j.status);
    const root=this.shadowRoot,body=root?.querySelector('tbody');if(!body)return;
    body.replaceChildren();root.querySelector('.error').textContent=this.error||'';
    const all=this.filtered(),limit=Math.max(1,Number(this.config.limit)||100),rows=all.slice(0,limit),size=Math.max(1,Math.min(100,Number(this.config.page_size)||20)),pages=Math.max(1,Math.ceil(rows.length/size));
    this.page=Math.max(0,Math.min(this.page||0,pages-1));
    const fmt=(v,n=2)=>v==null||!Number.isFinite(Number(v))?'—':Number(v).toLocaleString('pl-PL',{minimumFractionDigits:n,maximumFractionDigits:n});
    const partial=j=>{const values=[j.material_cost,j.energy_cost].filter(v=>v!=null&&Number.isFinite(Number(v)));return values.length?values.reduce((s,v)=>s+Number(v),0):null;};
    const seconds=v=>{if(v==null||!Number.isFinite(Number(v))||v<=0)return '—';const m=Math.round(v/60);return m<60?Math.max(1,m)+' min':Math.floor(m/60)+' h '+(m%60)+' min';};
    const known=all.map(partial).filter(v=>v!=null),full=all.filter(j=>j.total_cost!=null).length;
    root.querySelector('.summary').textContent=(this.rows?all.length+' wydruków':'Wczytywanie…')+' · Znane koszty: '+(known.length?fmt(known.reduce((a,b)=>a+b,0))+' zł':'—')+' · Pełne rozliczenie: '+full+'/'+all.length;
    for(const j of rows.slice(this.page*size,(this.page+1)*size)){
      const tr=document.createElement('tr');const cell=(s,cls='')=>{const td=document.createElement('td');td.className=cls;td.textContent=s;tr.append(td);return td;};
      const name=cell(String(j.filename||'').replace(/\.gcode(\.3mf)?$/,''),'name');const date=document.createElement('small');date.textContent=(j.start_time?new Date(j.start_time*1000).toLocaleString('pl-PL'):'—')+' · #'+j.id;name.append(document.createElement('br'),date);
      const m=cell('','material');for(const x of (j.materials||[])){const line=document.createElement('div'),dot=document.createElement('span');line.className='material-line';dot.className='dot';dot.style.background=/^#?[a-f0-9]{6}$/i.test(x.color||'')?'#'+x.color.replace(/^#/,''):'#888';line.append(dot,document.createTextNode((x.name||'Szpula')+' #'+x.id+(x.grams!=null&&j.materials.length>1?' · '+fmt(x.grams,1)+' g':x.planned_grams!=null?' · plan '+fmt(x.planned_grams,1)+' g':'')));m.append(line);}
      const mass=document.createElement('small');mass.textContent=j.grams!=null?fmt(j.grams,1)+' g':j.planned_grams!=null?'Plan: '+fmt(j.planned_grams,1)+' g':'— g';m.append(mass);if(j.material_source){const src=document.createElement('small');src.textContent=({plan_estimate:'Szacunek z 3MF',spool_snapshot:'Roznica stanow Spoolmana (szacunek)',spool_history:'Historia Spoolmana',manual_allocation:'Korekta reczna',moonraker_length:'Licznik drukarki'})[j.material_source]||j.material_source;m.append(document.createElement('br'),src);}
      if(j.inventory_sync){const sync=document.createElement('small');sync.textContent=j.inventory_sync.state==='confirmed'?'Spoolman: ostatnia korekta potwierdzona':'Spoolman: niepotwierdzona korekta — sprawdz stan magazynu';m.append(document.createElement('br'),sync);}
      if(j.active_spool){const a=document.createElement('small');a.textContent='Aktywna: '+(j.active_spool.name||'')+' #'+j.active_spool.id;m.append(document.createElement('br'),a);}
      if(this.printers.find(p=>p.name===j.printer)?.permissions?.includes("history")){const b=document.createElement('button');b.textContent=j.manual_allocation?'Korekta gramatury':j.corrected_spool?'Korekta #'+j.corrected_spool:'Koryguj';b.style.marginTop='5px';b.onclick=async()=>{const p=this.printers.find(p=>p.name===j.printer);const ids=p.spools.map(s=>s.id+': '+s.name).join('\n');if(!active(j)){const initial=Object.entries(j.manual_allocation||Object.fromEntries((j.materials||[]).filter(x=>x.grams!=null).map(x=>[x.id,Number(Number(x.grams).toFixed(3))]))).map(([id,g])=>id+':'+g).join(', ');const raw=window.prompt('Gramatura per szpula, np. 1:12.28, 4:130.48. Wpisz 0 aby usunac korekte. W kolejnym kroku wybierzesz, czy zmienic stan Spoolmana.\n'+ids,initial);if(raw===null)return;const grams={};if(raw.trim()!=='0'){for(const part of raw.split(',')){const match=part.trim().match(/^(\d+)\s*:\s*(\d+(?:\.\d+)?)$/);if(!match||Object.hasOwn(grams,match[1])){alert('Nieprawidlowy format');return;}grams[match[1]]=Number(match[2]);}if(!Object.values(grams).some(g=>g>0))return;}let booked;if(p.permissions?.includes('inventory')&&Object.keys(grams).length&&confirm('Zaktualizowac rowniez magazyn Spoolmana? Wybierz OK tylko jesli znasz faktycznie rozliczone zuzycie tego wydruku. Anuluj = tylko historia.')){const old=window.prompt('Podaj gramature FAKTYCZNIE juz odjeta w Spoolmanie dla tego wydruku (np. 1:30, 4:12). 0 = nic nie odjeto. Nie wpisuj szacunku z historii.',j.inventory_sync?.state==='confirmed'?(Object.entries(j.inventory_sync.target).map(([id,g])=>id+':'+g).join(', ')||'0'):'');if(old===null)return;booked={};if(!old.trim())return;if(old.trim()!=='0'){for(const part of old.split(',')){const match=part.trim().match(/^(\d+)\s*:\s*(\d+(?:\.\d+)?)$/);if(!match||Object.hasOwn(booked,match[1])){alert('Nieprawidlowy format');return;}booked[match[1]]=Number(match[2]);}}const delta=Array.from(new Set([...Object.keys(booked),...Object.keys(grams)])).map(id=>'#'+id+': '+((grams[id]||0)-(booked[id]||0)).toFixed(3)+' g zuzycia').join('\n');if(!confirm('Potwierdz zmiany zuzycia w Spoolmanie:\n'+delta+'\nDrukarka musi byc bezczynna.'))return;}try{await this._hass.callWS({type:'print_registry/allocate',printer:j.printer,job:j.id,grams,...(booked!==undefined?{booked}:{})});await this.refresh();}catch(e){this.error=String(e.message||e);this.draw();}return;}return;};b.disabled=active(j);m.append(document.createElement('br'),b);}

      cell(seconds(j.total_duration??j.print_duration),'num');cell(fmt(j.energy_kwh,3),'num');cell(fmt(j.material_cost)+(j.material_cost!=null&&j.price_estimated?'*':''),'num');cell(fmt(j.energy_cost)+(j.energy_cost!=null&&j.tariff_estimated?'*':''),'num');
      const total=j.total_cost??partial(j);const totalCell=cell(fmt(total)+(total!=null&&(j.total_cost==null||j.price_estimated||j.tariff_estimated)?'*':''),'num');if(total!=null&&j.total_cost==null)totalCell.title='Tylko znane składniki kosztu';
      const statuses={completed:'✓ Ukończony',in_progress:'● W toku',printing:'● W toku',paused:'Ⅱ Pauza',cancelled:'× Anulowany',error:'× Błąd',klippy_shutdown:'× Błąd Klippera',klippy_disconnect:'× Rozłączony',server_exit:'× Restart'};
      cell(j.printer_offline&&['in_progress','printing','paused'].includes(j.status)?'Offline · ostatni stan: '+statuses[j.status]:statuses[j.status]||j.status,'status '+(j.status==='completed'?'success':['in_progress','printing','paused'].includes(j.status)?'active':'fail'));if(j.pause_stats){const st=j.pause_stats;const details=document.createElement('details');const sum=document.createElement('summary');sum.textContent='Pauzy: '+st.pauses;details.append(sum);const text=document.createElement('small');text.textContent='Auto: '+st.automatic+' · Ręczne z karty: '+st.manual+' · Nieustalone: '+st.unattributed+' · Próby: '+st.attempts+' · Blokady: '+st.blocked+' · Czas pauz: '+st.pause_seconds+' s (z dostępnego logu)';details.append(text);tr.lastElementChild.append(details);}body.append(tr);
    }
    if(!rows.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=8;td.textContent=this.rows?'Brak pasujących wydruków.':'Wczytywanie historii…';tr.append(td);if(j.pause_stats){const st=j.pause_stats;const details=document.createElement('details');const sum=document.createElement('summary');sum.textContent='Pauzy: '+st.pauses;details.append(sum);const text=document.createElement('small');text.textContent='Auto: '+st.automatic+' · Ręczne z karty: '+st.manual+' · Nieustalone: '+st.unattributed+' · Próby: '+st.attempts+' · Blokady: '+st.blocked+' · Czas pauz: '+st.pause_seconds+' s (z dostępnego logu)';details.append(text);tr.lastElementChild.append(details);}body.append(tr);}
    root.querySelector('.page').textContent=(this.page+1)+' / '+pages+' · '+rows.length+' z '+all.length;
    root.querySelector('.prev').disabled=this.page<=0;root.querySelector('.next').disabled=this.page>=pages-1;
  }
  csv(){
    const keys=['id','filename','status','start_time','end_time','total_duration','length_mm','grams','planned_grams','energy_kwh','material_cost','energy_cost','total_cost','material_source','energy_source','tariff','tariff_estimated','price_estimated'];
    const esc=v=>{let s=String(v??'');if(/^[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"';};
    const data='\ufeff'+[[...keys,'spools'].join(';'),...this.filtered().map(j=>[...keys.map(k=>esc(j[k])),esc((j.materials||[]).map(m=>m.id+': '+(m.name||'')).join(', '))].join(';'))].join('\n');
    const url=URL.createObjectURL(new Blob([data],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='print-registry.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
}
if(!customElements.get('print-registry-card'))customElements.define('print-registry-card',PrintRegistryCard);
