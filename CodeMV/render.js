// 分片 -> 带颜色的顶点和索引 -> WebGL。播放器不读取原始视频。
(() => {
  'use strict';
  const FRAMES = Number(globalThis.document?.documentElement.dataset.frames) || 5908, GROUP = 48;
  const cache = new Map(), loading = new Map();

  async function unzip(base64) {
    let bytes;
    if (Uint8Array.fromBase64) bytes = Uint8Array.fromBase64(base64);
    else {
      const str = atob(base64);
      bytes = new Uint8Array(str.length);
      for (let i = 0; i < str.length; ++i) bytes[i] = str.charCodeAt(i);
    }
    const decoded = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
    return new Response(decoded).arrayBuffer();
  }

  // 由内联 Worker 解压，避免每两秒阻塞主线程。无网络依赖，也支持 file://。
  let worker;
  function finished(id, data, error) {
    const item = loading.get(id);
    if (!item) return;
    loading.delete(id);
    if (error) { item.reject(new Error('分片 ' + id + ' 读取失败 · ' + error)); return; }
    try {
      const view = new DataView(data), frames = [];
      let p = 0;
      const count = Math.min(GROUP, FRAMES - id * GROUP);
      for (let f = 0; f < count; ++f) {
        const size = view.getUint32(p, true);
        if (size < 8 || p + size > data.byteLength) throw Error('帧长度错误');
        frames.push(new Uint8Array(data, p, size));
        p += size;
      }
      if (p !== data.byteLength) throw Error('分片长度错误');
      // 当前组及邻近的组驻留。长时间播放也无需保存全片网格。
      if (cache.size >= 4) cache.delete(cache.keys().next().value);
      cache.set(id, frames);
      item.resolve(frames);
    } catch (e) { item.reject(e); }
  }
  function setupWorker() {
    const code = unzip.toString() + `
      onmessage = async ({data: {id, text}}) => {
        try {
          const data = await unzip(text);
          postMessage({id, data}, [data]);
        } catch (e) { postMessage({id, error: e.message}); }
      };
    `;
    const url = URL.createObjectURL(new Blob([code], {type:'text/javascript'}));
    try {
      worker = new Worker(url);
      worker.onmessage = ({data}) => finished(data.id, data.data, data.error);
      worker.onerror = () => {
        worker.terminate();
        worker = null;
        for (const [id, item] of loading) if (item.text) unpack(id, item.text);
      };
    } catch { worker = null; }
    finally { URL.revokeObjectURL(url); }
  }
  function unpack(id, text) {
    const item = loading.get(id);
    if (!item) return;
    item.text = text;
    if (worker) worker.postMessage({id, text});
    else unzip(text).then(data => finished(id, data), e => finished(id, null, e));
  }
  // Node 校验程序复用网页实际使用的解包和解码函数。
  if (typeof window === 'undefined') {
    module.exports = {unzip, decode};
    return;
  }
  window.feedMesh = unpack;

  function group(id) {
    if (cache.has(id)) {
      const frames = cache.get(id);
      cache.delete(id);
      cache.set(id, frames);
      return frames;
    }
    if (loading.has(id)) return loading.get(id).promise;
    const item = {};
    item.promise = new Promise((resolve, reject) => Object.assign(item, {resolve, reject}));
    loading.set(id, item);
    const script = document.createElement('script');
    script.src = 'mesh/' + String(id).padStart(3,'0') + '.js';
    script.onload = script.onerror = () => {
      script.remove();
      if (!item.text) finished(id, null, '请检查 ' + script.getAttribute('src'));
    };
    document.head.appendChild(script);
    return item.promise;
  }
  function preload(id) {
    if (id * GROUP >= FRAMES || cache.has(id) || loading.has(id) || loading.size >= 2) return;
    group(id).catch(() => {});  // 预读失败时，跳转到对应分片会重试并提示。
  }

  // 逆变换见 src/mesh.cpp 的 encode。按顶点复原坐标、颜色和朝向一致的三角形。
  function decode(bytes) {
    const n = bytes[4] | bytes[5] << 8, m = bytes[6] | bytes[7] << 8;
    const xy = new Uint16Array(n * 2), rgba = new Uint8Array(n * 4);
    const idx = new Uint16Array(m * 3);
    let p = 8 + n * 3;
    function read() {
      let v = bytes[p++];
      if (v < 128) return v;
      v = (v & 127) | bytes[p++] << 7;
      if (v < 16384) return v;
      return (v & 16383) | bytes[p++] << 14;
    }
    const delta = v => (v >>> 1) ^ -(v & 1);
    let x = 0, y = 0, g = 0, rg = 0, bg = 0;
    for (let i = 0; i < n; i++) {
      g += bytes[8+i]; rg += bytes[8+n+i]; bg += bytes[8+n+n+i];
      rgba[4*i] = g + rg; rgba[4*i+1] = g; rgba[4*i+2] = g + bg; rgba[4*i+3] = 255;
      xy[2*i] = x += delta(read());
      xy[2*i+1] = y += delta(read());
    }
    const counts = p;
    let j = 0;
    p += n;
    for (let i = 0; i < n; i++) {
      for (let left = bytes[counts+i]; left > 0; --left) {
        idx[j++] = i;
        idx[j++] = i + read();
        idx[j++] = i + read();
      }
    }
    if (j !== idx.length || p !== bytes.length) throw Error('三角形数据不完整');
    return {xy, rgba, idx, vertices:n, triangles:m};
  }

  function gpu(gl) {
    const vertex = `#version 300 es
      layout(location=0) in vec2 pos;
      layout(location=1) in vec3 paint;
      out vec3 rgb;
      out vec3 bary;
      void main() {
        // 坐标在文件中偏移了一个像素；OpenGL 像素中心位于半整数处。
        vec2 uv = (pos-0.5)/vec2(1920.0,1080.0);
        gl_Position = vec4(uv * vec2(2.0,-2.0) + vec2(-1.0,1.0), 0.0, 1.0);
        rgb = paint;
        int k = gl_VertexID % 3;
        bary = k==0 ? vec3(1,0,0) : k==1 ? vec3(0,1,0) : vec3(0,0,1);
      }`;
    const fragment = `#version 300 es
      precision highp float;
      in vec3 rgb;
      in vec3 bary;
      uniform int mode;
      uniform float split;
      out vec4 result;
      void main() {
        if (mode == 0 || (mode == 3 && gl_FragCoord.x >= split)) { result = vec4(rgb,1.0); return; }
        // 重心坐标除以其梯度得到到三条边的像素距离。对密集区域的线条降低亮度。
        vec3 dx = dFdx(bary), dy = dFdy(bary);
        vec3 slope = max(vec3(0.00001),sqrt(dx*dx+dy*dy));
        vec3 dist = bary/slope;
        float radius = 1.0 / (slope.x + slope.y + slope.z);
        float edge = 1.0-smoothstep(0.0,1.02,min(dist.x,min(dist.y,dist.z)));
        float weight = mix(0.36,1.0,smoothstep(0.0,2.5,radius));
        if(mode == 1) {
          vec3 ink = mix(vec3(0.87,0.99,1.0),vec3(0.04,0.15,0.26),
                        smoothstep(0.26,0.78,dot(rgb,vec3(0.25,0.6,0.15))));
          result = vec4(mix(rgb,ink,0.48*weight*edge),1.0);
        } else {
          vec3 ink = mix(vec3(0.24,0.78,0.98),vec3(0.89,0.98,1.0),rgb);
          result = vec4(mix(vec3(0.024,0.067,0.13),ink,edge*(0.35+weight*0.65)),1.0);
        }
      }`;
    const program = gl.createProgram();
    for (const [type, text] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, text);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
      gl.attachShader(program, s);
      gl.deleteShader(s);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    gl.disable(gl.DITHER);
    const modeId = gl.getUniformLocation(program, 'mode');
    const splitId = gl.getUniformLocation(program, 'split');
    const positions = gl.createBuffer(), colors = gl.createBuffer(), indices = gl.createBuffer();
    function attribute(slot, buffer, size, type) {
      gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
      gl.enableVertexAttribArray(slot);
      gl.vertexAttribPointer(slot, size, type, slot===1, 0, 0);
    }
    attribute(0, positions, 2, gl.UNSIGNED_SHORT);
    attribute(1, colors, 4, gl.UNSIGNED_BYTE);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,indices);
    const coords = new Uint32Array(3*64000), paints = new Uint32Array(3*64000);
    return function draw(xy,rgba,idx,mode,split) {
      gl.uniform1f(splitId, split * gl.drawingBufferWidth);
      gl.uniform1i(modeId, mode);
      if (mode) {
        // 展开三个角，着色器可以按 gl_VertexID 为每个角分配重心坐标。
        const a = new Uint32Array(xy.buffer), b = new Uint32Array(rgba.buffer);
        for (let i=0; i<idx.length; ++i) { coords[i]=a[idx[i]]; paints[i]=b[idx[i]]; }
        xy = coords.subarray(0,idx.length);
        rgba = paints.subarray(0,idx.length);
      }
      gl.bindBuffer(gl.ARRAY_BUFFER,positions);
      gl.bufferData(gl.ARRAY_BUFFER,xy,gl.STREAM_DRAW);
      gl.bindBuffer(gl.ARRAY_BUFFER,colors);
      gl.bufferData(gl.ARRAY_BUFFER,rgba,gl.STREAM_DRAW);
      if (mode) gl.drawArrays(gl.TRIANGLES,0,idx.length);
      else {
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,idx,gl.STREAM_DRAW);
        gl.drawElements(gl.TRIANGLES,idx.length,gl.UNSIGNED_SHORT,0);
      }
    };
  }

  window.createFilm = function(canvas) {
    if (!window.DecompressionStream) throw Error('请使用支持 DecompressionStream 的新版浏览器');
    setupWorker();
    const gl = canvas.getContext('webgl2',{alpha:false,depth:false,stencil:false,antialias:false});
    let render = gl ? gpu(gl) : window.createSoftwareRenderer(canvas);
    let cachedFrame, lastMode, seq=0, lastIndex=-1;
    let split = 0.4;
    const show = () => render(cachedFrame.xy,cachedFrame.rgba,cachedFrame.idx,lastMode,split);
    canvas.addEventListener('webglcontextlost', e => e.preventDefault());
    canvas.addEventListener('webglcontextrestored', () => {
      render = gpu(gl);
      if (cachedFrame) show();
    });
    return {
      setSplit(position) {
        split = position;
        if (cachedFrame && lastMode === 3) show();
      },
      async draw(index, mode=0) {
        const request = ++seq;
        const id = Math.floor(index/GROUP);
        if (lastIndex !== index) {
          const pack = cache.get(id) || await group(id);
          if (request !== seq) return null;
          cachedFrame = decode(pack[index % GROUP]);
          lastIndex = index;
        }
        lastMode = mode;
        show();
        if (index === 1002) preload(0);
        else if (index % GROUP >= 18) preload(id+1);
        return {vertices:cachedFrame.vertices, triangles:cachedFrame.triangles};
      }
    };
  };
})();
