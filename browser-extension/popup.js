/* 主面板 · SnipStudio */
(function () {
  const $ = (id) => document.getElementById(id);

  function toast(msg) {
    $('toast').textContent = msg;
    $('toast').classList.remove('hidden');
    setTimeout(() => $('toast').classList.add('hidden'), 3200);
  }

  function send(msg) {
    return new Promise((resolve) => {
      chrome.runtime.sendMessage(msg, (res) => resolve(res || { ok: false }));
    });
  }

  document.querySelectorAll('.tab').forEach((b) => {
    b.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach((x) => x.classList.toggle('active', x === b));
      document.querySelectorAll('.pane').forEach((p) => p.classList.toggle('active', p.id === 'pane-' + b.dataset.tab));
      if (b.dataset.tab === 'history') renderHistory();
    });
  });

  async function captureQuick(delayMs) {
    const res = await send({ type: 'capture-quick', delayMs });
    if (!res.ok) toast('截屏失败：' + (res.error || '请重试'));
    else window.close();
  }

  $('btnQuick').addEventListener('click', () => captureQuick(0));
  $('btnDelay').addEventListener('click', () => captureQuick(Number($('delaySelect').value) * 1000));
  $('delaySelect').addEventListener('click', (e) => e.stopPropagation());
  $('btnArea').addEventListener('click', async () => {
    const res = await send({ type: 'start-area-selection' });
    if (!res.ok) toast('无法启动框选：' + (res.error || '请重试'));
    else window.close();
  });

  $('btnRecordTab').addEventListener('click', async () => {
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      let streamId = '';
      if (tab && chrome.tabCapture && chrome.tabCapture.getMediaStreamId) {
        try {
          streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
        } catch (_) {}
      }
      const res = await send({ type: 'open-recorder', options: { mode: 'tab', streamId, auto: true } });
      if (!res.ok) toast('打开录屏失败：' + res.error);
      else window.close();
    } catch (err) {
      toast('打开录屏失败：' + err.message);
    }
  });

  $('btnRecordDisplay').addEventListener('click', async () => {
    const res = await send({ type: 'open-recorder', options: { mode: 'display', auto: false } });
    if (!res.ok) toast('打开录屏失败：' + res.error);
    else window.close();
  });

  /* 历史 */
  function stamp(ms) {
    const d = new Date(ms);
    const p = (n) => String(n).padStart(2, '0');
    return p(d.getMonth() + 1) + '/' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  async function renderHistory() {
    const list = await window.SnipHistory.listShots();
    $('historyCount').textContent = '最近截图（' + list.length + ' / 40）';
    const box = $('historyList');
    if (!list.length) {
      box.innerHTML = '<div class="empty">还没有保存的截图。编辑图片时点「存历史」即可收录。</div>';
      return;
    }
    box.innerHTML = '';
    list.forEach((item) => {
      const card = document.createElement('div');
      card.className = 'card';
      const img = document.createElement('img');
      img.src = item.thumbUrl;
      img.title = '点击重新编辑';
      img.addEventListener('click', () => {
        chrome.runtime.sendMessage({ type: 'open-editor', dataUrl: item.dataUrl });
        window.close();
      });
      const foot = document.createElement('div');
      foot.className = 'card-foot';
      const t = document.createElement('span');
      t.textContent = stamp(item.createdAt);
      const del = document.createElement('button');
      del.textContent = '删除';
      del.addEventListener('click', async () => {
        await window.SnipHistory.deleteShot(item.id);
        renderHistory();
      });
      foot.appendChild(t);
      foot.appendChild(del);
      card.appendChild(img);
      card.appendChild(foot);
      box.appendChild(card);
    });
  }

  $('btnClearHistory').addEventListener('click', async () => {
    await window.SnipHistory.clearShots();
    renderHistory();
    toast('历史已清空');
  });

  /* 设置 */
  chrome.storage.local.get('settings', (res) => {
    const s = res.settings || {};
    if (s.defaultFormat) $('formatSelect').value = s.defaultFormat;
    if (s.jpegQuality) { $('qualityRange').value = s.jpegQuality; $('qVal').textContent = s.jpegQuality; }
    if (s.delaySeconds) $('delaySelect').value = String(s.delaySeconds);
  });

  function saveSettings() {
    chrome.storage.local.set({
      settings: {
        defaultFormat: $('formatSelect').value,
        jpegQuality: Number($('qualityRange').value),
        delaySeconds: Number($('delaySelect').value),
        recordFps: 30
      }
    });
  }
  $('formatSelect').addEventListener('change', saveSettings);
  $('qualityRange').addEventListener('input', (e) => {
    $('qVal').textContent = e.target.value;
    saveSettings();
  });
  $('delaySelect').addEventListener('change', saveSettings);
})();
