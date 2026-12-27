// 每个顶点都是手绘原片上的一个采样点。找出颜色插值误差最大的地方，
// 插入一点并重新连接其周围的 Delaunay 三角形，直到误差或顶点数达标。
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <queue>
#include <vector>
#include <cassert>
using namespace std;
namespace {
constexpr int W=1920, H=1080;
struct Point { int x,y; uint8_t r,g,b; };
struct Face { int v[3], adj[3]; int revision; };
struct Hit {
    float score;
    int id,rev,x,y;
    bool operator<(const Hit& b) const { return score < b.score; }
};
struct Rim { int a,b,other; };

inline int cross(int x1,int y1,int x2,int y2) { return x1*y2-x2*y1; }
inline bool containsInCircle(const Point &a,const Point &b,const Point &c,const Point &p) {
    // 整数运算保证圆周附近的判断一致
    int ax=a.x-p.x,ay=a.y-p.y,bx=b.x-p.x,by=b.y-p.y,cx=c.x-p.x,cy=c.y-p.y;
    int64_t aa=ax*ax+ay*ay, bb=bx*bx+by*by, cc=cx*cx+cy*cy;
    return aa*cross(bx,by,cx,cy)+bb*cross(cx,cy,ax,ay)+cc*cross(ax,ay,bx,by)>0;
}

// 扫描三角形覆盖的像素中心。顶点坐标允许比边界各多一像素，保证角落被覆盖。
template<class F> inline void rows(Point a,Point b,Point c,F line) {
    if(a.y>b.y) swap(a,b);
    if(b.y>c.y) swap(b,c);
    if(a.y>b.y) swap(a,b);
    float k=float(c.x-a.x)/(c.y-a.y);
    auto half=[&](const Point& u,const Point& v,int bottom){
        if(u.y==v.y) return;
        float j=float(v.x-u.x)/(v.y-u.y);
        for(int y=max(0,u.y);y<=min(H-1,bottom);y++){
            float x1=a.x+(y-a.y)*k, x2=u.x+(y-u.y)*j;
            if(x1>x2) swap(x1,x2);
            int left=max(0,int(ceilf(x1-.0003f))), right=min(W-1,int(floorf(x2+.0003f)));
            if(left<=right) line(y,left,right);
        }
    };
    half(a,b,b.y-(b.y<c.y));
    half(b,c,c.y);
}
struct Mesh {
    const uint8_t *src;
    vector<Point> pts;
    vector<Face> tri;
    vector<int> links,unused,cavity;
    vector<Rim> rim;
    priority_queue<Hit> queue;
    float limit;
    int counter=0;
    Mesh(const uint8_t *source,int cap,float threshold):src(source),links(cap,-1),limit(threshold){
        pts.reserve(cap); tri.reserve(2*cap);
    }
    int point(int x,int y) {
        int pix=clamp(y,0,H-1)*W+clamp(x,0,W-1);
        auto rgb=src+3*pix;
        pts.push_back({x,y,rgb[2],rgb[1],rgb[0]});
        return int(pts.size())-1;
    }
    // 边 e=3*t+i 从 v[i] 指向 v[(i+1)%3]，adj 中记录反方向的半边。
    void join(int e,int f) {
        tri[e/3].adj[e%3]=f;
        if(f>=0) tri[f/3].adj[f%3]=e;
    }
    int face(int a,int b,int c){
        int n;
        if(unused.empty()){ n=int(tri.size());tri.emplace_back(); }
        else{n=unused.back();unused.pop_back();}
        tri[n]={{a,b,c},{-1,-1,-1},++counter};
        return n;
    }
    void rate(int n) {
        auto &f=tri[n];
        auto &a=pts[f.v[0]], &b=pts[f.v[1]], &c=pts[f.v[2]];
        int bx=b.x-a.x, by=b.y-a.y, cx=c.x-a.x, cy=c.y-a.y;
        int area=cross(bx,by,cx,cy);
        if(area<=1) return;
        float q=1.f/area;
        int start[]={a.b,a.g,a.r},db[]={b.b-a.b,b.g-a.g,b.r-a.r},dc[]={c.b-a.b,c.g-a.g,c.r-a.r};
        float dx[3],dy[3];
        for(int j=0;j<3;j++){
            dx[j]=cross(db[j],dc[j],by,cy)*q; dy[j]=cross(bx,cx,db[j],dc[j])*q;
        }
        float peak=0; int px=0,py=0;
        rows(a,b,c,[&](int y,int x0,int x1){
            const auto *col=src+3*(y*W+x0);
            float s[3];for(int j=0;j<3;j++)s[j]=start[j]+(y-a.y)*dy[j];
            for(int x=x0;x<=x1;x++,col+=3){
                float e=0;
                for(int j=0;j<3;j++)e=max(e,fabsf(s[j]+(x-a.x)*dx[j]-col[j]));
                if(e>peak){peak=e;px=x;py=y;}
            }
        });
        // 限制细碎噪声的优先级，保留细线及星点
        float score=peak*(.76f+.24f*min(1.f,area/75.f));
        if(score>limit) queue.push({score,n,f.revision,px,py});
    }
    void seed(){
        // 沿图像外围延长一像素后，所有新增采样点都在初始矩形内部。
        constexpr int nx=20,ny=11;
        for(int y=0;y<=ny;y++)for(int x=0;x<=nx;x++)
            point(x*(W+1)/nx-1,y*(H+1)/ny-1);
        for(int y=0;y<ny;y++)for(int x=0;x<nx;x++){
            int a=y*(nx+1)+x, b=a+1, d=a+nx+1, c=d+1;
            int t=face(a,b,c), u=face(a,c,d);
            join(3*t+2,3*u);
            if(x) join(3*u+2,3*(t-2)+1);
            if(y) join(3*t,3*(u-nx*2)+1);
            rate(t);rate(u);
        }
    }
    void refine(const Hit& h) {
        int k=point(h.x,h.y);
        const auto &p=pts[k];
        cavity.clear(); rim.clear();
        cavity.push_back(h.id);tri[h.id].revision=0;
        for(size_t j=0;j<cavity.size();j++){
            int n=cavity[j];
            const auto &f=tri[n];
            for(int i=0;i<3;i++){
                int e=f.adj[i];
                if(e>=0){
                    auto &other=tri[e/3];
                    if(!other.revision) continue;
                    if(containsInCircle(pts[other.v[0]],pts[other.v[1]],pts[other.v[2]],p)){
                        other.revision=0;cavity.push_back(e/3); continue;
                    }
                }
                rim.push_back({f.v[i],f.v[(i+1)%3],e});
            }
            unused.push_back(n);
        }
        for(auto &edge:rim){
            int n=face(edge.a,edge.b,k);
            join(3*n,edge.other);
            links[edge.a]=n;
        }
        for(auto &edge:rim){
            int n=links[edge.a];
            join(3*n+1,3*links[edge.b]+2);
            rate(n);
        }
    }
    void generate(int cap){
        seed();
        while(!queue.empty() && int(pts.size())<cap){
            Hit h=queue.top();queue.pop();
            if(tri[h.id].revision==h.rev) refine(h);
        }
    }
    // 用像素覆盖面积校准颜色。一个孤立的星点不应使周围一大片天空都变亮。
    // 累积三角形中每个像素的残差，按重心权重分给三个顶点，再解稀疏正规方程。
    void fit(){
        struct Sum { float rgb[3]={},diag=1; };
        struct Pair { float ab=0,bc=0,ca=0; };
        vector<Sum> sums(pts.size());
        vector<Pair> pairs(tri.size());
        for(size_t i=0;i<tri.size();i++){
            auto &f=tri[i];
            auto &a=pts[f.v[0]], &b=pts[f.v[1]], &c=pts[f.v[2]];
            int bx=b.x-a.x,by=b.y-a.y,cx=c.x-a.x,cy=c.y-a.y;
            float q=1.f/cross(bx,by,cx,cy);
            auto &sa=sums[f.v[0]], &sb=sums[f.v[1]], &sc=sums[f.v[2]];
            auto &link=pairs[i];
            int start[]={a.b,a.g,a.r},db[]={b.b-a.b,b.g-a.g,b.r-a.r},dc[]={c.b-a.b,c.g-a.g,c.r-a.r};
            rows(a,b,c,[&](int y,int x0,int x1){
                const auto *col=src+3*(y*W+x0);
                for(int x=x0;x<=x1;x++,col+=3){
                    float v=q*cross(x-a.x,y-a.y,cx,cy),w=q*cross(bx,by,x-a.x,y-a.y),u=1-v-w;
                    sa.diag+=u*u;sb.diag+=v*v;sc.diag+=w*w;
                    link.ab+=u*v;link.bc+=v*w;link.ca+=w*u;
                    for(int j=0;j<3;j++){
                        float diff=col[j]-start[j]-v*db[j]-w*dc[j];
                        sa.rgb[j]+=u*diff;sb.rgb[j]+=v*diff;sc.rgb[j]+=w*diff;
                    }
                }
            });
        }
        vector<array<float,3>> corr(pts.size()),rhs(pts.size());
        for(int it=0;it<4;it++){
            for(size_t i=0;i<pts.size();i++)for(int j=0;j<3;j++)rhs[i][j]=sums[i].rgb[j];
            for(size_t i=0;i<tri.size();i++){
                auto &f=tri[i];int a=f.v[0],b=f.v[1],c=f.v[2]; auto &p=pairs[i];
                for(int j=0;j<3;j++){
                    rhs[a][j]-=p.ab*corr[b][j]+p.ca*corr[c][j];
                    rhs[b][j]-=p.ab*corr[a][j]+p.bc*corr[c][j];
                    rhs[c][j]-=p.bc*corr[b][j]+p.ca*corr[a][j];
                }
            }
            for(size_t i=0;i<pts.size();i++)for(int j=0;j<3;j++)
                corr[i][j]=.32f*corr[i][j]+.68f*rhs[i][j]/sums[i].diag;
        }
        for(size_t i=0;i<pts.size();i++){
            auto &p=pts[i];
            auto apply=[&](int val,int j){return uint8_t(clamp(int(val+.5f+corr[i][j]),0,255));};
            p.b=apply(p.b,0);p.g=apply(p.g,1);p.r=apply(p.r,2);
        }
    }
    // 纯 CPU 导出使用与 WebGL 成片相同的顶点与重心插值。
    void paint(uint8_t* out) const {
        for(auto &f:tri){
            auto &a=pts[f.v[0]], &b=pts[f.v[1]], &c=pts[f.v[2]];
            int bx=b.x-a.x,by=b.y-a.y,cx=c.x-a.x,cy=c.y-a.y;
            float q=1.f/cross(bx,by,cx,cy);
            float dx[3],dy[3]; int rgb[]={a.b,a.g,a.r},db[]={b.b-a.b,b.g-a.g,b.r-a.r},dc[]={c.b-a.b,c.g-a.g,c.r-a.r};
            for(int i=0;i<3;i++){
                dx[i]=cross(db[i],dc[i],by,cy)*q;
                dy[i]=cross(bx,cx,db[i],dc[i])*q;
            }
            rows(a,b,c,[&](int y,int x0,int x1){
                auto *dest=out+3*(y*W+x0);
                float s[3];
                for(int j=0;j<3;j++)s[j]=rgb[j]+.5f+(y-a.y)*dy[j];
                for(int x=x0;x<=x1;x++)for(int j=0;j<3;j++){
                    *dest++=uint8_t(clamp(int(s[j]+dx[j]*(x-a.x)),0,255));
                }
            });
        }
    }
    // Morton 空间排序使相邻点的位置、颜色和边编号常常只差一个小整数。
    static uint32_t spread(uint32_t v){
        v=(v|v<<8)&0x00ff00ffu; v=(v|v<<4)&0x0f0f0f0fu;
        v=(v|v<<2)&0x33333333u; return (v|v<<1)&0x55555555u;
    }
    int encode(uint8_t *dst) const {
        int n=int(pts.size()),m=int(tri.size());
        vector<pair<uint32_t,int>> order(n);
        for(int i=0;i<n;i++) order[i]={spread(pts[i].x+1)|(spread(pts[i].y+1)<<1),i};
        sort(order.begin(),order.end());
        vector<int> rank(n), head(n,-1), next(m);
        vector<array<int,2>> ends(m);
        auto *out=dst+8;
        auto put=[&](unsigned v){
            while(v>=128){*out++=uint8_t(v|128);v>>=7;}
            *out++=uint8_t(v);
        };
        int x=0,y=0,g=0,rg=0,bg=0;
        auto *color=out;out+=n*3;
        for(int i=0;i<n;i++){
            int j=order[i].second;rank[j]=i;
            auto &p=pts[j];
            color[i]=uint8_t(p.g-g);color[n+i]=uint8_t(p.r-p.g-rg);color[2*n+i]=uint8_t(p.b-p.g-bg);
            g=p.g;rg=p.r-p.g;bg=p.b-p.g;
            int dx=p.x+1-x,dy=p.y+1-y;
            put(dx<0?-2*dx-1:2*dx); put(dy<0?-2*dy-1:2*dy);
            x=p.x+1;y=p.y+1;
        }
        for(int i=0;i<m;i++){
            auto &f=tri[i]; int a=rank[f.v[0]],b=rank[f.v[1]],c=rank[f.v[2]];
            if(b<a && b<c){swap(a,b);swap(b,c);}
            else if(c<a && c<b){swap(a,c);swap(b,c);}
            next[i]=head[a];head[a]=i;ends[i]={b-a,c-a};
        }
        auto *counts=out;out+=n;
        for(int i=0;i<n;i++){
            int count=0;
            for(int j=head[i];j!=-1;j=next[j]){
                put(ends[j][0]);put(ends[j][1]);count++;
            }
            if(count>255) return -1;
            counts[i]=uint8_t(count);
        }
        int bytes=int(out-dst);
        memcpy(dst,&bytes,4);memcpy(dst+4,&n,2);memcpy(dst+6,&m,2);
        return bytes;
    }
};
}
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif
API int make_mesh(const uint8_t *input_bgr,int max_points,float threshold,uint8_t *packed,uint8_t *out_bgr){
    if(max_points<512||max_points>32000||threshold<1.f)return 0;
    Mesh mesh(input_bgr,max_points,threshold);
    mesh.generate(max_points);
    mesh.fit();
    if(out_bgr) mesh.paint(out_bgr);
    return mesh.encode(packed);
}
