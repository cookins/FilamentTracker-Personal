'use strict';
const $ = (id) => document.getElementById(id);
const state = { data: null, sha: '', page: 'dashboard', pending: null, roll: null, rollMode: '', print: null };
const table = (data, name) => data.tables[name];
const round = (n) => Math.round(Number(n) * 100) / 100;
const grams = (n) => `${round(n).toLocaleString()} g`;
const today = () => {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
};
function uniqueId(rows) { return rows.reduce((max, r) => Math.max(max, Number(r.id)), 0) + 1; }
function el(tag, className = '', value = '') { const node = document.createElement(tag); node.className = className; node.textContent = value; return node; }
function message(text) { $('message').textContent = text || ''; }
function currentRoll(data, fid) { return table(data, 'rolls').filter(r => r.filament_id === fid).sort((a,b) => b.opened_at.localeCompare(a.opened_at) || b.id - a.id)[0]; }
function printed(data, fid, since = '') {
  const dates = new Map(table(data, 'prints').map(p => [p.id, p.date]));
  return table(data, 'print_items').filter(i => i.filament_id === fid && (dates.get(i.print_id) || '') >= since)
    .reduce((sum, i) => sum + Number(i.grams), 0);
}
function inventory(data = state.data) {
  return table(data, 'filaments').filter(f => !f.archived).map(f => {
    const roll = currentRoll(data, f.id);
    const spares = table(data, 'spares').filter(s => s.filament_id === f.id);
    const remaining = roll ? Math.max(0, Number(roll.weight) + Number(roll.adjust) - printed(data, f.id, roll.opened_at)) : 0;
    return { f, roll, spares, remaining, pct: roll ? 100 * remaining / Math.max(1, Number(roll.weight)) : 0 };
  }).sort((a,b) => a.f.material.localeCompare(b.f.material) || a.f.name.localeCompare(b.f.name));
}
function printRows(data = state.data) {
  const fils = new Map(table(data, 'filaments').map(f => [f.id, f]));
  return table(data, 'prints').map(p => {
    const items = table(data, 'print_items').filter(i => i.print_id === p.id).map(i => ({ ...i, filament: fils.get(i.filament_id) }));
    return { p, items, total: items.reduce((v,i) => v + Number(i.grams), 0) };
  }).sort((a,b) => b.p.date.localeCompare(a.p.date) || b.p.id - a.p.id);
}
function card(title, sub) {
  const box = el('article','card');
  box.append(el('h2','',title));
  if (sub) box.append(el('p','muted',sub));
  return box;
}
function makeButton(text, callback) { const b = el('button','',text); b.type='button'; b.onclick=callback; return b; }
function renderDashboard() {
  const area = $('dashboard'); area.replaceChildren();
  const inv = inventory(), prints = printRows(), month = today().slice(0,7);
  const available = inv.reduce((s,x) => s + x.remaining + x.spares.reduce((a,y)=>a+Number(y.weight),0),0);
  const kpis = el('div','kpis');
  for (const [label, value] of [['Available',grams(available)],['Spare spools',String(inv.reduce((s,x)=>s+x.spares.length,0))],
    ['This month',grams(prints.filter(x=>x.p.date.startsWith(month)).reduce((s,x)=>s+x.total,0))],
    ['Low spools',String(inv.filter(x=>x.roll && x.pct < 15).length)]]) {
    const box=el('div','card'); box.append(el('span','',label),el('b','',value)); kpis.append(box);
  }
  area.append(kpis,el('h2','section-head','Needs attention'));
  const low=inv.filter(x=>x.roll && x.pct<15);
  if(!low.length) area.append(el('p','muted','No low spools.'));
  for(const x of low) area.append(card(x.f.name,`${grams(x.remaining)} left · ${x.spares.length} spare`));
  area.append(el('h2','section-head','Recent prints'));
  for(const x of prints.slice(0,7)) area.append(card(x.p.project,`${x.p.date} · ${grams(x.total)}`));
}
function renderInventory() {
  const area=$('inventoryList'); area.replaceChildren();
  const q=$('inventorySearch').value.trim().toLowerCase();
  for(const x of inventory().filter(x=>`${x.f.name} ${x.f.material} ${x.f.brand} ${x.f.color}`.toLowerCase().includes(q))) {
    const box=card(x.f.name,`${x.f.material} · ${x.roll?.brand || x.f.brand || 'No brand'} · ${x.f.color || 'No colour'}`);
    const line=el('div','row'); line.append(el('b','',x.roll?`${grams(x.remaining)} left`:'Sealed'),
      el('small','',`${x.spares.length} spare spool${x.spares.length===1?'':'s'}`)); box.append(line);
    if(x.roll){ const meter=el('div',`meter${x.pct<15?' warn':''}`); const fill=el('i'); fill.style.width=`${Math.max(0,Math.min(100,x.pct))}%`; meter.append(fill); box.append(meter); }
    const buttons=el('div','buttons');
    buttons.append(makeButton('+ Spare',()=>changeSpare(x.f,1)));
    if(x.spares.length) buttons.append(makeButton('− Spare',()=>changeSpare(x.f,-1)));
    if(x.spares.length) buttons.append(makeButton('Open spare',()=>openRoll(x,'open')));
    if(x.roll) buttons.append(makeButton('Correct remaining',()=>openRoll(x,'adjust')));
    box.append(buttons); area.append(box);
  }
}
function renderHistory() {
  const area=$('historyList'); area.replaceChildren();
  const q=$('historySearch').value.trim().toLowerCase();
  for(const x of printRows().filter(x=>`${x.p.project} ${x.p.notes}`.toLowerCase().includes(q))) {
    const box=card(x.p.project,`${x.p.date} · ${grams(x.total)}${x.p.failed?' · failed':''}`);
    if(x.p.group_id) box.append(el('small','',`Group #${x.p.group_id}`));
    for(const i of x.items) box.append(el('div','print-line',`${i.filament?.name || 'Unknown spool'} · ${grams(i.grams)}`));
    if(x.p.notes) box.append(el('p','muted',x.p.notes));
    const buttons=el('div','buttons');
    buttons.append(makeButton('Edit',()=>openPrint(x)));
    buttons.append(makeButton('Delete',()=>{
      if(!confirm(`Delete ${x.p.project}?`))return;
      save(data=>{data.tables.print_items=data.tables.print_items.filter(i=>i.print_id!==x.p.id);
        data.tables.prints=data.tables.prints.filter(p=>p.id!==x.p.id);});
    })); box.append(buttons); area.append(box);
  }
}
function renderStatistics() {
  const area=$('statistics');area.replaceChildren(); const prints=printRows();
  const total=prints.reduce((s,x)=>s+x.total,0),failed=prints.filter(x=>x.p.failed).reduce((s,x)=>s+x.total,0);
  const k=el('div','kpis');
  for(const [label,value] of [['Printed',grams(total)],['Prints',String(prints.length)],['Failed material',grams(failed)],['Filaments',String(inventory().length)]]){
    const box=el('div','card');box.append(el('span','',label),el('b','',value));k.append(box);
  } area.append(k);
  const monthly=new Map();for(const x of prints)monthly.set(x.p.date.slice(0,7),(monthly.get(x.p.date.slice(0,7))||0)+x.total);
  area.append(el('h2','section-head','Usage per month'));
  const max=Math.max(1,...monthly.values());
  for(const [month,g] of [...monthly].sort((a,b)=>b[0].localeCompare(a[0]))) {
    const box=card(month,grams(g)),bar=el('div','bar'),fill=el('i');fill.style.width=`${g/max*100}%`;bar.append(fill);box.append(bar);area.append(box);
  }
  const byMat=new Map(),byFil=new Map();
  for(const x of prints)for(const i of x.items){const mat=i.filament?.material||'?';byMat.set(mat,(byMat.get(mat)||0)+Number(i.grams));
    const name=i.filament?.name||'?';byFil.set(name,(byFil.get(name)||0)+Number(i.grams));}
  for(const [title,values] of [['By material',byMat],['By filament',byFil]]){
    area.append(el('h2','section-head',title));
    for(const [name,g] of [...values].sort((a,b)=>b[1]-a[1])) area.append(card(name,grams(g)));
  }
}
function render() { if(!state.data)return;renderDashboard();renderInventory();renderHistory();renderStatistics(); }
function page(name){state.page=name;document.querySelectorAll('.page').forEach(x=>x.hidden=x.id!==name);
  document.querySelectorAll('#tabs button').forEach(x=>x.classList.toggle('active',x.dataset.page===name));}
function save(change){
  if(state.pending){message('Save already in progress');return;}
  const draft=JSON.parse(JSON.stringify(state.data));
  try{change(draft);}catch(e){message(e.message);return;}
  state.pending=draft;message('Saving to GitHub…');Tracker.save(JSON.stringify(draft),state.sha);
}
function changeSpare(f,delta){save(data=>{
  const rows=table(data,'spares');
  if(delta>0){const roll=currentRoll(data,f.id),source=rows.find(s=>s.filament_id===f.id);
    rows.push({id:uniqueId(rows),filament_id:f.id,brand:roll?.brand||source?.brand||f.brand||'',
      weight:roll?.weight||source?.weight||1000,added_at:today(),spool_type:roll?.spool_type||source?.spool_type||'plastic',price:0});}
  else{const idx=rows.findLastIndex(s=>s.filament_id===f.id);if(idx<0)throw Error('No spare');rows.splice(idx,1);}
});}
function openRoll(x,mode){state.roll=x.f.id;state.rollMode=mode;
  $('rollTitle').textContent=mode==='open'?'Open spare spool':'Correct remaining';
  $('rollDescription').textContent=x.f.name;
  $('remainingField').hidden=mode==='open';
  $('rollForm').elements.remaining.value=round(x.remaining);
  $('rollDialog').showModal();}
function addItemRow(fid='',gramsValue=''){
  const row=el('div','item-row'),select=el('select'),weight=el('input');weight.type='number';weight.min='0.01';weight.step='0.01';weight.placeholder='g';weight.value=gramsValue;
  for(const f of table(state.data,'filaments')){const option=el('option','',f.name);option.value=f.id;select.append(option);}if(fid)select.value=fid;
  row.append(select,weight,makeButton('×',()=>row.remove()));$('printItems').append(row);}
function openPrint(x){state.print=x?.p.id||null;const form=$('printForm');form.reset();
  $('printTitle').textContent=x?'Edit print':'New print';form.elements.project.value=x?.p.project||'';
  form.elements.date.value=x?.p.date||today();form.elements.notes.value=x?.p.notes||'';
  form.elements.failed.checked=!!x?.p.failed;$('printItems').replaceChildren();
  for(const i of x?.items||[])addItemRow(i.filament_id,i.grams);
  if(!x)addItemRow();$('printDialog').showModal();}
function trackerReply(text){
  const r=JSON.parse(text);
  if(r.kind==='error'){state.pending=null;message(r.error||'GitHub request failed');return;}
  if(r.kind==='configured'){config.ready=true;config.repo=$('repo').value.trim();config.branch=$('branch').value.trim();
    $('setup').hidden=true;$('tabs').hidden=false;$('token').value='';Tracker.fetch();return;}
  if(r.kind==='loaded'){
    if(r.snapshot?.schema!==1||!r.snapshot.tables){message('Unsupported snapshot');return;}
    state.data=r.snapshot;state.sha=r.sha;state.pending=null;render();message('Synced with GitHub');return;
  }
  if(r.kind==='saved'){
    state.data=state.pending;state.sha=r.sha;state.pending=null;render();
    for(const dialog of document.querySelectorAll('dialog[open]'))dialog.close();message('Saved to GitHub');
  }
}
window.trackerReply=trackerReply;
document.querySelectorAll('#tabs button').forEach(b=>b.onclick=()=>page(b.dataset.page));page('dashboard');
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=() => $(b.dataset.close).close());
$('refresh').onclick=()=>{if(!state.pending){message('Refreshing…');Tracker.fetch();}};
$('connection').onclick=()=>{$('setup').hidden=!$('setup').hidden;};
$('inventorySearch').oninput=renderInventory;$('historySearch').oninput=renderHistory;
$('addFilament').onclick=()=>$('spoolDialog').showModal();
$('spoolForm').onsubmit=(event)=>{event.preventDefault();const f=event.target.elements;
  const name=f.name.value.trim(),material=f.material.value.trim(),brand=f.brand.value.trim(),weight=Number(f.weight.value);
  save(data=>{
    if(table(data,'filaments').some(x=>x.name.toLowerCase()===name.toLowerCase()))throw Error('Name already exists');
    if(!name||!material||!(weight>0))throw Error('Enter name, material and weight');
    const rows=table(data,'filaments'),id=uniqueId(rows);
    rows.push({id,name,material,color:f.color.value.trim(),hex:'#8a8f96',brand,stock:0,archived:0,notes:'',created_at:today()});
    const spares=table(data,'spares');spares.push({id:uniqueId(spares),filament_id:id,brand,weight,added_at:today(),spool_type:'plastic',price:0});
  });};
$('rollForm').onsubmit=(event)=>{event.preventDefault();const id=state.roll,mode=state.rollMode,remaining=Number(event.target.elements.remaining.value);
  save(data=>{const rows=table(data,'rolls'),roll=currentRoll(data,id);
    if(mode==='adjust'){
      if(!roll||!Number.isFinite(remaining)||remaining<0)throw Error('Invalid remaining weight');
      roll.adjust=round(remaining-Number(roll.weight)+printed(data,id,roll.opened_at));roll.adjusted_at=today();
    }else{
      const spares=table(data,'spares'),idx=spares.findIndex(s=>s.filament_id===id);
      if(idx<0)throw Error('No spare to open');const spare=spares.splice(idx,1)[0];
      rows.push({id:uniqueId(rows),filament_id:id,opened_at:today(),weight:spare.weight,adjust:0,
        brand:spare.brand,note:'',adjusted_at:'',dried_at:today(),tare:0,price:spare.price,spool_type:spare.spool_type});
    }
  });};
$('addPrint').onclick=()=>openPrint(null);$('moreItem').onclick=()=>addItemRow();
$('printForm').onsubmit=(event)=>{event.preventDefault();const f=event.target.elements;
  const items=[...$('printItems').children].map(row=>({filament_id:Number(row.querySelector('select').value),grams:Number(row.querySelector('input').value)}));
  const project=f.project.value.trim(),date=f.date.value,notes=f.notes.value.trim(),failed=Number(f.failed.checked),id=state.print;
  save(data=>{
    if(!project||!date||!items.length||items.some(i=>!(i.grams>0)||!i.filament_id))throw Error('Enter project and grams for every filament');
    const prints=table(data,'prints'),parts=table(data,'print_items');
    let pid=id;
    if(id){const p=prints.find(x=>x.id===id);if(!p)throw Error('Print no longer exists');Object.assign(p,{date,project,notes,failed});
      data.tables.print_items=parts.filter(x=>x.print_id!==id);
    }else{const p={id:uniqueId(prints),date,project,notes,created_at:new Date().toISOString(),failed,url:'',group_id:null};
      prints.push(p);pid=p.id;}
    for(const item of items)data.tables.print_items.push({id:uniqueId(data.tables.print_items),print_id:pid,
      filament_id:item.filament_id,grams:round(item.grams)});
  });};
$('connect').onclick=()=>{const repo=$('repo').value.trim(),branch=$('branch').value.trim(),token=$('token').value.trim();
  message('Connecting…');Tracker.configure(repo,branch,token);};
const config=JSON.parse(Tracker.config());
$('repo').value=config.repo||'';$('branch').value=config.branch||'filament-tracker-data';
$('setup').hidden=!!config.ready;$('tabs').hidden=!config.ready;
if(config.ready)Tracker.fetch();
setInterval(()=>{if(config.ready&&!state.pending)Tracker.fetch();},3600000);
