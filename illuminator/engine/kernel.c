// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Sascha Pape
/* Illuminator - schnelle Pixelroutinen. (c) 2026 Sascha Pape */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#ifdef _WIN32   /* dort zwei DLLs statt Auswahl beim Laden, siehe windows/bauen.sh */
#define MV
#else
#define MV __attribute__((target_clones("arch=x86-64-v3","default")))
#endif
#define LUTN 4096
static inline float clampf(float x,float a,float b){return x<a?a:(x>b?b:x);}
static inline float s2l(float c){return c<=0.04045f?c/12.92f:powf((c+0.055f)/1.055f,2.4f);}
static inline float l2s(float c){return c<=0.0031308f?c*12.92f:1.055f*powf(c,1.0f/2.4f)-0.055f;}
static inline float lutf(const float*t,float x){
  x=clampf(x,0.f,1.f)*(LUTN-1); int i=(int)x; if(i>LUTN-2)i=LUTN-2; float f=x-i; return t[i]+(t[i+1]-t[i])*f;}

MV void k_u16_to_f(const uint16_t*s,float*d,ptrdiff_t n){for(ptrdiff_t i=0;i<n;i++)d[i]=s[i]*(1.f/65535.f);}
MV void k_f_to_u8(const float*s,uint8_t*d,ptrdiff_t n){for(ptrdiff_t i=0;i<n;i++)d[i]=(uint8_t)(clampf(s[i],0.f,1.f)*255.f+0.5f);}
MV void k_f_to_u16(const float*s,uint16_t*d,ptrdiff_t n){for(ptrdiff_t i=0;i<n;i++)d[i]=(uint16_t)(clampf(s[i],0.f,1.f)*65535.f+0.5f);}
MV void k_luma(const float*s,float*d,ptrdiff_t n){for(ptrdiff_t i=0;i<n;i++)d[i]=0.2126f*s[3*i]+0.7152f*s[3*i+1]+0.0722f*s[3*i+2];}
MV void k_lut1(const float*s,float*d,ptrdiff_t n,const float*t){for(ptrdiff_t i=0;i<n;i++)d[i]=lutf(t,s[i]);}
MV void k_lut3(float*p,ptrdiff_t n,const float*r,const float*g,const float*b){
  for(ptrdiff_t i=0;i<n;i++){p[3*i]=lutf(r,p[3*i]);p[3*i+1]=lutf(g,p[3*i+1]);p[3*i+2]=lutf(b,p[3*i+2]);}}
/* Weiche Farbraumgrenze: Richtung Grau statt hart abschneiden */
static inline void fit(float*q,float y){
  y=clampf(y,0.f,1.f);
  float mx=q[0]>q[1]?q[0]:q[1]; if(q[2]>mx)mx=q[2];
  float mn=q[0]<q[1]?q[0]:q[1]; if(q[2]<mn)mn=q[2];
  float k=1.f; if(mx>1.f)k=(1.f-y)/(mx-y+1e-6f); if(mn<0.f){float a=y/(y-mn+1e-6f); if(a<k)k=a;}
  if(k<1.f){k=k<0?0:k; for(int c=0;c<3;c++)q[c]=clampf(y+(q[c]-y)*k,0.f,1.f);}
}
/* Verstaerkung in linearem Licht; zu helle Farben laufen weich nach Weiss */
MV void k_lin_gain(float*p,ptrdiff_t n,float r,float g,float b,const float*m,int soft){
  for(ptrdiff_t i=0;i<n;i++){float*q=p+3*i;float w=m?m[i]:1.f;
    float o[3]={l2s(s2l(q[0])*r),l2s(s2l(q[1])*g),l2s(s2l(q[2])*b)};
    if(soft)fit(o,0.2126f*o[0]+0.7152f*o[1]+0.0722f*o[2]);
    for(int c=0;c<3;c++)q[c]+=(o[c]-q[c])*w;}}
/* neue Helligkeit L2 anwenden, Farbton bleibt; sat steuert Farbmitnahme */
MV void k_relight(float*p,const float*L,const float*L2,ptrdiff_t n,float sat){
  for(ptrdiff_t i=0;i<n;i++){float*q=p+3*i;float a=L[i],b=clampf(L2[i],0.f,1.f);
    float g=(b+0.004f)/(a+0.004f); float cg=g>1.f?1.f+(g-1.f)*sat:g+(1.f-g)*(1.f-sat)*0.5f; if(cg>4.f)cg=4.f;
    q[0]=b+(q[0]-a)*cg;q[1]=b+(q[1]-a)*cg;q[2]=b+(q[2]-a)*cg; fit(q,b);}}
MV void k_mix(float*a,const float*b,const float*m,ptrdiff_t n,float k){
  if(m)for(ptrdiff_t i=0;i<n;i++){float w=m[i]*k;for(int c=0;c<3;c++)a[3*i+c]+=(b[3*i+c]-a[3*i+c])*w;}
  else for(ptrdiff_t i=0;i<3*n;i++)a[i]+=(b[i]-a[i])*k;}

static inline void rgb2lab(const float*q,float*L,float*A,float*B){
  float r=s2l(clampf(q[0],0,1)),g=s2l(clampf(q[1],0,1)),b=s2l(clampf(q[2],0,1));
  float l=cbrtf(0.4122214708f*r+0.5363325363f*g+0.0514459929f*b);
  float m=cbrtf(0.2119034982f*r+0.6806995451f*g+0.1073969566f*b);
  float s=cbrtf(0.0883024619f*r+0.2817188376f*g+0.6299787005f*b);
  *L=0.2104542553f*l+0.7936177850f*m-0.0040720468f*s;
  *A=1.9779984951f*l-2.4285922050f*m+0.4505937099f*s;
  *B=0.0259040371f*l+0.7827717662f*m-0.8086757660f*s;}
static inline void lab2rgb(float L,float A,float B,float*q){
  float l=L+0.3963377774f*A+0.2158037573f*B,m=L-0.1055613458f*A-0.0638541728f*B,s=L-0.0894841775f*A-1.2914855480f*B;
  l=l*l*l;m=m*m*m;s=s*s*s;
  q[0]=l2s(4.0767416621f*l-3.3077115913f*m+0.2309699292f*s);
  q[1]=l2s(-1.2684380046f*l+2.6097574011f*m-0.3413193965f*s);
  q[2]=l2s(-0.0041960863f*l-0.7034186147f*m+1.7076147010f*s);
  fit(q,0.2126f*q[0]+0.7152f*q[1]+0.0722f*q[2]);}
void k_lab(const float*p,float*o,ptrdiff_t n){for(ptrdiff_t i=0;i<n;i++)rgb2lab(p+3*i,o+3*i,o+3*i+1,o+3*i+2);}
void k_unlab(const float*p,float*o,ptrdiff_t n){for(ptrdiff_t i=0;i<n;i++)lab2rgb(p[3*i],p[3*i+1],p[3*i+2],o+3*i);}
/* ht: 361*3 (Drehung rad, Saettigungsfaktor, Helligkeit). vib/sat -1..1, nd 0..2 */
void k_hue(float*p,ptrdiff_t n,const float*mask,const float*ht,float vib,float sat,float nd){
  for(ptrdiff_t i=0;i<n;i++){
    float w=mask?mask[i]:1.f; if(w<=0.002f)continue;
    float*q=p+3*i,L,A,B; rgb2lab(q,&L,&A,&B);
    float C=sqrtf(A*A+B*B); float h=atan2f(B,A)*57.29578f; if(h<0)h+=360.f;
    float C0=C,dh=0,dl=0,sm=1;
    if(ht){int k=(int)h; if(k>359)k=359; float f=h-k; const float*t=ht+3*k;
      dh=t[0]+(t[3]-t[0])*f; sm=t[1]+(t[4]-t[1])*f; dl=t[2]+(t[5]-t[2])*f;
      float cw=clampf(C*14.f,0.f,1.f); dl*=cw; dh*=cw;}
    float v=vib; if(v!=0.f){float d=1.f-clampf(C/0.26f,0,1); d*=d;
      float sk=clampf(1.f-fabsf(h-52.f)/26.f,0,1); v*=d*(1.f-0.55f*sk)*clampf(C*60.f,0,1)*1.5f;}
    C*=sm*(1.f+v)*(1.f+sat);
    if(nd>0){float t0=0.20f-0.06f*nd; if(t0<0.06f)t0=0.06f; if(C>t0){float r=0.05f+0.03f/(nd+0.2f); C=t0+r*(1.f-expf(-(C-t0)/r));}}
    if(C<0)C=0;
    float a=cosf(dh),b=sinf(dh),s=C0>1e-6f?C/C0:0.f;
    float A2=(A*a-B*b)*s,B2=(A*b+B*a)*s,o[3];
    lab2rgb(clampf(L+dl,0,1),A2,B2,o);
    for(int c=0;c<3;c++)q[c]+=(o[c]-q[c])*w;}}
void k_skin(const float*p,float*o,ptrdiff_t n){
  for(ptrdiff_t i=0;i<n;i++){float L,A,B;rgb2lab(p+3*i,&L,&A,&B);
    float C=sqrtf(A*A+B*B),h=atan2f(B,A)*57.29578f;
    float a=clampf((h-8.f)/18.f,0,1)*clampf((86.f-h)/18.f,0,1);
    a*=clampf((C-0.012f)/0.022f,0,1)*clampf((0.20f-C)/0.05f,0,1)*clampf((L-0.22f)/0.12f,0,1);
    o[i]=a;}}
void k_lut3d(float*p,ptrdiff_t n,const float*t,int N,float amt){
  float S=N-1;
  for(ptrdiff_t i=0;i<n;i++){float*q=p+3*i;float r=clampf(q[0],0,1)*S,g=clampf(q[1],0,1)*S,b=clampf(q[2],0,1)*S;
    int ri=(int)r,gi=(int)g,bi=(int)b; if(ri>N-2)ri=N-2; if(gi>N-2)gi=N-2; if(bi>N-2)bi=N-2;
    float fr=r-ri,fg=g-gi,fb=b-bi;
    #define P(x,y,z) (t+3*(((bi+z)*N+(gi+y))*N+(ri+x)))
    const float*a=P(0,0,0),*z=P(1,1,1),*u,*v;float w0,w1,w2,w3;
    if(fr>fg){ if(fg>fb){u=P(1,0,0);v=P(1,1,0);w0=1-fr;w1=fr-fg;w2=fg-fb;w3=fb;}
      else if(fr>fb){u=P(1,0,0);v=P(1,0,1);w0=1-fr;w1=fr-fb;w2=fb-fg;w3=fg;}
      else{u=P(0,0,1);v=P(1,0,1);w0=1-fb;w1=fb-fr;w2=fr-fg;w3=fg;}}
    else{ if(fb>fg){u=P(0,0,1);v=P(0,1,1);w0=1-fb;w1=fb-fg;w2=fg-fr;w3=fr;}
      else if(fb>fr){u=P(0,1,0);v=P(0,1,1);w0=1-fg;w1=fg-fb;w2=fb-fr;w3=fr;}
      else{u=P(0,1,0);v=P(1,1,0);w0=1-fg;w1=fg-fr;w2=fr-fb;w3=fb;}}
    for(int c=0;c<3;c++){float x=w0*a[c]+w1*u[c]+w2*v[c]+w3*z[c];q[c]+=(x-q[c])*amt;}}}
/* Farbraeder: Farbe je Tonbereich (12 Werte: Tiefen, Mitten, Lichter, Global -> r,g,b Versatz) + 4 Helligkeiten */
MV void k_wheels(float*p,ptrdiff_t n,const float*mask,const float*c,const float*l,float bal){
  for(ptrdiff_t i=0;i<n;i++){float*q=p+3*i;float y=0.2126f*q[0]+0.7152f*q[1]+0.0722f*q[2];
    float w=mask?mask[i]:1.f;
    float t=clampf(y+bal*0.25f,0,1),s=(1-t)*(1-t),h=t*t,m=2*t*(1-t)*1.35f;
    float env=4.f*y*(1.f-y); env=0.25f+0.75f*env;
    float dl=(l[0]*s+l[1]*m+l[2]*h+l[3])*env,y2=0; float o[3];
    for(int k=0;k<3;k++){o[k]=q[k]+(c[k]*s+c[3+k]*m+c[6+k]*h+c[9+k])*env+dl;}
    y2=0.2126f*o[0]+0.7152f*o[1]+0.0722f*o[2]; fit(o,y2);
    for(int k=0;k<3;k++)q[k]+=(o[k]-q[k])*w;}}
/* Korn g um 0, Modus 0..6 */
MV void k_grain(float*p,ptrdiff_t n,const float*g,float amt,float tone,int mode){
  for(ptrdiff_t i=0;i<n;i++){float*q=p+3*i;float y=clampf(0.2126f*q[0]+0.7152f*q[1]+0.0722f*q[2],0,1);
    float w=(0.35f+2.6f*y*(1-y))*clampf(1.f+tone*(2*y-1),0.f,2.f)*amt;
    for(int c=0;c<3;c++){float v=q[c],b=clampf(0.5f+g[3*i+c]*w,0,1),o;
      switch(mode){
        case 1:o=v+b-0.5f;break;
        case 2:o=v<0.5f?2*v*b:1-2*(1-v)*(1-b);break;
        case 3:o=b<0.5f?2*v*b:1-2*(1-v)*(1-b);break;
        case 4:o=v+2*b-1;break;
        case 5:o=b<0.5f?1-(1-v)/(2*b+1e-4f):v/(2*(1-b)+1e-4f);break;
        case 6:o=v+g[3*i+c]*w*0.5f;break;
        default:o=b<0.5f?v-(1-2*b)*v*(1-v):v+(2*b-1)*(sqrtf(v<0?0:v)-v);}
      q[c]=clampf(o,0,1);}}}
/* Wavelet-Entrauschung: weicher Schwellwert auf Detailband */
MV void k_shrink(float*acc,const float*hi,const float*lo,ptrdiff_t n,float ty,float tc,float keep){
  for(ptrdiff_t i=0;i<n;i++)for(int c=0;c<3;c++){float d=hi[3*i+c]-lo[3*i+c],t=c?tc:ty;
    float a=fabsf(d),r=a>1e-7f?a*a/(a*a+t*t*3.f):0.f; if(!c)r=r+(1-r)*keep; acc[3*i+c]+=d*r;}}
MV void k_ycc(const float*p,float*o,ptrdiff_t n,int inv){
  if(!inv)for(ptrdiff_t i=0;i<n;i++){float r=p[3*i],g=p[3*i+1],b=p[3*i+2],y=0.2126f*r+0.7152f*g+0.0722f*b;o[3*i]=y;o[3*i+1]=b-y;o[3*i+2]=r-y;}
  else for(ptrdiff_t i=0;i<n;i++){float y=p[3*i],B=p[3*i+1]+y,R=p[3*i+2]+y;o[3*i]=R;o[3*i+2]=B;o[3*i+1]=(y-0.2126f*R-0.0722f*B)/0.7152f;}}
MV void k_dehaze(float*p,ptrdiff_t n,const float*t,const float*A){
  for(ptrdiff_t i=0;i<n;i++){float*q=p+3*i,T=t[i];for(int c=0;c<3;c++)q[c]=(q[c]-A[c])/T+A[c];
    float y=0.2126f*q[0]+0.7152f*q[1]+0.0722f*q[2]; if(y<0.f)y=0.f; fit(q,y);}}
