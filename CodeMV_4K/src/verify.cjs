// node src/verify.cjs [mesh 目录] [--legacy]。校验和浏览器共用解码函数，不依赖 npm 包。
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {unzip, unpack} = require('../render.js');
const args = process.argv.slice(2);
const legacy = args.includes('--legacy');
const [folder, framesArg] = args.filter(arg=>!arg.startsWith('--'));
const mesh = folder || path.resolve(__dirname,legacy?'../../CodeMV/mesh':'../mesh');
const limit = Number(framesArg || 5908);
if (!Number.isInteger(limit) || limit < 1 || limit > 5908) throw Error('需要 1 到 5908 的整数帧数');
const count = legacy ? 48 : 12;
const width = legacy ? 1921 : 3841;
const height = legacy ? 1081 : 2161;

function check(ok, reason) { if (!ok) throw Error(reason); }

function validate({xy,idx,rgba,vertices,triangles}, frame) {
  let area = 0, boundary = 0;
  for (let i=0; i<vertices; i++) {
    const x = xy[2*i], y = xy[2*i+1];
    if (x>width || y>height || rgba[i*4+3]!==255) throw Error('顶点越界 '+frame);
    if (!x || !y || x===width || y===height) boundary++;
  }
  check(triangles === 2*vertices-boundary-2,'外围顶点或面数量有误 '+frame);
  for (let i=0; i<idx.length; i+=3) {
    const a=2*idx[i], b=2*idx[i+1], c=2*idx[i+2];
    const twiceArea = (xy[b]-xy[a])*(xy[c+1]-xy[a+1]) - (xy[c]-xy[a])*(xy[b+1]-xy[a+1]);
    if (!(twiceArea>0 && a<b && a<c)) throw Error('三角形朝向或索引错误 '+frame);
    area += twiceArea;
  }
  check(area===2*width*height, '未完整覆盖画面 '+frame);
}

async function verify() {
  let totalV=0, totalT=0, maxV=0, size=0;
  const start=performance.now();
  for (let first=0; first<limit; first+=count) {
    const id=first/count;
    const script=fs.readFileSync(path.join(mesh,String(id).padStart(3,'0')+'.js'),'utf8');
    size+=script.length;
    const body=script.trim();
    const prefix='window.feedMesh('+id+',"';
    check(body.startsWith(prefix) && body.endsWith('");'),'分片格式有误 '+id);
    const raw=await unzip(body.slice(prefix.length,-3));
    const frames=unpack(raw,first,Math.min(count,limit-first),legacy);
    for (let i=0; i<frames.length; i++) {
      const frame=frames[i];
      validate(frame,first+i);
      totalV+=frame.vertices;
      totalT+=frame.triangles;
      maxV=Math.max(maxV,frame.vertices);
    }
    if ((id+1)%32===0) console.log(first+frames.length,'/',limit);
  }
  console.log(JSON.stringify({version:legacy?1:2,frames:limit,groups:Math.ceil(limit/count),
    vertices:totalV,triangles:totalT,peakVertices:maxV,bytes:size,seconds:+((performance.now()-start)/1000).toFixed(1)}));
}
verify().catch(e=>{ console.error(e); process.exitCode=1; });
