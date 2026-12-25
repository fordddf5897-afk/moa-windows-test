// Microsoft 의 WebView2 묶음은 BCJ2 로 한 번 더 싸여 있어서 7z 로 바로 안 풀린다. 그것만 푸는 작은 도구 (setup.sh 가 쓴다).
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
typedef uint8_t B; typedef uint32_t U;
int main(int c,char**v){FILE*f=fopen(v[1],"rb");U h[5];fread(h,4,5,f);size_t n=(size_t)h[1]+h[2]+h[3]+h[4];B*a=malloc(n);if(fread(a,1,n,f)!=n)return 1;
B*b0=a,*b1=a+h[1],*b2=b1+h[2],*b3=b2+h[3],*e3=b3+h[4];size_t os=h[0],op=0,ip=0,s0=h[1];B*o=malloc(os);uint16_t p[258];for(int i=0;i<258;i++)p[i]=1024;U code=0,r=0xffffffff;for(int i=0;i<5;i++)code=(code<<8)|*b3++;B prev=0;
#define NZ if(r<(1u<<24)){r<<=8;code=(code<<8)|(b3<e3?*b3++:0);}
for(;;){size_t lim=s0-ip;if(os-op<lim)lim=os-op;while(lim){B b=b0[ip];o[op++]=b;if((b&0xfe)==0xe8||(prev==0x0f&&(b&0xf0)==0x80))break;ip++;prev=b;lim--;}if(!lim||op==os)break;B b=b0[ip++];uint16_t*q=b==0xe8?p+prev:b==0xe9?p+256:p+257;U t=*q,bd=(r>>11)*t;if(code<bd){r=bd;*q=t+((2048-t)>>5);NZ prev=b;}else{r-=bd;code-=bd;*q=t-(t>>5);NZ B*w;if(b==0xe8){w=b1;b1+=4;}else{w=b2;b2+=4;}U d=((U)w[0]<<24|(U)w[1]<<16|(U)w[2]<<8|w[3])-((U)op+4);for(int i=0;i<4&&op<os;i++){prev=o[op++]=(B)d;d>>=8;}}}
printf("%zu/%zu\n",op,os);f=fopen(v[2],"wb");fwrite(o,1,os,f);fclose(f);return op!=os;}
