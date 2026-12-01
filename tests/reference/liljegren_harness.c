/* Reads lines: Tair_C RH_pct P_hPa u2_ms solar_Wm2 fdir cza
 * Prints: Tglobe_C Tnwb_C WBGT_C
 * Tglobe and Twb take air temperature in K and return deg C. */
#include <stdio.h>
#include "wbgt.h"
int main(void){
  double ta,rh,p,u,s,f,c;
  while (scanf("%lf %lf %lf %lf %lf %lf %lf",&ta,&rh,&p,&u,&s,&f,&c)==7){
    double tk=ta+273.15, r=rh/100.;
    double tg=Tglobe(tk,r,p,u,s,f,c);
    double tw=Twb(tk,r,p,u,s,f,c,1);
    printf("%.3f %.3f %.3f\n", tg, tw, 0.1*ta+0.2*tg+0.7*tw);
  }
  return 0;
}
