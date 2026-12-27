// 可选的本机预览。只允许读取播放器依赖，不提供原片、源码目录或磁盘目录列表。
'use strict';
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const types = {js:'text/javascript',css:'text/css',html:'text/html',m4a:'audio/mp4'};
const server = http.createServer((req,res) => {
  const file = req.url.slice(1).split('?')[0] || 'index.html';
  const allowed = /^(index\.html|style\.css|(?:render|player|software)\.js|music\.m4a|(?:CodeMV\/)?mesh\/\d{3}\.js)$/;
  if (!['HEAD','GET'].includes(req.method) || !allowed.test(file)) return res.writeHead(404).end();
  const legacy = process.env.CODEMV_FIRST || path.resolve(__dirname,'../../CodeMV');
  const full = file.startsWith('CodeMV/') ? path.join(legacy,file.slice(7)) : path.join(__dirname,'..',file);
  const info = fs.statSync(full,{throwIfNoEntry:false});
  if (!info?.isFile()) return res.writeHead(404).end();
  const {size} = info;
  const range = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || '');
  const start = range ? +range[1] : 0;
  const end = range && range[2] ? Math.min(size-1, +range[2]) : size-1;
  if (start > end) return res.writeHead(416, {'Content-Range':'bytes */'+size}).end();
  const headers = {
    'Content-Type': types[file.split('.').pop()], 'Content-Length':end-start+1,
    'Accept-Ranges':'bytes', 'Cache-Control':'no-store', 'Cross-Origin-Resource-Policy':'same-origin'
  };
  if (range) headers['Content-Range'] = 'bytes '+start+'-'+end+'/'+size;
  res.writeHead(range ? 206 : 200,headers);
  if (req.method === 'HEAD') return res.end();
  const stream = fs.createReadStream(full,{start,end});
  stream.on('error', () => res.destroy());
  res.on('close', () => stream.destroy());
  stream.pipe(res);
});
server.listen(0, '127.0.0.1', () => console.log('http://127.0.0.1:'+server.address().port+'/  按 Ctrl+C 结束预览。'));
