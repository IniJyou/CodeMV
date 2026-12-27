# 从网格重绘到稳定版

用 Windows PowerShell 在仓库根目录执行以下命令。V1 和 V2 可以独立运行。V3 需要 V2 的网格、音轨和对应的干净片源。只想看重绘效果时，直接运行下面的离线演示即可。

## 环境与素材

准备 64 位 Python 3.10+，把支持 C++17 的 MinGW-w64 `g++` 和带 libx264、AAC 的 FFmpeg 放进 PATH。网格校验和本机预览还用到 Node.js，建议 22 或更新版本。

```powershell
python -m pip install -r requirements.txt
python -B tools/demo.py -o work/demo
```

演示会生成并校验 48 帧原创动画。打开 `work/demo/index.html` 查看。仓库不附带原片、音轨、歌词、字体、模型权重和成片网格。请只使用有权处理的本地素材，把输入放在 `private/`，输出放在 `work/`，不要将素材及衍生文件提交到仓库。

## V1 · 1080p 网格

`private/clean.mp4` 可用自己的 1920×1080、恒定 24 fps、带 AAC 音轨的 MP4。先用至少两秒的片段测试，预览时访问终端打印的本机地址，按 Ctrl+C 停止服务。

```powershell
python -B CodeMV/src/build.py private/clean.mp4 --limit 48 -o work/v1-preview --export work/v1-preview/redraw.mp4
node CodeMV/src/verify.cjs work/v1-preview/mesh 48
node CodeMV/src/preview.cjs work/v1-preview
```

输出目录内有播放器、每 48 帧一组的 `mesh/`、复制的 `music.m4a` 和可选的 `redraw.mp4`。`--limit` 可设为 1 至 5908，不能超过片长。处理完整的 5908 帧时另选新目录。

```powershell
python -B CodeMV/src/build.py private/clean.mp4 -o work/v1 --export work/v1/redraw.mp4
```

## V2 · 双片源 4K 重绘

另装与设备匹配的 PyTorch。默认用 CUDA，只有 CPU 时可在 V2 构建命令末尾加 `--device cpu`。全片会生成数千张 4K PNG 和两套网格，留足数十 GB 的磁盘空间。

**先核对 SHA-256。** [build.py](../CodeMV_4K/src/build.py) 按顺序核对完整的 24 fps 干净片源和带额外片头的 30 fps 参考片，[upscale.py](../CodeMV_4K/src/upscale.py) 核对 AnimeVideo-v3 权重。即使只试算前 72 帧，三个文件也必须匹配。

```powershell
Get-FileHash -Algorithm SHA256 -Path private/clean.mp4,private/reference.mp4,private/realesr-animevideov3.pth
```

帧号换算和字幕避让范围针对这两个剪辑。只有第 58 至 5667 帧会参考第二份画面的顶部 864 行，音轨取自干净片源。重新封装也会改变指纹。手头的文件不匹配时，可以先用 V1 处理自己的素材。移植 V2 还需重新标定帧号与安全区。

```powershell
python -B -u CodeMV_4K/src/build.py private/clean.mp4 private/reference.mp4 --weights private/realesr-animevideov3.pth -o work/v2-preview --limit 72
node CodeMV_4K/src/verify.cjs work/v2-preview/mesh 72
```

短测帧数须为 12 的倍数。全片用独立目录，完成后校验 493 组网格。

```powershell
python -B -u CodeMV_4K/src/build.py private/clean.mp4 private/reference.mp4 --weights private/realesr-animevideov3.pth -o work/v2
node CodeMV_4K/src/verify.cjs work/v2/mesh
```

中断后可在原命令加 `--resume`，输入与参数须匹配 `work/v2/build.json`。已有 `redraw.mp4` 的目录不可重建。确认视频和网格无误后，可清理 `work/v2/cache/` 和 `work/v2/.build/geometry/`，保留 `mesh/` 和 `music.m4a` 给 V3 使用。

## V3 · 时域稳定与特效字幕

稳定处理需要 NVIDIA 显卡、兼容驱动和带 NVRTC 的 CUDA 版 PyTorch。它从 V2 网格重画，再用干净片源引导相邻帧融合。切镜点和字幕时间轴均按原项目的 5908 帧编排。

```powershell
python -B -u CodeMV_Final/src/stabilize.py --base work/v2 --clean private/clean.mp4 --cache work/stable
```

结果为 `work/stable/0000.png` 至 `5907.png`。中断后可用相同参数加 `--resume` 跳过开头连续存在的缓存帧。脚本不会核对缓存参数，换片源、半径或强度时请换目录。只改字幕或编码参数可复用这些 PNG。

### 准备字幕

只导出无字幕版可跳过本节。预览特效时，用几何符号生成 63 条占位字幕。

```powershell
python -B CodeMV_Final/subs/cues.py --placeholder
```

若有符合本项目分行的本地文本，改用 `python -B CodeMV_Final/subs/cues.py private/歌词.md`。两种方式都会覆盖 `CodeMV_Final/subs/cues.json`。UTF-8 Markdown 中用 `### 段落 1` 到 `### 段落 5` 分节，各表第一列表头为 `日文`，正文依次为 6、17、18、15、7 行。每行字符数见 [cues.py](../CodeMV_Final/subs/cues.py) 的 `TIMES` 第三项，按 Unicode 码位计算，含标点和全角空格。

绘制特效时，连同占位模式都需在以下位置放好字体文件。

- [Klee One](https://github.com/google/fonts/tree/main/ofl/kleeone) 放在 `CodeMV_Final/subs/KleeOne/KleeOne-SemiBold.ttf`
- [Shippori Mincho](https://github.com/google/fonts/tree/main/ofl/shipporimincho) 放在 `CodeMV_Final/subs/ShipporiMincho/ShipporiMincho-SemiBold.ttf`

### 编码与校验

用两个尚不存在的文件名同步导出无字幕版和特效版。只要无字幕版时，去掉 `--pair work/subtitled.mp4`。只要特效版时，使用 `--export work/subtitled.mp4 --lyrics` 替换整段输出参数。

```powershell
python -B -u CodeMV_Final/src/export.py --cache work/stable --audio work/v2/music.m4a --export work/plain.mp4 --pair work/subtitled.mp4
python -B CodeMV_Final/src/verify.py work/plain.mp4 work/subtitled.mp4 private/clean.mp4 --decode
```

第二条命令用于两份全长成片，会完整解码并核对 4K 画幅、帧数、时间戳和原 AAC 音轨。需要独立字幕时，运行 `python -B CodeMV_Final/src/extras.py`，在 `CodeMV_Final/` 下生成 `subs/日本語.srt` 和 `timeline.js`。两者都包含当前字幕全文，仅留在本地。

## 全片播放器与去闪对照

V2 播放器从 `CodeMV_4K/` 下读取 `mesh/` 和 `music.m4a`。将全片输出中的这两项放到该目录，打开 `CodeMV_4K/index.html`。对照第一版时，在相邻的 `CodeMV/` 下也放好对应的完整 V1 网格。短片请用 V1 生成的独立播放器。

V3 播放器约定两份 MP4 位于 `CodeMV_Final/`，文件名分别是 `所以我放弃了音乐 - 4K 稳定版.mp4` 和 `所以我放弃了音乐 - 4K 日语特效字幕版.mp4`。也可在编码时直接指定这两个路径。准备完整缓存、字幕和字体后，运行 `python -B CodeMV_Final/src/extras.py --cache work/stable` 生成时间轴、封面和字幕选帧，再打开 `CodeMV_Final/index.html`。

用与 README 相同的口径测量全片，并生成六个局部对照样本。以下命令沿用上文编码示例中的文件名。

```powershell
python -B CodeMV_Final/src/measure.py work/plain.mp4 --source private/clean.mp4 --old work/v2/redraw.mp4 --save work/whole.json
python -B CodeMV_Final/src/samples.py work/plain.mp4 --source private/clean.mp4 --old work/v2/redraw.mp4
python -B CodeMV_Final/src/plot.py work/plain.mp4 --source private/clean.mp4 --old work/v2/redraw.mp4
```

结果分别写入 `work/whole.json`、`CodeMV_Final/checks/samples/` 和 `CodeMV_Final/checks/去闪对照.png`。最后一条命令默认使用 Windows 的微软雅黑，其他字体可用 `--font` 和 `--bold` 指定。打开 `CodeMV_Final/checks/对照.html` 可以并排比较稳定前后同一位置的变化。
