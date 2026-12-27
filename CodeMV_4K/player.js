(() => {
  'use strict';
  const $ = s => document.querySelector(s);
  const stage = $('#stage'), sound = $('audio'), begin = $('#begin'), stats = $('#stats');
  const seek = $('#seek'), volume = $('#volume'), preview = $('#preview');
  const modes = [...$('#modes').children], list = $('#list'), chapters = $('#chapters');
  const split = $('#split'), canvas = $('canvas'), zoom = $('#zoom'), notice = $('#notice');
  const fps = 24, last = 5907, poster = 1002;
  const shots = [
    [0, '序幕'], [2.5, '站台'], [40.7, '草坡与钢琴'], [56.1, '窗边'],
    [93, '桥下'], [111.6, '高塔'], [138.7, '纸飞机'], [152.5, '深海'],
    [177, '草帽'], [182.7, '赤色天空'], [210, '堤岸'], [226.8, '尾声']
  ];
  // 每个定位点保存帧号和 1080p 构图中的焦点。两版相机使用同一组参数。
  const spots = [
    [96,1148,690,'站台'], [1002,604,840,'钢琴'], [2310,761,203,'桥架'],
    [3888,1050,757,'深海'], [4330,594,341,'草帽'], [4500,1510,808,'星轨']
  ];
  const spotButton = $('#showSpot');
  let spot = -1;
  function resetSpot() {
    spot = -1;
    spotButton.textContent = '看细节';
    spotButton.title = '暂停并定位到 4 倍局部';
  }
  function focusSpot(step) {
    const n = spot < 0 ? (step < 0 ? spots.length-1 : 0) : (spot+step+spots.length)%spots.length;
    const [index,x,y,title] = spots[n];
    if (mode !== 4) setMode(4);
    go(index/fps,false);
    moveSplit(.5);
    setView(x/1920,y/1080,4);
    spot = n;
    spotButton.textContent = title + ' · ' + (n+1) + '/' + spots.length;
    spotButton.title = '还原完整构图 (0)';
  }
  $('#backSpot').onclick = () => focusSpot(-1);
  $('#nextSpot').onclick = () => focusSpot(1);
  spotButton.onclick = () => spot < 0 ? focusSpot(1) : magnify(1);
  const clamp = (x, min, max) => Math.min(max, Math.max(min, x));
  const two = x => String(Math.floor(x)).padStart(2, '0');
  const clock = t => two(t / 60) + ':' + two(t % 60);
  const setFill = input => input.style.setProperty('--fill', (input.value / input.max * 100) + '%');
  function label(id, text, key) {
    $(id).title = text + ' (' + key + ')';
    $(id).setAttribute('aria-label', text);
  }

  let film, mode = 0, rendered = -1, drawing = false, failed = false;
  let cover = true, waiting = false, scrubbing = false, resumeDrag = false;
  let duration = Number(seek.max), raf = 0, hideTimer;
  const running = () => waiting || !sound.paused;
  const position = () => scrubbing ? +seek.value : sound.currentTime;
  // 给媒体时钟的微秒级舍入留出余量，避免逐帧定位时回落到上一帧。
  const frame = () => cover ? poster : clamp(Math.floor(position() * fps + .001), 0, last);
  const key = () => modes.length * frame() + mode;
  const chapter = t => shots.findLastIndex(([at]) => t >= at);

  let noticeTimer, details = false, sampleTime = 0, drawn = 0, rate = 0, info;
  function report() {
    stats.hidden = !details && (!mode || mode === 4);
    if (stats.hidden || !info) return;
    const text = [];
    if (details) {
      text.push(film.backend, '第 ' + (info.index+1) + ' 帧');
      if (running() && rate) text.push(rate.toFixed(1) + ' fps');
    }
    if (mode && mode !== 4) text.push(info.vertices.toLocaleString() + ' 顶点',info.triangles.toLocaleString() + ' 三角形');
    stats.textContent = text.join('　');
  }
  function record(result,index) {
    info = {...result,index};
    const now = performance.now();
    if (!sampleTime || !running()) {
      sampleTime = now;
      drawn = 0;
      rate = 0;
    } else {
      drawn++;
      if (now-sampleTime >= 1500) {
        rate = drawn*1000/(now-sampleTime);
        sampleTime = now;
        drawn = 0;
      }
    }
    report();
  }
  function tip(text) {
    notice.textContent = text;
    notice.hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { notice.hidden = true; }, 3400);
  }

  function fail(error) {
    failed = true;
    stop();
    $('#error').hidden = false;
    $('#error').textContent = '无法播放 · ' + (error?.message || String(error));
  }

  // 加载分片或拖动时最多保留一次绘制。完成后直接追上音频时间，不排队补帧。
  async function paint() {
    if (failed || drawing || !film) return;
    const target = key();
    if (target !== rendered) {
      drawing = true;
      try {
        const result = await film.draw(Math.floor(target / modes.length), mode);
        if (result) {
          rendered = target;
          record(result,Math.floor(target/modes.length));
          if (cover && begin.disabled) {
            begin.disabled = false;
            $('#begin span').textContent = '播放全片';
          }
        }
      } catch (error) {
        if (error.legacy) {
          if (mode === 4) {
            setMode(0);
            tip('对比需要相邻的 CodeMV 文件夹，已回到 4K 成片。');
          }
        } else fail(error);
      } finally {
        drawing = false;
      }
      if (failed) return;
      if (key() !== rendered) {
        requestAnimationFrame(paint);
        return;
      }
    }
    // 跳转和首次播放时先绘制落点，再启动音轨。
    if (waiting) {
      waiting = false;
      sound.play().catch(error => {
        if (error.name === 'AbortError') return;
        if (error.name === 'NotAllowedError') stop();
        else fail(error);
      });
    }
  }

  function update() {
    const t = position();
    if (!scrubbing) seek.value = t;
    setFill(seek);
    const time = clock(t);
    if ($('#now').textContent !== time) {
      $('#now').textContent = time;
      seek.setAttribute('aria-valuetext', time);
    }
    paint();
  }
  function tick() {
    if (sound.paused) return;
    update();
    raf = requestAnimationFrame(tick);
  }
  function state() {
    stage.classList.toggle('running', running());
    sampleTime = 0;
    report();
    label('#play', running() ? '暂停' : '播放', '空格');
    show();
  }
  function stop() {
    waiting = false;
    sound.pause();
    cancelAnimationFrame(raf);
    state();
  }
  function go(t, play = true) {
    if (failed || !film) return;
    stop();
    resetSpot();
    cover = scrubbing = false;
    stage.classList.remove('cover');
    closeList();
    sound.currentTime = clamp(t, 0, last / fps);
    waiting = play;
    state();
    update();
  }
  function toggle() {
    if (scrubbing || failed) return;
    if (running()) { stop(); update(); }
    else go(cover || sound.ended ? 0 : sound.currentTime);
  }
  function inspect() {
    if (cover) go(poster / fps, false);
  }
  function setMode(next) {
    mode = next;
    modes.forEach((button, i) => button.setAttribute('aria-pressed', i === mode));
    split.hidden = mode < 3;
    split.setAttribute('aria-label', mode === 4 ? '第一版与 4K 重绘分界线' : '线框与成片分界线');
    report();
    $('#sideNames').hidden = $('#detailsNav').hidden = mode !== 4;
    if (mode) inspect();
    show();
    paint();
  }
  function moveSplit(ratio) {
    ratio = clamp(ratio, .04, .96);
    stage.style.setProperty('--cut', (100*ratio) + '%');
    $('#sideNames').classList.toggle('farLeft',ratio < .17);
    $('#sideNames').classList.toggle('farRight',ratio > .83);
    split.setAttribute('aria-valuenow', Math.round(100*ratio));
    film?.setSplit(ratio);
  }
  split.onpointerdown = e => {
    split.setPointerCapture(e.pointerId);
    show();
  };
  split.onpointermove = e => {
    if (!split.hasPointerCapture(e.pointerId)) return;
    const rect = stage.getBoundingClientRect();
    moveSplit((e.clientX - rect.left) / rect.width);
    show();
  };
  split.onkeydown = e => {
    if (!['ArrowLeft','ArrowRight'].includes(e.key)) return;
    e.stopPropagation();
    e.preventDefault();
    moveSplit((Number(split.getAttribute('aria-valuenow')) + (e.key==='ArrowLeft' ? -2 : 2)) / 100);
    show();
  };
  // 坐标相对于原始构图。改变倍率时保持指针下方的细节在同一屏幕位置。
  let view = {x:.5,y:.5,z:1}, drag, dragged = false, wheelTick = 0;
  function setView(x,y,z) {
    if (z !== 4 && spot >= 0) resetSpot();
    const edge = .5/z;
    view = {x:clamp(x,edge,1-edge), y:clamp(y,edge,1-edge), z};
    film?.setCamera(view);
    $('#zoom span').textContent = z+'×';
    zoom.setAttribute('aria-label','当前 '+z+' 倍，'+(z===4?'重置画面':'放大画面'));
    stage.classList.toggle('magnified',z>1);
    show();
  }
  function magnify(z, u=.5, v=.5) {
    z = clamp(z,1,4);
    if (z === view.z) return;
    inspect();
    const shift = 1/view.z - 1/z;
    setView(view.x+(u-.5)*shift,view.y+(v-.5)*shift,z);
  }
  const nextZoom = () => magnify(view.z===4 ? 1 : view.z*2);
  zoom.onclick = nextZoom;
  stage.addEventListener('wheel', e => {
    if (e.ctrlKey || e.metaKey || e.target.closest('#controls') || !e.deltaY) return;
    e.preventDefault();
    if (performance.now() < wheelTick) return;
    wheelTick = performance.now() + 130;
    const r = stage.getBoundingClientRect();
    magnify(view.z * (e.deltaY < 0 ? 2 : .5),(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height);
  },{passive:false});
  canvas.onpointerdown = e => {
    dragged = false;
    if (view.z === 1 || e.button !== 0 || !e.isPrimary) return;
    canvas.setPointerCapture(e.pointerId);
    drag = {x:e.clientX,y:e.clientY,from:view,r:canvas.getBoundingClientRect()};
    stage.classList.add('dragging');
  };
  canvas.onpointermove = e => {
    if (!drag || !canvas.hasPointerCapture(e.pointerId)) return;
    const dx = e.clientX-drag.x, dy = e.clientY-drag.y;
    if (!dragged && Math.hypot(dx,dy) < 3) return;
    dragged = true;
    setView(drag.from.x-dx/drag.r.width/view.z,drag.from.y-dy/drag.r.height/view.z,view.z);
  };
  canvas.onlostpointercapture = () => { drag = null; stage.classList.remove('dragging'); };

  function show() {
    stage.classList.remove('quiet');
    clearTimeout(hideTimer);
    if (running() && !scrubbing && list.hidden) {
      hideTimer = setTimeout(() => stage.classList.add('quiet'), 2300);
    }
  }
  function closeList() {
    list.hidden = true;
    chapters.setAttribute('aria-expanded', 'false');
    show();
  }
  function toggleList() {
    if (!list.hidden) return closeList();
    list.hidden = false;
    chapters.setAttribute('aria-expanded', 'true');
    const active = cover ? -1 : chapter(position());
    [...list.children].forEach((b, i) => b.setAttribute('aria-current', i === active));
    list.scrollTop = active < 1 ? 0 : list.children[active].offsetTop - list.clientHeight / 2;
    show();
  }
  shots.forEach(([t, name]) => {
    const button = document.createElement('button');
    const time = document.createElement('time');
    time.textContent = clock(t);
    button.append(time, name);
    button.onclick = () => go(t);
    list.append(button);
    if (t) {
      const mark = document.createElement('i');
      mark.style.left = (t / duration * 100) + '%';
      $('#markers').append(mark);
    }
  });
  function adjustVolume(v) {
    sound.muted = false;
    sound.volume = clamp(v, 0, 1);
  }
  function updateVolume() {
    const silent = sound.muted || !sound.volume;
    volume.value = silent ? 0 : sound.volume;
    setFill(volume);
    stage.classList.toggle('muted', silent);
    label('#mute', silent ? '取消静音' : '静音', 'M');
  }
  function mute() {
    if (!sound.volume) adjustVolume(1);
    else sound.muted = !sound.muted;
  }
  function fullscreen() {
    if (!document.fullscreenEnabled) return;
    const action = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    action.catch(() => { $('#full').hidden = true; });
  }

  sound.onplay = () => {
    state();
    cancelAnimationFrame(raf);
    tick();
  };
  sound.onpause = state;
  sound.onended = () => {
    stop();
    cover = true;
    setView(.5,.5,1);
    setMode(0);
    stage.classList.add('cover');
    $('#begin span').textContent = '重新播放';
    paint();
  };
  sound.onvolumechange = updateVolume;
  sound.onloadedmetadata = () => {
    if (!Number.isFinite(sound.duration)) return;
    duration = sound.duration;
    seek.max = duration;
    $('#length').textContent = $('#begin time').textContent = clock(duration);
  };
  sound.onerror = () => fail('请检查同目录下的 music.m4a 文件');
  seek.oninput = () => {
    if (!scrubbing) {
      resumeDrag = running();
      scrubbing = true;
      stop();
    }
    update();
  };
  seek.onchange = () => go(+seek.value, resumeDrag);
  seek.onpointercancel = () => { if (scrubbing) go(+seek.value, resumeDrag); };
  seek.onpointermove = event => {
    const rect = seek.getBoundingClientRect();
    const ratio = clamp((event.clientX - rect.left) / rect.width, 0, 1);
    preview.hidden = false;
    preview.style.left = clamp(ratio * 100, 5, 95) + '%';
    preview.textContent = clock(duration * ratio);
  };
  seek.onpointerleave = () => { preview.hidden = true; };
  volume.oninput = () => adjustVolume(+volume.value);
  modes.forEach((button, i) => button.onclick = () => setMode(i));
  begin.onclick = $('#play').onclick = toggle;
  $('#mute').onclick = mute;
  $('#full').hidden = !document.fullscreenEnabled;
  $('#full').onclick = fullscreen;
  document.onfullscreenchange = () => label('#full', document.fullscreenElement ? '退出全屏' : '全屏', 'F');
  chapters.onclick = toggleList;
  stage.onpointermove = event => { if (event.pointerType !== 'touch') show(); };
  stage.onfocusin = show;
  stage.onclick = event => {
    if (event.target === canvas && dragged) { dragged = false; return; }
    if (event.target.closest('#list, #chapters, #split, #detailsNav')) return;
    const opened = !list.hidden;
    if (opened) closeList();
    if (opened || event.target.closest('button, input, #controls')) return;
    if (stage.classList.contains('quiet') && event.pointerType === 'touch') show();
    else toggle();
  };
  document.onkeydown = e => {
    if (e.altKey || e.metaKey || e.ctrlKey) return;
    const k = e.key.toLowerCase();
    if (k === 'enter' && e.target.matches('button')) return;
    const actions = {
      ' ': toggle, k: toggle, f: fullscreen, m: mute, c: toggleList, escape: closeList,
      g: () => setMode((mode + 1) % modes.length),
      1: () => setMode(0), 2: () => setMode(1), 3: () => setMode(2), 4: () => setMode(3),
      5: () => setMode(4), z: nextZoom, 0: () => magnify(1),
      h: () => { closeList(); stage.classList.add('quiet'); },
      '[': () => focusSpot(-1), ']': () => focusSpot(1),
      d: () => { details = !details; stage.classList.toggle('details',details); report(); },
      arrowleft: () => go((cover ? 0 : position()) - 5, cover || running()),
      arrowright: () => go((cover ? 0 : position()) + 5, cover || running()),
      arrowup: () => adjustVolume(sound.volume + .05),
      arrowdown: () => adjustVolume(sound.volume - .05),
      ',': () => go((frame() - 1) / fps, false),
      '.': () => go((frame() + 1) / fps, false)
    };
    if (!Object.hasOwn(actions, k)) return;
    e.preventDefault();
    show();
    if (!e.repeat || k.startsWith('arrow') || k === ',' || k === '.') actions[k]();
  };

  try {
    updateVolume();
    film = window.createFilm(canvas);
    if (sound.error) sound.onerror();
    else paint();
  } catch (error) {
    fail(error);
  }
})();
