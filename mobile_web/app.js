'use strict';
const $ = id => document.getElementById(id);
const video = $('feed'), overlay = $('overlay'), sheet = $('sheet');
const ctx = overlay.getContext('2d');
const foot = document.querySelector('.sheetfoot');
const scratch = document.createElement('canvas');
const tiny = document.createElement('canvas');
tiny.width = 24;
tiny.height = 18;
const thumb = tiny.getContext('2d', {willReadFrequently:true});
let stream, frameRequest, timer, expiry, toastTimer, photoURL, reportKey;
let cameraId = 0, operation = 0, gpsEnabled = false, ready = false, recording = false;
let mediaRecorder, recChunks = [], recTimer, recStart = 0;
let session, device;

function notify(message) {
  clearTimeout(toastTimer);
  $('notice').textContent = message;
  $('notice').hidden = false;
  toastTimer = setTimeout(() => $('notice').hidden = true, 3800);
}

function promptUser(title, text, retry=false) {
  $('headline').textContent = title;
  $('explain').textContent = text;
  $('retry').hidden = !retry;
  $('prompt').hidden = false;
}

async function request(path, {body, gps, binary=false, controller=new AbortController()}={}) {
  const headers = {'X-Session':session, 'X-Device':device};
  if (gps) headers['X-Location'] = gps;
  const timeout = setTimeout(() => controller.abort(), path==='live' ? 15000 : path.startsWith('video-') ? 180000 : 60000);
  try {
    const response = await fetch('/api/'+path, {method:body?'POST':'GET', headers, body, signal:controller.signal});
    if (!response.ok) {
      const payload = await response.json();
      const err = new Error(payload.error || 'Permintaan gagal.');
      err.code = response.status;
      throw err;
    }
    return await (binary ? response.blob() : response.json());
  } catch (err) {
    if (err.code && err.name==='Error') throw err;
    throw new Error('Koneksi terputus. Periksa Wi-Fi dan jendela QR di laptop.');
  } finally { clearTimeout(timeout); }
}

function resetStats(message) {
  clearTimeout(expiry);
  ctx.clearRect(0,0,overlay.width,overlay.height);
  $('stats').dataset.condition = '';
  $('condition').textContent = message;
  $('obstacles').textContent = $('damage').textContent = '–';
}

function render(data, mask) {
  const width = overlay.clientWidth, height = overlay.clientHeight;
  const pixelRatio = Math.min(window.devicePixelRatio||1, 2);
  overlay.width = Math.round(width*pixelRatio);
  overlay.height = Math.round(height*pixelRatio);
  ctx.scale(pixelRatio,pixelRatio);
  ctx.drawImage(mask,0,0,width,height);
  const sx = width/data.size[0], sy = height/data.size[1];
  ctx.lineWidth = 2.5;
  ctx.font = '600 13px system-ui, sans-serif';
  ctx.textBaseline = 'middle';
  const used = [];
  for (const box of data.boxes) {
    const [x1,y1,x2,y2] = box.rect;
    const x = x1*sx, y = y1*sy;
    ctx.strokeStyle = ctx.fillStyle = box.color;
    ctx.strokeRect(x,y,(x2-x1)*sx,(y2-y1)*sy);
    const w = Math.ceil(ctx.measureText(box.name).width)+14;
    const left = Math.max(0,Math.min(x-1,width-w));
    const options = [y-23,y,y+23,(y2*sy)-22].filter(n=>n>=0 && n<height-22);
    const top = options.find(n=>used.every(([a,b,c])=>left+w<a || left>c || Math.abs(n-b)>=22)) ?? options[0] ?? 0;
    used.push([left,top,left+w]);
    ctx.fillRect(left,top,w,22);
    ctx.fillStyle = box.color==='#2563EB'?'white':'#071c1e';
    ctx.fillText(box.name,left+7,top+11);
  }
  $('stats').dataset.condition = data.condition;
  $('condition').textContent = data.condition;
  $('obstacles').textContent = data.obstacles ?? '–';
  const cond = data.damage == null && data.puddles == null ? null : (data.damage ?? 0) + (data.puddles ?? 0);
  $('damage').textContent = cond ?? '–';
  clearTimeout(expiry);
  expiry = setTimeout(()=>resetStats('Memindai…'), 2500);
}

// Potong gambar persis seperti object-fit: cover pada video.
function snapshot(limit, quality) {
  const w = video.videoWidth, h = video.videoHeight, ratio = overlay.clientWidth/overlay.clientHeight;
  if (!w || !h || !ratio) throw new Error('Kamera belum siap.');
  const cropW = Math.min(w,h*ratio), cropH = Math.min(h,w/ratio);
  const scale = Math.min(1,limit/Math.max(cropW,cropH));
  scratch.width = Math.round(cropW*scale);
  scratch.height = Math.round(cropH*scale);
  scratch.getContext('2d').drawImage(video,(w-cropW)/2,(h-cropH)/2,cropW,cropH,0,0,scratch.width,scratch.height);
  return new Promise((resolve,reject)=>scratch.toBlob(
    b=>b ? resolve(b) : reject(new Error('Foto gagal diambil.')), 'image/jpeg',quality));
}

function sample() {
  thumb.drawImage(video,0,0,tiny.width,tiny.height);
  return thumb.getImageData(0,0,tiny.width,tiny.height).data;
}

function moved(before) {
  const now = sample();
  let diff = 0;
  for(let i=1;i<now.length;i+=4) diff+=Math.abs(now[i]-before[i]);
  return diff/(now.length/4)>32;
}

async function scan(id) {
  if (cameraId!==id || !stream) return;
  let wait = 70;
  try {
    const before = sample();
    const aspect = overlay.clientWidth/overlay.clientHeight;
    const body = await snapshot(640,.73);
    if (cameraId!==id) return;
    const controller = frameRequest = new AbortController();
    const data = await request('live',{body,controller});
    if (cameraId!==id) return;
    const mask = new Image();
    mask.src = 'data:image/png;base64,'+data.mask;
    await mask.decode();
    if (cameraId!==id) return;
    if (Math.abs(overlay.clientWidth/overlay.clientHeight-aspect)>.025 || moved(before)) {
      resetStats('Stabilkan kamera');
    } else render(data,mask);
  } catch(err) {
    if (cameraId!==id) return;
    if (err.code===401) {
      stopCamera();
      promptUser('Sesi berakhir',err.message);
      return;
    }
    resetStats(err.code===429?'Memindai…':'Menghubungkan…');
    if (err.code!==429) notify(err.message);
    wait = err.code===429 ? 500 : 2500;
  }
  if (cameraId===id) timer = setTimeout(()=>scan(id),wait);
}

function stopRecording(upload=true) {
  clearInterval(recTimer);
  $('recBadge').hidden = true;
  $('record').dataset.recording = 'false';
  $('record').querySelector('span').textContent = 'Rekam';
  $('record').querySelector('use').setAttribute('href', '#video');
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    mediaRecorder._shouldUpload = upload;
    mediaRecorder.stop();
  }
}

function startRecording() {
  if (!stream || typeof MediaRecorder === 'undefined') {
    return $('takeVideo').click();
  }
  const mime = ['video/webm;codecs=vp8', 'video/webm', 'video/mp4']
    .find(type => MediaRecorder.isTypeSupported(type)) || '';
  try {
    recChunks = [];
    mediaRecorder = new MediaRecorder(stream, mime ? {mimeType: mime} : undefined);
    mediaRecorder._shouldUpload = true;
  } catch {
    return $('takeVideo').click();
  }
  mediaRecorder.ondataavailable = e => { if (e.data && e.data.size > 0) recChunks.push(e.data); };
  mediaRecorder.onstop = () => {
    const shouldUpload = mediaRecorder._shouldUpload;
    const blob = new Blob(recChunks, {type: mediaRecorder.mimeType || 'video/webm'});
    recChunks = [];
    mediaRecorder = null;
    if (!shouldUpload) return;
    if (!blob.size) return notify('Rekaman kosong.');
    if (blob.size > 200 * 1024 * 1024) return notify('Video '+(blob.size/1048576).toFixed(1)+' MB melebihi batas 200 MB.');
    save(blob, 'video-record');
  };
  mediaRecorder.start(500);
  recStart = Date.now();
  $('recBadge').hidden = false;
  $('recTime').textContent = '00:00';
  $('record').dataset.recording = 'true';
  $('record').querySelector('span').textContent = 'Stop';
  $('record').querySelector('use').setAttribute('href', '#stop');
  recTimer = setInterval(() => {
    const secs = Math.floor((Date.now() - recStart) / 1000);
    const mm = String(Math.floor(secs / 60)).padStart(2, '0');
    const ss = String(secs % 60).padStart(2, '0');
    $('recTime').textContent = mm + ':' + ss;
    if (secs >= 30) stopRecording(true);
  }, 500);
}

function stopCamera() {
  stopRecording(false);
  ++cameraId;
  clearTimeout(timer);
  frameRequest?.abort();
  stream?.getTracks().forEach(track=>track.stop());
  video.srcObject = stream = null;
  $('shutter').disabled = true;
  resetStats('Kamera dijeda');
}

async function startCamera() {
  if (!ready || sheet.open || document.hidden) return;
  stopCamera();
  const id = cameraId;
  resetStats('Menunggu kamera');
  promptUser('Membuka kamera','Izinkan akses kamera untuk melihat kondisi trotoar.');
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error();
    const feed = await navigator.mediaDevices.getUserMedia({
      video:{facingMode:{ideal:'environment'},width:{ideal:1280},height:{ideal:720}},audio:false
    });
    if (cameraId!==id) { feed.getTracks().forEach(track=>track.stop()); return; }
    stream = video.srcObject = feed;
    await video.play();
    if (id!==cameraId) return;
    $('prompt').hidden = true;
    $('shutter').disabled = false;
    resetStats('Memindai…');
    scan(id);
  } catch(err) {
    if (id!==cameraId) return;
    stopCamera();
    $('shutter').disabled = false;
    resetStats('Mode foto');
    promptUser('Kamera belum aktif',
      'Periksa izin kamera dan HTTPS. Kamu tetap bisa mengetuk tombol foto atau memilih Galeri.',true);
  }
}

function locate() {
  return new Promise(resolve=>{
    if (!navigator.geolocation) return resolve(null);
    navigator.geolocation.getCurrentPosition(({coords:c})=>resolve([c.latitude,c.longitude,c.accuracy].join(',')),
      ()=>resolve(null), {enableHighAccuracy:true,maximumAge:15000,timeout:8000});
  });
}

$('gps').onclick = async()=>{
  if (gpsEnabled) {
    gpsEnabled = false;
    notify('Lokasi tidak disertakan.');
  } else {
    $('gps').disabled = true;
    gpsEnabled = Boolean(await locate());
    $('gps').disabled = false;
    notify(gpsEnabled?'GPS aktif untuk pemeriksaan berikutnya.':'Lokasi belum tersedia. Periksa izin GPS.');
  }
  $('gps').setAttribute('aria-pressed',String(gpsEnabled));
};

function panel(title, status) {
  if (!sheet.open) {
    stopCamera();
    sheet.showModal();
  }
  if (photoURL) URL.revokeObjectURL(photoURL);
  $('picture').removeAttribute('src');
  $('detail').hidden = $('entries').hidden = foot.hidden = true;
  $('sheetTitle').textContent = title;
  $('status').textContent = status;
  $('pdfError').textContent = '';
  $('scroll').scrollTop = 0;
  return ++operation;
}

function stamp(row) {
  const date = new Date(row.time).toLocaleString('id-ID',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'});
  const origins = {camera:'Kamera', gallery:'Galeri', 'video-record':'Rekam video', 'video-gallery':'Upload video'};
  const origin = origins[row.source] || 'Galeri';
  const extra = row.media_type==='video' && row.frames ? ' ('+row.frames+' sampel)' : '';
  return date+' · '+origin+extra;
}

function showExport(id) {
  reportKey = id;
  $('export').querySelector('span').textContent = id==='all'?'Ekspor semua ke PDF':'Ekspor PDF';
  foot.hidden = false;
}

async function detail(row, back) {
  const id = panel(back?'Hasil pemeriksaan':'Pemeriksaan tersimpan','Membuka foto…');
  try {
    const blob = await request('photo/'+row.id,{binary:true});
    if (id!==operation) return;
    $('picture').src = photoURL = URL.createObjectURL(blob);
    $('status').textContent = '';
    $('stamp').textContent = stamp(row);
    $('verdict').textContent = row.condition;
    $('metrics').replaceChildren();
    const items = row.items?.length ? row.items : (row.objects || []).map(name=>({name, hazard:false, note:''}));
    if (!items.length) {
      const group = document.createElement('div');
      const title = document.createElement('dt'), note = document.createElement('dd');
      title.textContent = 'Objek';
      note.textContent = 'Tidak ada';
      group.append(title, note);
      $('metrics').append(group);
    } else {
      for (const item of items) {
        const group = document.createElement('div');
        const title = document.createElement('dt'), note = document.createElement('dd');
        title.textContent = item.name;
        note.textContent = item.note || (item.hazard ? 'Berpotensi menghambat' : 'Terdeteksi');
        group.append(title, note);
        $('metrics').append(group);
      }
    }
    const loc = row.gps;
    $('place').textContent = loc ? 'Lokasi pemeriksaan · '+loc.lat+', '+loc.lon+' (±'+loc.accuracy+' m)' :
      'Lokasi tidak disertakan.';
    $('detail').hidden = false;
    $('back').hidden = !back;
    showExport(row.id);
  } catch(err) { if (id===operation) $('status').textContent = err.message; }
}

async function save(photo, kind) {
  if (recording) return;
  recording = true;
  const isVideo = kind.startsWith('video-');
  const id = panel('Pemeriksaan', isVideo ? 'Menganalisis sampel video…' : 'Menganalisis foto…');
  $('close').disabled = true;
  try {
    const [body,gps] = await Promise.all([photo, gpsEnabled ? locate() : null]);
    const row = await request(kind,{body,gps});
    if (id===operation) await detail(row,false);
  } catch(err) { if(id===operation) $('status').textContent = err.message; }
  finally { recording = false; $('close').disabled = false; }
}

async function showHistory() {
  const id = panel('Riwayat','Membuka riwayat…');
  try {
    const rows = await request('history');
    if (id!==operation) return;
    $('entries').replaceChildren();
    if (!rows.length) {
      $('status').textContent = 'Belum ada pemeriksaan. Kembali ke kamera untuk mengambil foto pertama.';
      return;
    }
    $('status').textContent = '';
    for (const row of rows) {
      const button = document.createElement('button');
      button.innerHTML = '<div><span></span><strong></strong><span></span></div><svg><use href="#arrow"/></svg>';
      button.querySelector('span').textContent = stamp(row);
      button.querySelector('strong').textContent = row.condition;
      const summaryText = row.summary || ((row.obstacles??'–')+' hambatan · '+((row.damage??0)+(row.puddles??0))+' kondisi');
      button.querySelector('span:last-child').textContent = summaryText + (row.gps?' · GPS':'');
      button.onclick = ()=>detail(row,true);
      $('entries').append(button);
    }
    $('entries').hidden = false;
    showExport('all');
  } catch(err) { if (id===operation) $('status').textContent = err.message; }
}

$('export').onclick = async()=>{
  $('export').disabled = true;
  $('pdfError').textContent = '';
  const id = operation, key = reportKey;
  try {
    const file = await request('report/'+key,{binary:true});
    if (id!==operation) return;
    const link = document.createElement('a');
    link.href = URL.createObjectURL(file);
    link.download = 'Walkable-AI-'+(key==='all'?'riwayat':key.slice(0,8))+'.pdf';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(()=>URL.revokeObjectURL(link.href),60000);
  } catch(err) { if (id===operation) $('pdfError').textContent = err.message; }
  finally { $('export').disabled = false; }
};

$('close').onclick = ()=>sheet.close();
sheet.oncancel = e=>{if (recording) e.preventDefault();};
sheet.onclose = ()=>{
  ++operation;
  if (photoURL) URL.revokeObjectURL(photoURL);
  startCamera();
};
$('history').onclick = $('back').onclick = showHistory;
$('retry').onclick = startCamera;
$('gallery').onclick = ()=>$('picker').click();
$('shutter').onclick = ()=>{
  if (!stream) return $('take').click();
  try { save(snapshot(1280,.93),'camera'); } catch(err) { notify(err.message); }
};
$('record').onclick = ()=>{
  if (mediaRecorder && mediaRecorder.state === 'recording') stopRecording(true);
  else startRecording();
};
for (const input of [$('picker'),$('take'),$('takeVideo')]) {
  input.onchange = ()=>{
    const file = input.files[0];
    input.value = '';
    if (!file) return;
    const isVideo = input === $('takeVideo') || file.type.startsWith('video/') || /\.(mp4|mov|webm)$/i.test(file.name);
    const limit = isVideo ? 200 * 1024 * 1024 : 16 * 1024 * 1024;
    if (file.size > limit) {
      const mb = (file.size / 1048576).toFixed(1);
      return notify(isVideo ? 'Video '+mb+' MB melebihi batas maks. 200 MB. Coba klip lebih pendek.'
                            : 'Foto '+mb+' MB melebihi batas maks. 16 MB.');
    }
    const kind = input === $('takeVideo') ? 'video-record' : isVideo ? 'video-gallery' : input === $('take') ? 'camera' : 'gallery';
    save(file, kind);
  };
}
$('fullscreen').hidden = !document.fullscreenEnabled;
$('fullscreen').onclick = async()=>{
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch { notify('Layar penuh tidak didukung browser ini.'); }
};
window.addEventListener('resize',()=>{if(stream) resetStats('Memindai…');});
document.addEventListener('visibilitychange',()=>document.hidden?stopCamera():startCamera());
window.addEventListener('pagehide',stopCamera);
window.addEventListener('pageshow',e=>{if(e.persisted) startCamera();});

async function init() {
  $('gallery').disabled = $('history').disabled = $('gps').disabled = $('record').disabled = true;
  try {
    session = location.hash.slice(1) || sessionStorage.getItem('walkable-session');
    if (!session) return promptUser('Pindai kode QR','Buka Walkable AI Mobile di laptop lalu pindai kode untuk memulai.');
    sessionStorage.setItem('walkable-session',session);
    history.replaceState(null,'',location.pathname);
    device = localStorage.getItem('walkable-device');
    if (!device) {
      device = Array.from(crypto.getRandomValues(new Uint8Array(24)),x=>x.toString(16).padStart(2,'0')).join('');
      localStorage.setItem('walkable-device',device);
    }
    await request('session');
    ready = true;
    $('gallery').disabled = $('history').disabled = $('gps').disabled = $('record').disabled = false;
    startCamera();
  } catch(err) {
    promptUser('Belum tersambung',err.name==='SecurityError'?'Izinkan penyimpanan situs di browser.':err.message);
    $('retry').hidden = false;
    $('retry').onclick = ()=>{ $('retry').onclick = startCamera; init(); };
  }
}
init();
