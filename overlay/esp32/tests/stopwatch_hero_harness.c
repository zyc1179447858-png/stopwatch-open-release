#include <stdio.h>
#include <string.h>
#include "sw_parse.h"
#include "stopwatch_caption_refresh.h"
static const char *mn(int m){return m==0?"PLAIN":m==1?"SHORT":m==2?"HERO":"LONG";}
static int fails;
static void show(const char*label,const char*s){
 static sw_parse_result r; sw_parse(s,&r);
 int chars=0; for(const unsigned char*q=(const unsigned char*)s;*q;q++) if((*q&0xc0)!=0x80&&*q!='\n')chars++;
 printf("%-28s in=[%s] chars=%d mode=%s fallback=%d trunc=%d invalid=%d title=[%s] hero=[%s] unit=[%s] body=[%s] action=[%s]\n",
  label,s,chars,mn(r.mode),r.fallback,r.input_truncated,r.invalid_utf8,r.title,r.hero_value,r.hero_unit,r.body,r.action);
}
static void expect_hero(const char*label,const char*s,const char*v,const char*u){
 static sw_parse_result r; sw_parse(s,&r);
 int ok=r.mode==SW_PARSE_HERO&&!r.fallback&&!strcmp(r.hero_value,v)&&!strcmp(r.hero_unit,u)&&r.body[0];
 printf("%s %s mode=%s hero=[%s] unit=[%s] body=[%s] fallback=%d\n",ok?"OK  ":"FAIL",label,mn(r.mode),r.hero_value,r.hero_unit,r.body,r.fallback);
 if(!ok)fails++;
}
static void expect_no_hero(const char*label,const char*s){
 static sw_parse_result r; sw_parse(s,&r);
 int ok=r.mode!=SW_PARSE_HERO;
 printf("%s %s mode=%s hero=[%s] fallback=%d body=[%s]\n",ok?"OK  ":"FAIL",label,mn(r.mode),r.hero_value,r.fallback,r.body);
 if(!ok)fails++;
}
static void expect_no_hero_body(const char*label,const char*s,const char*needle){
 static sw_parse_result r; sw_parse(s,&r);
 int ok=r.mode!=SW_PARSE_HERO&&strstr(r.body,needle)!=NULL;
 printf("%s %s mode=%s hero=[%s] unit=[%s] fallback=%d body=[%s] needle=[%s]\n",ok?"OK  ":"FAIL",label,mn(r.mode),r.hero_value,r.hero_unit,r.fallback,r.body,needle);
 if(!ok)fails++;
}
int main(void){
 const char *real="Acard 最高能拿 1150 刀。";
 puts("-- parse dump (real + controls; variants are NOT the real sentence)");
 show("REAL",real); show("ctrl 1150 yuan","Acard 最高能拿 1150 元。");
 show("variant nospace","Acard 最高能拿1150刀。"); show("variant comma","Acard 最高能拿 1,150 刀。");
 show("variant dollar","Acard 最高能拿 $1,150。"); show("variant no-period","Acard 最高能拿 1150 刀");
 show("bare","Acard 最高能拿 1150。"); show("multi","先拿 200 刀，再拿 1150 刀。");
 show("cn-num","最高能拿三刀。"); show("5digit","最高能拿 11500 刀。");
 puts("-- behaviour assertions");
 expect_hero("REAL hero 1150 dao",real,"1150","刀");
 expect_hero("ctrl yuan still hero","Acard 最高能拿 1150 元。","1150","元");
 expect_hero("nospace dao","Acard 最高能拿1150刀。","1150","刀");
 expect_no_hero("bare number no hero","Acard 最高能拿 1150。");
 expect_no_hero("multi number no hero","先拿 200 刀，再拿 1150 刀。");
 expect_no_hero("5-digit no hero","最高能拿 11500 刀。");
 expect_no_hero("dollar money no hero (A spec)","Acard 最高能拿 $1,150。");
 /* 1.2.20 dao word boundary: money slang only (Arabic, no word-forming suffix) */
 expect_no_hero_body("cn yi-dao no hero","切一刀就行。","一刀");
 expect_no_hero_body("cn san-dao no hero","最高能拿三刀。","三刀");
 expect_no_hero_body("3 dao-ju no hero","买了 3 刀具。","3 刀具");
 expect_no_hero_body("3 dao-liu no hero","3刀流很强。","3刀流");
 expect_hero("1150 dao zuoyou still hero","Acard 最高能拿 1150 刀左右。","1150","刀");
 /* refresh state machine, real timing: kept stored in message_done before
  * TTS queued; caption = opening page set in THINKING; audio -> SPEAKING
  * with same caption version; a_show guard mode==SPEAKING && shown[0]. */
 puts("-- refresh timing (THINKING=3 SPEAKING=4 IDLE=1)");
 int prev=-1;
 struct{int mode;int caption_fresh;const char*what;} seq[]={
  {3,1,"thinking caption=opening page"},{3,0,"thinking same"},{4,0,"SPEAKING same caption"},
  {4,0,"speaking same"},{1,0,"idle same (hide)"}};
 for(unsigned i=0;i<sizeof(seq)/sizeof(seq[0]);i++){
   int f=stopwatch_caption_refresh(prev,seq[i].mode,seq[i].caption_fresh,0,0);
   printf("frame %u %-32s prev=%d mode=%d caption_fresh=%d -> fresh=%d a_show_runs=%d\n",i,seq[i].what,prev,seq[i].mode,seq[i].caption_fresh,f,f&&seq[i].mode==4);
   if(i==2&&!f){puts("FAIL speaking frame not fresh");fails++;}
   prev=seq[i].mode;
 }
 printf(fails?"RESULT FAIL fails=%d\n":"RESULT PASS\n",fails);
 return fails?1:0;
}
