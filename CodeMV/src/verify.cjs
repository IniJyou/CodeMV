// node src/verify.cjs [mesh 目录]。使用与播放器相同的解码路径，无需安装 npm 包。
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {unzip, decode} = require('../render.js');
const mesh = process.argv[2] || path.resolve(__dirname,'../mesh');
const limit = Number(process.argv[3] || 5908);
if (!Number.isInteger(limit) || limit < 1 || limit > 5908) throw Error('需要 1 到 5908 的整数帧数');
function check(ok, reason) {
  if (!ok) throw Error(reason);
}
async function verify() {
  let totalV = 0, totalT = 0;
  for (let first = 0; first < limit; first += 48) {
    const id = first / 48;
    const script = fs.readFileSync(path.join(mesh, String(id).padStart(3,'0') + '.js'),'utf8').trim();
    const prefix = 'window.feedMesh(' + id + ',"';
    check(script.startsWith(prefix) && script.endsWith('");'), '分片格式有误 ' + id);
    const data = await unzip(script.slice(prefix.length,-3));
    const view = new DataView(data);
    let pos = 0;
    for (let frame = first; frame < Math.min(limit,first+48); ++frame) {
      const size = view.getUint32(pos,true);
      const {xy,idx,vertices,triangles} = decode(new Uint8Array(data,pos,size));
      check(vertices >= 252 && vertices <= 32000 && triangles === 2*vertices-64, '网格规模有误 ' + frame);
      let area = 0;
      for (let i = 0; i < idx.length; i+=3) {
        const a=2*idx[i], b=2*idx[i+1], c=2*idx[i+2];
        const twiceArea = (xy[b]-xy[a])*(xy[c+1]-xy[a+1]) - (xy[c]-xy[a])*(xy[b+1]-xy[a+1]);
        if (!(twiceArea > 0)) throw Error('三角形朝向或索引错误 ' + frame);
        area += twiceArea;
      }
      check(area === 2*1921*1081, '未完整覆盖画面 ' + frame);
      totalV += vertices;
      totalT += triangles;
      pos += size;
    }
    check(pos === data.byteLength, '分片大小有误 ' + id);
  }
  console.log(limit + ' 帧解码成功。顶点 ' + totalV + '，三角形 ' + totalT + '。');
}
verify().catch(e => { console.error(e); process.exitCode = 1; });
