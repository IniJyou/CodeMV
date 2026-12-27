// 分片 -> 带颜色的顶点和索引 -> WebGL。播放器不读取原始视频。
(() => {
  'use strict';
  const FRAMES = 5908, GROUP = 12, LEGACY = 48;
  const options = typeof location === 'undefined' ? null : new URLSearchParams(location.search);
  const cache = [new Map(), new Map()], loading = new Map();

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

  // 逆变换见 src/mesh.cpp 的 encode。按顶点复原坐标、颜色和朝向一致的三角形。
  function decode(bytes, old=false) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const h = old ? 8 : 12;
    const n = old ? view.getUint16(4,true) : view.getUint32(4,true);
    const m = old ? view.getUint16(6,true) : view.getUint32(8,true);
    if (old ? n < 252 || n > 32000 || m !== 2*n-64 : n < 943 || n > 260000 || m !== 2*n-126) {
      throw Error('网格规模有误');
    }
    const xy = new Uint16Array(n * 2), rgba = new Uint8Array(n * 4);
    const idx = old ? new Uint16Array(m * 3) : new Uint32Array(m * 3);
    let p = h + n * 3;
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
      g += bytes[h+i]; rg += bytes[h+n+i]; bg += bytes[h+n+n+i];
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

  function unpack(data, first, count, old) {
    const view = new DataView(data), frames = [];
    let p = 0;
    for (let i=first; i<Math.min(first+count,5908); i++) {
      const size = view.getUint32(p,true);
      if (size < (old ? 8 : 12) || p+size > data.byteLength) throw Error('帧长度错误');
      frames.push(decode(new Uint8Array(data,p,size),old));
      p += size;
    }
    if (p !== data.byteLength) throw Error('分片长度错误');
    return frames;
  }

  // Node 端直接调用网页的实际解码代码，检查所有分片。
  if (typeof window === 'undefined') {
    module.exports = {unzip, decode, unpack};
    return;
  }

  async function convert({id, url, text, old, count}) {
    // 本机 HTTP 预览可以在 Worker 里直接读分片。双击打开时走 script 回调。
    if (!text) {
      const r = await fetch(url);
      if (!r.ok) throw Error('分片 ' + id + ' 无法读取');
      const body = (await r.text()).trim();
      const head = 'window.feedMesh(' + id + ',"';
      if (!body.startsWith(head) || !body.endsWith('");')) throw Error('分片格式有误');
      text = body.slice(head.length, -3);
    }
    return unpack(await unzip(text), id*count, count, old);
  }

  let worker;
  function finish(key, frames, error) {
    const item = loading.get(key);
    if (!item) return;
    loading.delete(key);
    const {old,id} = item.data;
    if (error) {
      const reason = new Error('分片 ' + id + ' 加载失败 · ' + error);
      reason.legacy = old;
      item.reject(reason);
      return;
    }
    const store = cache[+old];
    if (store.size >= (old ? 2 : 4)) store.delete(store.keys().next().value);
    store.set(id, frames);
    item.resolve(frames);
  }
  function dispatch(item) {
    if (worker) worker.postMessage(item.data);
    else convert(item.data).then(f=>finish(item.data.key, f),e=>finish(item.data.key,null,e.message));
  }
  function setupWorker() {
    const code = [unzip,decode,unpack,convert].map(fn=>fn.toString()).join('\n') + `
      onmessage = async ({data}) => {
        const key = data.key;
        try {
          const frames = await convert(data);
          const buffers = frames.flatMap(f => [f.xy.buffer,f.rgba.buffer,f.idx.buffer]);
          postMessage({key, frames}, buffers);
        } catch (e) { postMessage({key, error:e.message}); }
      };
    `;
    const url = URL.createObjectURL(new Blob([code],{type:'text/javascript'}));
    try {
      worker = new Worker(url);
      worker.onmessage = ({data}) => finish(data.key,data.frames,data.error);
      worker.onerror = () => {
        worker.terminate();
        worker = null;
        for (const item of loading.values()) if (item.data.text || item.data.url) dispatch(item);
      };
    } catch { worker = null; }
    finally { URL.revokeObjectURL(url); }
  }

  window.feedMesh = (id,text) => {
    const key = Number(document.currentScript?.dataset.key);
    const item = loading.get(key);
    if (!item || item.data.id !== id) return;
    item.data.text = text;
    dispatch(item);
  };

  function group(id, old=false) {
    const store = cache[+old];
    if (store.has(id)) {
      const frames = store.get(id);
      store.delete(id);
      store.set(id,frames);
      return frames;
    }
    const key = old ? 1000+id : id;
    if (loading.has(key)) return loading.get(key).promise;
    const item = {data:{id,old,key,count:old?LEGACY:GROUP}};
    item.promise = new Promise((resolve,reject)=>Object.assign(item,{resolve,reject}));
    loading.set(key,item);
    const src = (old ? '../CodeMV/mesh/' : 'mesh/') + String(id).padStart(3,'0') + '.js';
    if (location.protocol === 'file:' || options.has('script')) {
      const script = document.createElement('script');
      script.src = src;
      script.dataset.key = key;
      script.onload = script.onerror = () => {
        script.remove();
        if (!item.data.text) finish(key,null,'请检查 ' + src);
        script.onload = script.onerror = null;
      };
      document.head.appendChild(script);
    } else {
      item.data.url = new URL(src,location.href).href;
      dispatch(item);
    }
    return item.promise;
  }
  function preload(id, old=false) {
    if (id*(old?LEGACY:GROUP) >= FRAMES || cache[+old].has(id) || loading.size >= 3) return;
    group(id,old).catch(()=>{}); // 跳转时还会重试，未使用的预读失败不打断播放。
  }

  function gpu(gl) {
    const vertex = `#version 300 es
      layout(location=0) in vec2 pos;
      layout(location=1) in vec3 paint;
      uniform vec3 camera;
      uniform vec2 dimensions;
      out vec3 rgb;
      out vec3 bary;
      void main() {
        // 坐标在文件中偏移了一个像素；OpenGL 像素中心位于半整数处。
        vec2 uv = ((pos-0.5)/dimensions-camera.xy)*camera.z + 0.5;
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
        float edge = 1.0-smoothstep(0.0,1.65,min(dist.x,min(dist.y,dist.z)));
        float weight = mix(0.36,1.0,smoothstep(0.0,4.0,radius));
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
    const cameraId = gl.getUniformLocation(program,'camera');
    const dimensions = gl.getUniformLocation(program,'dimensions');
    const positions = gl.createBuffer(), colors = gl.createBuffer(), indices = gl.createBuffer();
    function attribute(slot, buffer, size, type) {
      gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
      gl.enableVertexAttribArray(slot);
      gl.vertexAttribPointer(slot, size, type, slot===1, 0, 0);
    }
    attribute(0, positions, 2, gl.UNSIGNED_SHORT);
    attribute(1, colors, 4, gl.UNSIGNED_BYTE);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,indices);
    let coords = new Uint32Array(0), paints = new Uint32Array(0);
    function draw({xy,rgba,idx},mode,old) {
      gl.uniform2f(dimensions,old?1920:3840,old?1080:2160);
      gl.uniform1i(modeId, mode);
      if (mode) {
        // 展开三个角，着色器可以按 gl_VertexID 为每个角分配重心坐标。
        if (coords.length < idx.length) {
          coords = new Uint32Array(Math.max(idx.length,864000));
          paints = new Uint32Array(coords.length);
        }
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
        gl.drawElements(gl.TRIANGLES,idx.length,old?gl.UNSIGNED_SHORT:gl.UNSIGNED_INT,0);
      }
    }
    return (frame,mode,split,view,previous) => {
      gl.uniform3f(cameraId,view.x,view.y,view.z);
      const cut = Math.round(split*gl.drawingBufferWidth);
      gl.uniform1f(splitId,cut);
      if (mode !== 4) return draw(frame,mode,false);
      // 两代网格共用一个相机、一个像素矩阵，剪裁区各只着色一次。
      gl.enable(gl.SCISSOR_TEST);
      gl.scissor(0,0,cut,gl.drawingBufferHeight);
      draw(previous,0,true);
      gl.scissor(cut,0,gl.drawingBufferWidth-cut,gl.drawingBufferHeight);
      draw(frame,0,false);
      gl.disable(gl.SCISSOR_TEST);
    };
  }

  window.createFilm = function(canvas) {
    if (!window.DecompressionStream) throw Error('请使用支持 DecompressionStream 的新版浏览器');
    setupWorker();
    const gl = !options.has('cpu') && canvas.getContext('webgl2',{alpha:false,depth:false,stencil:false,antialias:false});
    let render = gl ? gpu(gl) : window.createSoftwareRenderer(canvas);
    let current, previous, lastMode, redraw=0, lastIndex=-1, oldIndex=-1;
    let split = 0.5, camera = {x:.5,y:.5,z:1};
    function show() {
      redraw = 0;
      if (current) return render(current,lastMode,split,camera,previous);
    }
    function invalidate() {
      if (!redraw) redraw = requestAnimationFrame(show);
    }
    canvas.addEventListener('webglcontextlost', e => e.preventDefault());
    canvas.addEventListener('webglcontextrestored', () => { render = gpu(gl); invalidate(); });
    return {
      backend: gl ? 'WebGL 2' : 'Canvas 2D',
      setSplit(ratio) {
        split = ratio;
        if (lastMode >= 3) invalidate();
      },
      setCamera(view) {
        camera = view;
        invalidate();
      },
      async draw(index, mode=0) {
        const id = Math.floor(index/GROUP), oldId = Math.floor(index/LEGACY);
        const next = index !== lastIndex ? group(id) : null;
        if (mode === 4 && index !== oldIndex) {
          const [pack,legacy] = await Promise.all([next,group(oldId,true)]);
          previous = legacy[index % LEGACY];
          oldIndex = index;
          if (pack) current = pack[index % GROUP];
        } else if (next) current = (await next)[index % GROUP];
        lastIndex = index;
        lastMode = mode;
        if (redraw) cancelAnimationFrame(redraw);
        await show();
        if (index === 1002) preload(0);
        preload(id+1);
        if (index % GROUP >= 5) preload(id+2);
        if (mode === 4 && index % LEGACY >= 14) preload(oldId+1,true);
        return {vertices:current.vertices,triangles:current.triangles};
      }
    };
  };
})();
