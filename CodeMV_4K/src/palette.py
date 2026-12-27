"""把两倍超分带来的大范围色偏校回无字幕片源，保持网格、采样点和帧号不变。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes as ct
from pathlib import Path
import struct
import time

import cv2 as cv
import numpy as np

from pack import WIDTH, HEIGHT, GROUP, FRAMES, compile_library, read_group, write_group

cv.setNumThreads(1)


def read_vertices(dll, data):
    fn = dll.read_palette
    fn.argtypes = [ct.c_char_p, ct.c_int, ct.c_void_p, ct.c_void_p, ct.c_void_p]
    fn.restype = ct.c_int
    count, = struct.unpack_from('<I', data, 4)
    if not 943 <= count <= 260000:
        raise ValueError('顶点数量超出限制')
    image = np.empty((HEIGHT, WIDTH, 3), np.uint8)
    xy = np.zeros(((count+511)//512, 512, 2), np.float32)
    colors = np.empty((count, 3), np.uint8)
    if fn(data, len(data), image.ctypes.data, xy.ctypes.data, colors.ctypes.data) != count:
        raise ValueError('无法解析几何分片')
    return image, xy, colors


def correction(original, image):
    # 先对同一画幅做面积平均。限制局部异常值，再在低分辨率上平滑差值。
    # 只加回这个缓慢变化的偏移量，保留模型和三角插值绘出的轮廓。
    def low(frame):
        return cv.resize(frame, (WIDTH//8, HEIGHT//8), interpolation=cv.INTER_AREA).astype(np.float32)
    error = np.clip(low(original)-low(image), -12., 12.)
    return np.clip(cv.GaussianBlur(error, (0, 0), 2.25), -8., 8.)


def apply_palette(data, xy, colors, field):
    # cv.remap 以左上像素中心为 (0,0)，xy 使用目标画布上的绝对像素中心坐标。
    gain = cv.remap(field, xy * .125 - .5, None, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
    n = len(colors)
    changed = np.clip(np.rint(colors + gain.reshape(-1, 3)[:n]), 0, 255).astype(np.uint8)
    b, g, r = changed.T
    planes = np.stack([g, r-g, b-g])
    planes[:, 1:] = planes[:, 1:]-planes[:, :-1]
    return data[:12] + planes.tobytes() + data[12+3*n:]


def calibrate(dll, original, data):
    image, xy, colors = read_vertices(dll, data)
    return apply_palette(data, xy, colors, correction(original, image))


def retint(a):
    from restore import ffmpeg_exe, raw_frames
    if a.root.resolve() == a.output.resolve():
        raise ValueError('请使用独立的校色目录')
    groups = (a.limit + GROUP - 1) // GROUP
    first = 0
    folder = a.output / 'mesh'
    folder.mkdir(parents=True, exist_ok=True)
    if a.resume:
        while first < groups and (folder/f'{first:03d}.js').is_file():
            first += 1
    if first == groups:
        return
    if any((folder/f'{g:03d}.js').exists() for g in range(first, groups)):
        raise ValueError('目标位置已有分片，请更换输出目录')
    dll = compile_library(a.compiler, a.output / '.build' / 'palette.dll')
    def get_packets(number):
        return list(read_group(a.root / 'mesh', number))
    start = time.monotonic()
    saved = None
    with (ThreadPoolExecutor(a.workers) as workers, ThreadPoolExecutor(2) as io,
          raw_frames(ffmpeg_exe(a.ffmpeg), a.clean, first * GROUP) as read):
        future = io.submit(get_packets, first)
        for g in range(first, groups):
            packets = future.result()
            if g+1 < groups:
                future = io.submit(get_packets, g+1)
            pending = []
            for index, data in packets:
                original = read()
                if original is None:
                    raise ValueError(f'原片在第 {index} 帧之前结束')
                pending.append(workers.submit(calibrate, dll, original, data))
            payloads = [task.result() for task in pending]
            if saved:
                saved.result()
            saved = io.submit(write_group, folder, g, payloads)
            current = packets[-1][0]+1
            if current % 120 == 0 or current == a.limit:
                speed = (current-first*GROUP)/(time.monotonic()-start)
                print(f'{current}/{a.limit}   {speed:.2f} fps', flush=True)
        saved.result()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('-o', '--output', type=Path, required=True)
    p.add_argument('--clean', type=Path, required=True)
    p.add_argument('--compiler', default='g++')
    p.add_argument('--ffmpeg')
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--limit', type=int, default=FRAMES)
    p.add_argument('--resume', action='store_true')
    args = p.parse_args()
    if not 1 <= args.limit <= FRAMES or (args.limit != FRAMES and args.limit % GROUP) or args.workers <= 0:
        p.error('请检查帧数和线程数')
    retint(args)
