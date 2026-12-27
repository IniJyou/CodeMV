// Output pixel centers are integers. The two-times-smaller guide and four-times-
// smaller motion grid use half-pixel center alignment. No previous output frame
// is ever sampled by restore_pixel. The filter is exactly bidirectional.
constexpr int W=3840,H=2160,N=W*H;
constexpr int GW=1920,GH=1080;
constexpr int FW=960,FH=540,FN=FW*FH;
using byte=unsigned char;
#define DEV __device__ __forceinline__
DEV int limit(int x,int w){return min(w-1,max(0,x));}
DEV float sat(float x){return __saturatef(x);}
DEV float sq(float x){return x*x;}
DEV float interp(float a,float b,float t){return a+t*(b-a);}
DEV float vlen(float a,float b){return sqrtf(a*a+b*b);}
DEV float ramp(float v,float low,float high){
    float q=sat((v-low)/(high-low));
    return q*q*(3.f-2.f*q);
}
DEV float guide(const byte* g,int x,int y){return g[limit(y,GH)*GW+limit(x,GW)];}
DEV float linear(const byte *g,float x,float y){
    int ix=__float2int_rd(x),iy=__float2int_rd(y);
    float u=x-ix,v=y-iy;
    return interp(interp(guide(g,ix,iy),guide(g,ix+1,iy),u),
                  interp(guide(g,ix,iy+1),guide(g,ix+1,iy+1),u),v);
}
DEV float luminance(float3 c){return 0.0722f*c.x+0.7152f*c.y+0.2126f*c.z;}
DEV byte round8(float x){return (byte)min(255,max(0,__float2int_rn(x)));}
DEV float2 vec(float2 a,float2 b,float w){
    return make_float2(interp(a.x,b.x,w),interp(a.y,b.y,w));
}
DEV float4 vec(float4 a,float4 b,float w){
    return make_float4(interp(a.x,b.x,w),interp(a.y,b.y,w),interp(a.z,b.z,w),interp(a.w,b.w,w));
}
template<class T> DEV T flow_at(const T *q,float u,float v){
    int x=__float2int_rd(u),y=__float2int_rd(v);
    int a=limit(x,FW),b=limit(x+1,FW),t=limit(y,FH)*FW,s=limit(y+1,FH)*FW;
    return vec(vec(q[t+a],q[t+b],u-x),vec(q[s+a],q[s+b],u-x),v-y);
}

extern "C" __global__ void pack_colors(const uchar3 *in,uchar4 *saved) {
    int x=blockIdx.x*blockDim.x+threadIdx.x,y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=W||y>=H)return;
    int i=y*W+x;
    uchar3 p=in[i];
    saved[i]=make_uchar4(p.x,p.y,p.z,(18*p.x+183*p.y+55*p.z+128)>>8);
}

// Refine DIS at the original luma resolution and decide when to hold a region
// perfectly still. In an uncovered region the inverse displacement disagrees,
// or the predicted patch itself has a large error. Both suppress mixing.
extern "C" __global__ void motion_link(const byte* g0,const byte* g1,
                         const float2* f,const float2* b,float4* out,
                         float ca,float cb,float cx,float cy) {
    int x=blockIdx.x*blockDim.x+threadIdx.x,y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=FW||y>=FH)return;
    int id=y*FW+x;
    int u=2*x+1,v=2*y+1;
    float same=0.f,peak=0.f,core=0.f;
    #pragma unroll
    for(int j=-2;j<=2;j++)for(int i=-2;i<=2;i++){
        float d=fabsf(guide(g0,u+i*2,v+j*2)-guide(g1,u+i*2,v+j*2));
        same+=d;peak=fmaxf(peak,d);
        if(i>=-1&&i<=1&&j>=-1&&j<=1)core+=d;
    }
    same*=.04f;
    core*=1.f/9.f;
    if(same<.40f && peak<=2.f){
        out[id]=make_float4(0.f,0.f,1.f,1.f);
        return;
    }
    float2 raw=f[id];
    float dx=2.f*raw.x,dy=2.f*raw.y;
    float use_prior=0.f;
    if(ca<1.f) {
        // Prefer measured camera motion in the aperture of a long edge only if
        // a wider patch still matches. Local movement can override the camera.
        float ax=ca*u-cb*v+cx,ay=cb*u+ca*v+cy;
        float prior=0,local=0;
        #pragma unroll
        for(int j=-2;j<=2;j++)for(int i=-2;i<=2;i++){
            int a=u+i*3,c=v+j*3;
            float ref=guide(g0,a,c);
            prior+=fminf(12.f,fabsf(ref-linear(g1,a+ax,c+ay)));
            local+=fminf(12.f,fabsf(ref-linear(g1,a+dx,c+dy)));
        }
        if(prior<=local+4.f && prior<=84.f){
            dx=ax;dy=ay;use_prior=1.f-ramp(prior,34.f,84.f);
        }
    }
    // A robust local Lucas-Kanade update limits the subpixel error on thin
    // line art. Use the guide's gradient throughout so holds do not drift.
    #pragma unroll 1
    for(int iter=0;iter<2;++iter){
        float xx=105.f,xy=0,yy=105.f,xt=0,yt=0;
        #pragma unroll
        for(int j=-2;j<=2;j++)for(int i=-2;i<=2;i++){
            int a=u+i*2,c=v+j*2;
            float gx=.5f*(guide(g0,a+1,c)-guide(g0,a-1,c));
            float gy=.5f*(guide(g0,a,c+1)-guide(g0,a,c-1));
            float dt=guide(g0,a,c)-linear(g1,a+dx,c+dy);
            float w=1.f/(1.f+.0025f*dt*dt);
            xx+=w*gx*gx; yy+=w*gy*gy; xy+=w*gx*gy;
            xt+=w*gx*dt; yt+=w*gy*dt;
        }
        float r=1.f/(xx*yy-xy*xy);
        float vx=(yy*xt-xy*yt)*r,vy=(xx*yt-xy*xt)*r;
        float t=.85f/fmaxf(1.f,vlen(vx,vy)*1.25f);
        dx+=vx*t;dy+=vy*t;
    }
    float warped=0.f,nearby=0.f;
    #pragma unroll
    for(int j=-2;j<=2;j++)for(int i=-2;i<=2;i++){
        int a=u+i*2,c=v+j*2;
        float d=fabsf(guide(g0,a,c)-linear(g1,a+dx,c+dy));
        warped+=d;
        if(i>=-1&&i<=1&&j>=-1&&j<=1)nearby+=d;
    }
    float err=.65f*warped*.04f+.35f*nearby/9.f;
    float base=.65f*same+.35f*core;
    float amount=vlen(dx,dy);
    float hold=(1.f-ramp(base,.70f,2.65f))*(1.f-ramp(peak,4.f,17.f));
    if((err>=base-.22f && base<3.5f) || amount<.045f || (hold>.75f && amount<.16f)){
        float strength=(1.f-ramp(base,1.1f,4.f))*(1.f-.75f*ramp(peak,5.f,25.f));
        out[id]=make_float4(0,0,strength,hold);
        return;
    }
    float2 rev=flow_at(b,x+dx*.5f,y+dy*.5f);
    float mismatch=vlen(.5f*dx+rev.x,.5f*dy+rev.y);
    float q=(1.f-ramp(err,1.05f,5.6f))*fmaxf(use_prior,1.f-ramp(mismatch,.32f,2.1f));
    q*=1.f-ramp(amount,30.f,80.f);
    if(err>base+.4f)q=0;
    if(q<.35f && hold>.15f){
        out[id]=make_float4(0,0,hold,hold);return;
    }
    out[id]=make_float4(2.f*dx,2.f*dy,q,0.f);
}

DEV float3 as3(uchar4 c){return make_float3(c.x,c.y,c.z);}
DEV float3 plus(float3 a,float3 b){return make_float3(a.x+b.x,a.y+b.y,a.z+b.z);}
DEV float3 minus3(float3 a,float3 b){return make_float3(a.x-b.x,a.y-b.y,a.z-b.z);}
DEV float3 times(float3 a,float t){return make_float3(a.x*t,a.y*t,a.z*t);}
DEV float maxabs(float3 a){return fmaxf(fabsf(a.x),fmaxf(fabsf(a.y),fabsf(a.z)));}
DEV float4 cubic_weights(float q){
    return make_float4(-.5f*q*sq(1-q),1.f-2.5f*q*q+1.5f*q*q*q,
                        .5f*q+2.f*q*q-1.5f*q*q*q,-.5f*q*q*(1-q));
}
DEV float3 row(const uchar4 *p,int x,float4 w) {
    return plus(plus(times(as3(p[limit(x-1,W)]),w.x),times(as3(p[limit(x,W)]),w.y)),
                plus(times(as3(p[limit(x+1,W)]),w.z),times(as3(p[limit(x+2,W)]),w.w)));
}
DEV float3 fetch(const uchar4* p,float x,float y) {
    int a=__float2int_rn(x),b=__float2int_rn(y);
    if(fabsf(x-a)+fabsf(y-b)<.03f) return as3(p[b*W+a]);
    a=__float2int_rd(x); b=__float2int_rd(y);
    float4 wx=cubic_weights(x-a),wy=cubic_weights(y-b);
    return plus(plus(times(row(p+W*limit(b-1,H),a,wx),wy.x),times(row(p+W*limit(b,H),a,wx),wy.y)),
                plus(times(row(p+W*limit(b+1,H),a,wx),wy.z),times(row(p+W*limit(b+2,H),a,wx),wy.w)));
}

DEV float line_power(const uchar4* src,int x,int y){
    int xa=limit(x-1,W),xb=limit(x+1,W),ya=limit(y-1,H),yb=limit(y+1,H);
    float c=src[y*W+x].w;
    return fmaxf(fmaxf(fabsf(src[y*W+xa].w-c),fabsf(src[y*W+xb].w-c)),
                 fmaxf(fabsf(src[ya*W+x].w-c),fabsf(src[yb*W+x].w-c)));
}

// Reject inconsistent colors independently of the guide. A fast edge can occupy
// different subpixels within a matching guide pixel. Keep it from spreading.
// Always sample a raw neighbor once, never an already resampled image.
extern "C" __global__ void restore_pixel(const uchar4* images,const float4* motion,
                               float4* out,int slots,int center,int left,int right,float strength,
                               const byte* lumas,float texture) {
    int x=blockIdx.x*blockDim.x+threadIdx.x,y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=W||y>=H)return;
    int id=y*W+x;
    const uchar4* frame=images+center*N;
    float3 now=as3(frame[id]);
    float edge=line_power(frame,x,y);
    const byte* ref=lumas+center*GW*GH;
    float u0=.5f*x-.25f,v0=.5f*y-.25f;
    float base=linear(ref,u0,v0);
    float low=base,high=base;
    if(texture>0.f){
        #pragma unroll
        for(int yy=-1;yy<=1;yy++)for(int xx=-1;xx<=1;xx++){
            float sample=guide(ref,x/2+2*xx,y/2+2*yy);
            low=fminf(low,sample);
            high=fmaxf(high,sample);
        }
    }
    float soft=texture*(1.f-ramp(high-low,24.f,54.f));
    float weight=1.f;
    float3 sum=make_float3(0,0,0);
    float lock=0;
    #pragma unroll
    for(int direction=0;direction<2;direction++){
        int n=direction?right:left;
        int stride=direction?1:-1;
        float px=x,py=y,confidence=1,held=1,falloff=1;
        int k=center;
        #pragma unroll 1
        for(int j=1;j<=n;j++){
            const float4* field=motion+(2*k+direction)*FN;
            float4 link=flow_at(field,(px-1.5f)*.25f,(py-1.5f)*.25f);
            confidence=fminf(confidence,link.z);
            if(confidence<.06f)break;
            held=fminf(held,link.w);
            px+=link.x;py+=link.y;
            if(px<0.f||px>W-1||py<0.f||py>H-1)break;
            k+=stride;
            if(k<0) k+=slots;
            if(k>=slots) k-=slots;
            float3 other=fetch(images+k*N,px,py);
            float3 d=minus3(other,now);
            float diff=.45f*fabsf(luminance(d))+.55f*maxabs(d);
            float threshold=interp(10.f+.34f*fminf(edge,95.f),24.f+.55f*fminf(edge,90.f),held);
            float w=confidence*falloff*sq(sat(1.f-sq(diff/threshold)));
            float edgeTrust=1.f-ramp(edge,4.f,38.f)*.45f*(1.f-held);
            w*=edgeTrust;
            // A small wave may be real even when DIS says "no motion".
            // Keep the component supported by the current source luma. Ignore
            // rounding noise and protect the coherent high-contrast edges.
            if(soft>.02f && w>.002f && held<.9999f){
                float obs=linear(lumas+k*GW*GH,.5f*px-.25f,.5f*py-.25f)-base;
                float predicted=luminance(d);
                float match=sat(obs*1.1644f*predicted/(predicted*predicted+.78f));
                float protect=.93f*soft*match*ramp(fabsf(obs),.75f,2.25f);
                d=times(d,1.f-protect);
            }
            sum=plus(sum,times(d,w));
            weight+=w;lock+=held*w;
            falloff*=interp(.75f,__expf(-.017f*(2.f*j+1.f)),held);
            confidence*=1.f-ramp(diff,threshold*.73f,threshold*1.75f)*.95f;
        }
    }
    float stability=lock/fmaxf(weight-1,.0001f);
    float keep=.14f*ramp(edge,6.f,38.f)*(1.f-stability);
    float3 delta=times(sum,strength*(1.f-keep)/weight);
    float3 color=plus(now,delta);
    float active=sat((weight-1)*.65f);
    out[id]=make_float4(color.x,color.y,color.z,active*strength*(1.f-.83f*stability));
}
// Restore the small loss of contrast from subpixel interpolation on travelling
// lines. Work on the temporally filtered result. A bounded luma correction
// avoids color fringes, and has zero weight on cuts or unmatched pixels.
DEV float luma4(float4 c){return .0722f*c.x+.7152f*c.y+.2126f*c.z;}
extern "C" __global__ void restore_edge(const float4* p,uchar3* out,float texture){
    int x=blockIdx.x*blockDim.x+threadIdx.x,y=blockIdx.y*blockDim.y+threadIdx.y;
    if(x>=W||y>=H)return;
    int id=y*W+x;
    float4 c=p[id];
    float l=luma4(c);
    float u=luma4(p[limit(y-2,H)*W+x]),d=luma4(p[limit(y+2,H)*W+x]);
    float a=luma4(p[y*W+limit(x-2,W)]),b=luma4(p[y*W+limit(x+2,W)]);
    float detail=l-(a+b+u+d)*.25f;
    float gain=(.039f-.029f*ramp(fabsf(detail),8,24))*c.w;
    float weak=texture*(1.f-ramp(fmaxf(fmaxf(fabsf(l-a),fabsf(l-b)),fmaxf(fabsf(l-u),fabsf(l-d))),8.f,18.f));
    float restore=0;
    if(weak>.01f){
        float up=luma4(p[limit(y-4,H)*W+x]),down=luma4(p[limit(y+4,H)*W+x]);
        float tx=luma4(p[y*W+limit(x-4,W)]),bx=luma4(p[y*W+limit(x+4,W)]);
        float d2=l-.25f*(up+down+tx+bx);
        float local=fmaxf(fmaxf(fabsf(l-up),fabsf(l-down)),fmaxf(fabsf(l-tx),fabsf(l-bx)));
        float coherent=ramp(detail*d2,.18f,2.f)*(1.f-ramp(local,11.f,27.f));
        restore=weak*coherent*c.w*fminf(.94f,fmaxf(-.94f,.168f*d2));
    }
    float adjust=fminf(1.25f,fmaxf(-1.25f,detail*gain+restore));
    out[id]=make_uchar3(round8(c.x+adjust),round8(c.y+adjust),round8(c.z+adjust));
}
