/* 录屏工作台 · SnipStudio
 * 支持标签页录制（tabCapture）与屏幕/窗口录制（getDisplayMedia），本地生成 webm
 */
(function () {
  const $ = (id) => document.getElementById(id);
  const video = $('preview');
  const params = new URLSearchParams(location.search);

  let stream = null;
  let recorder = null;
  let chunks = [];
  let elapsed = 0;
  let timerId = null;
  let startedAt = 0;
  let status = 'idle'; // idle | countdown | recording | paused
  let cancelCountdown = null;

  if (params.get('mode') === 'display') $('sourceSelect').value = 'display';
  $('modeLabel').textContent = $('sourceSelect').value === 'tab' ? '标签页录制' : '屏幕 / 窗口录制';
  $('sourceSelect').addEventListener('change', () => {
    $('modeLabel').textContent = $('sourceSelect').value === 'tab' ? '标签页录制' : '屏幕 / 窗口录制';
  });

  function fmt(sec) {
    const m = String(Math.floor(sec / 60)).padStart(2, '0');
    const s = String(sec % 60).padStart(2, '0');
    return m + ':' + s;
  }

  function updateUI() {
    $('timer').textContent = fmt(elapsed);
    $('placeholder').classList.toggle('hidden', status !== 'idle');
    $('stateBadge').classList.toggle('hidden', status !== 'recording' && status !== 'paused');
    $('stateBadge').classList.toggle('paused', status === 'paused');
    $('stateText').textContent = status === 'paused' ? '已暂停' : '录制中';
    $('btnStart').classList.toggle('hidden', status === 'recording' || status === 'paused' || status === 'countdown');
    $('btnPause').classList.toggle('hidden', !(status === 'recording' || status === 'paused'));
    $('btnPause').textContent = status === 'paused' ? '继续' : '暂停';
    $('btnStop').classList.toggle('hidden', !(status === 'recording' || status === 'paused'));
    $('result').classList.add('hidden');
    const lock = status === 'recording' || status === 'paused' || status === 'countdown';
    $('sourceSelect').disabled = lock;
    $('fpsSelect').disabled = lock;
    $('countdownSelect').disabled = lock;
    $('micCheck').disabled = lock;
    $('systemAudioCheck').disabled = lock;
  }

  function startTimer() {
    startedAt = Date.now() - elapsed * 1000;
    clearInterval(timerId);
    timerId = setInterval(() => {
      elapsed = Math.floor((Date.now() - startedAt) / 1000);
      $('timer').textContent = fmt(elapsed);
    }, 250);
  }

  function stopTimer() {
    clearInterval(timerId);
    timerId = null;
  }

  function pickMimeType() {
    const candidates = [
      'video/webm;codecs=vp9,opus',
      'video/webm;codecs=vp8,opus',
      'video/webm;codecs=vp9',
      'video/webm;codecs=vp8',
      'video/webm'
    ];
    return candidates.find((t) => MediaRecorder.isTypeSupported(t)) || '';
  }

  async function getStream() {
    const fps = Number($('fpsSelect').value) || 30;
    const mode = $('sourceSelect').value;
    const wantMic = $('micCheck').checked;
    const wantAudio = $('systemAudioCheck').checked;
    const tracks = [];

    if (mode === 'display') {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
        throw new Error('当前浏览器不支持屏幕录制，请改用「当前标签页」模式');
      }
      const displayStream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: fps },
        audio: wantAudio
      });
      displayStream.getVideoTracks().forEach((t) => tracks.push(t));
      displayStream.getAudioTracks().forEach((t) => tracks.push(t));
      const mainVideoTrack = displayStream.getVideoTracks()[0];
      if (mainVideoTrack) {
        mainVideoTrack.addEventListener('ended', () => {
          if (status === 'recording' || status === 'paused') stopRecording();
        });
      }
    } else {
      if (!window.chrome || !chrome.tabCapture) {
        throw new Error('标签页录制需要在浏览器扩展环境中使用');
      }
      let streamId = params.get('streamId') || '';
      if (!streamId) {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (!tab) throw new Error('找不到可录制的标签页');
        const res = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
        streamId = res;
      }
      const videoConstraints = {
        mandatory: {
          chromeMediaSource: 'tab',
          chromeMediaSourceId: streamId,
          maxFrameRate: fps,
          maxWidth: 1920,
          maxHeight: 1080
        }
      };
      let tabStream;
      try {
        tabStream = await navigator.mediaDevices.getUserMedia({
          video: videoConstraints,
          audio: wantAudio ? { mandatory: { chromeMediaSource: 'tab', chromeMediaSourceId: streamId } } : false
        });
      } catch (err) {
        // 部分页面无音频源时回退为纯画面
        tabStream = await navigator.mediaDevices.getUserMedia({ video: videoConstraints, audio: false });
      }
      tabStream.getTracks().forEach((t) => tracks.push(t));
    }

    if (wantMic) {
      const micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      micStream.getAudioTracks().forEach((t) => tracks.push(t));
    }
    return new MediaStream(tracks);
  }

  function wait(ms, onTick) {
    return new Promise((resolve, reject) => {
      let left = Math.ceil(ms / 1000);
      onTick(left);
      const id = setInterval(() => {
        left--;
        if (left <= 0) {
          clearInterval(id);
          cancelCountdown = null;
          resolve();
        } else onTick(left);
      }, 1000);
      cancelCountdown = () => { clearInterval(id); cancelCountdown = null; reject(new Error('已取消倒计时')); };
    });
  }

  async function startRecording() {
    $('result').classList.add('hidden');
    $('hint').textContent = '录制中，可随时暂停或停止';
    const sec = Number($('countdownSelect').value) || 0;
    try {
      if (sec > 0) {
        status = 'countdown';
        updateUI();
        $('countdown').classList.remove('hidden');
        await wait(sec * 1000, (n) => { $('countdown').textContent = n; });
        $('countdown').classList.add('hidden');
      }
      stream = await getStream();
      video.srcObject = stream;
      await video.play().catch(() => {});

      chunks = [];
      const mimeType = pickMimeType();
      recorder = new MediaRecorder(stream, mimeType ? { mimeType, videoBitsPerSecond: 4500000 } : undefined);
      recorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
      recorder.onstop = saveRecording;
      recorder.start(250);
      elapsed = 0;
      status = 'recording';
      startTimer();
      updateUI();
    } catch (err) {
      $('countdown').classList.add('hidden');
      if (status === 'countdown' || status === 'recording') {
        status = 'idle';
        updateUI();
      }
      $('hint').textContent = '启动失败：' + (err && err.message ? err.message : '请检查权限');
      releaseStream();
    }
  }

  function releaseStream() {
    if (stream) {
      stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
      stream = null;
    }
    video.srcObject = null;
  }

  function saveRecording() {
    stopTimer();
    releaseStream();
    const blob = new Blob(chunks, { type: recorder && recorder.mimeType ? recorder.mimeType : 'video/webm' });
    chunks = [];
    if (blob.size === 0) {
      $('hint').textContent = '录制内容为空，请重试';
      status = 'idle';
      updateUI();
      return;
    }
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    const name = 'SnipStudio-录屏-' + d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '-' +
      p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds()) + '.webm';
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);

    status = 'idle';
    updateUI();
    $('stateBadge').classList.add('hidden');
    $('result').classList.remove('hidden');
    $('resultText').textContent = '已保存 ' + name + '（' + fmt(elapsed) + '，' + (blob.size / 1024 / 1024).toFixed(1) + ' MB）';
    $('hint').textContent = '建议从头看 1 遍再发送';
  }

  function stopRecording() {
    if (cancelCountdown) cancelCountdown();
    if (recorder && recorder.state !== 'inactive') {
      recorder.stop();
    } else {
      status = 'idle';
      updateUI();
    }
  }

  $('btnStart').addEventListener('click', startRecording);
  $('btnPause').addEventListener('click', () => {
    if (!recorder) return;
    if (status === 'recording') {
      recorder.pause();
      status = 'paused';
      stopTimer();
      $('hint').textContent = '已暂停，点「继续」接着录';
    } else if (status === 'paused') {
      recorder.resume();
      status = 'recording';
      startTimer();
      $('hint').textContent = '录制中，可随时暂停或停止';
    }
    updateUI();
  });
  $('btnStop').addEventListener('click', stopRecording);
  $('btnAgain').addEventListener('click', () => {
    elapsed = 0;
    $('timer').textContent = '00:00';
    startRecording();
  });
  $('btnClose').addEventListener('click', () => {
    if (status === 'recording' || status === 'paused') {
      stopRecording();
      setTimeout(() => window.close(), 600);
    } else {
      if (window.chrome && chrome.runtime) chrome.runtime.sendMessage({ type: 'recorder-closed' });
      window.close();
    }
  });
  window.addEventListener('beforeunload', () => {
    if (window.chrome && chrome.runtime) chrome.runtime.sendMessage({ type: 'recorder-closed' });
  });

  updateUI();

  if (params.get('auto') === '1') {
    setTimeout(startRecording, 300);
  }
})();
