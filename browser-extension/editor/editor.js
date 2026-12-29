/* 截图编辑器 · SnipStudio
 * 支持：画笔、荧光笔、直线、箭头、矩形、椭圆、文字、步骤序号、马赛克、裁剪、橡皮、撤销重做、导出
 */
(function () {
  const $ = (id) => document.getElementById(id);
  const canvas = $('canvas');
  const ctx = canvas.getContext('2d');
  const stage = $('stage');
  const wrap = $('canvasWrap');
  const textInput = $('textInput');
  const cropBar = $('cropBar');

  const state = {
    tool: 'pen',
    color: '#ef4444',
    width: 3,
    opacity: 1,
    fontSize: 20,
    blockSize: 10,
    fill: false,
    watermark: false,
    watermarkText: '',
    zoom: 'fit',
    baseCanvas: null,
    annotations: [],
    undoStack: [],
    redoStack: [],
    drawing: null,
    cropRect: null,
    nextNumber: 1,
    sourceTitle: ''
  };

  const TOOL_KEYS = {
    b: 'pen', h: 'highlighter', l: 'line', a: 'arrow', r: 'rect',
    o: 'ellipse', t: 'text', n: 'number', m: 'mosaic', c: 'crop', e: 'eraser'
  };

  /* ---------------- 图片载入 ---------------- */

  function loadImage(src) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error('图片读取失败'));
      img.src = src;
    });
  }

  function setBaseFromImage(img, crop, viewport) {
    let sx = 0, sy = 0, sw = img.naturalWidth, sh = img.naturalHeight;
    if (crop && viewport && viewport.width > 0) {
      const scale = img.naturalWidth / viewport.width;
      sx = Math.max(0, Math.round(crop.x * scale));
      sy = Math.max(0, Math.round(crop.y * scale));
      sw = Math.min(img.naturalWidth - sx, Math.max(1, Math.round(crop.width * scale)));
      sh = Math.min(img.naturalHeight - sy, Math.max(1, Math.round(crop.height * scale)));
    }
    const base = document.createElement('canvas');
    base.width = sw;
    base.height = sh;
    base.getContext('2d').drawImage(img, sx, sy, sw, sh, 0, 0, sw, sh);
    state.baseCanvas = base;
    state.annotations = [];
    state.undoStack = [];
    state.redoStack = [];
    state.nextNumber = 1;
    canvas.width = sw;
    canvas.height = sh;
    applyZoom();
    render();
    $('imgMeta').textContent = (state.sourceTitle ? state.sourceTitle + ' · ' : '') + sw + ' × ' + sh + ' px';
  }

  /** 无扩展预览时的演示底图：模拟一个软件操作界面，方便直接体验标注 */
  function makeDemoImage() {
    const c = document.createElement('canvas');
    c.width = 1080;
    c.height = 660;
    const g = c.getContext('2d');
    g.fillStyle = '#f8fafc';
    g.fillRect(0, 0, c.width, c.height);
    // 窗口标题栏
    g.fillStyle = '#1e293b';
    g.fillRect(0, 0, c.width, 52);
    g.fillStyle = '#fff';
    g.font = '600 17px system-ui, "Microsoft YaHei", sans-serif';
    g.fillText('实训数据管理系统  ·  成绩录入', 24, 32);
    ['#f87171', '#fbbf24', '#4ade80'].forEach((col, i) => {
      g.beginPath(); g.arc(c.width - 96 + i * 28, 26, 6, 0, Math.PI * 2);
      g.fillStyle = col; g.fill();
    });
    // 左侧导航
    g.fillStyle = '#f1f5f9';
    g.fillRect(0, 52, 210, c.height - 52);
    const nav = ['工作台', '课程管理', '成绩录入', '实训项目', '报表导出', '系统设置'];
    nav.forEach((item, i) => {
      const y = 84 + i * 48;
      if (i === 2) {
        g.fillStyle = '#dbeafe';
        g.fillRect(12, y - 24, 186, 40);
        g.fillStyle = '#2563eb';
      } else g.fillStyle = '#475569';
      g.font = '14px system-ui, "Microsoft YaHei", sans-serif';
      g.fillText(item, 32, y + 2);
    });
    // 顶部表单
    g.fillStyle = '#fff';
    g.fillRect(230, 76, 820, 112);
    g.strokeStyle = '#e2e8f0'; g.lineWidth = 1;
    g.strokeRect(230.5, 76.5, 819, 111);
    g.fillStyle = '#0f172a';
    g.font = '600 16px system-ui, "Microsoft YaHei", sans-serif';
    g.fillText('新增成绩记录', 256, 108);
    const fields = [['姓名', '张明'], ['课程', '数据库实务'], ['分数', '92']];
    fields.forEach(([label, val], i) => {
      const x = 256 + i * 250;
      g.fillStyle = '#64748b'; g.font = '12px system-ui, "Microsoft YaHei", sans-serif';
      g.fillText(label, x, 140);
      g.fillStyle = '#fff'; g.strokeStyle = '#cbd5e1';
      g.fillRect(x, 148, 210, 30); g.strokeRect(x + .5, 148.5, 209, 29);
      g.fillStyle = '#0f172a'; g.font = '13px system-ui, "Microsoft YaHei", sans-serif';
      g.fillText(val, x + 10, 168);
    });
    g.fillStyle = '#2563eb';
    g.fillRect(956, 146, 72, 32);
    g.fillStyle = '#fff'; g.font = '600 13px system-ui, "Microsoft YaHei", sans-serif';
    g.fillText('保存', 980, 167);
    // 表格
    g.fillStyle = '#fff';
    g.fillRect(230, 208, 820, 396);
    g.strokeStyle = '#e2e8f0'; g.strokeRect(230.5, 208.5, 819, 395);
    g.fillStyle = '#f1f5f9'; g.fillRect(231, 209, 818, 42);
    g.fillStyle = '#334155'; g.font = '600 13px system-ui, "Microsoft YaHei", sans-serif';
    ['序号', '姓名', '课程名称', '实训成绩', '状态', '操作'].forEach((h, i) => {
      g.fillText(h, 256 + [0, 80, 200, 430, 560, 680][i], 236);
    });
    const rows = [
      ['01', '李明', '数据库实务', '92', '已录入'],
      ['02', '王芳', '网页设计', '88', '已录入'],
      ['03', '陈浩', '网络配置', '76', '待复核'],
      ['04', '赵敏', '数据库实务', '95', '已录入'],
      ['05', '周杰', '系统运维', '81', '已录入'],
      ['06', '吴静', '网页设计', '90', '已录入']
    ];
    rows.forEach((row, i) => {
      const y = 286 + i * 50;
      if (i % 2 === 1) { g.fillStyle = '#f8fafc'; g.fillRect(231, y - 24, 818, 50); }
      g.fillStyle = '#334155'; g.font = '13px system-ui, "Microsoft YaHei", sans-serif';
      row.forEach((cell, j) => {
        g.fillText(cell, 256 + [0, 80, 200, 430, 560][j], y);
      });
      g.fillStyle = '#2563eb';
      g.fillText('编辑', 936, y);
      g.strokeStyle = '#e2e8f0';
      g.beginPath(); g.moveTo(231, y + 26); g.lineTo(1049, y + 26); g.stroke();
    });
    return c.toDataURL('image/png');
  }

  async function init() {
    let payload = null;
    const params = new URLSearchParams(location.search);
    const key = params.get('token');
    if (key && window.chrome && chrome.storage && chrome.storage.session) {
      try {
        const data = await chrome.storage.session.get(key);
        payload = data[key];
        await chrome.storage.session.remove(key);
      } catch (_) {}
    }
    if (payload && payload.dataUrl) {
      state.sourceTitle = payload.tabTitle || '';
      const img = await loadImage(payload.dataUrl);
      setBaseFromImage(img, payload.crop, payload.viewport);
      $('statusText').textContent = '已载入截屏，可直接标注';
    } else {
      const img = await loadImage(makeDemoImage());
      state.sourceTitle = '示例画面';
      setBaseFromImage(img);
      $('statusText').textContent = '演示模式：可试标注，或点「打开图片」编辑本地截图';
    }
    bindEvents();
  }

  /* ---------------- 工具与属性 ---------------- */

  function setTool(tool) {
    state.tool = tool;
    document.querySelectorAll('.tool').forEach((b) => b.classList.toggle('active', b.dataset.tool === tool));
    canvas.classList.toggle('tool-eraser', tool === 'eraser');
    $('cropBar').classList.toggle('hidden', tool !== 'crop');
    state.cropRect = null;
    state.drawing = null;
    render();
    const tips = {
      pen: '画笔：按住拖动自由绘制', highlighter: '荧光笔：半透明高亮重点',
      line: '直线：从起点拖到终点', arrow: '箭头：拖出指向箭头',
      rect: '矩形：拖拽画框', ellipse: '椭圆：拖拽画椭圆',
      text: '文字：点击画面输入文字', number: '序号：点击放置步骤编号，自动递增',
      mosaic: '马赛克：拖拽遮挡敏感信息', crop: '裁剪：拖拽框选保留区域后点「应用裁剪」',
      eraser: '橡皮：点击某个标注将其删除'
    };
    $('statusText').textContent = tips[tool] || '';
  }

  function setColor(color) {
    state.color = color;
    $('colorPicker').value = color;
    document.querySelectorAll('.swatch').forEach((b) => b.classList.toggle('active', b.dataset.color === color));
  }

  function applyZoom() {
    if (!state.baseCanvas) return;
    let scale = 1;
    if (state.zoom === 'fit') {
      const availW = Math.max(200, stage.clientWidth - 48);
      const availH = Math.max(200, stage.clientHeight - 48);
      scale = Math.min(availW / canvas.width, availH / canvas.height, 1);
      $('zoomVal').textContent = '适应 ' + Math.round(scale * 100) + '%';
    } else {
      scale = state.zoom;
      $('zoomVal').textContent = Math.round(scale * 100) + '%';
    }
    canvas.style.width = Math.round(canvas.width * scale) + 'px';
    canvas.style.height = Math.round(canvas.height * scale) + 'px';
  }

  /* ---------------- 绘制与渲染 ---------------- */

  function pointOf(e) {
    const r = canvas.getBoundingClientRect();
    return {
      x: (e.clientX - r.left) * (canvas.width / r.width),
      y: (e.clientY - r.top) * (canvas.height / r.height)
    };
  }

  function baseAnn(type, p) {
    return {
      type,
      color: state.color,
      width: state.width,
      opacity: state.opacity,
      fontSize: state.fontSize,
      blockSize: state.blockSize,
      fill: state.fill,
      points: [{ x: p.x, y: p.y }]
    };
  }

  function drawArrowHead(g, p1, p2, size, color) {
    const ang = Math.atan2(p2.y - p1.y, p2.x - p1.x);
    const spread = Math.PI / 7;
    g.beginPath();
    g.moveTo(p2.x, p2.y);
    g.lineTo(p2.x - size * Math.cos(ang - spread), p2.y - size * Math.sin(ang - spread));
    g.lineTo(p2.x - size * Math.cos(ang + spread), p2.y - size * Math.sin(ang + spread));
    g.closePath();
    g.fillStyle = color;
    g.fill();
  }

  function drawAnnotation(g, ann) {
    const pts = ann.points || [];
    if (!pts.length) return;
    g.save();
    g.globalAlpha = ann.opacity == null ? 1 : ann.opacity;
    g.strokeStyle = ann.color;
    g.fillStyle = ann.color;
    g.lineWidth = ann.width;
    g.lineCap = 'round';
    g.lineJoin = 'round';

    if (ann.type === 'pen' || ann.type === 'highlighter') {
      if (ann.type === 'highlighter') {
        g.globalAlpha = 0.34;
        g.lineWidth = Math.max(8, ann.width * 4);
      }
      g.beginPath();
      g.moveTo(pts[0].x, pts[0].y);
      for (let i = 1; i < pts.length; i++) g.lineTo(pts[i].x, pts[i].y);
      if (pts.length === 1) g.lineTo(pts[0].x + 0.1, pts[0].y + 0.1);
      g.stroke();
    } else if ((ann.type === 'line' || ann.type === 'arrow') && pts.length >= 2) {
      const p0 = pts[0], p1 = pts[pts.length - 1];
      g.beginPath(); g.moveTo(p0.x, p0.y); g.lineTo(p1.x, p1.y); g.stroke();
      if (ann.type === 'arrow') drawArrowHead(g, p0, p1, Math.max(11, ann.width * 4.2), ann.color);
    } else if ((ann.type === 'rect' || ann.type === 'ellipse') && pts.length >= 2) {
      const x = Math.min(pts[0].x, pts[1].x);
      const y = Math.min(pts[0].y, pts[1].y);
      const w = Math.abs(pts[1].x - pts[0].x);
      const h = Math.abs(pts[1].y - pts[0].y);
      if (ann.fill) {
        g.globalAlpha = 0.16;
        if (ann.type === 'rect') g.fillRect(x, y, w, h);
        else { g.beginPath(); g.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2); g.fill(); }
        g.globalAlpha = ann.opacity == null ? 1 : ann.opacity;
      }
      if (ann.type === 'rect') g.strokeRect(x, y, w, h);
      else { g.beginPath(); g.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2); g.stroke(); }
    } else if (ann.type === 'text') {
      g.font = '600 ' + ann.fontSize + 'px system-ui, "Microsoft YaHei", sans-serif';
      g.textBaseline = 'top';
      g.lineWidth = Math.max(3, ann.fontSize / 7);
      g.strokeStyle = 'rgba(255,255,255,.92)';
      g.strokeText(ann.text, pts[0].x, pts[0].y);
      g.fillStyle = ann.color;
      g.fillText(ann.text, pts[0].x, pts[0].y);
    } else if (ann.type === 'number') {
      const r = Math.max(13, ann.fontSize * 0.78);
      g.beginPath();
      g.arc(pts[0].x, pts[0].y, r, 0, Math.PI * 2);
      g.fillStyle = ann.color;
      g.fill();
      g.lineWidth = 2;
      g.strokeStyle = '#fff';
      g.stroke();
      g.fillStyle = '#fff';
      g.font = '700 ' + Math.round(r * 1.05) + 'px system-ui, sans-serif';
      g.textAlign = 'center';
      g.textBaseline = 'middle';
      g.fillText(String(ann.value), pts[0].x, pts[0].y + 1);
    } else if (ann.type === 'mosaic' && pts.length >= 2) {
      const x = Math.max(0, Math.floor(Math.min(pts[0].x, pts[1].x)));
      const y = Math.max(0, Math.floor(Math.min(pts[0].y, pts[1].y)));
      const w = Math.min(canvas.width - x, Math.abs(Math.round(pts[1].x - pts[0].x)));
      const h = Math.min(canvas.height - y, Math.abs(Math.round(pts[1].y - pts[0].y)));
      if (w > 2 && h > 2) {
        const bw = Math.max(1, Math.round(w / ann.blockSize));
        const bh = Math.max(1, Math.round(h / ann.blockSize));
        const tmp = document.createElement('canvas');
        tmp.width = bw; tmp.height = bh;
        tmp.getContext('2d').drawImage(canvas, x, y, w, h, 0, 0, bw, bh);
        g.imageSmoothingEnabled = false;
        g.drawImage(tmp, 0, 0, bw, bh, x, y, w, h);
      }
    }
    g.restore();
  }

  function render() {
    if (!state.baseCanvas) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(state.baseCanvas, 0, 0);
    state.annotations.forEach((ann) => drawAnnotation(ctx, ann));
    if (state.drawing) drawAnnotation(ctx, state.drawing);

    if (state.watermark && state.watermarkText) {
      ctx.save();
      ctx.font = '600 18px system-ui, "Microsoft YaHei", sans-serif';
      ctx.globalAlpha = 0.55;
      ctx.fillStyle = '#ffffff';
      ctx.strokeStyle = 'rgba(15,23,42,.45)';
      ctx.lineWidth = 3;
      const text = state.watermarkText;
      const x = canvas.width - ctx.measureText(text).width - 22;
      const y = canvas.height - 22;
      ctx.strokeText(text, x, y);
      ctx.fillText(text, x, y);
      ctx.restore();
    }

    if (state.tool === 'crop' && state.cropRect) {
      const r = state.cropRect;
      ctx.save();
      ctx.fillStyle = 'rgba(15,23,42,.48)';
      ctx.fillRect(0, 0, canvas.width, r.y);
      ctx.fillRect(0, r.y + r.h, canvas.width, canvas.height - r.y - r.h);
      ctx.fillRect(0, r.y, r.x, r.h);
      ctx.fillRect(r.x + r.w, r.y, canvas.width - r.x - r.w, r.h);
      ctx.strokeStyle = '#3b82f6';
      ctx.lineWidth = 2;
      ctx.strokeRect(r.x + .5, r.y + .5, r.w, r.h);
      ctx.restore();
    }
  }

  /* ---------------- 历史栈 ---------------- */

  function pushUndo() {
    state.undoStack.push({
      baseCanvas: state.baseCanvas,
      annotations: state.annotations.slice(),
      nextNumber: state.nextNumber
    });
    if (state.undoStack.length > 30) state.undoStack.shift();
    state.redoStack = [];
    updateHistoryButtons();
  }

  function restore(snap) {
    state.baseCanvas = snap.baseCanvas;
    state.annotations = snap.annotations.slice();
    state.nextNumber = snap.nextNumber;
    canvas.width = state.baseCanvas.width;
    canvas.height = state.baseCanvas.height;
    applyZoom();
    render();
    updateHistoryButtons();
  }

  function undo() {
    if (!state.undoStack.length) return;
    state.redoStack.push({
      baseCanvas: state.baseCanvas,
      annotations: state.annotations.slice(),
      nextNumber: state.nextNumber
    });
    restore(state.undoStack.pop());
    $('statusText').textContent = '已撤销';
  }

  function redo() {
    if (!state.redoStack.length) return;
    state.undoStack.push({
      baseCanvas: state.baseCanvas,
      annotations: state.annotations.slice(),
      nextNumber: state.nextNumber
    });
    restore(state.redoStack.pop());
    $('statusText').textContent = '已重做';
  }

  function updateHistoryButtons() {
    $('btnUndo').disabled = state.undoStack.length === 0;
    $('btnRedo').disabled = state.redoStack.length === 0;
  }

  /* ---------------- 命中检测（橡皮擦） ---------------- */

  function distToSegment(p, a, b) {
    const dx = b.x - a.x, dy = b.y - a.y;
    if (dx === 0 && dy === 0) return Math.hypot(p.x - a.x, p.y - a.y);
    const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy)));
    return Math.hypot(p.x - (a.x + t * dx), p.y - (a.y + t * dy));
  }

  function hitTest(ann, p) {
    const pts = ann.points || [];
    if (!pts.length) return false;
    if (ann.type === 'pen' || ann.type === 'highlighter' || ann.type === 'line' || ann.type === 'arrow') {
      const tol = Math.max(9, ann.width * 2.2);
      for (let i = 1; i < pts.length; i++) {
        if (distToSegment(p, pts[i - 1], pts[i]) <= tol) return true;
      }
      return pts.length === 1 && Math.hypot(p.x - pts[0].x, p.y - pts[0].y) <= tol;
    }
    if (ann.type === 'rect' || ann.type === 'mosaic' || ann.type === 'ellipse') {
      if (pts.length < 2) return false;
      const x = Math.min(pts[0].x, pts[1].x), y = Math.min(pts[0].y, pts[1].y);
      const w = Math.abs(pts[1].x - pts[0].x), h = Math.abs(pts[1].y - pts[0].y);
      if (ann.type === 'ellipse') {
        const nx = (p.x - (x + w / 2)) / Math.max(1, w / 2 + 6);
        const ny = (p.y - (y + h / 2)) / Math.max(1, h / 2 + 6);
        return nx * nx + ny * ny <= 1;
      }
      return p.x >= x - 5 && p.x <= x + w + 5 && p.y >= y - 5 && p.y <= y + h + 5;
    }
    if (ann.type === 'number') {
      return Math.hypot(p.x - pts[0].x, p.y - pts[0].y) <= Math.max(15, ann.fontSize * 0.8);
    }
    if (ann.type === 'text') {
      ctx.save();
      ctx.font = '600 ' + ann.fontSize + 'px system-ui, "Microsoft YaHei", sans-serif';
      const w = ctx.measureText(ann.text || '').width;
      ctx.restore();
      return p.x >= pts[0].x - 4 && p.x <= pts[0].x + w + 4 &&
        p.y >= pts[0].y - 4 && p.y <= pts[0].y + ann.fontSize + 4;
    }
    return false;
  }

  /* ---------------- 导出 ---------------- */

  function exportDataUrl(format, quality) {
    return canvas.toDataURL(format, quality);
  }

  function downloadImage(format, quality) {
    const ext = format === 'image/jpeg' ? 'jpg' : 'png';
    const url = exportDataUrl(format, quality);
    const name = 'SnipStudio-' + formatStamp() + '.' + ext;
    if (window.chrome && chrome.runtime && chrome.runtime.sendMessage) {
      chrome.runtime.sendMessage({ type: 'download', url, filename: name }, () => {
        if (chrome.runtime.lastError) fallbackDownload(url, name);
      });
    } else fallbackDownload(url, name);
    $('statusText').textContent = '已导出 ' + name;
  }

  function fallbackDownload(url, name) {
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  function formatStamp() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '-' + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds());
  }

  async function copyToClipboard() {
    try {
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
      $('statusText').textContent = '已复制到剪贴板，可直接粘贴到文档或聊天窗口';
    } catch (err) {
      downloadImage('image/png');
      $('statusText').textContent = '剪贴板不可用，已改为下载图片';
    }
  }

  async function saveToHistory() {
    if (!window.SnipHistory) return;
    const thumb = document.createElement('canvas');
    const scale = Math.min(1, 360 / canvas.width);
    thumb.width = Math.round(canvas.width * scale);
    thumb.height = Math.round(canvas.height * scale);
    thumb.getContext('2d').drawImage(canvas, 0, 0, thumb.width, thumb.height);
    await window.SnipHistory.addShot({
      dataUrl: exportDataUrl('image/png'),
      thumbUrl: thumb.toDataURL('image/jpeg', 0.75),
      width: canvas.width,
      height: canvas.height,
      title: state.sourceTitle || '截屏'
    });
    $('statusText').textContent = '已存入本地历史（最多保留 40 张）';
  }

  /* ---------------- 事件绑定 ---------------- */

  function bindEvents() {
    document.querySelectorAll('.tool').forEach((b) => {
      b.addEventListener('click', () => setTool(b.dataset.tool));
    });
    document.querySelectorAll('.swatch').forEach((b) => {
      b.addEventListener('click', () => setColor(b.dataset.color));
    });
    $('colorPicker').addEventListener('input', (e) => setColor(e.target.value));
    $('widthRange').addEventListener('input', (e) => {
      state.width = Number(e.target.value);
      $('widthVal').textContent = state.width;
    });
    $('opacityRange').addEventListener('input', (e) => {
      state.opacity = Number(e.target.value) / 100;
      $('opacityVal').textContent = e.target.value;
    });
    $('fontRange').addEventListener('input', (e) => {
      state.fontSize = Number(e.target.value);
      $('fontVal').textContent = state.fontSize;
    });
    $('blockRange').addEventListener('input', (e) => {
      state.blockSize = Number(e.target.value);
      $('blockVal').textContent = state.blockSize;
    });
    $('fillCheck').addEventListener('change', (e) => { state.fill = e.target.checked; });
    $('watermarkCheck').addEventListener('change', (e) => {
      state.watermark = e.target.checked;
      $('watermarkText').classList.toggle('hidden', !state.watermark);
      render();
    });
    $('watermarkText').addEventListener('input', (e) => {
      state.watermarkText = e.target.value;
      render();
    });
    $('btnZoomIn').addEventListener('click', () => {
      state.zoom = Math.min(3, (state.zoom === 'fit' ? canvas.getBoundingClientRect().width / canvas.width : state.zoom) + 0.15);
      applyZoom();
    });
    $('btnZoomOut').addEventListener('click', () => {
      state.zoom = Math.max(0.2, (state.zoom === 'fit' ? canvas.getBoundingClientRect().width / canvas.width : state.zoom) - 0.15);
      applyZoom();
    });
    $('btnZoomFit').addEventListener('click', () => { state.zoom = 'fit'; applyZoom(); });
    $('btnZoom100').addEventListener('click', () => { state.zoom = 1; applyZoom(); });
    window.addEventListener('resize', applyZoom);

    $('btnUndo').addEventListener('click', undo);
    $('btnRedo').addEventListener('click', redo);
    $('btnClear').addEventListener('click', () => {
      if (!state.annotations.length) return;
      pushUndo();
      state.annotations = [];
      state.nextNumber = 1;
      render();
      $('statusText').textContent = '已清空标注，可 Ctrl+Z 撤销';
    });
    $('btnCopy').addEventListener('click', copyToClipboard);
    $('btnDownload').addEventListener('click', () => {
      const fmt = window.chrome && chrome.storage
        ? null : 'image/png';
      if (fmt) downloadImage(fmt);
      else chrome.storage.local.get('settings', (res) => {
        const s = res.settings || {};
        downloadImage(s.defaultFormat === 'jpeg' ? 'image/jpeg' : 'image/png', (s.jpegQuality || 92) / 100);
      });
    });
    $('btnSave').addEventListener('click', saveToHistory);
    $('btnClose').addEventListener('click', () => {
      if (window.chrome && chrome.windows) chrome.windows.remove(chrome.windows.WINDOW_ID_CURRENT);
      else window.close();
    });
    $('btnOpenLocal').addEventListener('click', () => $('filePicker').click());
    $('filePicker').addEventListener('change', async (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const url = URL.createObjectURL(file);
      const img = await loadImage(url);
      state.sourceTitle = file.name;
      setBaseFromImage(img);
      URL.revokeObjectURL(url);
      $('statusText').textContent = '已打开本地图片：' + file.name;
      e.target.value = '';
    });

    $('btnCropApply').addEventListener('click', applyCrop);
    $('btnCropCancel').addEventListener('click', () => {
      state.cropRect = null;
      render();
      $('statusText').textContent = '已取消裁剪';
    });

    /* 画布指针事件 */
    canvas.addEventListener('pointerdown', onPointerDown);
    canvas.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', onPointerUp);

    canvas.addEventListener('mousemove', (e) => {
      const p = pointOf(e);
      $('coordText').textContent = Math.round(p.x) + ', ' + Math.round(p.y);
    });

    /* 文字输入 */
    textInput.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter') commitText();
      if (e.key === 'Escape') hideTextInput();
    });
    textInput.addEventListener('blur', () => {
      if (!textInput.classList.contains('hidden')) setTimeout(commitText, 80);
    });

    /* 全局快捷键 */
    document.addEventListener('keydown', (e) => {
      if (textInput === document.activeElement || /INPUT|TEXTAREA/.test(document.activeElement.tagName)) return;
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === 'z') {
        e.preventDefault();
        if (e.shiftKey) redo(); else undo();
      } else if ((e.ctrlKey || e.metaKey) && k === 'y') {
        e.preventDefault(); redo();
      } else if ((e.ctrlKey || e.metaKey) && k === 'c') {
        e.preventDefault(); copyToClipboard();
      } else if ((e.ctrlKey || e.metaKey) && k === 's') {
        e.preventDefault(); $('btnDownload').click();
      } else if (e.key === 'Escape') {
        state.cropRect = null;
        state.drawing = null;
        render();
      } else if (!e.ctrlKey && !e.metaKey && !e.altKey && TOOL_KEYS[k]) {
        setTool(TOOL_KEYS[k]);
      }
    });
  }

  let textPoint = null;

  function showTextInput(p) {
    textPoint = p;
    const scale = canvas.getBoundingClientRect().width / canvas.width;
    textInput.style.left = Math.round(p.x * scale) + 'px';
    textInput.style.top = Math.round(p.y * scale) + 'px';
    textInput.style.fontSize = Math.round(state.fontSize * scale) + 'px';
    textInput.classList.remove('hidden');
    textInput.value = '';
    textInput.focus();
  }

  function hideTextInput() {
    textInput.classList.add('hidden');
    textPoint = null;
  }

  function commitText() {
    if (textInput.classList.contains('hidden')) return;
    const value = textInput.value.trim();
    const p = textPoint;
    hideTextInput();
    if (!value || !p) return;
    pushUndo();
    const ann = baseAnn('text', p);
    ann.text = value;
    state.annotations.push(ann);
    render();
  }

  function applyCrop() {
    const r = state.cropRect;
    if (!r || r.w < 10 || r.h < 10) {
      $('statusText').textContent = '请先拖出一个不小于 10×10 的裁剪区域';
      return;
    }
    pushUndo();
    const next = document.createElement('canvas');
    next.width = r.w;
    next.height = r.h;
    next.getContext('2d').drawImage(state.baseCanvas, r.x, r.y, r.w, r.h, 0, 0, r.w, r.h);
    state.baseCanvas = next;
    state.annotations = [];
    state.nextNumber = 1;
    state.cropRect = null;
    canvas.width = r.w;
    canvas.height = r.h;
    applyZoom();
    render();
    $('imgMeta').textContent = (state.sourceTitle ? state.sourceTitle + ' · ' : '') + r.w + ' × ' + r.h + ' px';
    $('statusText').textContent = '已裁剪为 ' + r.w + ' × ' + r.h + ' px（标注已重置，可 Ctrl+Z 撤销裁剪）';
  }

  function onPointerDown(e) {
    if (e.button !== 0 || !textInput.classList.contains('hidden')) return;
    const p = pointOf(e);
    canvas.setPointerCapture && canvas.setPointerCapture(e.pointerId);

    if (state.tool === 'eraser') {
      for (let i = state.annotations.length - 1; i >= 0; i--) {
        if (hitTest(state.annotations[i], p)) {
          pushUndo();
          state.annotations.splice(i, 1);
          render();
          $('statusText').textContent = '已删除 1 个标注';
          return;
        }
      }
      $('statusText').textContent = '此处没有标注';
      return;
    }
    if (state.tool === 'text') { showTextInput(p); return; }
    if (state.tool === 'number') {
      pushUndo();
      const ann = baseAnn('number', p);
      ann.value = state.nextNumber++;
      ann.color = state.color;
      state.annotations.push(ann);
      render();
      return;
    }
    if (state.tool === 'crop') {
      state.cropRect = { x: p.x, y: p.y, w: 0, h: 0, startX: p.x, startY: p.y };
      render();
      return;
    }
    state.drawing = baseAnn(state.tool, p);
    render();
  }

  function onPointerMove(e) {
    if (state.tool === 'crop' && state.cropRect) {
      const p = pointOf(e);
      const r = state.cropRect;
      r.x = Math.max(0, Math.min(p.x, r.startX));
      r.y = Math.max(0, Math.min(p.y, r.startY));
      r.w = Math.min(canvas.width - r.x, Math.abs(p.x - r.startX));
      r.h = Math.min(canvas.height - r.y, Math.abs(p.y - r.startY));
      render();
      return;
    }
    if (!state.drawing) return;
    const p = pointOf(e);
    const ann = state.drawing;
    if (['pen', 'highlighter'].includes(ann.type)) {
      const last = ann.points[ann.points.length - 1];
      if (Math.hypot(p.x - last.x, p.y - last.y) >= 1.2) ann.points.push(p);
      else ann.points[ann.points.length - 1] = p;
    } else if (['line', 'arrow', 'rect', 'ellipse', 'mosaic'].includes(ann.type)) {
      ann.points = [ann.points[0], p];
    }
    render();
  }

  function onPointerUp() {
    if (state.cropRect) {
      if (state.cropRect.w < 10 || state.cropRect.h < 10) state.cropRect = null;
      render();
      return;
    }
    if (!state.drawing) return;
    pushUndo();
    state.annotations.push(state.drawing);
    state.drawing = null;
    render();
  }

  init().catch((err) => {
    $('statusText').textContent = '初始化失败：' + err.message;
  });
})();
