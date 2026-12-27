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
constexpr int W=3840, H=2160;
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
        constexpr int nx=40,ny=22;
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
    // Delaunay 网格只关心点的位置。这里比较同一个凸四边形两种连法
    // 的像素误差，让网格边沿帽檐、桥梁和星轨走，避免切过细线。
    struct Loss { float cost=-1; float worst=0; };
    int area2(int i,int j,int k) const {
        const Point &a=pts[i],&b=pts[j],&c=pts[k];
        return cross(b.x-a.x,b.y-a.y,c.x-a.x,c.y-a.y);
    }
    Loss loss(int i,int j,int k) const {
        const Point &a=pts[i],&b=pts[j],&c=pts[k];
        int bx=b.x-a.x, by=b.y-a.y, cx=c.x-a.x, cy=c.y-a.y;
        float q=1.f/cross(bx,by,cx,cy);
        int start[]={a.b,a.g,a.r},db[]={b.b-a.b,b.g-a.g,b.r-a.r},dc[]={c.b-a.b,c.g-a.g,c.r-a.r};
        float dx[3],dy[3];
        for(int u=0;u<3;u++){
            dx[u]=cross(db[u],dc[u],by,cy)*q; dy[u]=cross(bx,cx,db[u],dc[u])*q;
        }
        float score=0,peak=0;
        rows(a,b,c,[&](int y,int x0,int x1){
            const auto *col=src+3*(y*W+x0);
            float s[3];for(int u=0;u<3;u++)s[u]=start[u]+(y-a.y)*dy[u];
            for(int x=x0;x<=x1;x++,col+=3){
                float err=0;
                for(int u=0;u<3;u++){
                    float d=s[u]+(x-a.x)*dx[u]-col[u];
                    err+=d*d;
                }
                peak=max(peak,err);
                score+=err;
            }
        });
        return {score,peak};
    }
    void align_edges(int passes) {
        vector<Loss> error(tri.size());
        for(int pass=0; pass<passes; ++pass){
            int flips=0;
            for(int ti=0; ti<int(tri.size()); ++ti){
                auto &t=tri[ti];
                for(int i=0; i<3;i++){
                    int opposite=t.adj[i];
                    if(opposite<0 || opposite/3<=ti) continue;
                    int st=opposite/3,j=opposite%3;
                    auto &s=tri[st];
                    int a=t.v[i], b=t.v[(i+1)%3], c=t.v[(i+2)%3], d=s.v[(j+2)%3];
                    int f=area2(c,d,b),g=area2(d,c,a);
                    if(f<=0 || g<=0 || f+g<=3) continue;
                    auto &p=pts[c], &q=pts[d];
                    int dd=(q.x-p.x)*(q.x-p.x)+(q.y-p.y)*(q.y-p.y);
                    if(dd>32*min(f,g)) continue;
                    if(error[ti].cost<0) error[ti]=loss(a,b,c);
                    if(error[st].cost<0) error[st]=loss(b,a,d);
                    float before=error[ti].cost+error[st].cost;
                    if(before<4.f) continue;
                    Loss e=loss(c,d,b);
                    if(e.cost>.955f*before) continue;
                    Loss h=loss(d,c,a);
                    if(e.cost+h.cost+1.f>=.955f*before) continue;
                    if(max(e.worst,h.worst)>1.16f*max(error[ti].worst,error[st].worst)+2.f) continue;
                    int bc=t.adj[(i+1)%3],ca=t.adj[(i+2)%3],ad=s.adj[(j+1)%3],db=s.adj[(j+2)%3];
                    t.v[0]=c;t.v[1]=d;t.v[2]=b;
                    s.v[0]=d;s.v[1]=c;s.v[2]=a;
                    join(ti*3,st*3);
                    join(ti*3+1,db); join(ti*3+2,bc);
                    join(st*3+1,ca); join(st*3+2,ad);
                    error[ti]=e;error[st]=h;++flips;
                    break;
                }
            }
            if(flips==0) break;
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
        auto *out=dst+12;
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
        memcpy(dst,&bytes,4);memcpy(dst+4,&n,4);memcpy(dst+8,&m,4);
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
    if(max_points<1024||max_points>260000||threshold<1.f)return 0;
    Mesh mesh(input_bgr,max_points,threshold);
    mesh.generate(max_points);
    mesh.align_edges(2);
    mesh.fit();
    if(out_bgr) mesh.paint(out_bgr);
    return mesh.encode(packed);
}

// 从已保存的分片重绘成片。只读取几何与颜色，可在没有超分缓存时独立导出。
// 每个分片内一帧的结构：12 字节小端头、3 个颜色差分平面、
// ZigZag 坐标差、各顶点关联的三角形个数、相对于最小顶点的两个索引差。
static int rasterize(const uint8_t *buf, int bytes, uint8_t *out, float *xy, uint8_t *bgr){
    if(!buf || !out || bytes<12) return -1;
    uint32_t size,n,m;
    memcpy(&size,buf,4);memcpy(&n,buf+4,4);memcpy(&m,buf+8,4);
    if(size!=uint32_t(bytes)||n<943||n>260000||m!=2*n-126||size<12+6*n+2*m)return -2;
    Mesh mesh(nullptr,int(n),0);
    auto color=buf+12;
    auto p=color+3*n;
    const auto end=buf+bytes;
    auto var=[&](){
        int v=0;
        for(int shift=0;shift<=14;shift+=7){
            if(p>=end) return -1;
            unsigned c=*p++;
            v|=int(c&127)<<shift;
            if(c<128) return v;
        }
        return -1;
    };
    int x=0,y=0,g=0,rg=0,bg=0;
    for(uint32_t i=0;i<n;i++) {
        int dx=var(),dy=var();
        if(dx<0||dy<0) return -3;
        x+=(dx>>1)^-(dx&1); y+=(dy>>1)^-(dy&1);
        if(x<0 || x>W+1 || y<0 || y>H+1) return -4;
        g+=color[i];rg+=color[n+i];bg+=color[2*n+i];
        mesh.pts.push_back({x-1,y-1,uint8_t(g+rg),uint8_t(g),uint8_t(g+bg)});
        if(xy && bgr) {
            xy[2*i]=float(x)-.5f; xy[2*i+1]=float(y)-.5f;
            bgr[3*i]=uint8_t(g+bg); bgr[3*i+1]=uint8_t(g); bgr[3*i+2]=uint8_t(g+rg);
        }
    }
    if(end-p<n) return -5;
    auto counts=p;p+=n;
    int64_t area=0;
    for(int i=0;i<int(n);i++)for(int left=counts[i];left>0;left--){
        int b=i+var(),c=i+var();
        if(b<=i||c<=i||b>=int(n)||c>=int(n))return -6;
        int a=mesh.area2(i,b,c);
        if(a<=0)return -7;
        area+=a;
        mesh.face(i,b,c);
    }
    if(p!=end || mesh.tri.size()!=m || area!=2ll*(W+1)*(H+1)) return -8;
    mesh.paint(out);
    return int(n);
}
API int draw_mesh(const uint8_t *buf, int bytes, uint8_t *out){
    return rasterize(buf,bytes,out,nullptr,nullptr);
}
// 同时返回像素中心坐标和顶点底色，供低频色偏校正使用。几何连接和坐标不变。
API int read_palette(const uint8_t *buf,int bytes,uint8_t *out,float *xy,uint8_t *bgr){
    return rasterize(buf,bytes,out,xy,bgr);
}
