"""离线演示。生成两秒原创海湾动画及静音 AAC，再用 1080p 网格管线重绘并校验。"""
import argparse
import base64
from math import cos, pi, sin
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import zlib

import cv2 as cv
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
W, H, FPS, COUNT = 1920, 1080, 24, 48
LIMIT = 5000
SEA = 666
AA = cv.LINE_AA


def color(hex_rgb):
    return tuple(bytes.fromhex(hex_rgb)[::-1])


def polygon(image, points, paint):
    cv.fillPoly(image, [np.array(points, np.int32)], color(paint), AA)


def gradient(stops):
    ys, colors = zip(*stops)
    channels = [np.interp(np.arange(H), ys, c) for c in zip(*map(color, colors))]
    return np.repeat(np.array(channels, np.uint8).T[:, None], W, axis=1)


def coast():
    """远处的山脊留一处缺口，给夕阳和倒影。"""
    landscape = gradient([(0, '171948'), (255, '725699'), (477, 'ee8e98'),
                          (SEA, 'ffd899'), (SEA + 1, '545897'), (H, '101938')])
    rng = np.random.default_rng(2411)
    for x, y, r in zip(rng.integers(W, size=32), rng.integers(300, size=32),
                       rng.choice([1, 2], 32, p=[.84, .16])):
        cv.circle(landscape, (int(x), int(y)), int(r), color('ffe7cb'), -1, AA)
    # 太阳周围的暖光渐变由像素至圆心的距离决定。
    y, x = np.ogrid[:SEA, :W]
    glow = np.exp(-((x - 1290)**2 + (y - 552)**2) / 157000)
    sky = landscape[:SEA]
    sky[:] = np.minimum(255, sky + glow[:, :, None] * (9, 38, 37))
    cv.circle(landscape, (1290, 552), 147, color('fff5c2'), -1, AA)
    for x, y, w in [(964, 498, 269), (1191, 514, 69), (1366, 566, 251),
                    (1314, 577, 106), (584, 462, 266), (652, 475, 115)]:
        polygon(landscape, [(x, y), (x+w, y-5), (x+w-28, y+2)], 'ffc795')
    for paint, outline in [
        ('b16a8a', [(0, 483), (372, 566), (649, 489), (733, 510), (807, 504),
                    (1089, 637), (1390, 666), (1674, 503), (1751, 518), (W, 417)]),
        ('664e81', [(0, 440), (230, 539), (449, 509), (736, 611), (844, 607),
                    (1050, 666), (1470, 666), (1750, 543), (W, 579)]),
        ('352f60', [(0, 513), (371, 605), (598, 582), (840, 666),
                    (1560, 666), (1745, 604), (1814, 608), (W, 549)]),
        ('191c43', [(0, 564), (240, 562), (345, 515), (473, 531), (594, 622), (717, 666)])
    ]:
        polygon(landscape, outline + [(outline[-1][0], SEA), (0, SEA)], paint)

    # 塔身、灯室、栏杆和迎光面。
    polygon(landscape, [(354, 339), (397, 339), (413, 541), (337, 541)], '1d1d42')
    polygon(landscape, [(387, 346), (396, 346), (411, 531), (392, 527)], 'f19a82')
    for y in (379, 424, 469):
        cv.rectangle(landscape, (373, y), (379, y+14), color('ffc674'), -1)
    cv.rectangle(landscape, (354, 288), (397, 344), color('151738'), -1)
    cv.rectangle(landscape, (360, 300), (393, 332), color('ffb555'), -1)
    cv.circle(landscape, (381, 316), 13, color('fff9cf'), -1, AA)
    polygon(landscape, [(344, 291), (376, 264), (407, 291)], '181837')
    for a, b, thickness in [((375, 265), (375, 245), 3), ((333, 337), (416, 337), 7),
                            ((335, 317), (414, 317), 2)]:
        cv.line(landscape, a, b, color('161634'), thickness, AA)
    for x in (336, 347, 404, 414):
        cv.line(landscape, (x, 317), (x, 336), color('161634'), 2, AA)
    return landscape


def frames():
    base = coast()
    # 与前一帧无关的周期动画，首尾连播时相位连续。
    y, x = np.ogrid[1:H-SEA+1, :W]
    depth = y.astype(np.float32) / (H-SEA)
    x = x.astype(np.float32)
    by, bx = np.ogrid[-156:157, :940]
    attenuation = np.clip(1 - bx / 940, 0, 1)**1.5 * .62
    for i in range(COUNT):
        t = 2 * pi * i / COUNT
        frame = base.copy()
        # 在倒影之前合成慢扫的灯束。
        cone = np.abs(by - bx*.086*sin(t)) / (9 + bx*.095)
        mix = (attenuation * np.clip((1-cone)*5, 0, 1))[:, :, None]
        light = frame[160:473, 381:1321]
        light[:] = light*(1-mix) + mix*color('ffeaad')

        ripple = np.sin(62*depth - 2*t + .010*x) + .6*np.sin(139*depth + 3*t - .003*x)
        horizontal = x + ripple * (3 + 12*depth)
        vertical = SEA - y.astype(np.float32) + (1 + 6*depth) * ripple
        reflection = cv.remap(frame[:SEA], horizontal, vertical, cv.INTER_LINEAR,
                              borderMode=cv.BORDER_REPLICATE)
        water = frame[SEA:]
        reflection = cv.GaussianBlur(reflection, (0, 0), 2.6)
        cv.addWeighted(reflection, .56, water, .44, 0, dst=water)

        # 小船随浮力轻微起伏，水面闪光全由相位控制。
        for k in range(12):
            y0 = 686 + k*26
            x0 = 1290 + round(118*sin(k*7) + 28*cos(t + k))
            length = round(19 + 14*cos(2*t+k))
            cv.line(frame, (x0-length, y0), (x0+length, y0), color('ffe4a8'), 2, AA)
        u, v = 1050 + round(18*sin(t)), 858 + round(6*cos(2*t))
        polygon(frame, [(u-8,v-171), (u-8,v-15), (u-96,v-15)], 'fff1cb')
        polygon(frame, [(u+3,v-145), (u+3,v-19), (u+62,v-19)], 'e27a73')
        cv.line(frame, (u-3,v), (u-3,v-186), color('171734'), 4, AA)
        polygon(frame, [(u-4,v-184), (u+38,v-177), (u-4,v-169)], 'ff9159')
        polygon(frame, [(u-111,v-7), (u+93,v-7), (u+72,v+14), (u-82,v+14)], '171734')
        for k in range(4):
            half = 67 - 8*k
            cx = u + round(11*sin(3*t+k))
            yy = v + 20 + k*9
            cv.line(frame, (cx-half, yy), (cx+half, yy), color('2e2852'), 3, AA)
        yield cv.GaussianBlur(frame, (7, 7), 1.1)


def source_movie(ffmpeg, output):
    cmd = [ffmpeg, '-v', 'error', '-xerror', '-n', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
           '-s', f'{W}x{H}', '-framerate', str(FPS), '-i', 'pipe:0', '-f', 'lavfi',
           '-i', f'anullsrc=r=48000:cl=stereo:d={COUNT/FPS}', '-c:v', 'libx264',
           '-pix_fmt', 'yuv420p', '-preset', 'veryfast', '-crf', '13', '-c:a', 'aac', output]
    with sp.Popen(cmd, stdin=sp.PIPE) as proc:
        try:
            for image in frames():
                proc.stdin.write(image)
            proc.stdin.close()
            if proc.wait():
                raise sp.CalledProcessError(proc.returncode, cmd)
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            raise


def verify(folder, ffmpeg):
    # 只解析网格的数据段，不执行生成的 JavaScript。
    script = (folder/'mesh'/'000.js').read_bytes().strip()
    prefix = b'window.feedMesh(0,"'
    if not script.startswith(prefix) or not script.endswith(b'");'):
        raise ValueError('演示网格文件头有误')
    data = zlib.decompress(base64.b64decode(script[len(prefix):-3], validate=True))
    pos = triangles = 0
    for i in range(COUNT):
        size, n, m = struct.unpack_from('<IHH', data, pos)
        if not (252 <= n <= LIMIT and m == 2*n-64 and 8 < size <= len(data)-pos):
            raise ValueError(f'网格结构错误，帧号 {i}')
        pos += size
        triangles += m
    if pos != len(data):
        raise ValueError('网格含多余数据')

    redraw = folder/'redraw.mp4'
    audio = sp.check_output([ffmpeg, '-v', 'error', '-xerror', '-nostdin', '-i', redraw,
                             '-map', '0:a:0', '-ar', '48000', '-ac', '2', '-f', 's16le', '-'])
    if len(audio) < COUNT / FPS * 48000 * 4 or any(audio):
        raise ValueError('静音轨长度或内容不符')
    clips = [cv.VideoCapture(str(p)) for p in (folder/'source.mp4', redraw)]
    errors = []
    try:
        if any(not v.isOpened() or abs(v.get(cv.CAP_PROP_FPS) - FPS) > .01 for v in clips):
            raise ValueError('视频帧率或格式不符')
        for i in range(COUNT):
            a, b = (v.read()[1] for v in clips)
            if any(image is None or image.shape != (H, W, 3) for image in (a, b)):
                raise ValueError(f'视频缺帧或尺寸不符，帧号 {i}')
            errors.append(cv.norm(a, b, cv.NORM_L1) / a.size)
        if any(v.read()[0] for v in clips) or not (0 < min(errors) <= max(errors) < 15):
            raise ValueError('视频帧数或重绘误差异常')
    finally:
        for clip in clips:
            clip.release()
    print(f'校验通过，{COUNT} 帧，{triangles:,} 个三角形，平均通道绝对误差 {np.mean(errors):.2f}/255')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++')
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('-o', '--output', type=Path, default=ROOT/'work'/'demo')
    args = parser.parse_args()
    compiler = shutil.which(args.compiler)
    ffmpeg = shutil.which(args.ffmpeg)
    if not compiler or not ffmpeg:
        parser.error('需要 g++ 和 FFmpeg，请配置 PATH 或传入 --compiler 与 --ffmpeg')
    dest = args.output.resolve()
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        parser.error('输出目录已有内容，请通过 --output 指定另一个目录')
    dest.parent.mkdir(parents=True, exist_ok=True)
    cv.setNumThreads(1)
    with TemporaryDirectory(prefix='build-', dir=dest.parent) as temp:
        folder = Path(temp)
        source = folder/'source.mp4'
        source_movie(ffmpeg, source)
        sp.run([sys.executable, '-B', ROOT/'CodeMV'/'src'/'build.py', source, '--limit', str(COUNT),
                '--max-points', str(LIMIT), '--compiler', compiler, '--ffmpeg', ffmpeg,
                '-o', folder, '--export', folder/'redraw.mp4'], check=True)
        verify(folder, ffmpeg)
        dest.mkdir(exist_ok=True)
        for path in list(folder.iterdir()):
            if path.name != '.build':
                path.rename(dest/path.name)
    print('演示源片', dest/'source.mp4')
    print('网格重绘', dest/'redraw.mp4')
    print('网格分片', dest/'mesh'/'000.js')
    if (dest/'index.html').is_file():
        print('交互播放器', dest/'index.html')


if __name__ == '__main__':
    main()
