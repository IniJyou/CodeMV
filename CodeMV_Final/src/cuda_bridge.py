"""用 PyTorch 自带的 NVRTC 在当前 GPU 上编译本项目的时域融合内核。"""
import ctypes as ct
import os
from pathlib import Path

import torch

P = ct.c_void_p
S = ct.c_char_p
I = ct.c_int
Z = ct.c_size_t


class Kernels:
    def __init__(self, filename):
        if not torch.cuda.is_available():
            raise RuntimeError("本次 4K 稳定重建使用 NVIDIA CUDA，请安装支持 CUDA 的 PyTorch")
        self.guard = torch.empty(1, device='cuda')
        folder = Path(torch.__file__).resolve().parent / 'lib'
        if os.name == 'nt':
            libs = sorted(x for x in folder.glob('nvrtc64_*.dll') if '.alt.' not in x.name)
            if not libs:
                raise FileNotFoundError('未在 PyTorch 中找到 NVRTC')
            self.folder = os.add_dll_directory(str(folder))
            nv = self.compiler = ct.CDLL(str(libs[-1]))
            self.driver = ct.WinDLL('nvcuda.dll')
        else:
            nv = self.compiler = ct.CDLL('libnvrtc.so')
            self.driver = ct.CDLL('libcuda.so.1')
        arch = torch.cuda.get_device_capability()
        opts = [('--gpu-architecture=compute_%d%d' % arch).encode(), b'--std=c++17', b'--use_fast_math']
        program = P()
        self.ok(nv.nvrtcCreateProgram(ct.byref(program), S(Path(filename).read_bytes()),
                                      S(b'stabilize.cu'), 0, None, None))
        try:
            status = nv.nvrtcCompileProgram(program,len(opts),(S*len(opts))(*opts))
            if status:
                size = Z()
                nv.nvrtcGetProgramLogSize(program,ct.byref(size))
                log = ct.create_string_buffer(size.value)
                nv.nvrtcGetProgramLog(program,log)
                raise RuntimeError(log.value.decode(errors='replace'))
            size = Z()
            self.ok(nv.nvrtcGetPTXSize(program,ct.byref(size)))
            code = ct.create_string_buffer(size.value)
            self.ok(nv.nvrtcGetPTX(program,code))
            self.module = P()
            self.ok(self.driver.cuModuleLoadData(ct.byref(self.module),code))
        finally:
            nv.nvrtcDestroyProgram(ct.byref(program))
        self.func = {}

    @staticmethod
    def ok(code):
        if code:
            raise RuntimeError(f'CUDA 调用失败，错误码 {code}')

    def __call__(self, name, w, h, *args):
        if name not in self.func:
            fn = P()
            self.ok(self.driver.cuModuleGetFunction(ct.byref(fn),self.module,S(name.encode())))
            self.func[name] = fn
        vals = []
        for arg in args:
            if isinstance(arg,torch.Tensor):
                assert arg.device == self.guard.device and arg.is_contiguous()
                vals.append(P(arg.data_ptr()))
            elif isinstance(arg,int):
                vals.append(I(arg))
            else:
                vals.append(ct.c_float(float(arg)))
        pointers = (P*len(vals))(*(ct.addressof(v) for v in vals))
        stream = P(torch.cuda.current_stream().cuda_stream)
        self.ok(self.driver.cuLaunchKernel(self.func[name],(w+31)//32,(h+7)//8,1,
                                           32,8,1,0,stream,pointers,None))
