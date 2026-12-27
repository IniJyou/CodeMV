// Whole-picture version of the local metrics in flicker.py. One thread visits one
// unscaled reference pixel and all four pixels in each corresponding 4K frame.
// Inputs are limited-range Y' bytes. All reductions are exact integer sums.
using u8=unsigned char;
using u32=unsigned int;
constexpr int W=3840,H=2160, w=1920,h=1080;
#define DEV __device__ __forceinline__
DEV u32 grad(const u8* p, int x,int y){
    // 3x3 Sobel, BORDER_REFLECT_101, before scaling by 1/8.
    int l=x==0?1:x-1, r=x==W-1?W-2:x+1;
    int t=(y==0?1:y-1)*W, b=(y==H-1?H-2:y+1)*W;
    int dx=(int)p[t+r]-p[t+l]+2*((int)p[y*W+r]-p[y*W+l])+p[b+r]-p[b+l];
    int dy=(int)p[b+l]-p[t+l]+2*((int)p[b+x]-p[t+x])+p[b+r]-p[t+r];
    return dx*dx+dy*dy;
}
DEV void group(u32* dst,int col,u32 val){
    #pragma unroll
    for(int k=16;k;k>>=1)val+=__shfl_down_sync(0xffffffffu,val,k);
    // A 32 x 8 block covers 1024 4K samples. Even a worst-case gradient sum
    // is bounded by 1024*2*1020^2, which fits in a signed 32-bit output bin.
    if(threadIdx.x==0)atomicAdd(dst+col*(w/32)*(h/8),val);
}
extern "C" __global__ void measure(const u8* a,const u8* b,const u8* c,
    const u8* p,const u8* q,const u8* r,const u8* u,const u8* v,const u8* z, u32* totals){
    const int x=blockIdx.x*32+threadIdx.x, y=blockIdx.y*8+threadIdx.y;
    const int i=y*w+x;
    const bool moving=max(abs((int)b[i]-a[i]),abs((int)b[i]-c[i]))>=8;
    int lo=255,hi=0,diff=0;
    #pragma unroll
    for(int dy=-1;dy<=1;dy++){
        #pragma unroll
        for(int dx=-1;dx<=1;dx++){
            int m=max(0,min(y+dy,h-1))*w+max(0,min(x+dx,w-1));
            int val=(int)b[m];
            lo=min(lo,val);hi=max(hi,val);
            diff=max(diff,max(abs(val-a[m]),abs(val-c[m])));
        }
    }
    bool still=diff<=1,edge=hi-lo>=6;
    u32 before=0,after=0,old_grad=0,new_grad=0,old_high=0,new_high=0;
    #pragma unroll
    for(int k=0;k<4;k++){
        const int sx=2*x+(k&1),sy=2*y+(k>>1),j=sy*W+sx;
        if(still){
            int old_d=2*q[j]-p[j]-r[j],new_d=2*v[j]-u[j]-z[j];
            before+=old_d*old_d;after+=new_d*new_d;
            old_high+=abs(old_d)>6;new_high+=abs(new_d)>6;
        }
        if(edge){
            old_grad+=grad(q,sx,sy);new_grad+=grad(v,sx,sy);
        }
    }
    u32* dst=totals+blockIdx.y*(w/32)+blockIdx.x;
    group(dst,0,still?4:0);
    group(dst,1,before);group(dst,2,after);
    group(dst,3,edge && still?4:0);
    group(dst,4,edge?before:0);group(dst,5,edge?after:0);
    group(dst,6,edge?4:0);
    group(dst,7,old_grad);group(dst,8,new_grad);
    group(dst,9,edge && moving?4:0);
    group(dst,10,moving?old_grad:0);group(dst,11,moving?new_grad:0);
    group(dst,12,diff==0?4:0);
    group(dst,13,diff==0?before:0);group(dst,14,diff==0?after:0);
    group(dst,15,old_high);group(dst,16,new_high);
}
