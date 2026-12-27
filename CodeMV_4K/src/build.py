"""为本项目的两份片源重建独立的网格和视频，默认写入新的 rebuild 目录。"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
from pack import HERE, ROOT, FRAMES, GROUP


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def run(name, *params):
    sp.run([sys.executable, '-B', '-u', str(HERE / name), *map(str, params)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('clean', type=Path, help='原始的无字幕 24 fps 片源')
    parser.add_argument('reference', type=Path, help='带片头的 30 fps 参考片')
    parser.add_argument('--weights', required=True, type=Path)
    parser.add_argument('-o', '--output', type=Path, default=ROOT / 'rebuild')
    parser.add_argument('--compiler', default='g++')
    parser.add_argument('--ffmpeg')
    parser.add_argument('--workers', type=int, default=5)
    parser.add_argument('--device', default='cuda')
    parser.add_argument('--limit', type=int, default=FRAMES, help='前 N 帧，取 12 的倍数或全长 5908')
    parser.add_argument('--max-points', type=int, default=144000)
    parser.add_argument('--threshold', type=float, default=5.45)
    parser.add_argument('--resume', action='store_true', help='在同一输出目录、同一组参数下继续')
    a = parser.parse_args()
    if not 1 <= a.limit <= FRAMES or (a.limit != FRAMES and a.limit % GROUP):
        parser.error('试算帧数请使用 12 的倍数。全片不需要 --limit')
    if not (1024 <= a.max_points <= 260000 and 1 <= a.threshold <= 255 and a.workers > 0):
        parser.error('请检查顶点数、误差阈值或线程数')
    if not shutil.which(a.compiler):
        parser.error('请用 --compiler 指定 MinGW-w64 的 g++.exe')
    out = a.output.resolve()
    if out == ROOT or out == HERE or out == ROOT / 'mesh':
        parser.error('请使用独立的输出目录，避免替换随附的播放器或网格')
    movie = out / 'redraw.mp4'
    if movie.exists():
        parser.error('该目录已有成片，请指定新的输出目录')
    # 这里的字幕安全区与帧号换算针对特定剪辑。先核对输入，避免意外交换片源。
    inputs = [a.clean, a.reference, a.weights]
    if not all(file.is_file() for file in inputs):
        parser.error('请检查两份片源和权重路径')
    sources = [digest(file) for file in inputs]
    if sources[:2] != [
        '3bc5de55775a0613803693f149f121a9ab5959cd81a30d735e420d968f4d2944',
        'ca610b9eb03ce0456aadbc5bb043815a56fd9a6cf14eab5ef4bdc876223e5d79',
    ]:
        parser.error('输入与本次使用的两个剪辑不符，请先核实片源顺序和时间线')
    manifest = out / 'build.json'
    settings = dict(sources=sources, limit=a.limit, max_points=a.max_points,
                    threshold=a.threshold, device=a.device)
    if out.exists() and any(out.iterdir()):
        if not a.resume or not manifest.is_file():
            parser.error('输出目录已有内容。请选择空目录，或在原任务上指定 --resume')
        if json.loads(manifest.read_text(encoding='utf8')) != settings:
            parser.error('重启参数与上次不同，请换用空目录')
    out.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(settings, indent=2), encoding='utf8')
    ff = ['--ffmpeg', a.ffmpeg] if a.ffmpeg else []
    resume = ['--resume'] if a.resume else []
    cache = out / 'cache'
    run('restore.py', a.clean, a.reference, '--cache', cache, '--stop', a.limit,
        '--device', a.device, '--weights', a.weights, *ff, *resume)
    geometry = out / '.build' / 'geometry'
    run('bake.py', '--cache', cache, '--output', geometry, '--compiler', a.compiler,
        '--workers', a.workers, '--max-points', a.max_points, '--threshold', a.threshold,
        '--end-group', (a.limit + GROUP - 1) // GROUP, *resume)
    run('palette.py', '--root', geometry, '--output', out, '--clean', a.clean,
        '--compiler', a.compiler, '--workers', min(a.workers, 4), '--limit', a.limit, *ff, *resume)
    run('export.py', '--root', out, '--export', movie, '--compiler', a.compiler,
        '--clean', a.clean, '--limit', a.limit, *ff)
    print('已导出', movie, flush=True)
    print('确认成片和分片后，可以清理本次的中间目录', cache, geometry, flush=True)


if __name__ == '__main__':
    main()
