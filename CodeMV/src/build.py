"""从本地 MV 重建网页用的三角网格，也可同时将重绘画面输出为 MP4。"""

import argparse
import base64
import ctypes as ct
import math
import os
import shutil
import subprocess
import time
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np


SRC = Path(__file__).resolve().parent
WIDTH, HEIGHT, FPS, FRAMES = 1920, 1080, 24, 5908
GROUP = 48


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="原片 MP4")
    parser.add_argument("-o", "--output", "--out", type=Path, default=SRC.parent,
                        help="网页根目录，默认是 src 的上一级")
    parser.add_argument("--export", type=Path, help="同时输出重绘成片的 MP4 路径")
    parser.add_argument("--workers", type=int, default=min(10, max(1, (os.cpu_count() or 4) - 4)))
    parser.add_argument("--compiler", default="g++", help="MinGW-w64 的 g++.exe")
    parser.add_argument("--ffmpeg", help="ffmpeg.exe，默认查找 PATH 或 imageio-ffmpeg")
    parser.add_argument("--limit", type=int, default=FRAMES, help="仅处理前 N 帧，短测建议用 -o 另存")
    parser.add_argument("--max-points", type=int, default=28000, help="每帧最大顶点数，512 至 32000")
    parser.add_argument("--threshold", type=float, default=8.5, help="细分误差阈值")
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error(f"找不到原片 {args.source}")
    if args.workers < 1 or not 1 <= args.limit <= FRAMES:
        parser.error(f"workers 须为正数，limit 范围为 1 至 {FRAMES}")
    if not 512 <= args.max_points <= 32000 or not (1 <= args.threshold < math.inf):
        parser.error("max-points 范围为 512 至 32000，threshold 须为不小于 1 的有限数")
    if args.export and (args.export.suffix.lower() != ".mp4" or
                        args.export.resolve() == args.source.resolve()):
        parser.error("--export 需要独立的 .mp4 路径，不能覆盖原片")
    args.ffmpeg = args.ffmpeg or shutil.which("ffmpeg")
    if not args.ffmpeg:
        try:
            import imageio_ffmpeg
        except ImportError:
            parser.error("请用 --ffmpeg 指定 ffmpeg.exe")
        args.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    return args


def compile_mesh(args):
    cache = (args.output / ".build").resolve()
    cache.mkdir(parents=True, exist_ok=True)
    dll = cache / ("mesh.dll" if os.name == "nt" else "mesh.so")
    compiler = shutil.which(args.compiler)
    if not compiler:
        raise FileNotFoundError(f"找不到编译器 {args.compiler}，请用 --compiler 指定 g++.exe")
    env = dict(os.environ, TMP=str(cache), TEMP=str(cache), TMPDIR=str(cache))
    # 若同时安装多套 MinGW，让 g++ 优先调用同目录的汇编器和链接器。
    env["PATH"] = str(Path(compiler).resolve().parent) + os.pathsep + env.get("PATH", "")
    link = "-static" if os.name == "nt" else "-fPIC"
    subprocess.run([compiler, "-std=c++17", "-O3", "-march=native", "-ffast-math",
                    "-shared", link, "-o", dll, SRC / "mesh.cpp"], env=env, check=True)
    # CDLL 在调用 C++ 函数期间释放 GIL，各帧可以并行建网。
    make_mesh = ct.CDLL(str(dll)).make_mesh
    make_mesh.argtypes = [ct.c_void_p, ct.c_int, ct.c_float, ct.c_void_p, ct.c_void_p]
    make_mesh.restype = ct.c_int
    return make_mesh


def redraw(args, make_mesh, index, frame):
    packed = np.empty(args.max_points * 24 + 64, np.uint8)
    pixels = np.empty_like(frame) if args.export else None
    size = make_mesh(frame.ctypes.data, args.max_points, args.threshold, packed.ctypes.data,
                     pixels.ctypes.data if pixels is not None else None)
    if not 0 < size <= packed.size:
        raise RuntimeError(f"第 {index} 帧生成网格失败，返回值 {size}")
    return packed[:size].tobytes(), pixels


def write_group(folder, number, frames):
    # 分片只含网格。以 JS 形式加载，让本地 file:// 页面无需启动服务器。
    payload = base64.b64encode(zlib.compress(b"".join(frames), 3))
    path = folder / f"{number:03d}.js"
    temp = path.with_suffix(".js.tmp")
    temp.write_bytes(f'window.feedMesh({number},"'.encode() + payload + b'");\n')
    temp.replace(path)


def extract_audio(args):
    audio = args.output / "music.m4a"
    temp = args.output / ".build" / "music.m4a"
    trim = ["-t", str(args.limit / FPS)] if args.limit < FRAMES else []
    subprocess.run([args.ffmpeg, "-v", "error", "-y", "-i", args.source,
                    "-map", "0:a:0", "-c:a", "copy", *trim, "-movflags", "+faststart", temp],
                   check=True)
    temp.replace(audio)


@contextmanager
def movie_writer(args):
    if not args.export:
        yield None
        return
    args.export.parent.mkdir(parents=True, exist_ok=True)
    temp = args.export.with_suffix(".part.mp4")
    if temp.resolve() == args.source.resolve():
        raise ValueError("编码临时文件与原片同名，请调整 --export")
    # 输入 0 仅含 CPU 渲染后的像素，输入 1 只取音轨。全片保留片尾的音频余量。
    cmd = [args.ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s:v", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "pipe:0", "-i", args.source,
           "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-threads:v", "4",
           "-filter_threads", "2", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p",
           "-c:a", "copy", "-movflags", "+faststart"]
    if args.limit < FRAMES:
        cmd.extend(["-t", str(args.limit / FPS)])
    with subprocess.Popen([*cmd, temp], stdin=subprocess.PIPE) as proc:
        try:
            yield proc.stdin.write
            proc.stdin.close()
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode, proc.args)
        except BaseException:
            proc.kill()
            raise
    temp.replace(args.export)


def process(args, cap, make_mesh, write):
    start = time.monotonic()
    pending = deque()
    chunk = []
    saving = sending = None
    # 最多排队两轮任务，以提交顺序收取结果。磁盘压缩和视频管道各只保留一项工作。
    with (ThreadPoolExecutor(args.workers) as pool, ThreadPoolExecutor(1) as storage,
          ThreadPoolExecutor(1) as video):
        next_frame = 0
        for i in range(args.limit):
            while next_frame < args.limit and len(pending) < 2 * args.workers:
                ok, frame = cap.read()
                if not ok or frame.shape != (HEIGHT, WIDTH, 3) or frame.dtype != np.uint8:
                    raise RuntimeError(f"第 {next_frame} 帧解码失败或画面规格与原片不符")
                pending.append(pool.submit(redraw, args, make_mesh, next_frame,
                                           np.ascontiguousarray(frame)))
                next_frame += 1
            data, pixels = pending.popleft().result()
            chunk.append(data)
            if write:
                if sending:
                    sending.result()
                sending = video.submit(write, pixels)
            if len(chunk) == GROUP or i + 1 == args.limit:
                if saving:
                    saving.result()
                saving = storage.submit(write_group, args.output / "mesh", i // GROUP, chunk)
                chunk = []
                speed = (i + 1) / (time.monotonic() - start)
                print(f"{i+1:4d}/{args.limit}  {speed:.1f} fps  "
                      f"剩余约 {(args.limit-i-1)/speed:.0f} 秒", flush=True)
        saving.result()
        if sending:
            sending.result()


def write_player(folder, count):
    """Package the player with the new mesh. Never change the source template."""
    src = SRC.parent
    if folder.resolve() == src:
        return
    html = (src / "index.html").read_text(encoding="utf-8")
    html = html.replace("<html ", f'<html data-frames="{count}" ', 1)
    html = html.replace("だから僕は音楽を辞めた · ヨルシカ", "CodeMV · Mesh player")
    html = html.replace("ヨルシカ", "TRIANGLE MESH").replace("だから僕は音楽を辞めた", "CodeMV")
    html = html.replace("所以我放弃了音乐", "CodeMV").replace('lang="ja"', 'lang="en"')
    seconds = count // FPS
    html = html.replace("04:06", f"{seconds // 60:02d}:{seconds % 60:02d}")
    html = html.replace('max="246.21"', f'max="{count / FPS}"')
    for name in ("render.js", "software.js", "player.js", "style.css"):
        shutil.copyfile(src / name, folder / name)
    (folder / "index.html").write_text(html, encoding="utf-8")


def main():
    args = arguments()
    if args.output.resolve() == SRC.parent and args.limit < FRAMES:
        raise ValueError("短片需要另选输出目录，例如 -o work/clip")
    if args.output.resolve() != SRC.parent:
        for name in ("index.html", "style.css", "player.js", "software.js", "render.js", "music.m4a", "mesh"):
            if (args.output / name).exists():
                raise FileExistsError(f"输出目录已有 {name}，请用 -o 指向新目录")
    cap = cv2.VideoCapture(str(args.source))
    try:
        if not cap.isOpened() or abs(cap.get(cv2.CAP_PROP_FPS) - FPS) > 0.01:
            raise ValueError("无法打开原片或帧率不符，需要 24 fps 的 MP4")
        (args.output / "mesh").mkdir(parents=True, exist_ok=True)
        make_mesh = compile_mesh(args)
        extract_audio(args)
        with movie_writer(args) as write:
            process(args, cap, make_mesh, write)
    finally:
        cap.release()
    write_player(args.output, args.limit)
    print("已完成", args.output.resolve())


if __name__ == "__main__":
    main()
