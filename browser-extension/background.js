/* 截屏录屏工作台 · 后台服务 Worker
 * 职责：快捷键调度、截屏抓取、选区注入、编辑器/录屏窗口管理
 */

const EDITOR_URL = 'editor/editor.html';
const RECORDER_URL = 'recorder/recorder.html';

let activeRecorderWindowId = null;

function token() {
  return 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
}

async function getActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function openEditorWindow(params = {}) {
  const key = 'pending:' + token();
  await chrome.storage.session.set({ [key]: params });
  const win = await chrome.windows.create({
    url: chrome.runtime.getURL(EDITOR_URL) + '?token=' + encodeURIComponent(key),
    type: 'popup',
    width: 1180,
    height: 820,
    focused: true
  });
  return win;
}

/** 抓取当前标签页可见区域，并交给编辑器窗口 */
async function captureVisible(options = {}) {
  const { delayMs = 0, crop = null, viewport = null } = options;
  if (delayMs > 0) {
    await new Promise((resolve) => setTimeout(resolve, delayMs));
  }
  const tab = await getActiveTab();
  if (!tab || !tab.id) throw new Error('没有可截取的标签页');
  const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, {
    format: 'png'
  });
  await openEditorWindow({
    dataUrl,
    crop,
    viewport,
    source: 'visible',
    tabTitle: tab.title || ''
  });
}

/** 在标签页内注入选区遮罩 */
async function startAreaSelection() {
  const tab = await getActiveTab();
  if (!tab || !tab.id) throw new Error('没有可截取的标签页');
  if (/^(chrome|edge|about|devtools):/.test(tab.url || '')) {
    await chrome.notifications.create({
      type: 'basic',
      iconUrl: 'icons/icon48.png',
      title: '无法框选此页面',
      message: '浏览器内部页面不支持选区截屏，请使用「快速截屏」或「屏幕/窗口录屏」。'
    });
    return;
  }
  await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    files: ['content.js']
  });
}

/** 打开录屏控制窗口 */
async function openRecorderWindow(options = {}) {
  const { streamId = '', mode = 'tab', auto = false } = options;
  if (activeRecorderWindowId !== null) {
    try {
      const existing = await chrome.windows.get(activeRecorderWindowId);
      if (existing) {
        await chrome.windows.update(activeRecorderWindowId, { focused: true });
        return;
      }
    } catch (_) {
      activeRecorderWindowId = null;
    }
  }
  const query = new URLSearchParams({ mode, auto: auto ? '1' : '0' });
  if (streamId) query.set('streamId', streamId);
  const win = await chrome.windows.create({
    url: chrome.runtime.getURL(RECORDER_URL) + '?' + query.toString(),
    type: 'popup',
    width: 430,
    height: 560,
    focused: true
  });
  activeRecorderWindowId = win.id;
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.storage.local.set({
    settings: {
      defaultFormat: 'png',
      jpegQuality: 92,
      delaySeconds: 0,
      recordFps: 30,
      showWatermark: false,
      watermarkText: ''
    }
  });
});

chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  if (!msg || !msg.type) return;

  switch (msg.type) {
    case 'capture-quick': {
      captureVisible({ delayMs: msg.delayMs || 0 })
        .then(() => respond({ ok: true }))
        .catch((err) => respond({ ok: false, error: err.message }));
      return true;
    }

    case 'start-area-selection': {
      startAreaSelection()
        .then(() => respond({ ok: true }))
        .catch((err) => respond({ ok: false, error: err.message }));
      return true;
    }

    case 'selection-complete': {
      captureVisible({ crop: msg.rect, viewport: msg.viewport })
        .then(() => respond({ ok: true }))
        .catch((err) => respond({ ok: false, error: err.message }));
      return true;
    }

    case 'selection-cancel': {
      respond({ ok: true });
      return;
    }

    case 'open-editor': {
      openEditorWindow({ dataUrl: msg.dataUrl, source: 'history' })
        .then(() => respond({ ok: true }))
        .catch((err) => respond({ ok: false, error: err.message }));
      return true;
    }

    case 'open-recorder': {
      openRecorderWindow(msg.options || {})
        .then(() => respond({ ok: true }))
        .catch((err) => respond({ ok: false, error: err.message }));
      return true;
    }

    case 'recorder-closed': {
      if (sender.window && sender.window.id === activeRecorderWindowId) {
        activeRecorderWindowId = null;
      }
      respond({ ok: true });
      return;
    }

    case 'download': {
      const filename = msg.filename || 'snipstudio-' + Date.now();
      chrome.downloads.download(
        { url: msg.url, filename, saveAs: Boolean(msg.saveAs) },
        (id) => respond({ ok: !chrome.runtime.lastError, id })
      );
      return true;
    }

    case 'notify': {
      chrome.notifications.create({
        type: 'basic',
        iconUrl: 'icons/icon48.png',
        title: msg.title || '截屏录屏工作台',
        message: msg.message || ''
      });
      respond({ ok: true });
      return;
    }

    default:
      return;
  }
});

chrome.commands.onCommand.addListener((command) => {
  if (command === 'capture-quick') {
    captureVisible().catch(showError);
  } else if (command === 'capture-area') {
    startAreaSelection().catch(showError);
  } else if (command === 'record-tab') {
    openRecorderWindow({ mode: 'tab', auto: false }).catch(showError);
  }
});

chrome.windows.onRemoved.addListener((windowId) => {
  if (windowId === activeRecorderWindowId) activeRecorderWindowId = null;
});

function showError(err) {
  chrome.notifications.create({
    type: 'basic',
    iconUrl: 'icons/icon48.png',
    title: '操作未完成',
    message: err && err.message ? err.message : '请重试，或检查浏览器权限设置。'
  });
}
