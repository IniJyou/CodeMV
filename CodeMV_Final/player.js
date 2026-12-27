'use strict';
(() => {
  const $=id=>document.getElementById(id);
  const stage=$('theater'), seek=$('seek'), vol=$('vol'), list=$('list'), paper=$('paper');
  const movies={
    jp:{video:$('jp'),url:'所以我放弃了音乐 - 4K 日语特效字幕版.mp4',name:'日语特效版'},
    clean:{video:$('clean'),url:'所以我放弃了音乐 - 4K 稳定版.mp4',name:'无字幕版'}
  };
  const fps=24, expected=246.21236, lastFrame=5907/fps;
  const rates=[1,1.25,1.5,.5,.75];
  const still=matchMedia('(prefers-reduced-motion: reduce)').matches;
  let mode='jp', video=movies[mode].video, target=mode, speed=1;
  let switching=null, stayPaused=true, started=false, looping=-1, active=-1;
  let muted=false, dim=false, idleTimer, noticeTimer, resumeAt=0, drag=null;
  const keys=new Set(['j','l','b','f','m','k','[',']','1','2',',','.',' ','arrowleft','arrowright','arrowup','arrowdown']);
  const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
  const fmt=t=>String(Math.floor(t/60)).padStart(2,'0')+':'+String(Math.floor(t%60)).padStart(2,'0');
  const duration=()=>Number.isFinite(video.duration)?video.duration:expected;
  const setIcon=(id,icon,label,shortcut)=>{
    $(id).querySelector('use').setAttribute('href','#i-'+icon);
    $(id).setAttribute('aria-label',label);
    $(id).title=label+' · '+shortcut;
  };
  function notice(text,ms=1450){
    clearTimeout(noticeTimer);
    $('status').textContent=text;
    $('status').hidden=!text;
    if(text && ms)noticeTimer=setTimeout(()=>{$('status').hidden=true;},ms);
  }
  function reveal(){
    clearTimeout(idleTimer);
    stage.classList.remove('quiet');
    if(!stayPaused && paper.hidden && drag===null){
      idleTimer=setTimeout(()=>{
        if(!stayPaused && paper.hidden && drag===null && !switching)stage.classList.add('quiet');
      },2350);
    }
  }
  function modeUI(){
    for(const key of Object.keys(movies)){
      $('to-'+key).setAttribute('aria-pressed',String(target===key));
      movies[key].video.setAttribute('aria-hidden',String(mode!==key));
      movies[key].video.classList.toggle('on',mode===key);
    }
  }
  function playUI(){
    if(video.ended)setIcon('toggle','replay','重新播放','空格');
    else if(stayPaused)setIcon('toggle','play','播放','空格');
    else setIcon('toggle','pause','暂停','空格');
    reveal();
  }
  function level(){
    for(const m of Object.values(movies)){
      m.video.volume=Number(vol.value);
      m.video.muted=muted || m.video!==video;
      m.video.playbackRate=speed;
    }
    vol.style.setProperty('--pct',(muted?0:100*Number(vol.value))+'%');
    if(muted || !Number(vol.value))setIcon('mute','mute','取消静音','M');
    else setIcon('mute','volume','静音','M');
    $('speed').textContent=speed+'×';
  }

  // Optional viewer attenuation around the short white inserts of the source.
  // Use a gradual envelope wider than a frame, including on 60 Hz displays.
  const flashes=[
    [1514,1524,1535,1544,.36],[1544,1547,1551,1558,.10],
    [1613,1619,1623,1630,.29],[1636,1644,1656,1662,.16],
    [1660,1664,1666,1672,.13],[1751,1758,1761,1769,.15],
    [2980,2990,3008,3018,.15],[4354,4368,4374,4387,.35],
    [5711,5718,5722,5731,.20],[5803,5812,5818,5828,.30]
  ];
  function veil(t){
    if(!dim)return;
    let opacity=0;
    const f=t*fps;
    for(const [a,b,c,d,p] of flashes){
      if(f<=a || f>=d)continue;
      const u=Math.min((f-a)/(b-a),(d-f)/(d-c),1);
      opacity=Math.max(opacity,p*u*u*(3-2*u));
    }
    $('veil').style.opacity=opacity.toFixed(3);
  }
  function containing(t){
    let ans=-1;
    for(let i=0;i<lyrics.length && lyrics[i][0]<=t;i++)ans=i;
    return ans;
  }
  const runs=[];
  let emphasized=null;
  const nodes=lyrics.map(([from,to,text,section,parts],i)=>{
    if(i && section!==lyrics[i-1][3])list.append(document.createElement('hr'));
    const row=document.createElement('button');
    const time=document.createElement('time'), span=document.createElement('span');
    time.textContent=fmt(from);
    span.lang='ja';
    row.setAttribute('aria-label',fmt(from)+' '+text);
    runs.push(parts.map(([at,words])=>{
      const group=document.createElement('b');
      group.textContent=words;
      span.append(group,document.createElement('wbr'));
      return [at,group];
    }));
    row.append(time,span);
    row.onclick=()=>{resumeAt=0;goLine(i,true);};
    list.append(row);
    if(!i || section!==lyrics[i-1][3]){
      const dot=document.createElement('i');
      dot.style.left=100*from/expected+'%';
      $('sections').append(dot);
    }
    return row;
  });
  function centerLine(which,quick=false){
    if(paper.hidden)return;
    const row=nodes[Math.max(which,0)];
    const gap=row.getBoundingClientRect().top-list.getBoundingClientRect().top-(list.clientHeight-row.offsetHeight)/2;
    list.scrollTo({top:list.scrollTop+gap,behavior:quick || still?'instant':'smooth'});
  }
  function tick(t){
    if(!Number.isFinite(t))t=0;
    seek.max=duration();
    if(drag===null){
      seek.value=t;
      seek.style.setProperty('--pct',(t/duration()*100)+'%');
      seek.setAttribute('aria-valuetext',fmt(t));
    }
    const clock=fmt(t);
    if($('clock').textContent!==clock)$('clock').textContent=clock;
    const pos=containing(t);
    const current=(pos>=0 && t<lyrics[pos][1])?pos:-1;
    if(current!==active){
      if(active>=0)nodes[active].removeAttribute('aria-current');
      active=current;
      if(active>=0){
        nodes[active].setAttribute('aria-current','true');
        if(performance.now()>=resumeAt)centerLine(active);
      }
    }
    let currentRun=null;
    if(active>=0 && !paper.hidden){
      for(const [at,el] of runs[active])if(t>=at)currentRun=el;
    }
    if(currentRun!==emphasized){
      emphasized?.classList.remove('note');
      currentRun?.classList.add('note');
      emphasized=currentRun;
    }
    if(!video.seeking)veil(t);
  }
  const wide=matchMedia('(min-width: 950px) and (min-height: 460px)');
  function sheetLayout(){
    const open=!paper.hidden;
    const dock=open && wide.matches;
    stage.classList.toggle('dock',dock);
    $('screen').hidden=!open || dock;
    for(const element of document.querySelectorAll('.hud,#picture'))element.inert=open && !dock;
  }
  wide.addEventListener('change',sheetLayout);
  function showSheet(open){
    paper.hidden=!open;
    sheetLayout();
    tick(video.currentTime);
    $('lines').setAttribute('aria-expanded',String(open));
    if(open){
      resumeAt=0;
      centerLine(containing(video.currentTime),true);
      $('close').focus({preventScroll:true});
    }else $('lines').focus({preventScroll:true});
    reveal();
  }
  function loop(i){
    looping=i;
    for(const id of ['repeat','solo-loop'])$(id).setAttribute('aria-pressed',String(i>=0));
    if(i>=0)notice('单句循环  ·  '+fmt(lyrics[i][0]));
    else notice('已取消单句循环');
  }
  function pickLoop(){
    if(looping>=0){loop(-1);return;}
    const p=containing(video.currentTime);
    loop(p<0?0:video.currentTime<lyrics[p][1]?p:Math.min(p+1,lyrics.length-1));
    goLine(looping,true);
  }
  let animation=0;
  function renderClock(){
    animation=0;
    if(started && !stayPaused && !switching && drag===null){
      const t=video.currentTime;
      if(looping>=0 && t>=lyrics[looping][1] && !video.seeking){
        video.currentTime=lyrics[looping][0];
      }
      tick(video.currentTime);
    }
    if(!stayPaused)animation=requestAnimationFrame(renderClock);
  }

  function openPicture(){
    started=true;
    if(video.readyState>=2 && !video.seeking && video.currentTime>0)stage.classList.remove('cover');
  }
  async function play(want){
    stayPaused=!want;
    playUI();
    if(switching)return;
    if(stayPaused){video.pause();tick(video.currentTime);return;}
    if(!animation)animation=requestAnimationFrame(renderClock);
    const current=video;
    if(video.ended)video.currentTime=0;
    openPicture();
    try {
      await current.play();
      if(current===video && !switching && !stayPaused){
        $('error').hidden=true;
        stage.classList.remove('cover');
        playUI();
      }
    }catch(error){
      if(error.name==='AbortError' || current!==video || switching)return;
      stayPaused=true;
      if(error.name==='NotAllowedError')notice('请点播放继续');
      else $('error').hidden=false;
      playUI();
    }
  }
  function seekTime(t,keep=false){
    const time=clamp(t,0,lastFrame);
    if(!keep && looping>=0)loop(-1);
    if(switching)cancelSwitch();
    openPicture();
    video.currentTime=time;
    tick(time);
    reveal();
  }
  function goLine(i,autoplay=false){
    const to=clamp(i,0,lyrics.length-1);
    if(looping>=0)looping=to;
    seekTime(lyrics[to][0],true);
    if(autoplay)play(true);
  }
  function step(dir){
    const now=video.currentTime;
    const pos=containing(now+.015);
    if(dir>0)goLine(pos+1);
    else goLine(pos>=0 && now>=lyrics[pos][1]?pos:pos-1);
  }
  function frame(dir){
    play(false);
    const i=clamp(Math.floor(video.currentTime*fps+.001)+dir,0,5907);
    seekTime((i+.5)/fps);
    notice((i+1)+' / 5908',850);
  }
  function cancelSwitch(){
    switching?.abort();
    switching=null;
    target=mode;
    modeUI();
    notice('');
    if(!stayPaused && video.paused)play(true);
  }
  function ready(v,events,test,signal){
    if(signal.aborted)return Promise.reject(new DOMException('Cancelled','AbortError'));
    if(test())return Promise.resolve();
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>finish(new Error('timeout')),12000);
      const done=()=>{if(test())finish();};
      const fail=()=>finish(new Error('media'));
      const abort=()=>finish(new DOMException('Cancelled','AbortError'));
      function finish(error){
        clearTimeout(timer);
        events.forEach(e=>v.removeEventListener(e,done));
        v.removeEventListener('error',fail);
        signal.removeEventListener('abort',abort);
        if(error)reject(error);else resolve();
      }
      events.forEach(e=>v.addEventListener(e,done));
      v.addEventListener('error',fail,{once:true});
      signal.addEventListener('abort',abort,{once:true});
      if(v.error)fail();
    });
  }
  async function switchTo(key){
    if(key===target)return;
    if(key===mode)return cancelSwitch();
    if(switching)switching.abort();
    target=key;
    const job=switching=new AbortController();
    const fresh=movies[key].video, old=video;
    old.pause();
    const saved=clamp(old.currentTime,0,lastFrame);
    modeUI();
    reveal();
    const slow=setTimeout(()=>{if(switching===job)notice('正在定位到 '+fmt(saved),0);},350);
    try{
      fresh.pause();
      fresh.muted=true;
      if(!fresh.hasAttribute('src') || fresh.error)fresh.src=movies[key].url;
      fresh.preload='auto';
      await ready(fresh,['loadedmetadata'],()=>fresh.readyState>=1,job.signal);
      if(job.signal.aborted)return;
      if(Math.abs(fresh.currentTime-saved)>.0005)fresh.currentTime=saved;
      await ready(fresh,['loadeddata','canplay','seeked'],()=>fresh.readyState>=2 && !fresh.seeking,job.signal);
      await new Promise(resolve=>requestAnimationFrame(resolve));
      if(switching!==job || job.signal.aborted)return;
      video=fresh;
      mode=key;
      switching=null;
      old.muted=true;
      old.preload='metadata';
      $('error').hidden=true;
      modeUI();
      level();
      tick(saved);
      notice('');
      if(started)stage.classList.remove('cover');
      if(!stayPaused)await play(true);
      else playUI();
    }catch(error){
      if(error.name==='AbortError' || switching!==job)return;
      cancelSwitch();
      notice('切换失败，请检查同目录的 '+movies[key].name+' MP4',3400);
    }finally{clearTimeout(slow);}
  }
  function adjustVolume(value){
    vol.value=clamp(value,0,1);
    muted=false;
    level();
  }
  function changeMute(){
    if(!Number(vol.value)){vol.value=.72;muted=false;}
    else muted=!muted;
    level();
  }
  async function full(){
    try{
      if(document.fullscreenElement)await document.exitFullscreen();
      else if(stage.requestFullscreen)await stage.requestFullscreen();
      else if(video.webkitEnterFullscreen)video.webkitEnterFullscreen();
      else throw Error();
    }catch{notice('当前浏览器不支持页面全屏');}
  }
  function toggleDim(){
    dim=!dim;
    $('dim').setAttribute('aria-pressed',String(dim));
    if(dim && !video.seeking)veil(video.currentTime);
    else $('veil').style.opacity=0;
    notice(dim?'已弱化原片闪白':'已恢复原片亮度');
  }
  function togglePlay(){play(stayPaused);}
  $('to-jp').onclick=()=>switchTo('jp');
  $('to-clean').onclick=()=>switchTo('clean');
  $('begin').onclick=e=>{e.stopPropagation();play(true);};
  $('toggle').onclick=togglePlay;
  $('prev').onclick=()=>step(-1);
  $('next').onclick=()=>step(1);
  $('lines').onclick=()=>showSheet(paper.hidden);
  $('screen').onclick=$('close').onclick=()=>showSheet(false);
  $('follow').onclick=()=>{resumeAt=0;centerLine(containing(video.currentTime));};
  $('repeat').onclick=$('solo-loop').onclick=pickLoop;
  $('dim').onclick=toggleDim;
  $('speed').onclick=()=>{
    speed=rates[(rates.indexOf(speed)+1)%rates.length];level();reveal();
  };
  $('mute').onclick=changeMute;
  $('full').onclick=full;
  vol.oninput=()=>adjustVolume(Number(vol.value));
  for(const evt of ['wheel','touchmove','pointerdown']){
    list.addEventListener(evt,()=>{resumeAt=performance.now()+5500;},{passive:true});
  }
  document.addEventListener('fullscreenchange',()=>{
    if(document.fullscreenElement)setIcon('full','small','退出全屏','F');
    else setIcon('full','full','全屏','F');
  });
  // Keep a single clock and silence the other element at all times.
  for(const m of Object.values(movies)){
    const v=m.video;
    v.addEventListener('loadedmetadata',()=>{
      if(v===video)$('length').textContent=fmt(duration());
    });
    v.addEventListener('error',()=>{
      if(v===video && !switching){
        stayPaused=true;
        playUI();
        $('error').hidden=false;
      }
    });
    for(const evt of ['loadeddata','seeked','timeupdate']){
      v.addEventListener(evt,()=>{
        if(v!==video || switching || drag!==null || v.seeking)return;
        if(started && v.readyState>=2)stage.classList.remove('cover');
        if(looping>=0 && !stayPaused && v.currentTime>=lyrics[looping][1]){
          v.currentTime=lyrics[looping][0];
        }
        tick(v.currentTime);
      });
    }
    v.addEventListener('ended',()=>{
      if(v!==video || switching)return;
      stayPaused=true;
      playUI();
      tick(duration());
    });
  }
  function scrubEnd(){
    if(drag===null)return;
    const resume=drag;
    drag=null;
    seekTime(Number(seek.value));
    if(resume)play(true);
    else playUI();
  }
  seek.onpointerdown=()=>{
    if(switching)cancelSwitch();
    drag=!stayPaused;
    video.pause();
    reveal();
  };
  seek.oninput=()=>{
    const t=Number(seek.value);
    seek.style.setProperty('--pct',100*t/duration()+'%');
    seek.setAttribute('aria-valuetext',fmt(t));
    if(drag===null)seekTime(t);
    else{
      $('clock').textContent=fmt(t);
      $('peek').textContent=fmt(t);
      openPicture();
      video.currentTime=clamp(t,0,lastFrame);
    }
  };
  window.addEventListener('pointerup',scrubEnd);
  window.addEventListener('pointercancel',scrubEnd);
  seek.addEventListener('change',scrubEnd);
  seek.onpointermove=e=>{
    if(e.pointerType==='touch')return;
    const rect=seek.getBoundingClientRect();
    const x=clamp(e.clientX-rect.left,0,rect.width);
    const hint=$('peek');
    hint.hidden=false;
    hint.style.left=clamp(x,31,rect.width-31)+'px';
    hint.textContent=fmt(x/rect.width*duration());
  };
  seek.onpointerleave=()=>{$('peek').hidden=true;};
  let single;
  $('picture').onclick=e=>{
    if(stage.classList.contains('quiet') && e.pointerType==='touch'){reveal();return;}
    if(!started)return play(true);
    clearTimeout(single);
    single=setTimeout(togglePlay,200);
  };
  $('picture').ondblclick=()=>{clearTimeout(single);full();};
  document.addEventListener('pointermove',reveal,{passive:true});
  stage.addEventListener('focusin',reveal);
  document.addEventListener('keydown',e=>{
    if(e.ctrlKey||e.metaKey||e.altKey)return;
    const k=e.key.toLowerCase();
    if(k==='escape'&&!paper.hidden){showSheet(false);return;}
    if(!keys.has(k))return;
    if(e.target.tagName==='INPUT' && k.startsWith('arrow'))return;
    if(k===' ' && e.target.closest('#paper') && e.target.matches('button:focus-visible,a:focus-visible'))return;
    e.preventDefault();
    if(e.repeat && !['arrowleft','arrowright','arrowup','arrowdown',',','.'].includes(k))return;
    reveal();
    switch(k){
      case ' ': case 'k':togglePlay();break;
      case '1':switchTo('jp');break;
      case '2':switchTo('clean');break;
      case 'j':showSheet(paper.hidden);break;
      case 'l':pickLoop();break;
      case 'b':toggleDim();break;
      case 'm':changeMute();break;
      case 'f':full();break;
      case '[':step(-1);break;
      case ']':step(1);break;
      case ',':frame(-1);break;
      case '.':frame(1);break;
      case 'arrowleft':seekTime(video.currentTime-5);break;
      case 'arrowright':seekTime(video.currentTime+5);break;
      case 'arrowup':adjustVolume(Number(vol.value)+.05);break;
      case 'arrowdown':adjustVolume(Number(vol.value)-.05);break;
    }
  });
  modeUI();
  level();
  video.src=movies[mode].url;
  tick(0);
  renderClock();
})();
