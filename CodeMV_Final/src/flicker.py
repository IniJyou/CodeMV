"""同一条 24 fps 时间线上比较两支无字幕 4K 重绘视频，沿用原片确定每个取样区的运动。

首次运行以旧版为基线
  python flicker.py --save baseline.json
随后复用基线
  python flicker.py 新版.mp4 --baseline baseline.json --save current.json
也可直接比较
  python flicker.py 新版.mp4 --source 原片.mp4 --old 旧版.mp4 --only bench grass bridge

取样均由原片确定，不允许新版自行筛掉高误差像素。所有数值在 BT.709 视频范围 Y'
中计算，单位是 8 位码值。不要拿烧录字幕的版本做定量比较。
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

os.environ['OPENBLAS_NUM_THREADS'] = '1'
import cv2 as cv
import numpy as np

cv.setNumThreads(1)
FRAMES = 5908
# 名称、首帧（从零计）、帧数、原片 1080p 的矩形左上角与宽高。
# 实际测试矩形在 4K 下各分量乘二，端点各留一帧算双向差分。
SAMPLES = {
    'canopy': (82, 36, 236, 180, 488, 240),
    'bench':  (82, 36, 432, 756, 544, 184),
    'hat':    (155, 32, 400, 140, 448, 440),
    'pan':    (476, 30, 456, 80, 544, 400),
    'city':   (818, 36, 72, 390, 552, 242),
    'slope':  (986, 36, 0, 780, 460, 280),
    'piano':  (986, 36, 408, 688, 592, 384),
    'field':  (1092, 32, 76, 136, 576, 476),
    'lamp':   (1488, 36, 304, 96, 460, 516),
    'window': (1720, 34, 230, 48, 500, 480),
    'grass':  (2034, 40, 760, 918, 816, 160),
    'bridge': (2254, 32, 776, 0, 624, 472),
    'rail':   (2620, 36, 502, 450, 552, 356),
    'stars':  (3118, 42, 372, 8, 564, 266),
    'clouds': (3386, 32, 350, 748, 540, 304),
    'deep':   (3596, 32, 1180, 762, 632, 314),
    'diver':  (3800, 40, 716, 656, 512, 412),
    'sky':    (4480, 40, 472, 204, 720, 360),
    'sea':    (5036, 32, 300, 304, 600, 330),
    'walk':   (5150, 40, 532, 576, 556, 496),
    'face':   (5520, 38, 332, 454, 552, 540),
    'dusk':   (5608, 40, 188, 168, 552, 336),
}


# 原定的 22 个窗口，用来比较不同修订。水面局部另算，单独列出。
CORE = list(SAMPLES)
WATER = {
    'early_water': (1780, 32, 918, 49, 752, 360),
    'pier_water':  (5036, 32, 32, 832, 372, 228),
    'after_pier':  (5362, 40, 76, 930, 660, 140),
}
SAMPLES.update(WATER)


def find_movie(root, nbytes):
    return next((f for f in root.glob('*.mp4') if f.stat().st_size == nbytes), None)


def crop(exe, movie, sample, scale):
    """从目标帧之前半帧定位，保留时间戳取整的片源，按样本顺序读取无缩放的 Y 平面。"""
    start, count, left, top, w, h = sample
    w, h = w * scale, h * scale
    vf = f'crop={w}:{h}:{left*scale}:{top*scale}:exact=1,extractplanes=y,settb=1/24,setpts=N'
    cmd = [exe, '-v', 'error', '-nostdin', '-threads', '1', '-ss', str((start-.5)/24),
           '-i', str(movie), '-an', '-sn', '-filter_threads', '1', '-vf', vf, '-frames:v',
           str(count), '-fps_mode', 'passthrough', '-pix_fmt', 'gray', '-threads:v', '1',
           '-f', 'rawvideo', 'pipe:1']
    with sp.Popen(cmd, stdout=sp.PIPE) as proc:
        try:
            for i in range(count):
                raw = proc.stdout.read(w*h)
                if len(raw) != w*h:
                    raise ValueError(f'{movie} 缺少取样帧 {start+i}')
                yield np.frombuffer(raw, np.uint8).reshape(h, w)
            if proc.wait():
                raise sp.CalledProcessError(proc.returncode, cmd)
        finally:
            if proc.poll() is None:
                proc.kill()


def check_movie(path, scale):
    if not path or not path.is_file():
        raise ValueError(f'找不到输入视频 {path}')
    r = cv.VideoCapture(str(path), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 1])
    try:
        actual = [r.get(q) for q in [cv.CAP_PROP_FRAME_WIDTH, cv.CAP_PROP_FRAME_HEIGHT,
                                    cv.CAP_PROP_FRAME_COUNT, cv.CAP_PROP_FPS]]
        if not r.isOpened() or actual[:3] != [1920*scale, 1080*scale, FRAMES] or abs(actual[3]-24) > .001:
            raise ValueError(f'{path} 尺寸、帧数或帧率不符 {actual}')
    finally:
        r.release()


def estimate(ref, neighbor):
    # 相机单向平移场景。只在中心块和邻帧确实匹配时报告运动补偿误差。
    pad = 24
    inner = ref[pad:-pad, pad:-pad]
    if cv.meanStdDev(inner)[1][0,0] < 2:
        return None
    scores = cv.matchTemplate(neighbor, inner, cv.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv.minMaxLoc(scores)
    if score < .94 or min(x, y) == 0 or max(x, y) >= 2*pad:
        return None

    def sub(a, b, c):
        return .5*(a-c) / min(-1.e-7, a-2*b+c)
    return (float(x-pad+sub(*scores[y,x-1:x+2])), float(y-pad+sub(*scores[y-1:y+2,x])))


def warp(img, shift, scale=1):
    dx, dy = shift
    m = np.float32([[1,0,dx*scale],[0,1,dy*scale]])
    return cv.warpAffine(img, m, img.shape[::-1], flags=cv.INTER_CUBIC | cv.WARP_INVERSE_MAP,
                         borderMode=cv.BORDER_REFLECT_101)


def bigger(img):
    return cv.resize(img, None, fx=2, fy=2, interpolation=cv.INTER_NEAREST)


def temporal(a, b, c):
    return cv.subtract(b, cv.addWeighted(a, .5, c, .5, 0., dtype=cv.CV_32F), dtype=cv.CV_32F)


def gradient(im):
    # 4K 原生梯度，在 1080p 原片有边缘的位置测量。只测全图高频会把噪声算成锐度。
    gx = cv.Sobel(im, cv.CV_32F, 1, 0, scale=1/8)
    gy = cv.Sobel(im, cv.CV_32F, 0, 1, scale=1/8)
    return gx*gx + gy*gy


class Stats:
    def __init__(self):
        self.values = {}

    def add(self, key, vals, mask, squared=True):
        n = cv.countNonZero(mask)
        val, total = self.values.get(key, (0., 0))
        if n:
            if squared:
                val += cv.norm(vals, cv.NORM_L2SQR, mask)
            else:
                val += cv.mean(vals, mask)[0]*n
        self.values[key] = (val, total+n)

    def result(self, key, ratio=False):
        val, n = self.values.get(key, (0., 0))
        if n < 512:
            return None
        return (val/n)**(.5 if not ratio else 1.)


def compare_frames(ref, out, follow):
    metrics = Stats()
    n_still = n_pixels = 0
    previous, long_window = [], []
    cross_sum = ref_sum = 0.
    for i, c in enumerate(out):
        previous.append(c)
        long_window.append(c)
        if len(long_window)==9:
            # 还需防止仅在每隔几帧才变一次的亮度漂移，要求原片整个窗口内都静止。
            center = ref[i-4]
            dev = np.zeros_like(center)
            for near in ref[i-8:i+1]:
                cv.max(dev, cv.absdiff(near, center), dev)
            fixed = bigger((cv.dilate(dev,None)<=1).astype(np.uint8))
            slow = temporal(long_window[0], long_window[4], c)
            metrics.add('slow', slow, fixed)
            long_window.pop(0)
        if i < 2:
            continue
        a = previous.pop(0)
        b = previous[0]
        par, mid, nxt = ref[i-2:i+1]
        diff = cv.max(cv.absdiff(mid, par),cv.absdiff(mid, nxt))
        # 当前像素及 3×3 邻域在两个方向的变化量都不超过 1，视为近静止。
        static = (cv.dilate(diff, None)<=1).astype(np.uint8)
        detail = (cv.morphologyEx(mid, cv.MORPH_GRADIENT, None)>=6).astype(np.uint8)
        moving = (diff>=8).astype(np.uint8)
        static4 = bigger(static)
        edge4 = bigger(detail)
        n_still += cv.countNonZero(static)
        n_pixels += static.size
        dt = temporal(a,b,c)
        metrics.add('flicker', dt, static4)
        metrics.add('exact', dt, bigger((cv.dilate(diff,None)==0).astype(np.uint8)))
        metrics.add('flicker_edge', dt, static4 & edge4)
        metrics.add('flicker_flat', dt, static4 & (1-edge4))
        metrics.add('src_flicker', temporal(par, mid, nxt), static)
        metrics.add('flash_rate', (np.abs(dt)>3).astype(np.uint8), static4, False)
        reduced = cv.resize(b.astype(np.float32), mid.shape[::-1], interpolation=cv.INTER_AREA)
        error = cv.subtract(reduced, mid, dtype=cv.CV_32F)
        metrics.add('motion_error', error, moving)
        # 在 1080p 采样网格上投影到原片边缘方向。只有方向与原片一致的梯度才加分。
        for x,y in [(1,0),(0,1)]:
            src = cv.Sobel(mid,cv.CV_32F,x,y,scale=1/8)
            est = cv.Sobel(reduced,cv.CV_32F,x,y,scale=1/8)
            cross_sum += cv.sumElems(src*est*detail)[0]
            ref_sum += cv.sumElems(src*src*detail)[0]
        metrics.add('down_error', error, np.ones_like(mid))
        g = gradient(b)
        metrics.add('sharp', g, edge4, False)
        metrics.add('sharp_move', g, bigger(moving & detail), False)
        if follow:
            p, q = estimate(mid,par), estimate(mid,nxt)
            if p and q:
                l, r = warp(par,p), warp(nxt,q)
                still = (cv.max(cv.absdiff(l,mid),cv.absdiff(r,mid))<=2).astype(np.uint8)
                still[:25,:]=still[-25:,:]=still[:,:25]=still[:,-25:]=0
                compensated = temporal(warp(a,p,2),b,warp(c,q,2))
                metrics.add('travel', compensated, bigger(still & detail))
    row = dict(still_fraction=n_still/n_pixels, aligned_gain=cross_sum/ref_sum if ref_sum else None)
    for name in ('flicker', 'flicker_edge', 'flicker_flat', 'src_flicker', 'flash_rate', 'exact', 'slow',
                 'motion_error', 'down_error', 'sharp', 'sharp_move', 'travel'):
        row[name] = metrics.result(name, name=='flash_rate')
    return row


def baseline_id(path):
    # 变更阈值、取样框或算法后拒绝旧缓存。
    return hashlib.sha256(Path(__file__).read_bytes() + hashlib.sha256(path.read_bytes()).digest()).hexdigest()


def analyze(args, movie, names):
    check_movie(movie, 2)
    report = {'movie':movie.name, 'protocol':baseline_id(args.source), 'rows':{}}
    for name in names:
        sample = SAMPLES[name]
        ref = list(crop(args.ffmpeg, args.source, sample, 1))
        out = crop(args.ffmpeg, movie, sample, 2)
        row = compare_frames(ref, out, name in ('pan','slope','piano','field','window','grass','bridge','rail'))
        report['rows'][name] = row
        print(f'{name:>9}  {sample[0]/24:6.2f}s  ' +
              '  '.join(f'{k}={v:.4f}' for k,v in row.items() if v is not None), flush=True)
    return report


def print_pair(old, new, names):
    print('\n逐项输出新版相对旧版百分比变化，负数代表数值下降，锐度列以接近零为宜。')
    keys = ('flicker','flicker_edge','exact','slow','motion_error','down_error','sharp','sharp_move','aligned_gain','travel')
    print(' '*10 + ''.join(f'{k:>14}' for k in keys))
    ratios = {k:[] for k in keys}
    for name in names:
        row = f'{name:>10}'
        for k in keys:
            x, y = old['rows'][name][k], new['rows'][name][k]
            if x and y is not None:
                p = 100*(y/x-1)
                ratios[k].append(p)
                row+=f'{p:+13.2f}%'
            else:
                row+=f'{"-":>14}'
        print(row)
    print(f'{"median":>10}' + ''.join(f'{np.median(v):+13.2f}%' if v else f'{"-":>14}' for v in ratios.values()))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('movie', nargs='?', type=Path, help='新的无字幕 3840×2160、24 fps MP4')
    p.add_argument('--source', type=Path, help='干净的 1920×1080、24 fps 原片')
    p.add_argument('--old', type=Path, help='上一版无字幕 4K MP4')
    p.add_argument('--ffmpeg')
    p.add_argument('--only', nargs='+', choices=list(SAMPLES))
    p.add_argument('--baseline', type=Path, help='预先由 --save 导出的旧版 JSON')
    p.add_argument('--save', type=Path, help='将本次新版或单独运行时的旧版原始指标保存为 JSON')
    args = p.parse_args()
    root = Path(__file__).resolve().parents[2]
    args.source = args.source or find_movie(root,29726862)
    args.old = args.old or find_movie(root/'CodeMV_4K',650049595)
    args.ffmpeg = args.ffmpeg or shutil.which('ffmpeg')
    if not args.ffmpeg:
        import imageio_ffmpeg
        args.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    names = args.only or list(SAMPLES)
    check_movie(args.source,1)
    if args.baseline:
        old = json.loads(args.baseline.read_text(encoding='utf8'))
        if old['protocol'] != baseline_id(args.source) or not set(names)<=set(old['rows']):
            p.error('协议或取样不匹配，请重建基线。')
    else:
        old = analyze(args,args.old,names)
    result = old
    if args.movie:
        result = analyze(args,args.movie,names)
        if args.only:
            print_pair(old,result,names)
        else:
            print('原定的 22 个窗口')
            print_pair(old,result,CORE)
            print('另测的 3 个水面窗口')
            print_pair(old,result,list(WATER))
    if args.save:
        if args.save.suffix.lower() != '.json':
            p.error('--save 需为 JSON 文件')
        args.save.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')


if __name__ == '__main__':
    main()
