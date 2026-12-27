// Optional local preview for clients that block file:// media. No dependencies.
'use strict';
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname,'..');
const allowed = new Set([
 'index.html','style.css','player.js','timeline.js','cover.jpg','字幕选帧.jpg',
 'checks/对照.html','checks/去闪对照.png','checks/compare.css','checks/compare.js',
 ...['samples','bench','hat','window','early_water','grass','diver'].map(s=>'checks/samples/'+s+'.js'),
 'subs/日本語.srt','subs/ShipporiMincho/ShipporiMincho-SemiBold.ttf',
 '所以我放弃了音乐 - 4K 稳定版.mp4','所以我放弃了音乐 - 4K 日语特效字幕版.mp4'
]);
const mime={html:'text/html; charset=utf-8',js:'text/javascript; charset=utf-8',css:'text/css',
            mp4:'video/mp4',jpg:'image/jpeg',png:'image/png',ttf:'font/ttf',srt:'application/x-subrip'};
const server = http.createServer((req,res)=>{
  let file;
  try { file=decodeURIComponent(req.url.split('?')[0].slice(1)) || 'index.html'; }
  catch { return res.writeHead(400).end(); }
  if (!['HEAD','GET'].includes(req.method) || !allowed.has(file)) return res.writeHead(404).end();
  const full=path.join(root,file);
  const stat=fs.statSync(full,{throwIfNoEntry:false});
  if (!stat?.isFile()) return res.writeHead(404).end();
  const size=stat.size;
  const range=/^bytes=(\d*)-(\d*)$/.exec(req.headers.range || '');
  let start=0,end=size-1;
  if(range){
    if (range[1]){start=Number(range[1]);if(range[2])end=Math.min(end,Number(range[2]));}
    else start=Math.max(0,size-Number(range[2]));
    if (start>end) return res.writeHead(416,{'Content-Range':'bytes */'+size}).end();
  }
  const headers={
    'Content-Type':mime[file.split('.').pop()], 'Content-Length':end-start+1,
    'Accept-Ranges':'bytes','Cache-Control':'no-cache','X-Content-Type-Options':'nosniff',
    'Cross-Origin-Resource-Policy':'same-origin'
  };
  if(range) headers['Content-Range']='bytes '+start+'-'+end+'/'+size;
  res.writeHead(range?206:200,headers);
  if(req.method==='HEAD')return res.end();
  const stream=fs.createReadStream(full,{start,end});
  stream.on('error',()=>res.destroy());
  res.on('close',()=>stream.destroy());
  stream.pipe(res);
});
server.listen(0,'127.0.0.1',()=>console.log('http://127.0.0.1:'+server.address().port+'/  按 Ctrl+C 关闭'));
