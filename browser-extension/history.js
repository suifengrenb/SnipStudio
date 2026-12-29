/* 本地截图历史（IndexedDB，纯本地存储，不上传） */
(function (global) {
  const DB_NAME = 'snipstudio_history';
  const STORE = 'shots';
  const MAX_ITEMS = 40;

  function openDB() {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE)) {
          const store = db.createObjectStore(STORE, { keyPath: 'id' });
          store.createIndex('createdAt', 'createdAt');
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }

  async function tx(mode, fn) {
    const db = await openDB();
    return new Promise((resolve, reject) => {
      const t = db.transaction(STORE, mode);
      const store = t.objectStore(STORE);
      let result;
      try {
        result = fn(store);
      } catch (err) {
        reject(err);
        return;
      }
      t.oncomplete = () => {
        db.close();
        resolve(result && result.result !== undefined ? result.result : result);
      };
      t.onerror = () => {
        db.close();
        reject(t.error);
      };
    });
  }

  async function addShot({ dataUrl, thumbUrl, width, height, title }) {
    const item = {
      id: 's' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
      createdAt: Date.now(),
      dataUrl,
      thumbUrl: thumbUrl || dataUrl,
      width,
      height,
      title: title || '截屏'
    };
    await tx('readwrite', (store) => store.put(item));
    const all = await listShots();
    if (all.length > MAX_ITEMS) {
      const stale = all.slice(MAX_ITEMS);
      await tx('readwrite', (store) => {
        stale.forEach((s) => store.delete(s.id));
      });
    }
    return item;
  }

  async function listShots() {
    const items = await tx('readonly', (store) => store.getAll());
    return (items || []).sort((a, b) => b.createdAt - a.createdAt);
  }

  async function getShot(id) {
    return tx('readonly', (store) => store.get(id));
  }

  async function deleteShot(id) {
    return tx('readwrite', (store) => store.delete(id));
  }

  async function clearShots() {
    return tx('readwrite', (store) => store.clear());
  }

  global.SnipHistory = { addShot, listShots, getShot, deleteShot, clearShots };
})(window);
