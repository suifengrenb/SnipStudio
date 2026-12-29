/* 页面内框选区域截屏遮罩（注入脚本） */
(function () {
  if (window.__SNIPSTUDIO_SELECTION__) return;
  window.__SNIPSTUDIO_SELECTION__ = true;

  const overlay = document.createElement('canvas');
  overlay.style.cssText = [
    'position:fixed',
    'left:0',
    'top:0',
    'width:100vw',
    'height:100vh',
    'z-index:2147483647',
    'cursor:crosshair',
    'display:block',
    'user-select:none'
  ].join(';');
  document.documentElement.appendChild(overlay);

  const ctx = overlay.getContext('2d');
  const tip = document.createElement('div');
  tip.textContent = '按住鼠标拖拽框选区域 · Esc 取消';
  tip.style.cssText = [
    'position:fixed',
    'left:50%',
    'top:24px',
    'transform:translateX(-50%)',
    'z-index:2147483647',
    'background:rgba(15,23,42,.88)',
    'color:#fff',
    'font:13px/1.5 system-ui,-apple-system,"Microsoft YaHei",sans-serif',
    'padding:8px 16px',
    'border-radius:999px',
    'pointer-events:none',
    'box-shadow:0 8px 24px rgba(0,0,0,.2)'
  ].join(';');
  document.documentElement.appendChild(tip);

  let start = null;
  let current = null;
  let active = false;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const dpr = window.devicePixelRatio || 1;
  overlay.width = Math.round(vw * dpr);
  overlay.height = Math.round(vh * dpr);
  ctx.scale(dpr, dpr);

  function draw() {
    ctx.clearRect(0, 0, vw, vh);
    ctx.fillStyle = 'rgba(15, 23, 42, 0.48)';
    ctx.fillRect(0, 0, vw, vh);
    if (!start || !current) return;

    const x = Math.min(start.x, current.x);
    const y = Math.min(start.y, current.y);
    const w = Math.abs(current.x - start.x);
    const h = Math.abs(current.y - start.y);

    ctx.clearRect(x, y, w, h);
    ctx.strokeStyle = '#3b82f6';
    ctx.lineWidth = 2;
    ctx.strokeRect(x + 0.5, y + 0.5, w, h);

    // 三分辅助线
    ctx.save();
    ctx.strokeStyle = 'rgba(59,130,246,.35)';
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    for (let i = 1; i <= 2; i++) {
      ctx.beginPath();
      ctx.moveTo(x + (w * i) / 3, y);
      ctx.lineTo(x + (w * i) / 3, y + h);
      ctx.moveTo(x, y + (h * i) / 3);
      ctx.lineTo(x + w, y + (h * i) / 3);
      ctx.stroke();
    }
    ctx.restore();

    const label = Math.round(w) + ' × ' + Math.round(h);
    ctx.font = '12px system-ui, sans-serif';
    const tw = ctx.measureText(label).width;
    const bx = Math.min(x, vw - tw - 18);
    const by = y > 30 ? y - 28 : y + 6;
    ctx.fillStyle = '#2563eb';
    ctx.fillRect(bx, by, tw + 16, 22);
    ctx.fillStyle = '#fff';
    ctx.fillText(label, bx + 8, by + 15);
  }

  function cleanup() {
    document.removeEventListener('mousedown', onDown, true);
    document.removeEventListener('mousemove', onMove, true);
    document.removeEventListener('mouseup', onUp, true);
    document.removeEventListener('keydown', onKey, true);
    overlay.remove();
    tip.remove();
    delete window.__SNIPSTUDIO_SELECTION__;
  }

  function onDown(e) {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    active = true;
    start = { x: e.clientX, y: e.clientY };
    current = { x: e.clientX, y: e.clientY };
    draw();
  }

  function onMove(e) {
    if (!active) return;
    e.preventDefault();
    e.stopPropagation();
    current = { x: e.clientX, y: e.clientY };
    draw();
  }

  function onUp(e) {
    if (!active) return;
    e.preventDefault();
    e.stopPropagation();
    active = false;
    const rect = {
      x: Math.round(Math.min(start.x, current.x)),
      y: Math.round(Math.min(start.y, current.y)),
      width: Math.round(Math.abs(current.x - start.x)),
      height: Math.round(Math.abs(current.y - start.y))
    };
    cleanup();
    if (rect.width < 10 || rect.height < 10) return;
    chrome.runtime.sendMessage({
      type: 'selection-complete',
      rect,
      viewport: { width: vw, height: vh, dpr }
    });
  }

  function onKey(e) {
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      cleanup();
      chrome.runtime.sendMessage({ type: 'selection-cancel' });
    }
  }

  document.addEventListener('mousedown', onDown, true);
  document.addEventListener('mousemove', onMove, true);
  document.addEventListener('mouseup', onUp, true);
  document.addEventListener('keydown', onKey, true);
  draw();
})();
