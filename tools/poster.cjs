// Render the demo's middle frame with the player's software rasterizer.
// Usage: node tools/poster.cjs [work/demo] [ffmpeg]
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {unzip, decode} = require('../CodeMV/render.js');
globalThis.window = {};
require('../CodeMV/software.js');

async function main() {
  const root = process.argv[2] || path.join(__dirname, '../work/demo');
  const script = fs.readFileSync(path.join(root, 'mesh/000.js'), 'utf8').trim();
  const prefix = 'window.feedMesh(0,"';
  if (!script.startsWith(prefix) || !script.endsWith('");')) throw Error('Invalid demo mesh');
  const data = await unzip(script.slice(prefix.length, -3));
  const view = new DataView(data);
  let pos = 0;
  for (let i = 0; i < 24; i++) pos += view.getUint32(pos, true);
  const frame = decode(new Uint8Array(data, pos, view.getUint32(pos, true)));

  const width = 1920, height = 1080;
  const dataRGBA = new Uint8ClampedArray(width * height * 4);
  const draw = window.createSoftwareRenderer({
    width, height,
    getContext: () => ({createImageData: () => ({data: dataRGBA}), putImageData() {}})
  });
  draw(frame.xy, frame.rgba, frame.idx, 3, 0.4);
  const dest = path.join(root, 'preview.png');
  execFileSync(process.argv[3] || 'ffmpeg', [
    '-v', 'error', '-y', '-f', 'rawvideo', '-pixel_format', 'rgba',
    '-video_size', width + 'x' + height, '-i', 'pipe:0', '-frames:v', '1',
    '-vf', 'scale=1200:-2:flags=lanczos,format=rgb24', dest
  ], {input: dataRGBA});
  console.log(dest);
}

main().catch(err => { console.error(err); process.exitCode = 1; });
