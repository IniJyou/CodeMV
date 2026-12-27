// 兼容没有 WebGL 2 的浏览器。每个线程仅负责指定的水平区域，仍按 4K 逐像素着色。
function createBand(width, fullHeight, top, bottom) {
  'use strict';
  const littleEndian = new Uint8Array(Uint32Array.of(1).buffer)[0] === 1;
  const height = bottom - top;
  let pixels, coverage;

  function fill(xy, color, idx, xMin, xMax) {
    for (let i = 0; i < idx.length; i += 3) {
      let a = idx[i] * 2, b = idx[i + 1] * 2, c = idx[i + 2] * 2, swap;
      if (xy[a + 1] > xy[b + 1]) { swap = a; a = b; b = swap; }
      if (xy[b + 1] > xy[c + 1]) { swap = b; b = c; c = swap; }
      if (xy[a + 1] > xy[b + 1]) { swap = a; a = b; b = swap; }
      // 还原像素中心坐标。最外圈顶点在画布外一像素处。
      const ax = xy[a] - 1, ay = xy[a + 1] - 1 - top;
      const bx = xy[b] - 1, by = xy[b + 1] - 1 - top;
      const cx = xy[c] - 1, cy = xy[c + 1] - 1 - top;
      if (ay >= height || cy <= 0) continue;
      const ab = by - ay, ac = cy - ay;
      const area = (bx - ax) * ac - (cx - ax) * ab;
      if (!area) continue;
      a *= 2; b *= 2; c *= 2;

      // 沿长边 AC 和横向各求一次颜色梯度，行内只需累加。
      const slope = (cx - ax) / ac;
      const ra = color[a], ga = color[a + 1], ba = color[a + 2];
      const ry = (color[c] - ra) / ac;
      const gy = (color[c + 1] - ga) / ac;
      const byColor = (color[c + 2] - ba) / ac;
      const scale = ac / area;
      const rx = (color[b] - ra - ab * ry) * scale;
      const gx = (color[b + 1] - ga - ab * gy) * scale;
      const blueX = (color[b + 2] - ba - ab * byColor) * scale;
      for (let half = 0; half < 2; ++half) {
        const x0 = half ? bx : ax, y0 = half ? by : ay;
        const y1 = half ? cy : by;
        if (y0 === y1) continue;
        const shortSlope = ((half ? cx : bx) - x0) / (y1 - y0);
        const stop = Math.min(y1, height);
        for (let y = Math.max(0, Math.ceil(y0)); y < stop; ++y) {
          const dy = y - ay;
          const u = ax + dy * slope, v = x0 + (y - y0) * shortSlope;
          // 左闭右开，避免相邻三角形在共享边上重复着色。
          const left = Math.max(xMin, Math.ceil(Math.min(u, v) - 1e-7));
          const right = Math.min(xMax, Math.ceil(Math.max(u, v) - 1e-7));
          const dx = left - u;
          let r = ra + .5 + dy * ry + dx * rx;
          let g = ga + .5 + dy * gy + dx * gx;
          let blue = ba + .5 + dy * byColor + dx * blueX;
          const end = y * width + right;
          for (let p = y * width + left; p < end; ++p) {
            pixels[p] = 0xff000000 | r | (g << 8) | (blue << 16);
            r += rx; g += gx; blue += blueX;
          }
        }
      }
    }
  }

  // 沿跨度较大的坐标轴步进，用相邻两点的覆盖率抗锯齿。
  function edge(xy, a, b) {
    const x = Math.round(xy[a * 2]) - 1, y = Math.round(xy[a * 2 + 1]) - 1 - top;
    const dx = Math.round(xy[b * 2]) - 1 - x, dy = Math.round(xy[b * 2 + 1]) - 1 - top - y;
    if ((x<0 && x+dx<0) || (x>=width && x+dx>=width) ||
        (y<0 && y+dy<0) || (y>=height && y+dy>=height)) return;
    const steep = Math.abs(dy) > Math.abs(dx);
    const steps = Math.max(Math.abs(dx), Math.abs(dy));
    const delta = (steep ? dx : dy) / steps;
    const stride = steep ? width : 1, cross = steep ? 1 : width;
    const step = (steep ? dy : dx) < 0 ? -1 : 1;
    const limit = steep ? width : height, length = steep ? height : width;
    let u = steep ? y : x, v = steep ? x : y;
    for (let k = 0; k <= steps; ++k, u += step, v += delta) {
      if (u < 0 || u >= length) continue;
      const lo = Math.floor(v), p = u * stride + lo * cross;
      const fraction = Math.round((v - lo) * 255);
      if (lo >= 0 && lo < limit) coverage[p] = Math.max(coverage[p], 255 - fraction);
      if (lo >= -1 && lo + 1 < limit) coverage[p + cross] = Math.max(coverage[p + cross], fraction);
    }
  }

  function wires(xy, idx, only, split) {
    if (!coverage) coverage = new Uint8Array(pixels.length);
    else coverage.fill(0);
    // 相邻三角形的共享边方向相反，每条内部边画一次。
    for (let i = 0; i < idx.length; i += 3) {
      const a = idx[i], b = idx[i + 1], c = idx[i + 2];
      if (a < b) edge(xy, a, b);
      if (b < c) edge(xy, b, c);
      if (c < a) edge(xy, c, a);
    }
    const limit = Math.round(width * split);
    for (let i = 0; i < pixels.length; i++) {
      if (limit < width) {
        if (i % width >= limit) continue;
        pixels[i] = 0xff221106;
      }
      const amount = coverage[i];
      if (!amount) continue;
      const base = pixels[i];
      // 叠加模式下，亮背景用深蓝线，暗背景用浅青线。
      const ink = only ? 0xfde899 : (base & 0xff00) > 0x7900 ? 0x492504 : 0xffedb5;
      const w = only ? amount + 1 : (amount * .44) | 0;
      const rb = ((base & 0xff00ff) * (256 - w) + (ink & 0xff00ff) * w) >>> 8;
      const g = ((base & 0x00ff00) * (256 - w) + (ink & 0x00ff00) * w) >>> 8;
      pixels[i] = 0xff000000 | (rb & 0xff00ff) | (g & 0x00ff00);
    }
  }

  let buffer = new Float64Array(0);
  function camera(xy, view, old) {
    if (view.z === 1 && !old) return xy;
    if (buffer.length < xy.length) buffer = new Float64Array(xy.length);
    const scale = (old ? 2 : 1) * view.z;
    const x0 = (.5-view.x*view.z)*width+.5-.5*scale;
    const y0 = (.5-view.y*view.z)*fullHeight+.5-.5*scale;
    for (let i = 0; i < xy.length; i+=2) {
      buffer[i] = xy[i] * scale + x0;
      buffer[i+1] = xy[i+1] * scale + y0;
    }
    return buffer;
  }
  return function draw(output, current, mode, split, view, old) {
    pixels = new Uint32Array(output);
    let cut = 0;
    if (mode === 4) {
      cut = Math.round(width * split);
      fill(camera(old.xy,view,true),old.rgba,old.idx,0,cut);
      mode = 0;
    }
    const {rgba,idx} = current;
    const xy = camera(current.xy,view,false);
    if (mode === 2) pixels.fill(0xff221106);
    else fill(xy,rgba,idx,cut,width);
    if (mode) wires(xy, idx, mode >= 2, mode === 3 ? split : 1);
    if (!littleEndian) {
      for (let i = 0; i < pixels.length; i++) {
        const p = pixels[i];
        pixels[i] = (p << 24) | ((p & 0xff00) << 8) | ((p >>> 8) & 0xff00) | (p >>> 24);
      }
    }
    pixels = null;
  };
}

window.createSoftwareRenderer = function createSoftwareRenderer(canvas) {
  'use strict';
  const ctx = canvas.getContext('2d', {alpha:false});
  if (!ctx) throw new Error('浏览器无法创建 Canvas 2D 画布');
  const {width,height} = canvas;
  const cpu = typeof navigator === 'undefined' ? 1 : navigator.hardwareConcurrency || 1;
  const count = Math.min(4, Math.max(1, Math.floor(cpu/2)));
  const bands = [];
  let single, image, active, queued, completed;
  function serial(args) {
    if (!single) {
      single = createBand(width,height,0,height);
      image = ctx.createImageData(width,height);
    }
    single(image.data.buffer,...args);
    ctx.putImageData(image,0,0);
  }
  function dispose() {
    for (const band of bands) band.worker.terminate();
    bands.length = 0;
    const pending = [active,queued];
    active = queued = null;
    for (const item of pending) if (item) {
      try { serial(item.args); item.resolve(); } catch (e) { item.reject(e); }
    }
  }
  function begin(item) {
    active = item;
    completed = 0;
    try {
      for (const band of bands) band.worker.postMessage({args:item.args,buffer:band.buffer},[band.buffer]);
    } catch { dispose(); }
  }
  function done(band,buffer) {
    if (!bands.length) return;
    band.buffer = buffer;
    if (++completed !== bands.length) return;
    // 所有区域在同一次事件内上屏，以免在快速横移镜头中出现拼接线。
    try {
      for (const b of bands) {
        const data = new ImageData(new Uint8ClampedArray(b.buffer),width,b.rows);
        ctx.putImageData(data,0,b.top);
      }
      active.resolve();
    } catch (e) { active.reject(e); }
    active = null;
    if (queued) { const item = queued; queued = null; begin(item); }
  }
  if (count > 1 && typeof Worker !== 'undefined') {
    const code = createBand.toString() + `
      let draw;
      onmessage = ({data}) => {
        if (data.init) { draw = createBand(...data.init); return; }
        draw(data.buffer,...data.args);
        postMessage(data.buffer,[data.buffer]);
      };`;
    const url = URL.createObjectURL(new Blob([code],{type:'text/javascript'}));
    try {
      for (let i=0; i<count; ++i) {
        const top = Math.floor(height*i/count), bottom = Math.floor(height*(i+1)/count);
        const band = {top,rows:bottom-top,buffer:new ArrayBuffer(width*(bottom-top)*4),worker:new Worker(url)};
        bands.push(band);
        band.worker.onmessage = event => done(band,event.data);
        band.worker.onerror = dispose;
        band.worker.postMessage({init:[width,height,top,bottom]});
      }
    } catch { dispose(); }
    finally { URL.revokeObjectURL(url); }
  }
  return (...args) => {
    if (!bands.length) return serial(args);
    return new Promise((resolve,reject) => {
      const item = {args,resolve,reject};
      if (!active) begin(item);
      else {
        // 平移和拖动只需要显示最后一个位置。
        if (queued) queued.resolve();
        queued = item;
      }
    });
  };
};
