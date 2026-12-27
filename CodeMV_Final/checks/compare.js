'use strict';
(() => {
  const q=id=>document.getElementById(id);
  const canvases=Array.from(document.querySelectorAll('canvas'));
  const contexts=canvases.map(c=>c.getContext('2d',{alpha:false}));
  const seek=q('seek'), status=q('status'), zoom=q('zoom'), play=q('play');
  let frame=0,rate=1,epoch=0,queued=0,active,planes,pixels;
  let playing=!matchMedia('(prefers-reduced-motion:reduce)').matches, heat=false, enlarged=false;
  const tabs=samples.map(s=>{
    const b=document.createElement('button');
    b.textContent=s.title;
    b.onclick=()=>choose(s);
    q('scenes').append(b);
    return b;
  });
  const pct=(n,d)=>100*(1-n/d);
  const pad=x=>String(x).padStart(2,'0');
  function stamp(n){
    return pad(Math.floor(n/1440))+':'+pad(Math.floor(n/24)%60)+' · 第 '+(n+1)+' 帧';
  }
  function report(s){
    status.textContent=s;
    status.hidden=!s;
  }
  function transport(){
    play.disabled=seek.disabled=q('rate').disabled=heat || !planes;
    play.textContent=playing && !heat && planes?'暂停':'播放';
    q('heat').setAttribute('aria-pressed',String(heat));
    q('clip').setAttribute('aria-pressed',String(!heat));
    q('scale').hidden=!heat;
    q('rate').textContent=rate+'×';
    q('tip').textContent=heat?'近静止区域用统一的色标显示。两侧都用原片选取同一批像素。':active.tip;
  }
  function layout(){
    if(!active)return;
    for(const c of canvases){
      const box=c.parentElement;
      const fit=Math.min(box.clientWidth/active.w,box.clientHeight/active.h);
      c.style.width=active.w*fit+'px';
      c.style.height=active.h*fit+'px';
    }
  }
  // The black level and BT.709 matrix are the same for both sides.
  // One original 4:2:0 chroma sample is shared by the respective 2x2 luma block.
  function picture(src,out){
    const w=active.w,h=active.h,size=w*h;
    const y0=frame*size*1.5,u0=y0+size,v0=u0+size/4;
    for(let y=0,j=0;y<h;y++){
      let uv=(y>>1)*(w>>1);
      for(let x=0;x<w;x+=2,uv++){
        const u=src[u0+uv]-128,v=src[v0+uv]-128;
        const r=459*v+128,g=-55*u-136*v+128,b=541*u+128;
        let p=298*(src[y0+j]-16),k=j*4;
        out[k]=(p+r)>>8; out[k+1]=(p+g)>>8; out[k+2]=(p+b)>>8; out[k+3]=255;
        p=298*(src[y0+j+1]-16);
        out[k+4]=(p+r)>>8;out[k+5]=(p+g)>>8;out[k+6]=(p+b)>>8;out[k+7]=255;
        j+=2;
      }
    }
  }
  function chart(src,out){
    let i=active.w*active.h*active.k*1.5;
    for(let j=0;j<out.length;j+=4){
      out[j]=src[i++];out[j+1]=src[i++];out[j+2]=src[i++];out[j+3]=255;
    }
  }
  function paint(){
    if(!planes)return;
    for(let side=0;side<2;side++){
      (heat?chart:picture)(planes[side],pixels.data);
      contexts[side].putImageData(pixels,0,0);
    }
    seek.value=frame;
    q('time').textContent=heat?active.k+' 帧汇总':stamp(active.n+frame);
  }
  const loop=now=>{
    queued=0;
    if(!planes || !playing || heat || document.hidden)return;
    const f=Math.max(0,Math.floor((now-epoch)*rate*.024))%active.k;
    if(f!==frame){frame=f;paint();}
    queued=requestAnimationFrame(loop);
  };
  function sync(){
    if(queued)cancelAnimationFrame(queued);
    epoch=performance.now()-frame/(rate*.024);
    transport();
    paint();
    queued=requestAnimationFrame(loop);
  }
  function zoomAt(u=.5,v=.5){
    for(const c of canvases){
      c.style.transformOrigin=(Math.max(0,Math.min(1,u))*100)+'% '+(Math.max(0,Math.min(1,v))*100)+'%';
      c.style.transform=enlarged?'scale(2)':'none';
    }
  }
  for(const c of canvases){
    c.parentElement.addEventListener('pointermove',e=>{
      if(!enlarged)return;
      const r=c.parentElement.getBoundingClientRect();
      zoomAt(.5+(e.clientX-r.x-r.width/2)/c.clientWidth,.5+(e.clientY-r.y-r.height/2)/c.clientHeight);
    });
  }
  async function unpack(text,s){
    const bytes=atob(text),bin=new Uint8Array(bytes.length);
    for(let i=0;i<bin.length;i++)bin[i]=bytes.charCodeAt(i);
    const input=new Blob([bin]).stream().pipeThrough(new DecompressionStream('deflate'));
    const array=new Uint8Array(await new Response(input).arrayBuffer());
    const stride=s.w*s.h*1.5,limit=stride*s.k;
    if(array.length!==limit+s.w*s.h*3)throw new Error('取样不完整');
    // Invert the lossless temporal delta transform in unsigned byte space.
    for(let i=stride;i<limit;i++)array[i]+=array[i-stride];
    return array;
  }

  window.decodePair=async(id,pair)=>{
    const s=active;
    if(id!==s.id)return;
    try{
      const sides=await Promise.all(pair.map(a=>unpack(a,s)));
      if(active!==s)return;
      planes=sides;
      pixels=contexts[0].createImageData(s.w,s.h);
      report('');
      sync();
    }catch(e){
      if(active===s)report('无法读取取样，请用新版浏览器打开，或查看上方的对照图。');
    }
  };
  function choose(s){
    if(active===s && planes)return;
    active=s;planes=null;frame=0;
    tabs.forEach((b,i)=>b.setAttribute('aria-pressed',String(samples[i]===s)));
    for(const c of canvases){c.width=s.w;c.height=s.h;}
    seek.max=s.k-1;seek.value=0;
    q('time').textContent=stamp(s.n);
    q('oldn').textContent='波动值　'+s.old.toFixed(3);
    q('newn').textContent='波动值　'+s.new.toFixed(3);
    q('drop').textContent=pct(s.new,s.old).toFixed(1)+'%';
    layout();zoomAt();transport();
    report('正在载入本地取样…');
    const script=document.createElement('script');
    script.onload=()=>script.remove();
    script.onerror=()=>{
      script.remove();
      if(active===s)report('找不到本地取样，请检查 samples 文件夹。');
    };
    script.src='samples/'+s.id+'.js';
    document.body.append(script);
  }
  play.onclick=()=>{playing=!playing;sync();};
  q('rate').onclick=()=>{rate=rate===1?.5:1;sync();};
  q('clip').onclick=()=>{heat=false;sync();};
  q('heat').onclick=()=>{heat=true;sync();};
  zoom.onclick=()=>{
    enlarged=!enlarged;
    zoom.setAttribute('aria-pressed',String(enlarged));
    zoom.textContent=enlarged?'还原':'放大 2×';
    document.body.classList.toggle('zoom',enlarged);
    zoomAt();
  };
  seek.oninput=()=>{frame=Number(seek.value);playing=false;sync();};
  document.addEventListener('keydown',e=>{
    if(!planes || heat || e.metaKey || e.shiftKey || e.ctrlKey || e.altKey)return;
    if(e.key===' ' && !e.repeat){playing=!playing;}
    else if(e.key==='ArrowLeft' || e.key==='ArrowRight'){
      playing=false;frame=(frame+(e.key==='ArrowLeft'?-1:1)+active.k)%active.k;
    }else return;
    e.preventDefault();sync();
  });
  document.addEventListener('visibilitychange',sync);
  window.addEventListener('resize',layout);
  choose(samples[0]);
})();
