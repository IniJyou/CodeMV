"""面向动画的二倍超分，用官方 Real-ESRGAN AnimeVideo-v3 的预训练权重。
权重与模型说明 https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0
输入、输出均为 BGR uint8。神经网络只在构建时运行。
"""
import hashlib
from pathlib import Path
import numpy as np
import torch
from torch import nn
import torch.nn.functional as F

WEIGHTS_SHA256 = 'b8a8376811077954d82ca3fcf476f1ac3da3e8a68a4f4d71363008000a18b75d'


class AnimeDetail:
    def __init__(self, weights, device='cuda'):
        weights = Path(weights)
        if hashlib.sha256(weights.read_bytes()).hexdigest() != WEIGHTS_SHA256:
            raise ValueError('需要官方 realesr-animevideov3.pth 权重')
        state = torch.load(weights, map_location='cpu', weights_only=True)['params']
        layers = []
        for i in range(35):
            w = state[f'body.{i}.weight']
            if w.ndim == 1:
                op = nn.PReLU(w.shape[0])
            else:
                b = state[f'body.{i}.bias']
                # 将 4× 子像素通道聚合成 2×，等价于先重排再对每个 2×2 方块取平均。
                if i == 34:
                    def half_phase(t):
                        return t.reshape(3,2,2,2,2,*t.shape[1:]).mean((2,4)).reshape(12,*t.shape[1:])
                    w,b = half_phase(w),half_phase(b)
                op = nn.Conv2d(w.shape[1],w.shape[0],3,padding=1)
                op.bias.data.copy_(b)
            op.weight.data.copy_(w)
            layers.append(op)
        self.dtype = torch.float16 if str(device).startswith('cuda') else torch.float32
        self.device = device
        self.net = nn.Sequential(*layers,nn.PixelShuffle(2)).eval().to(
            device=device,dtype=self.dtype,memory_format=torch.channels_last)
        self.net.requires_grad_(False)

    @torch.inference_mode()
    def tensor(self, frame):
        if not frame.flags.writeable:
            frame=frame.copy()
        rgb = torch.from_numpy(frame).to(device=self.device,dtype=self.dtype)
        rgb = rgb.flip(2).permute(2,0,1).unsqueeze(0).div_(255.)
        # 镜像延拓，避免画面四周被零填充压暗
        center = F.pad(rgb,(16,16,16,16),mode='reflect').contiguous(memory_format=torch.channels_last)
        res = self.net(center)[:,:,32:-32,32:-32]
        return res + F.interpolate(rgb,scale_factor=2,mode='nearest')

    def __call__(self, frame):
        out = self.tensor(frame)
        return out[0].permute(1,2,0).flip(2).mul_(255).round_().clamp_(0,255).byte().cpu().numpy()
