const $ = s => document.querySelector(s);
const COLORS = ['#c2410c','#1d4e89','#3f6b3a','#8a5a00','#7a2e5e','#0f6e6e','#6b4f2a','#a23b3b','#4b5563'];
const api = async (url, opt) => { const r = await fetch(url, opt); if (!r.ok) throw new Error((await r.json().catch(()=>({}))).detail || `HTTP ${r.status} ${r.statusText||''}`.trim()); return r.json(); };
const named = async (name, pr) => { try { return await pr; } catch (e) { throw new Error(`${name}: ${e.message || e}`); } };  // labels which call failed
const J = (m, body) => ({method: m, headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)});

let P = null, cur = -1, selBox = -1, activeCls = 0, saveT = null, tool = 'select';
let img = new Image(), scale = 1, offX = 0, offY = 0, drag = null;

/* undo: per-image box snapshots for Ctrl+Z (boxes only; capped so it can't grow unbounded). */
let undo = [];
function pushUndo(id, boxes){ undo.push({id, boxes}); if (undo.length > 50) undo.shift(); }
function snap(){ const im = IM(); if (!im) return; pushUndo(im.id, JSON.parse(JSON.stringify(im.boxes))); }
function doUndo(){ const u = undo.pop(); if (!u || !P) return; const i = P.images.findIndex(x => x.id === u.id); if (i < 0) return;
  cur = i; P.images[cur].boxes = u.boxes; selBox = Math.min(selBox, P.images[cur].boxes.length - 1);
  queueSave(); renderList(); renderClasses(); renderRight(); draw(); }

/* effort telemetry: time + interaction counts per image, for the "measure the AI" readout.
   shortcut: sec counts wall-clock while the image is open, idle included -- fine for a class MVP,
   not a controlled user study. Upgrade to activity-gated timing if you run a real study. */
let tTick = 0;
const S = () => { const im = IM(); if (!im) return {}; const s = im.stats = im.stats || {};
  for (const k of ['sec','draws','edits','dels','ai']) if (typeof s[k] !== 'number' || s[k] !== s[k]) s[k] = 0;  // {} from the DB is truthy; ensure numbers so sec never goes NaN
  return s; };
function bumpTime(){ const im = IM(); if (!im || !tTick) return; S().sec += (performance.now() - tTick) / 1000; tTick = performance.now(); }
const cv = $('#cv'), ctx = cv.getContext('2d');

/* ---------- navigation ---------- */
function show(v){ for (const id of ['home','label','dataset','export']) $('#view-'+id).hidden = id !== v;
  $('#tabs').hidden = v === 'home'; document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === v));
  if (v === 'label') { requestAnimationFrame(fit); startAIPoll(); } else stopAIPoll();
  if (v==='dataset') renderDataset(); if (v==='export') renderExport(); }
$('#home').onclick = e => { e.preventDefault(); P = null; $('#crumb').textContent=''; loadHome(); };
$('#tabs').onclick = e => { if (e.target.dataset.tab) show(e.target.dataset.tab); };

/* ---------- home ---------- */
async function loadHome(){
  show('home');
  const ps = await api('/api/projects');
  $('#plist').innerHTML = '<tr><th>Project</th><th>Images</th><th>Labelled</th><th></th></tr>' + (ps.map(p =>
    `<tr><td><a href="#" data-id="${p.id}">${esc(p.name)}</a></td><td class="mono">${p.images}</td>
     <td><span class="bar6"><i style="width:${p.images?100*p.done/p.images:0}%"></i></span><span class="mono">${p.done}/${p.images}</span></td>
     <td><button class="x" data-del="${p.id}" title="Delete project">✕</button></td></tr>`).join('') || '<tr><td colspan="4" class="mono">No projects yet.</td></tr>');
}
$('#plist').onclick = async e => {
  if (e.target.dataset.id) { e.preventDefault(); openProject(e.target.dataset.id); }
  if (e.target.dataset.del && confirm('Delete this project and its images?')) { await api('/api/projects/'+e.target.dataset.del, {method:'DELETE'}); loadHome(); }
};
$('#newp').onsubmit = async e => { e.preventDefault(); const n = $('#newname').value; if(!n.trim()) return;
  const r = await api('/api/projects', J('POST',{name:n})); $('#newname').value=''; openProject(r.id); };

async function openProject(id){
  P = await api('/api/projects/'+id); $('#crumb').textContent = P.name;
  cur = P.images.length ? 0 : -1; selBox = -1; activeCls = 0; show('label'); renderAll();
  try { if (!localStorage.getItem('tour_done')) setTimeout(startTour, 700); } catch {}
}

/* ---------- uploads ---------- */
$('#file').onchange = async e => {
  const fd = new FormData(); [...e.target.files].forEach(f => fd.append('files', f));
  if (!e.target.files.length) return;
  await api(`/api/projects/${P.id}/images`, {method:'POST', body: fd}); e.target.value = '';
  const first = P.images.length; P = await api('/api/projects/'+P.id); if (cur < 0 && P.images.length) cur = first; renderAll();
};

/* ---------- rendering ---------- */
const colorOf = c => COLORS[c % COLORS.length];
const IM = () => P && P.images[cur];
function renderAll(){ renderList(); renderClasses(); renderRight(); loadImage(); }
function renderList(){
  const f = $('#filter').value;
  $('#ilist').innerHTML = P.images.map((im,i) => ({im,i})).filter(({im}) => f==='all' || (f==='done') === im.done)
    .map(({im,i}) => `<li data-i="${i}" class="${i===cur?'on':''}"><img loading="lazy" src="/api/images/${im.id}/file"><span class="n">${esc(im.filename)}</span><span class="cnt">${im.boxes.length||''}</span><span class="tick">${im.done?'✓':''}</span></li>`).join('');
}
$('#ilist').onclick = e => { const li = e.target.closest('li'); if (li) go(+li.dataset.i); };
$('#filter').onchange = renderList;
function renderClasses(){
  const counts = {}; P.images.forEach(i => { i.boxes.forEach(b => counts[b.cls] = (counts[b.cls]||0)+1); (i.polys||[]).forEach(pg => counts[pg.cls] = (counts[pg.cls]||0)+1); });
  $('#classes').innerHTML = P.classes.map((c,i) => `<li data-i="${i}" class="${i===activeCls?'on':''}"><span class="key">${i<9?i+1:''}</span><span class="sw" style="background:${colorOf(i)}"></span><span class="cn">${esc(c)}</span><span class="ct">${counts[i]||0}</span></li>`).join('') || '<li class="mono">Add a class to begin.</li>';
  $('#imglabel').innerHTML = '<option value="">— none —</option>' + P.classes.map(c => `<option>${esc(c)}</option>`).join('');
}
$('#classes').onclick = e => { const li = e.target.closest('li[data-i]'); if(!li) return; activeCls = +li.dataset.i;
  const im = IM(); if (im && selBox>=0) { snap(); im.boxes[selBox].cls = activeCls; queueSave(); } renderClasses(); renderRight(); draw(); };
$('#addc').onsubmit = async e => { e.preventDefault(); const v = $('#newc').value.trim(); if(!v) return;
  const r = await api(`/api/projects/${P.id}/classes`, J('PUT',{classes:[...P.classes, v]})); P.classes = r.classes; $('#newc').value=''; renderClasses(); };
function renderRight(){
  const im = IM(); $('#imglabel').value = im?.label || ''; $('#bcount').textContent = im ? im.boxes.length : '';
  $('#boxes').innerHTML = im ? im.boxes.map((b,i) => `<li data-i="${i}" class="${i===selBox?'on':''}"><span class="sw" style="background:${colorOf(b.cls)}"></span>${esc(P.classes[b.cls]??'?')}${b.score!=null?` <span class="mono">${Math.round(b.score*100)}%</span>`:''}<span class="mono" style="margin-left:auto">${Math.round(b.w)}×${Math.round(b.h)}</span></li>`).join('') : '';
  $('#donebtn').textContent = im?.done ? 'Done ✓ (undo)' : 'Mark done'; $('#imgname').textContent = im ? `${im.filename}  ·  ${im.w}×${im.h}  ·  ${cur+1}/${P.images.length}` : '';
  $('#empty').style.display = im ? 'none' : 'grid';
  if (!im) $('#empty').textContent = (!P || !P.images.length) ? 'Upload images (top-left) to start — then add your classes on the right.' : 'Pick an image from the list on the left.';
  if ($('#noobj')) $('#noobj').checked = !!im?.empty;
  if ($('#pcount')) $('#pcount').textContent = im && im.polys ? im.polys.length : '';
  if ($('#toolhint')) $('#toolhint').style.display = im ? 'flex' : 'none';
  const sb = im && selBox >= 0 ? im.boxes[selBox] : null, geo = $('#geo');
  if (geo) { geo.hidden = !sb;
    if (sb) { $('#gx').textContent = Math.round(sb.x); $('#gy').textContent = Math.round(sb.y);
      $('#gw').textContent = Math.round(sb.w); $('#gh').textContent = Math.round(sb.h);
      $('#gsrc').textContent = sb.score != null ? `AI ${Math.round(sb.score*100)}%` : 'manual'; } }
}
$('#boxes').onclick = e => { const li = e.target.closest('li'); if(li){ selBox = +li.dataset.i; renderRight(); draw(); } };
$('#imglabel').onchange = e => { const im = IM(); if(im){ im.label = e.target.value || null; queueSave(); renderList(); draw(); } };

/* ---------- canvas ---------- */
function loadImage(){ const im = IM(); if (!im) { draw(); return; } tTick = performance.now(); img = new Image(); img.onload = () => { fit(); }; img.src = `/api/images/${im.id}/file`; $('#sugg').innerHTML=''; }
function fit(){
  const w = $('#wrap'); const dpr = devicePixelRatio || 1;
  cv.width = w.clientWidth*dpr; cv.height = w.clientHeight*dpr; cv.style.width = w.clientWidth+'px'; cv.style.height = w.clientHeight+'px';
  ctx.setTransform(dpr,0,0,dpr,0,0);
  const im = IM(); if (im) { scale = Math.min((w.clientWidth-40)/im.w, (w.clientHeight-40)/im.h); offX = (w.clientWidth - im.w*scale)/2; offY = (w.clientHeight - im.h*scale)/2; }
  draw();
}
addEventListener('resize', () => { if (!$('#view-label').hidden) fit(); });
const toImg = e => { const r = cv.getBoundingClientRect(); return {x:(e.clientX-r.left-offX)/scale, y:(e.clientY-r.top-offY)/scale}; };
const clamp = (v,a,b) => Math.max(a, Math.min(b, v));
/* wheel = zoom toward cursor; keeps the image point under the pointer fixed. */
cv.onwheel = e => { const im = IM(); if (!im) return; e.preventDefault();
  const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
  const ix = (mx - offX) / scale, iy = (my - offY) / scale;
  scale = clamp(scale * (e.deltaY < 0 ? 1.1 : 1/1.1), 0.05, 40);
  offX = mx - ix * scale; offY = my - iy * scale; draw(); };
function draw(){
  const W = cv.clientWidth, H = cv.clientHeight; ctx.clearRect(0,0,W,H); const im = IM(); if (!im || !img.complete) return;
  ctx.drawImage(img, offX, offY, im.w*scale, im.h*scale);
  ctx.lineWidth = 2; ctx.font = '12px ui-monospace,Menlo,monospace';
  im.boxes.forEach((b,i) => { const x=offX+b.x*scale, y=offY+b.y*scale, w=b.w*scale, h=b.h*scale, c=colorOf(b.cls), sel=i===selBox;
    ctx.strokeStyle=c; ctx.fillStyle=c+(sel?'30':'14'); ctx.setLineDash(sel?[]:[]); ctx.fillRect(x,y,w,h); ctx.strokeRect(x,y,w,h);
    const t = (P.classes[b.cls] ?? '?') + (b.score!=null ? ` ${Math.round(b.score*100)}%` : ''); const tw = ctx.measureText(t).width+10; ctx.fillStyle=c; ctx.fillRect(x-1,y-18,tw,18); ctx.fillStyle='#fff'; ctx.fillText(t,x+4,y-5);
    if (sel) handles(b).forEach(([hx,hy]) => { ctx.fillStyle='#fff'; ctx.strokeStyle=c; ctx.fillRect(offX+hx*scale-4,offY+hy*scale-4,8,8); ctx.strokeRect(offX+hx*scale-4,offY+hy*scale-4,8,8); }); });
  (im.polys||[]).forEach(pg => { const c = colorOf(pg.cls); ctx.strokeStyle=c; ctx.fillStyle=c+'22'; ctx.lineWidth=2; ctx.beginPath();
    pg.points.forEach((pt,k) => { const X=offX+pt[0]*scale, Y=offY+pt[1]*scale; k ? ctx.lineTo(X,Y) : ctx.moveTo(X,Y); }); ctx.closePath(); ctx.fill(); ctx.stroke(); });
  if (im.label) { const t = 'label: ' + im.label; ctx.font = '13px ui-monospace,Menlo,monospace'; const w2 = ctx.measureText(t).width + 14;
    ctx.fillStyle = 'rgba(20,20,24,.82)'; ctx.fillRect(8, 8, w2, 23); ctx.fillStyle = '#fff'; ctx.fillText(t, 15, 23); }
  if (drag && drag.mode==='new') { const r = norm(drag.x0,drag.y0,drag.x1,drag.y1); ctx.strokeStyle=colorOf(activeCls); ctx.setLineDash([5,4]); ctx.strokeRect(offX+r.x*scale,offY+r.y*scale,r.w*scale,r.h*scale); ctx.setLineDash([]); }
}
const handles = b => [[b.x,b.y],[b.x+b.w,b.y],[b.x,b.y+b.h],[b.x+b.w,b.y+b.h]];
const norm = (x0,y0,x1,y1) => ({x:Math.min(x0,x1), y:Math.min(y0,y1), w:Math.abs(x1-x0), h:Math.abs(y1-y0)});
cv.onmousedown = e => {
  const im = IM(); if (!im) return;
  if (e.button === 1 || e.altKey || tool === 'pan') { e.preventDefault(); drag = {mode:'pan', sx:e.clientX, sy:e.clientY, ox:offX, oy:offY}; return; }
  if (e.button === 0 && tool === 'sam') { const q = toImg(e); samAt(clamp(q.x,0,im.w), clamp(q.y,0,im.h)); return; }
  if (e.button === 0 && tool === 'erase') { const q = toImg(e);
    for (let i=im.boxes.length-1;i>=0;i--){ const b=im.boxes[i]; if (q.x>=b.x&&q.x<=b.x+b.w&&q.y>=b.y&&q.y<=b.y+b.h){ snap(); im.boxes.splice(i,1); selBox=-1; S().dels++; queueSave(); renderList(); renderClasses(); renderRight(); draw(); return; } } return; }
  const p = toImg(e); const tol = 8/scale;
  if (selBox>=0) { const b = im.boxes[selBox]; const hs = handles(b);
    for (let k=0;k<4;k++) if (Math.abs(p.x-hs[k][0])<tol && Math.abs(p.y-hs[k][1])<tol) { drag = {mode:'resize', k, b, pre: JSON.stringify(im.boxes)}; return; } }
  for (let i=im.boxes.length-1;i>=0;i--) { const b = im.boxes[i];
    if (p.x>=b.x&&p.x<=b.x+b.w&&p.y>=b.y&&p.y<=b.y+b.h) { selBox=i; activeCls=b.cls; drag={mode:'move',b,dx:p.x-b.x,dy:p.y-b.y,pre:JSON.stringify(im.boxes)}; renderClasses(); renderRight(); draw(); return; } }
  selBox=-1; if (!P.classes.length) { alert('Add a class first.'); return; }
  drag = {mode:'new', x0:clamp(p.x,0,im.w), y0:clamp(p.y,0,im.h), x1:p.x, y1:p.y}; renderRight(); draw();
};
addEventListener('mousemove', e => { if (!drag) return;
  if (drag.mode==='pan') { offX = drag.ox + (e.clientX-drag.sx); offY = drag.oy + (e.clientY-drag.sy); draw(); return; }
  const im = IM(), p = toImg(e); p.x = clamp(p.x,0,im.w); p.y = clamp(p.y,0,im.h);
  if (drag.mode==='new') { drag.x1=p.x; drag.y1=p.y; }
  else if (drag.mode==='move') { const b=drag.b; b.x = clamp(p.x-drag.dx,0,im.w-b.w); b.y = clamp(p.y-drag.dy,0,im.h-b.h); }
  else { const b=drag.b; const ax = drag.k%2===0 ? b.x+b.w : b.x, ay = drag.k<2 ? b.y+b.h : b.y; const r = norm(ax,ay,p.x,p.y); Object.assign(b,r); }
  draw(); });
addEventListener('mouseup', () => { if (!drag) return;
  if (drag.mode==='pan') { drag = null; return; }
  const im = IM();
  if (drag.mode==='new') { const r = norm(drag.x0,drag.y0,drag.x1,drag.y1); if (r.w>4 && r.h>4) { snap(); im.boxes.push({...r, cls:activeCls}); selBox = im.boxes.length-1; S().draws++; queueSave(); } }
  else { if (drag.pre && drag.pre !== JSON.stringify(im.boxes)) { pushUndo(im.id, JSON.parse(drag.pre)); S().edits++; queueSave(); } }
  drag = null; renderList(); renderClasses(); renderRight(); draw(); });

/* ---------- save / navigate ---------- */
function queueSave(){ clearTimeout(saveT); saveT = setTimeout(flush, 350); }
async function flush(){ const im = IM(); if (!im) return; clearTimeout(saveT); bumpTime();
  await api('/api/images/'+im.id, J('PUT',{label:im.label, boxes:im.boxes, polys:im.polys||[],
    done:im.done, empty:!!im.empty, stats:im.stats||{}})); }
async function go(i){ if (i<0 || i>=P.images.length) return; await flush(); cur=i; selBox=-1; renderList(); renderRight(); loadImage(); }
$('#next').onclick = () => go(cur+1); $('#prev').onclick = () => go(cur-1);
$('#donebtn').onclick = () => { const im = IM(); if (!im) return; im.done = !im.done; queueSave(); renderRight(); renderList(); if (im.done) go(cur+1); };
addEventListener('keydown', e => {
  if (!P || $('#view-label').hidden || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  if (e.key==='?') { e.preventDefault(); toggleHelp(); return; }
  if (e.key==='Escape') { toggleHelp(false); return; }
  const im = IM(); if (!im) return;
  if ((e.ctrlKey||e.metaKey) && (e.key==='z'||e.key==='Z')) { e.preventDefault(); doUndo(); return; }
  if (e.key==='f'||e.key==='F') { fit(); return; }
  if (e.key==='d'||e.key==='D') { $('#autolabel').click(); return; }
  if (e.key==='v'||e.key==='V') { setTool('select'); return; }
  if (e.key==='g'||e.key==='G') { setTool('sam'); return; }
  if (e.key==='e'||e.key==='E') { setTool('erase'); return; }
  if (e.key==='n'||e.key==='N') go(cur+1); else if (e.key==='p'||e.key==='P') go(cur-1);
  else if (e.key===' ') { e.preventDefault(); $('#donebtn').click(); }
  else if (/^[1-9]$/.test(e.key) && +e.key <= P.classes.length) { activeCls = +e.key-1; if (selBox>=0) { snap(); im.boxes[selBox].cls = activeCls; queueSave(); } renderClasses(); renderRight(); draw(); }
  else if ((e.key==='Delete'||e.key==='Backspace') && selBox>=0) { snap(); im.boxes.splice(selBox,1); selBox=-1; S().dels++; queueSave(); renderList(); renderClasses(); renderRight(); draw(); }
  else if (e.key.startsWith('Arrow') && selBox>=0) { e.preventDefault(); snap(); const b=im.boxes[selBox], s = e.shiftKey?10:1;
    if (e.key==='ArrowLeft') b.x=Math.max(0,b.x-s); if (e.key==='ArrowRight') b.x=Math.min(im.w-b.w,b.x+s); if (e.key==='ArrowUp') b.y=Math.max(0,b.y-s); if (e.key==='ArrowDown') b.y=Math.min(im.h-b.h,b.y+s); queueSave(); draw(); }
});

/* ---------- model suggestion ---------- */
$('#suggest').onclick = () => busy($('#suggest'), async () => { const im = IM(); if (!im) return; const box = $('#sugg'); box.innerHTML = '<span class="spin"></span><span class="msg">Running…</span>';
  try { const r = await api(`/api/images/${im.id}/suggest`, {method:'POST'});
    box.innerHTML = r.suggestions.map(s => `<button data-l="${esc(s.label)}"><span>${esc(s.label)}</span><span class="mono">${(100*s.score).toFixed(1)}%</span></button>`).join('');
    box.onclick = async e => { const b = e.target.closest('button'); if(!b) return; const lab = b.dataset.l;
      if (!P.classes.includes(lab)) { const rr = await api(`/api/projects/${P.id}/classes`, J('PUT',{classes:[...P.classes, lab]})); P.classes = rr.classes; renderClasses(); }
      im.label = lab; S().ai = 1; queueSave(); renderRight(); renderList(); draw(); aimsg(`Added "${lab}" as a class and tagged this image.`); };
  } catch (err) { box.innerHTML = `<span class="msg">${esc(err.message)}</span>`; } });

/* ---------- AI box/polygon assist ---------- */
const aimsg = m => $('#aimsg').innerHTML = `<span class="msg">${esc(m)}</span>`;
const aiwait = m => $('#aimsg').innerHTML = `<span class="spin"></span><span class="msg">${esc(m)}</span>`;
/* disable a button + show it's working while an async call runs, so nothing looks frozen or double-fires. */
async function busy(btn, fn){ if (btn){ btn.disabled = true; btn.classList.add('busy'); }
  try { return await fn(); } finally { if (btn){ btn.disabled = false; btn.classList.remove('busy'); } } }

/* YOLO-World warms in the background on the server; reflect that so the first Detect click isn't a silent wait. */
let aiPoll = null;
function setAIStat(s){ const el = $('#aistat');
  if (el){ if (s.world === 'ready'){ el.hidden = true; }
    else if (s.world === 'error'){ el.hidden = false; el.className = 'pill err'; el.textContent = 'AI offline'; el.title = s.error || ''; }
    else { el.hidden = false; el.className = 'pill warm'; el.textContent = 'warming up…'; el.title = 'Detector is warming up — ready in a moment'; } }
  const g = $('#gpu'); if (g && s.device){ g.hidden = false; g.textContent = 'AI: ' + s.device.replace(/^GPU: /, ''); g.className = 'pill' + (s.device.startsWith('GPU') ? ' gpu' : ''); }
}
async function pollAI(){ try { const s = await api('/api/ai/status'); setAIStat(s); if (s.world !== 'loading') stopAIPoll(); } catch {} }
function startAIPoll(){ if (aiPoll) return; pollAI(); aiPoll = setInterval(pollAI, 3000); }
function stopAIPoll(){ if (aiPoll){ clearInterval(aiPoll); aiPoll = null; } }

/* keyboard/mouse help overlay (press ?) */
const SHORTCUTS = [['drag','draw a new box'],['click','select a box'],['V','select / draw tool'],['G','magic select (SAM)'],['E','erase tool'],['1–9','set the selected box’s class'],['arrows','nudge (Shift = ×10)'],['Del','remove the selected box'],['D','auto-label with the chosen engine'],['N / P','next / previous image'],['Space','mark done & advance'],['F','fit image to screen'],['wheel','zoom toward cursor'],['alt / middle-drag','pan'],['Ctrl+Z','undo'],['?','this help']];
function toggleHelp(force){ const h = $('#help'); if (!h) return; const open = force ?? h.hidden;
  if (open && !h.dataset.built){ h.querySelector('.sheet').innerHTML =
    '<h3>Keyboard &amp; mouse</h3><table class="t">' + SHORTCUTS.map(([k,d]) => `<tr><td><span class="kbd">${esc(k)}</span></td><td>${esc(d)}</td></tr>`).join('') + '</table>'; h.dataset.built = '1'; }
  h.hidden = !open; }
$('#helpbtn').onclick = () => toggleHelp();
$('#help').onclick = e => { if (e.target.id === 'help') toggleHelp(false); };

$('#conf').oninput = e => $('#confval').textContent = (+e.target.value).toFixed(2);
let lastExtras = [];
function aiMeta(models, n){
  let html = `<span class="msg">Added ${n} box(es) via <b>${esc(models)}</b> — delete wrong ones, then it saves.</span>`;
  if (lastExtras.length) html += `<div class="extras"><span class="xlbl">Also detected (not your classes):</span> ` +
    lastExtras.map(e => `<button class="xchip" data-l="${esc(e.label)}">+ ${esc(e.label)} ×${e.count}</button>`).join(' ') + `</div>`;
  $('#aimsg').innerHTML = html;
  $('#aimsg').querySelectorAll('.xchip').forEach(btn => btn.onclick = () => addExtra(btn.dataset.l));
}
async function addExtra(label){               // one-click add a class the detector saw but you hadn't defined
  const ex = lastExtras.find(e => e.label === label), im = IM(); if (!ex || !im) return;
  if (!P.classes.includes(label)) { const rr = await api(`/api/projects/${P.id}/classes`, J('PUT',{classes:[...P.classes, label]})); P.classes = rr.classes; }
  const ci = P.classes.indexOf(label);
  ex.boxes.forEach(d => im.boxes.push({x:d.x, y:d.y, w:d.w, h:d.h, cls:ci, score:d.score}));
  lastExtras = lastExtras.filter(e => e.label !== label);
  S().ai = 1; queueSave(); renderClasses(); renderRight(); renderList(); draw(); aiMeta('hybrid', im.boxes.length);
}
/* one Auto-label button, routed by the Engine dropdown; "auto" is the hybrid COCO + open-vocab detector. */
$('#autolabel').onclick = () => busy($('#autolabel'), async () => { const im = IM(); if (!im) return;
  const eng = $('#engine').value, conf = +$('#conf').value;
  if ((eng === 'auto' || eng === 'world') && !P.classes.length) { aimsg('Add at least one class first (the AI detects your class names).'); return; }
  aiwait('Detecting…'); lastExtras = [];
  try {
    if (eng === 'auto') {
      const r = await api(`/api/images/${im.id}/detect_hybrid`, J('POST',{labels:P.classes, conf}));
      r.detections.forEach(d => im.boxes.push({x:d.x, y:d.y, w:d.w, h:d.h, cls:P.classes.indexOf(d.label), score:d.score}));
      lastExtras = r.extras || [];
      S().ai = 1; queueSave(); renderClasses(); renderRight(); renderList(); draw();
      aiMeta([r.coco && 'COCO detector', r.world && 'YOLO-World (open-vocab)'].filter(Boolean).join(' + ') || 'hybrid', r.detections.length);
    } else if (eng === 'world') {
      const r = await api(`/api/images/${im.id}/detect_open`, J('POST',{labels:P.classes, conf}));
      r.detections.forEach(d => im.boxes.push({x:d.x, y:d.y, w:d.w, h:d.h, cls:P.classes.indexOf(d.label), score:d.score}));
      S().ai = 1; queueSave(); renderClasses(); renderRight(); renderList(); draw();
      aimsg(`Added ${r.detections.length} box(es) via YOLO-World (open-vocab) — delete wrong ones, then it saves.`);
    } else {
      const r = await api(`/api/images/${im.id}/detect?conf=${conf}&engine=${eng === 'coco' ? 'base' : 'finetuned'}`, {method:'POST'});
      const cur2 = [...P.classes];
      r.detections.forEach(d => { if (!cur2.includes(d.label)) cur2.push(d.label);
        im.boxes.push({x:d.x, y:d.y, w:d.w, h:d.h, cls:cur2.indexOf(d.label), score:d.score}); });
      if (cur2.length !== P.classes.length) { const rr = await api(`/api/projects/${P.id}/classes`, J('PUT',{classes:cur2})); P.classes = rr.classes; }
      S().ai = 1; queueSave(); renderClasses(); renderRight(); renderList(); draw();
      aimsg(`Added ${r.detections.length} box(es) via ${eng === 'coco' ? 'COCO detector' : 'your fine-tuned model'} — delete wrong ones, then it saves.`);
    }
  } catch (err) { aimsg(err.message); } });

async function samAt(x, y){ const im = IM(); if (!im) return; aimsg('Segmenting…');
  try { const r = await api(`/api/images/${im.id}/segment`, J('POST',{x, y}));
    if (r.polygon && r.polygon.length) { (im.polys = im.polys || []).push({points:r.polygon, cls:activeCls});
      S().ai = 1; queueSave(); renderRight(); draw(); aimsg(`Added polygon (${r.polygon.length} pts) as "${P.classes[activeCls]||'?'}".`); }
    else aimsg('No mask at that point — click nearer the object centre.');
  } catch (err) { aimsg(err.message); } }

$('#rmpoly').onclick = () => { const im = IM(); if (!im || !(im.polys||[]).length) return; im.polys.pop(); queueSave(); renderRight(); draw(); };
$('#noobj').onchange = e => { const im = IM(); if (!im) return; im.empty = e.target.checked; queueSave(); };
$('#alnext').onclick = () => busy($('#alnext'), async () => { if (!P) return; aiwait('Ranking…');
  try { const r = await api(`/api/projects/${P.id}/rank`);
    const curId = IM() && IM().id;
    const next = (r.ranked || []).find(x => x.id !== curId) || (r.ranked || [])[0];   // don't land back on the current image
    if (next) { const i = P.images.findIndex(x => x.id === next.id); if (i >= 0) go(i); aimsg(`Hardest next: ${next.ambiguous} ambiguous box(es), top conf ${Math.round(100*next.max_conf)}%.`); }
    else aimsg('All images are marked done.');
  } catch (err) { aimsg(err.message); } });

/* ---------- dataset + export ---------- */
async function renderDataset(){
 try {
  try { await flush(); } catch (e) { console.warn('dataset: save skipped —', e.message); }  // a save hiccup must not blank the tab
  P = await api('/api/projects/'+P.id); const ims = P.images;
  const sp = {train:0,valid:0,test:0}; ims.forEach(i => sp[i.split]++);
  const nb = ims.reduce((a,i)=>a+i.boxes.length,0), done = ims.filter(i=>i.done).length;
  const perCls = P.classes.map((c,k) => ({c, boxes: ims.reduce((a,i)=>a+i.boxes.filter(b=>b.cls===k).length,0), imgs: ims.filter(i=>i.label===c).length}));
  const mx = Math.max(1, ...perCls.map(p => p.boxes));
  let m = {}, mErr = null; try { m = await api('/api/projects/'+P.id+'/metrics'); } catch (e) { mErr = e.message; console.warn('dataset: metrics failed —', e.message); }
  const su = m.speedup_manual_over_assisted;
  $('#view-dataset').innerHTML = `<h1>${esc(P.name)}</h1>
   <div class="stats"><div><b>${ims.length}</b><span>images</span></div><div><b>${done}</b><span>marked done</span></div><div><b>${nb}</b><span>boxes</span></div><div><b>${ims.reduce((a,i)=>a+(i.polys?i.polys.length:0),0)}</b><span>polygons</span></div><div><b>${m.images_empty||0}</b><span>no-object</span></div><div><b>${sp.train}/${sp.valid}/${sp.test}</b><span>train / valid / test</span></div></div>
   <h3>Effort — how much the AI saved <span class="mono" style="font-weight:400">(measured, not claimed)</span></h3>
   <div class="stats"><div><b>${m.images_measured??'—'}</b><span>images timed</span></div><div><b>${m.median_sec_manual||'—'}s</b><span>median, manual</span></div><div><b>${m.median_sec_assisted||'—'}s</b><span>median, AI-assisted</span></div><div><b>${su?su+'×':'—'}</b><span>speed-up</span></div><div><b>${Math.round(100*(m.ai_usage_rate||0))}%</b><span>used AI</span></div></div>
   <p class="mono">${mErr ? `⚠️ effort metrics failed to load — ${esc(mErr)}` : su ? (su >= 1 ? `AI-assisted labelling was ${su}× faster per image on this set.` : `On this set AI-assisted was <b>slower</b> (${su}×). This happens when the model's first-call wait is timed and the assisted images were the dense ones. Compare matched images for a fair number.`) : `${m.images_measured||0} image(s) timed. For a speed-up number, label some images <b>without</b> Auto-label (manual) and some <b>with</b> it.`}</p>
   <button id="resplit">Re-shuffle split 70/20/10</button>
   <h3>Class balance</h3><table class="t"><tr><th>Class</th><th>Boxes</th><th></th><th>Images tagged</th></tr>${perCls.map(p=>`<tr><td>${esc(p.c)}</td><td class="mono">${p.boxes}</td><td style="width:50%"><span class="bar6" style="width:${100*p.boxes/mx}%;background:var(--line)"><i style="width:100%;background:var(--ink)"></i></span></td><td class="mono">${p.imgs}</td></tr>`).join('') || '<tr><td class="mono">No classes.</td></tr>'}</table>
   <h3>AI check — how close the suggestions are to your labels <span class="mono" style="font-weight:400">(precision / recall / F1 @ IoU 0.5)</span></h3>
   <p class="mono">Runs open-vocab detection on your reviewed (Done) images and scores it against your own boxes — the same numbers the report uses.</p>
   <div class="inline"><button id="aicheck">Run check</button> <span id="aicheckmsg" class="mono"></span></div>
   <div id="aicheckout" style="margin-top:8px"></div>
   <h3>Fine-tune a detector on your labels <span class="mono" style="font-weight:400">(GPU, experimental)</span></h3>
   <p class="mono">Trains a YOLO detector on your corrected boxes, so Auto-label then proposes THIS project's classes. Needs reviewed images in both the train and valid splits.</p>
   <div class="inline"><label class="mono">Epochs <input id="ftep" type="number" value="40" min="5" max="100" style="width:4em"></label>
    <button id="ftstart" class="solid">Start fine-tune</button><button id="ftref">Refresh status</button></div>
   <div id="ftstat" class="mono" style="margin-top:8px"></div>`;
  $('#resplit').onclick = async () => { await api(`/api/projects/${P.id}/resplit`, {method:'POST'}); renderDataset(); };
  $('#aicheck').onclick = () => busy($('#aicheck'), async () => {
    $('#aicheckmsg').innerHTML = '<span class="spin"></span>running the detector on your reviewed images…'; $('#aicheckout').innerHTML = '';
    try {
      const r = await api(`/api/projects/${P.id}/insights`);
      const card = (v,l) => `<div><b>${v}</b><span>${l}</span></div>`;
      const rows = Object.entries(r.per_class).map(([c,v]) => `<tr><td>${esc(c)}</td><td class="mono">${v.precision}</td><td class="mono">${v.recall}</td><td class="mono">${v.f1}</td><td style="width:38%"><span class="bar6" style="width:100%;background:var(--line)"><i style="width:${Math.round(100*v.f1)}%"></i></span></td></tr>`).join('');
      $('#aicheckmsg').textContent = `${r.images_evaluated} reviewed image(s), scored at IoU ≥ ${r.iou_threshold}`;
      $('#aicheckout').innerHTML =
        `<div class="stats">${card(r.precision,'precision')}${card(r.recall,'recall')}${card(r.f1,'F1')}${card(r.images_evaluated,'images scored')}</div>` +
        `<table class="t"><tr><th>Class</th><th>P</th><th>R</th><th>F1</th><th></th></tr>${rows}<tr><td><b>overall</b></td><td class="mono"><b>${r.precision}</b></td><td class="mono"><b>${r.recall}</b></td><td class="mono"><b>${r.f1}</b></td><td></td></tr></table>`;
    } catch (e) { $('#aicheckmsg').textContent = e.message; }
  });
  const ftStatus = async () => { try { const s = await api(`/api/projects/${P.id}/finetune/status`); const st = s.state;
      $('#ftstat').textContent = st==='done' ? `✅ ${s.msg} (train=${s.train}, val=${s.val})`
        : st==='error' ? `⚠️ ${s.msg}` : st==='idle' ? s.msg : `⏳ ${st}: ${s.msg}`;
    } catch (e) { $('#ftstat').textContent = e.message; } };
  $('#ftstart').onclick = async () => { try { await api(`/api/projects/${P.id}/finetune`, J('POST',{epochs:+$('#ftep').value||20})); ftStatus(); } catch (e) { $('#ftstat').textContent = e.message; } };
  $('#ftref').onclick = ftStatus; ftStatus();
 } catch (e) {
  console.error('renderDataset failed:', e);
  $('#view-dataset').innerHTML = `<h1>Dataset</h1><p class="mono">This tab failed to load — ${esc(e.message||String(e))}</p><button id="dsretry">Retry</button>`;
  const b = $('#dsretry'); if (b) b.onclick = renderDataset;
 }
}
function renderExport(){
  const f = [['coco','COCO JSON','Boxes + polygon segmentation, one file per split.'],['yolo','YOLO','Normalised box labels plus data.yaml.'],['yoloseg','YOLO-seg','Normalised polygon labels plus data.yaml.'],['voc','Pascal VOC','One XML per image (boxes).'],['classification','Folders by label','Image-level labels, one folder per class.'],['metrics','Effort log (CSV)','Per-image time, clicks, edits; manual vs AI, plus a summary.']];
  $('#view-export').innerHTML = `<h1>Export</h1><p class="mono">Splits follow the Dataset tab. Unlabelled images export with empty annotations.</p><div class="dl">${f.map(([k,t,d])=>`<a href="/api/projects/${P.id}/export/${k}"><b>${t}</b><span>${d}</span></a>`).join('')}</div>`;
}
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

/* guided tour: a spotlight walkthrough of the editor (auto-runs once, replayable from the home page) */
const TOUR = [
  ['#uplabel', 'Upload images', 'Add any images — street scenes, medical, documents. The tool makes no assumption about the domain.'],
  ['#addc', 'Your classes', 'Add the labels you care about. The AI detects THESE names, not a fixed 80-class list.'],
  ['#autolabel', 'Auto-label', 'Let the AI pre-label the image, then fix what’s wrong. Shortcut: D.'],
  ['#engine', 'Pick the engine', 'Open-vocab (your classes), COCO, or your fine-tuned model — at the confidence you set below.'],
  ['#rail', 'Tools', 'Select & draw, ✦ magic SAM mask, ⌫ erase, ✋ pan — with V / G / E shortcuts.'],
  ['#tabs', 'Dataset & Export', 'See stats, score the AI against your labels (precision/recall), and export to COCO / YOLO / VOC.'],
];
let tourI = 0;
function showTourStep(){ const step = TOUR[tourI]; if (!step) return endTour(); const el = $(step[0]);
  if (!el || !el.getClientRects().length) { return tourI < TOUR.length - 1 ? (tourI++, showTourStep()) : endTour(); }
  const r = el.getBoundingClientRect(), hole = $('#tourhole'), pop = $('#tourpop');
  hole.style.left = (r.left-6)+'px'; hole.style.top = (r.top-6)+'px'; hole.style.width = (r.width+12)+'px'; hole.style.height = (r.height+12)+'px';
  pop.querySelector('h4').textContent = step[1]; pop.querySelector('.ttext').textContent = step[2];
  pop.querySelector('.tcount').textContent = `${tourI+1} / ${TOUR.length}`;
  $('#tprev').disabled = tourI === 0; $('#tnext').textContent = tourI === TOUR.length-1 ? 'Done' : 'Next';
  let top = r.bottom + 10; if (top + 150 > innerHeight) top = Math.max(10, r.top - 160);
  pop.style.left = Math.min(Math.max(10, r.left), innerWidth - 300) + 'px'; pop.style.top = top + 'px'; }
function endTour(){ $('#tour').hidden = true; try { localStorage.setItem('tour_done', '1'); } catch {} }
function startTour(){ if (!P) return; show('label'); tourI = 0; $('#tour').hidden = false; requestAnimationFrame(showTourStep); }
if ($('#tnext')) $('#tnext').onclick = () => (tourI < TOUR.length-1 ? (tourI++, showTourStep()) : endTour());
if ($('#tprev')) $('#tprev').onclick = () => { if (tourI > 0) { tourI--; showTourStep(); } };
if ($('#tdone')) $('#tdone').onclick = endTour;
if ($('#tourbtn')) $('#tourbtn').onclick = async () => { if (!P) { const ps = await api('/api/projects').catch(()=>[]); if (ps[0]) await openProject(ps[0].id); else { $('#newname').focus(); $('#newname').placeholder = 'Create a project first — the tour starts automatically'; return; } } startTour(); };

/* left tool rail: one active tool drives the canvas (select/draw · magic SAM · erase · pan) */
function setTool(t){ tool = t; document.querySelectorAll('#rail [data-tool]').forEach(b => b.classList.toggle('on', b.dataset.tool === t));
  cv.style.cursor = {pan:'grab', sam:'cell', erase:'crosshair'}[t] || 'crosshair';
  const h = $('#toolhint'); if (h){ h.querySelector('.tht').textContent = {select:'Select — click a box, or drag to draw', sam:'Magic (SAM) — click an object to mask it', erase:'Erase — click a box to delete it', pan:'Pan — drag to move the image'}[t] || ''; h.classList.toggle('ai', t === 'sam'); } }
if ($('#rail')) $('#rail').onclick = e => { const b = e.target.closest('[data-tool]'); if (b) setTool(b.dataset.tool); };
if ($('#railundo')) $('#railundo').onclick = doUndo;
if ($('#railfit')) $('#railfit').onclick = fit;
setTool('select');

/* theme: light (ours) / dark (reference-style), remembered per browser */
function applyTheme(t){ document.documentElement.dataset.theme = t; const b = $('#theme'); if (b) b.textContent = t === 'dark' ? '☀' : '☾'; try { localStorage.setItem('theme', t); } catch {} }
$('#theme').onclick = () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
try { applyTheme(localStorage.getItem('theme') || 'light'); } catch { applyTheme('light'); }

loadHome();
