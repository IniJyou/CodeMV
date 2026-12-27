# CodeMV

用代码把一支 MV 拆成 5,908 帧，再用彩色三角形一帧帧画回来。

起因是 GPT 额度用不完，想看看让它用代码复刻一整支 MV，能做到哪一步。选的是ヨルシカ的[《だから僕は音楽を辞めた》](https://youtu.be/KTZ-y85Erus)。第一版跑通了全片，第二版把线条细节补到了 4K，最后一版处理画面闪烁，加上了跟着镜头变化的日语字幕。

![自制示例。左边是灯塔和倒影的三角线框，右边是着色后的帆船与落日](docs/demo.png)

*图中是仓库自带的静音示例。左右两边共用同一份网格，拖动网页里的分界线就能看到灯塔怎么从线条变成画面。*

## 先跑一遍

准备 Python 3.10+、支持 C++17 的 g++ 和带 libx264、AAC 编码器的 FFmpeg。示例只需要 CPU。本项目在 Windows 上用 Python 3.12、MinGW-w64 和 FFmpeg 7.1 测过。

```sh
git clone https://github.com/IniJyou/CodeMV.git
cd CodeMV
python -m pip install -r requirements.txt
python tools/demo.py
```

打开 **`work/demo/index.html`**，点播放，按 **4** 切到对照模式。按 **1** 看成片，**2** 叠加网格，**3** 只看线框。播放器优先用 WebGL 2，也提供软件渲染。

[示例脚本](tools/demo.py) 先画出灯塔、晚霞和移动的帆船，生成两秒的 1080p 动画，再调用第一版的构建器重绘 48 帧。脚本会检查网格、视频帧数、静音轨和重绘误差。输出目录还包含源片 `source.mp4`、重绘视频 `redraw.mp4` 和网页读取的 `mesh/000.js`。

- 如果系统找不到工具，给脚本传入 `--compiler` 和 `--ffmpeg` 的可执行文件路径。
- 再跑一次请改用空目录，例如 `python tools/demo.py -o work/demo2`。
- 浏览器限制本地媒体时，可安装 Node.js 22+，运行 `node CodeMV/src/preview.cjs work/demo`，再打开终端打印的本机地址。

## 三版代码怎么读

| 版本 | 做了什么 | 从哪里开始 |
| --- | --- | --- |
| [CodeMV](CodeMV/) | 1080p 自适应三角剖分、分片压缩、网页实时绘制 | [网格生成](CodeMV/src/mesh.cpp) · [播放器渲染](CodeMV/render.js) |
| [CodeMV_4K](CodeMV_4K/) | 对齐两份片源，保留干净画面和音轨，补线条、超分辨率重建、稳定顶点颜色 | [细节融合](CodeMV_4K/src/restore.py) · [颜色调整](CodeMV_4K/src/palette.py) |
| [CodeMV_Final](CodeMV_Final/) | 在重绘帧上做双向时域滤波，按镜头安排字幕的位置、动效和笔触 | [防闪烁](CodeMV_Final/src/stabilize.cu) · [字幕分镜](CodeMV_Final/src/score.py) · [字形动画](CodeMV_Final/src/lyrics.py) |

**为什么灯塔上有这么多三角形？** 构建器从稀疏网格开始，用三个顶点的颜色插值填满三角形，再和输入帧比较。在误差大的地方加入新的采样点，重新连接附近的三角形。平滑的天空只需几个大色块，塔尖、船帆和水面反光自然会分得更细。前两版网页按音频时钟解码网格，最终版网页播放预先导出的 4K 视频。

在这支 MV 的 5,908 帧上，1080p 和 4K 两次重绘分别累计生成了 **190,187,988** 和 **709,480,506** 个三角形。逐帧独立选点会让静止的线条轻微跳动。用[同一套测量程序](CodeMV_Final/src/measure.py)对比稳定前后的无字幕 4K 成片，得到以下结果。

| 全片测量项 | 第二版 | 最终版 | 变化 |
| --- | ---: | ---: | ---: |
| 近静止区域的亮度波动 | 0.4283 | 0.2111 | −50.72% |
| 轮廓区域的边缘梯度 | 9.4491 | 9.4483 | −0.009% |

取样位置由原始 1080p 画面决定。亮度波动取中间帧与前后两帧均值之差的均方根，边缘梯度取 4K 亮度平面上 Sobel 梯度的均方根。数值只反映这次剪辑的测量结果。

## 换成自己的素材

第一版可直接试自己的本地片段。下面的命令读取一段 **1920 × 1080、恒定 24 fps、含 AAC 音轨** 的 MP4，重绘前 48 帧并打包独立播放器。请确保输入至少有两秒，输出目录为空。

```sh
python CodeMV/src/build.py private/clip.mp4 --limit 48 -o work/clip --export work/clip/redraw.mp4
```

第二版的片源对齐、第三版的镜头和字幕时间都按特定剪辑编排。完整构建需要匹配的本地输入和额外的 GPU 环境。详见[重建说明](docs/rebuild.md)。

## 检查结果

```sh
python -m unittest discover -s tests -v
node CodeMV/src/verify.cjs work/demo/mesh 48
node tools/poster.cjs work/demo
```

第一条命令用占位符测试字幕分句、排版和导出。后两条需要先生成示例并安装 Node.js 22+，分别校验三角形的方向与覆盖面积、用同一套网页渲染代码输出 `work/demo/preview.png`。

## 原作与许可

原作｜ヨルシカ《だから僕は音楽を辞めた》 · 词曲编曲｜n-buna · 演唱｜suis · [原 MV ↗](https://youtu.be/KTZ-y85Erus)

这是一个非官方的个人实验。项目代码和自制灯塔示例按 [MIT](LICENSE) 开源。仓库不分发原片、音轨、歌词、全片网格、重绘成片、字体或模型权重。原作和第三方资源的权利归各自权利人所有。请使用你有权处理的素材。
