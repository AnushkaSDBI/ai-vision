const $ = s => document.querySelector(s);
const COLORS = ['#c2410c','#1d4e89','#3f6b3a','#8a5a00','#7a2e5e','#0f6e6e','#6b4f2a','#a23b3b','#4b5563'];
const api = async (url, opt) => { const r = await fetch(url, opt); if (!r.ok) throw new Error((await r.json().catch(()=>({}))).detail || r.statusText); return r.json(); };
const J = (m, body) => ({method: m, headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)});

let P = null, cur = -1, selBox = -1, activeCls = 0, saveT = null;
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
const S = () => { const im = IM(); if (!im) return {}; im.stats = im.stats || {sec:0,draws:0,edits:0,dels:0,ai:0}; return im.stats; };
function bumpTime(){ const im = IM(); if (!im || !tTick) return; S().sec += (performance.now() - tTick) / 1000; tTick = performance.now(); }
const cv = $('#cv'), ctx = cv.getContext('2d');

/* ---------- navigation ---------- */
function show(v){ for (const id of ['home','label','dataset','export']) $('#view-'+id).hidden = id !== v;
  $('#tabs').hidden = v === 'home'; document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === v));
  if (v === 'label') requestAnimationFrame(fit); if (v==='dataset') renderDataset(); if (v==='export') renderExport(); }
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
  const counts = {}; P.images.forEach(i => i.boxes.forEach(b => counts[b.cls] = (counts[b.cls]||0)+1));
  $('#classes').innerHTML = P.classes.map((c,i) => `<li data-i="${i}" class="${i===activeCls?'on':''}"><span class="key">${i<9?i+1:''}</span><span class="sw" style="background:${colorOf(i)}"></span><span class="cn">${esc(c)}</span><span class="ct">${counts[i]||0}</span></li>`).join('') || '<li class="mono">Add a class to begin.</li>';
  $('#imglabel').innerHTML = '<option value="">— none —</option>' + P.classes.map(c => `<option>${esc(c)}</option>`).join('');
}
$('#classes').onclick = e => { const li = e.target.closest('li[data-i]'); if(!li) return; activeCls = +li.dataset.i;
  const im = IM(); if (im && selBox>=0) { snap(); im.boxes[selBox].cls = activeCls; queueSave(); } renderClasses(); renderRight(); draw(); };
$('#addc').onsubmit = async e => { e.preventDefault(); const v = $('#newc').value.trim(); if(!v) return;
  const r = await api(`/api/projects/${P.id}/classes`, J('PUT',{classes:[...P.classes, v]})); P.classes = r.classes; $('#newc').value=''; renderClasses(); };
function renderRight(){
  const im = IM(); $('#imglabel').value = im?.label || ''; $('#bcount').textContent = im ? im.boxes.length : '';
  $('#boxes').innerHTML = im ? im.boxes.map((b,i) => `<li data-i="${i}" class="${i===selBox?'on':''}"><span class="sw" style="background:${colorOf(b.cls)}"></span>${esc(P.classes[b.cls]??'?')}<span class="mono" style="margin-left:auto">${Math.round(b.w)}×${Math.round(b.h)}</span></li>`).join('') : '';
  $('#donebtn').textContent = im?.done ? 'Done ✓ (undo)' : 'Mark done'; $('#imgname').textContent = im ? `${im.filename}  ·  ${im.w}×${im.h}  ·  ${cur+1}/${P.images.length}` : '';
  $('#empty').style.display = im ? 'none' : 'grid';
  if ($('#noobj')) $('#noobj').checked = !!im?.empty;
  if ($('#pcount')) $('#pcount').textContent = im && im.polys ? im.polys.length : '';
}
$('#boxes').onclick = e => { const li = e.target.closest('li'); if(li){ selBox = +li.dataset.i; renderRight(); draw(); } };
$('#imglabel').onchange = e => { const im = IM(); if(im){ im.label = e.target.value || null; queueSave(); renderList(); } };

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
    const t = P.classes[b.cls] ?? '?'; const tw = ctx.measureText(t).width+10; ctx.fillStyle=c; ctx.fillRect(x-1,y-18,tw,18); ctx.fillStyle='#fff'; ctx.fillText(t,x+4,y-5);
    if (sel) handles(b).forEach(([hx,hy]) => { ctx.fillStyle='#fff'; ctx.strokeStyle=c; ctx.fillRect(offX+hx*scale-4,offY+hy*scale-4,8,8); ctx.strokeRect(offX+hx*scale-4,offY+hy*scale-4,8,8); }); });
  (im.polys||[]).forEach(pg => { const c = colorOf(pg.cls); ctx.strokeStyle=c; ctx.fillStyle=c+'22'; ctx.lineWidth=2; ctx.beginPath();
    pg.points.forEach((pt,k) => { const X=offX+pt[0]*scale, Y=offY+pt[1]*scale; k ? ctx.lineTo(X,Y) : ctx.moveTo(X,Y); }); ctx.closePath(); ctx.fill(); ctx.stroke(); });
  if (drag && drag.mode==='new') { const r = norm(drag.x0,drag.y0,drag.x1,drag.y1); ctx.strokeStyle=colorOf(activeCls); ctx.setLineDash([5,4]); ctx.strokeRect(offX+r.x*scale,offY+r.y*scale,r.w*scale,r.h*scale); ctx.setLineDash([]); }
}
const handles = b => [[b.x,b.y],[b.x+b.w,b.y],[b.x,b.y+b.h],[b.x+b.w,b.y+b.h]];
const norm = (x0,y0,x1,y1) => ({x:Math.min(x0,x1), y:Math.min(y0,y1), w:Math.abs(x1-x0), h:Math.abs(y1-y0)});
cv.onmousedown = e => {
  const im = IM(); if (!im) return;
  if (e.button === 1 || e.altKey) { e.preventDefault(); drag = {mode:'pan', sx:e.clientX, sy:e.clientY, ox:offX, oy:offY}; return; }
  if (e.button === 0 && $('#sammode').checked) { const q = toImg(e); samAt(clamp(q.x,0,im.w), clamp(q.y,0,im.h)); return; }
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
  if (!P || $('#view-label').hidden || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return; const im = IM(); if (!im) return;
  if ((e.ctrlKey||e.metaKey) && (e.key==='z'||e.key==='Z')) { e.preventDefault(); doUndo(); return; }
  if (e.key==='f'||e.key==='F') { fit(); return; }
  if (e.key==='n'||e.key==='N') go(cur+1); else if (e.key==='p'||e.key==='P') go(cur-1);
  else if (e.key===' ') { e.preventDefault(); $('#donebtn').click(); }
  else if (/^[1-9]$/.test(e.key) && +e.key <= P.classes.length) { activeCls = +e.key-1; if (selBox>=0) { snap(); im.boxes[selBox].cls = activeCls; queueSave(); } renderClasses(); renderRight(); draw(); }
  else if ((e.key==='Delete'||e.key==='Backspace') && selBox>=0) { snap(); im.boxes.splice(selBox,1); selBox=-1; S().dels++; queueSave(); renderList(); renderClasses(); renderRight(); draw(); }
  else if (e.key.startsWith('Arrow') && selBox>=0) { e.preventDefault(); snap(); const b=im.boxes[selBox], s = e.shiftKey?10:1;
    if (e.key==='ArrowLeft') b.x=Math.max(0,b.x-s); if (e.key==='ArrowRight') b.x=Math.min(im.w-b.w,b.x+s); if (e.key==='ArrowUp') b.y=Math.max(0,b.y-s); if (e.key==='ArrowDown') b.y=Math.min(im.h-b.h,b.y+s); queueSave(); draw(); }
});

/* ---------- model suggestion ---------- */
$('#suggest').onclick = async () => { const im = IM(); if (!im) return; const box = $('#sugg'); box.innerHTML = '<span class="msg">Running…</span>';
  try { const r = await api(`/api/images/${im.id}/suggest`, {method:'POST'});
    box.innerHTML = r.suggestions.map(s => `<button data-l="${esc(s.label)}"><span>${esc(s.label)}</span><span class="mono">${(100*s.score).toFixed(1)}%</span></button>`).join('');
    box.onclick = e => { const b = e.target.closest('button'); if(!b) return; im.label = b.dataset.l; S().ai = 1; queueSave(); renderRight(); renderList(); };
  } catch (err) { box.innerHTML = `<span class="msg">${esc(err.message)}</span>`; } };

/* ---------- AI box/polygon assist ---------- */
const aimsg = m => $('#aimsg').innerHTML = `<span class="msg">${esc(m)}</span>`;

$('#autolabel').onclick = async () => { const im = IM(); if (!im) return; aimsg('Detecting…');
  try { const r = await api(`/api/images/${im.id}/detect?conf=0.25`, {method:'POST'});
    const cur2 = [...P.classes];
    r.detections.forEach(d => { if (!cur2.includes(d.label)) cur2.push(d.label);
      im.boxes.push({x:d.x, y:d.y, w:d.w, h:d.h, cls:cur2.indexOf(d.label)}); });
    if (cur2.length !== P.classes.length) { const rr = await api(`/api/projects/${P.id}/classes`, J('PUT',{classes:cur2})); P.classes = rr.classes; }
    S().ai = 1; queueSave(); renderClasses(); renderRight(); renderList(); draw();
    aimsg(`Added ${r.detections.length} COCO box(es) — delete wrong ones, then it saves.`);
  } catch (err) { aimsg(err.message); } };

$('#openvocab').onclick = async () => { const im = IM(); if (!im) return;
  if (!P.classes.length) { aimsg('Add at least one class first.'); return; } aimsg('Detecting your labels…');
  try { const r = await api(`/api/images/${im.id}/detect_open`, J('POST',{labels:P.classes, conf:0.1}));
    r.detections.forEach(d => im.boxes.push({x:d.x, y:d.y, w:d.w, h:d.h, cls:P.classes.indexOf(d.label)}));
    S().ai = 1; queueSave(); renderRight(); renderList(); draw();
    aimsg(`Added ${r.detections.length} box(es) for your labels (any class, any domain).`);
  } catch (err) { aimsg(err.message); } };

async function samAt(x, y){ const im = IM(); if (!im) return; aimsg('Segmenting…');
  try { const r = await api(`/api/images/${im.id}/segment`, J('POST',{x, y}));
    if (r.polygon && r.polygon.length) { (im.polys = im.polys || []).push({points:r.polygon, cls:activeCls});
      S().ai = 1; queueSave(); renderRight(); draw(); aimsg(`Added polygon (${r.polygon.length} pts) as "${P.classes[activeCls]||'?'}".`); }
    else aimsg('No mask at that point — click nearer the object centre.');
  } catch (err) { aimsg(err.message); } }

$('#rmpoly').onclick = () => { const im = IM(); if (!im || !(im.polys||[]).length) return; im.polys.pop(); queueSave(); renderRight(); draw(); };
$('#noobj').onchange = e => { const im = IM(); if (!im) return; im.empty = e.target.checked; queueSave(); };
$('#alnext').onclick = async () => { if (!P) return; aimsg('Ranking…');
  try { const r = await api(`/api/projects/${P.id}/rank`);
    if (r.ranked && r.ranked.length) { const i = P.images.findIndex(x => x.id === r.ranked[0].id); if (i >= 0) go(i); $('#aimsg').innerHTML=''; }
    else aimsg('All images are marked done.');
  } catch (err) { aimsg(err.message); } };

/* ---------- dataset + export ---------- */
async function renderDataset(){
  await flush(); P = await api('/api/projects/'+P.id); const ims = P.images;
  const sp = {train:0,valid:0,test:0}; ims.forEach(i => sp[i.split]++);
  const nb = ims.reduce((a,i)=>a+i.boxes.length,0), done = ims.filter(i=>i.done).length;
  const perCls = P.classes.map((c,k) => ({c, boxes: ims.reduce((a,i)=>a+i.boxes.filter(b=>b.cls===k).length,0), imgs: ims.filter(i=>i.label===c).length}));
  const mx = Math.max(1, ...perCls.map(p => p.boxes));
  const m = await api('/api/projects/'+P.id+'/metrics');
  const su = m.speedup_manual_over_assisted;
  $('#view-dataset').innerHTML = `<h1>${esc(P.name)}</h1>
   <div class="stats"><div><b>${ims.length}</b><span>images</span></div><div><b>${done}</b><span>marked done</span></div><div><b>${nb}</b><span>boxes</span></div><div><b>${ims.reduce((a,i)=>a+(i.polys?i.polys.length:0),0)}</b><span>polygons</span></div><div><b>${m.images_empty||0}</b><span>no-object</span></div><div><b>${sp.train}/${sp.valid}/${sp.test}</b><span>train / valid / test</span></div></div>
   <h3>Effort — how much the AI saved <span class="mono" style="font-weight:400">(measured, not claimed)</span></h3>
   <div class="stats"><div><b>${m.images_measured}</b><span>images timed</span></div><div><b>${m.median_sec_manual||'—'}s</b><span>median, manual</span></div><div><b>${m.median_sec_assisted||'—'}s</b><span>median, AI-assisted</span></div><div><b>${su?su+'×':'—'}</b><span>speed-up</span></div><div><b>${Math.round(100*m.ai_usage_rate)}%</b><span>used AI</span></div></div>
   <p class="mono">${su ? `AI-assisted labelling was ${su}× faster per image on this set.` : 'Label some images manually and some with the AI suggestion to get a comparison. Export the effort log (CSV) for the report.'}</p>
   <button id="resplit">Re-shuffle split 70/20/10</button>
   <h3>Class balance</h3><table class="t"><tr><th>Class</th><th>Boxes</th><th></th><th>Images tagged</th></tr>${perCls.map(p=>`<tr><td>${esc(p.c)}</td><td class="mono">${p.boxes}</td><td style="width:50%"><span class="bar6" style="width:${100*p.boxes/mx}%;background:var(--line)"><i style="width:100%;background:var(--ink)"></i></span></td><td class="mono">${p.imgs}</td></tr>`).join('') || '<tr><td class="mono">No classes.</td></tr>'}</table>
   <h3>Fine-tune a detector on your labels <span class="mono" style="font-weight:400">(GPU, experimental)</span></h3>
   <p class="mono">Trains a YOLO detector on your corrected boxes, so Auto-label then proposes THIS project's classes. Needs reviewed images in both the train and valid splits.</p>
   <div class="inline"><label class="mono">Epochs <input id="ftep" type="number" value="20" min="5" max="60" style="width:4em"></label>
    <button id="ftstart" class="solid">Start fine-tune</button><button id="ftref">Refresh status</button></div>
   <div id="ftstat" class="mono" style="margin-top:8px"></div>`;
  $('#resplit').onclick = async () => { await api(`/api/projects/${P.id}/resplit`, {method:'POST'}); renderDataset(); };
  const ftStatus = async () => { try { const s = await api(`/api/projects/${P.id}/finetune/status`); const st = s.state;
      $('#ftstat').textContent = st==='done' ? `✅ ${s.msg} (train=${s.train}, val=${s.val})`
        : st==='error' ? `⚠️ ${s.msg}` : st==='idle' ? s.msg : `⏳ ${st}: ${s.msg}`;
    } catch (e) { $('#ftstat').textContent = e.message; } };
  $('#ftstart').onclick = async () => { try { await api(`/api/projects/${P.id}/finetune`, J('POST',{epochs:+$('#ftep').value||20})); ftStatus(); } catch (e) { $('#ftstat').textContent = e.message; } };
  $('#ftref').onclick = ftStatus; ftStatus();
}
function renderExport(){
  const f = [['coco','COCO JSON','Boxes + polygon segmentation, one file per split.'],['yolo','YOLO','Normalised box labels plus data.yaml.'],['yoloseg','YOLO-seg','Normalised polygon labels plus data.yaml.'],['voc','Pascal VOC','One XML per image (boxes).'],['classification','Folders by label','Image-level labels, one folder per class.'],['metrics','Effort log (CSV)','Per-image time, clicks, edits; manual vs AI, plus a summary.']];
  $('#view-export').innerHTML = `<h1>Export</h1><p class="mono">Splits follow the Dataset tab. Unlabelled images export with empty annotations.</p><div class="dl">${f.map(([k,t,d])=>`<a href="/api/projects/${P.id}/export/${k}"><b>${t}</b><span>${d}</span></a>`).join('')}</div>`;
}
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
loadHome();
