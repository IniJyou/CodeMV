"""只读验收无字幕版与特效字幕版。依赖 Python 3 标准库和 FFmpeg。

python verify.py 无字幕.mp4 特效字幕.mp4 music.m4a [--ffmpeg 路径] [--decode]
第三个参数也可传入提供音轨的 24 fps 原片。失败时以非零状态退出。
"""
import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path
import struct
import subprocess

FRAMES, FPS = 5908, 24


def check(ok, message):
    if not ok:
        raise ValueError(message)


def boxes(f, end):
    while f.tell() < end:
        pos = f.tell()
        size, tag = struct.unpack('>I4s', f.read(8))
        if size == 1:
            size, = struct.unpack('>Q', f.read(8))
        stop = pos + size if size else end
        check(f.tell() <= stop <= end, '无效的 MP4 box 边界')
        yield tag, stop
        f.seek(stop)


def inspect(path):
    """只读 moov 内的时间表与轨道描述，跳过媒体数据。"""
    tracks, movie = [], {}

    def visit(f, end, target):
        for tag, stop in boxes(f, end):
            if tag == b'trak':
                tracks.append({})
                visit(f, stop, tracks[-1])
            elif tag in (b'moov', b'edts', b'mdia', b'minf', b'stbl'):
                visit(f, stop, target)
            elif tag in (b'mvhd', b'tkhd', b'mdhd', b'hdlr', b'elst', b'stsd',
                         b'stts', b'ctts', b'stsz'):
                check(4 <= stop-f.tell() <= 2**20, '异常轨道表长度')
                data = f.read(stop-f.tell())
                ver = data[0]
                def get(fmt, offset):
                    return struct.unpack_from('>'+fmt, data, offset)
                if tag in (b'mvhd', b'mdhd'):
                    target['scale'], target['duration'] = get('IQ', 20) if ver else get('II', 12)
                elif tag == b'tkhd':
                    target['length'], = get('Q', 28) if ver else get('I', 20)
                elif tag == b'hdlr':
                    target['kind'] = data[8:12]
                elif tag == b'elst':
                    check(get('I', 4) == (1,), '不支持多段或空白编辑')
                    length, shift, rate = get('QqI' if ver else 'IiI', 8)
                    check(rate == 65536 and shift >= 0, '轨道存在空白或变速')
                    target['edit'], target['shift'] = length, shift
                elif tag == b'stsd':
                    check(get('I', 4) == (1,), '轨道样本描述不唯一')
                    target['codec'] = data[12:16]
                    if target['codec'] == b'mp4a':
                        channels, bits = get('HH', 32)
                        target['sound'] = (channels, bits, get('I', 40)[0])
                    else:
                        target['size'] = get('HH', 40)
                elif tag == b'stsz':
                    fixed, count = get('II', 4)
                    check(0 < count < 100000, '样本数超出本片范围')
                    target['sizes'] = (fixed,)*count if fixed else get(f'{count}I', 12)
                else:
                    fmt = 'Ii' if tag == b'ctts' and ver else 'II'
                    count, = get('I', 4)
                    check(len(data) == 8+count*8, '时间表不完整')
                    pairs = list(struct.iter_unpack('>'+fmt, data[8:]))
                    check(sum(n for n,_ in pairs) < 100000, '时间表样本数超出范围')
                    target[tag] = [v for n,v in pairs for _ in range(n)]

    with path.open('rb') as f:
        visit(f, path.stat().st_size, movie)
    check(movie['scale'] > 0, '电影时间基无效')
    for t in tracks:
        n = len(t['sizes'])
        t.setdefault(b'ctts', [0]*n)
        check(n == len(t[b'stts']) == len(t[b'ctts']), '样本数与时间表不匹配')
        check(t['scale'] > 0 and sum(t[b'stts']) == t['duration'], '轨道时长不匹配')
        check(t.get('edit', t['length']) == t['length'], '编辑时长与轨道头不匹配')
        t['span'] = Fraction(t['length'], movie['scale'])
    return tracks


def verify(path, exe, reference=None, decode=False):
    tracks = inspect(path)
    audio = [t for t in tracks if t['kind'] == b'soun']
    video = [t for t in tracks if t['kind'] == b'vide']
    check(len(audio) == 1 and audio[0]['codec'] == b'mp4a', '应有一条 AAC 音轨')
    a = audio[0]
    check(a.get('shift', 0) == 0 and not any(a[b'ctts']), '音频起点不为零')
    cmd = [exe, '-v', 'error', '-xerror', '-nostdin', '-threads', '2', '-i', str(path)]
    # 直接输出 AAC 包，既不带 ADTS/容器头也不重编码。原片约 4 MB。
    raw = subprocess.check_output(cmd + ['-map', '0:a:0', '-c', 'copy', '-f', 'data', 'pipe:1'])
    check(len(raw) == sum(a['sizes']), '读取的音频字节数不匹配')
    a['sha256'] = hashlib.sha256(raw).hexdigest()
    if reference is None:
        return a
    check(len(tracks) == 2 and len(video) == 1, '应恰好有一条视频轨和一条音轨')
    for key in ('sha256', 'sound', 'scale', 'duration', 'span', b'stts', 'sizes'):
        check(a[key] == reference[key], f'音轨与参考不一致，字段 {key}')
    v = video[0]
    check(v['size'] == (3840, 2160), '分辨率不是 3840×2160')
    check(len(v['sizes']) == FRAMES, '视频样本数不是 5908')
    step, rem = divmod(v['scale'], FPS)
    check(rem == 0 and all(dt == step for dt in v[b'stts']), '视频解码时钟不等间隔')
    # B 帧按解码顺序存储。叠加合成偏移、扣除编辑偏移，再按显示时刻排序。
    pts = sorted(i*step+offset-v.get('shift', 0) for i,offset in enumerate(v[b'ctts']))
    check(all(t == i*step for i,t in enumerate(pts)), '显示时间戳未从零开始或存在跳帧')
    check(abs(v['span']-Fraction(FRAMES, FPS)) <= Fraction(1, 1000), '轨道被裁切或延长')
    if decode:
        progress = subprocess.check_output(cmd + [
            '-map', '0:v:0', '-map', '0:a:0', '-filter_threads', '1', '-fps_mode', 'passthrough',
            '-nostats', '-progress', 'pipe:1', '-f', 'null', '-'], text=True)
        fields = dict(line.split('=', 1) for line in progress.splitlines() if '=' in line)
        check(fields.get('progress') == 'end' and int(fields['frame']) == FRAMES, '完整解码帧数异常')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('plain', 'subtitled', 'source'):
        p.add_argument(name, type=Path)
    p.add_argument('--ffmpeg', default='ffmpeg', help='FFmpeg 可执行文件路径，默认从 PATH 查找')
    p.add_argument('--decode', action='store_true', help='完整解码成片视频和音频，丢弃输出')
    args = p.parse_args()
    files = [args.plain.resolve(), args.subtitled.resolve()]
    current = args.source
    try:
        a = verify(current, args.ffmpeg)
        for current in dict.fromkeys(files):
            verify(current, args.ffmpeg, a, args.decode)
    except (OSError, ValueError, KeyError, struct.error, subprocess.CalledProcessError) as error:
        print(json.dumps({'ok': False, 'file': str(current), 'error': str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps({
        'ok': True, 'files':[f.name for f in files], 'decoded':args.decode,
        'video':{'size':'3840x2160', 'frames':FRAMES, 'fps':FPS, 'step':'1/24 s', 'start':0},
        'audio':{'packets':len(a['sizes']), 'start':0, 'duration':a['duration']/a['scale'],
                 'sha256':a['sha256']}
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    raise SystemExit(main())
