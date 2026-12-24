/* The 59-check manifest/version suite, in-tree at last and compiled
 * against the production esp32/main/ota_logic.c (it used to test a
 * tree-external copy). Note: 11 of the 59 exercise
 * sw_ota_download_verdict / sw_ota_url_allowed, which production does
 * not call -- count them as parser-model coverage, not firmware paths. */
#include "../main/ota_logic.h"
#include <stdio.h>
#include <string.h>
static int n, bad;
#define T(x) do{ n++; if(!(x)){ bad++; printf("FAIL %d: %s\n",__LINE__,#x);} }while(0)
static const char *H="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
static int mk(char *b,size_t c,const char *v,const char *sha,long sz,const char *bd){
 return snprintf(b,c,"{\"version\":\"%s\",\"file\":\"firmware.bin\",\"sha256\":\"%s\",\"size\":%ld,\"board\":\"%s\"}",v,sha,sz,bd);}
int main(void){
 char j[512]; sw_ota_manifest_t m;
 int l=mk(j,sizeof j,"1.0.1+gabc",H,4132864,"m5stack_stopwatch");
 T(sw_ota_parse_manifest(j,l,&m)); T(m.size==4132864u); T(m.sha256[0]==0xaa);
 T(sw_ota_validate(&m,"1.0.0+g32258a9a.dirty","m5stack_stopwatch")==SW_OTA_OK);
 /* downgrade / same / suffix-only */
 T(!sw_ota_version_newer("1.0.0","1.0.1")); T(!sw_ota_version_newer("1.0.0+zzzz","1.0.0+gabc"));
 T(!sw_ota_version_newer("1.0.0","1.0.0")); T(sw_ota_version_newer("1.10.0","1.9.9"));
 T(sw_ota_version_newer("2.0.0","1.99.99")); T(!sw_ota_version_newer("v1.2.3","1.0.0"));
 T(!sw_ota_version_valid("1.2")); T(!sw_ota_version_valid("1.2.3;rm")); T(!sw_ota_version_valid(""));
 l=mk(j,sizeof j,"0.9.9",H,1000,"m5stack_stopwatch"); T(sw_ota_parse_manifest(j,l,&m));
 T(sw_ota_validate(&m,"1.0.0","m5stack_stopwatch")==SW_OTA_ERR_VERSION);
 /* oversize / board / zero */
 l=mk(j,sizeof j,"9.0.0",H,4194305,"m5stack_stopwatch"); T(sw_ota_parse_manifest(j,l,&m));
 T(sw_ota_validate(&m,"1.0.0","m5stack_stopwatch")==SW_OTA_ERR_SIZE);
 l=mk(j,sizeof j,"9.0.0",H,4194304,"m5stack_stopwatch"); T(sw_ota_parse_manifest(j,l,&m));
 T(sw_ota_validate(&m,"1.0.0","m5stack_stopwatch")==SW_OTA_OK);
 l=mk(j,sizeof j,"9.0.0",H,0,"m5stack_stopwatch"); T(sw_ota_parse_manifest(j,l,&m));
 T(sw_ota_validate(&m,"1.0.0","m5stack_stopwatch")==SW_OTA_ERR_SIZE);
 l=mk(j,sizeof j,"9.0.0",H,1000,"other_board"); T(sw_ota_parse_manifest(j,l,&m));
 T(sw_ota_validate(&m,"1.0.0","m5stack_stopwatch")==SW_OTA_ERR_BOARD);
 /* bad format: url key, dup, missing, traversal, bad hash, trailing, escape, float */
 const char *bad_j[]={
  "{\"version\":\"9.0.0\",\"file\":\"f.bin\",\"sha256\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\",\"size\":1,\"url\":\"https://evil/x\"}",
  "{\"version\":\"9.0.0\",\"version\":\"9.0.1\",\"file\":\"f.bin\",\"sha256\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\",\"size\":1}",
  "{\"version\":\"9.0.0\",\"file\":\"../f.bin\",\"sha256\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\",\"size\":1,\"board\":\"m5stack_stopwatch\"}",
  "{\"version\":\"9.0.0\",\"file\":\"f.bin\",\"sha256\":\"zz\",\"size\":1,\"board\":\"m5stack_stopwatch\"}",
  "{\"version\":\"9.0.0\",\"file\":\"f.bin\",\"sha256\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\",\"size\":1.5,\"board\":\"m5stack_stopwatch\"}",
  "{\"version\":\"9.0.0\",\"file\":\"f.bin\",\"sha256\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\",\"size\":-1,\"board\":\"m5stack_stopwatch\"}",
  "{\"version\":\"9.0.0\",\"file\":\"f.exe\",\"sha256\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\",\"size\":1,\"board\":\"m5stack_stopwatch\"}",
  "not json","{}",""};
 for(unsigned i=0;i<sizeof bad_j/sizeof *bad_j;i++) T(!sw_ota_parse_manifest(bad_j[i],strlen(bad_j[i]),&m));
 l=mk(j,sizeof j,"9.0.0",H,1000,"m5stack_stopwatch"); j[l]='x';
 T(!sw_ota_parse_manifest(j,l+1,&m));
 /* source: only configured host/port/paths */
 char u[160]; T(sw_ota_build_url("192.0.2.50",8766,SW_OTA_DOWNLOAD_PATH,u,sizeof u));
 T(!strcmp(u,"https://192.0.2.50:8766/v1/firmware/download"));
 T(sw_ota_url_allowed(u,"192.0.2.50",8766));
 T(!sw_ota_url_allowed("https://evil.example:8766/v1/firmware/download","192.0.2.50",8766));
 T(!sw_ota_url_allowed("http://192.0.2.50:8766/v1/firmware/download","192.0.2.50",8766));
 T(!sw_ota_url_allowed("https://192.0.2.50:8766/v1/firmware/download?x=1","192.0.2.50",8766));
 T(!sw_ota_url_allowed("https://192.0.2.50:9999/v1/firmware/download","192.0.2.50",8766));
 T(!sw_ota_build_url("a/b",8766,SW_OTA_DOWNLOAD_PATH,u,sizeof u));
 T(!sw_ota_build_url("user@host",8766,SW_OTA_DOWNLOAD_PATH,u,sizeof u));
 T(!sw_ota_build_url("host:1",8766,SW_OTA_DOWNLOAD_PATH,u,sizeof u));
 T(!sw_ota_build_url("host",8766,"/etc/passwd",u,sizeof u));
 T(!sw_ota_build_url("",8766,SW_OTA_DOWNLOAD_PATH,u,sizeof u));
 /* conditions */
 sw_ota_conditions_t c={1,0,0,0,80}; T(sw_ota_may_trigger(&c)==SW_OTA_OK);
 c.locked=1; T(sw_ota_may_trigger(&c)==SW_OTA_ERR_LOCKED); c.locked=0;
 c.in_call=1; T(sw_ota_may_trigger(&c)==SW_OTA_ERR_IN_CALL); c.in_call=0;
 c.battery_pct=39; T(sw_ota_may_trigger(&c)==SW_OTA_ERR_BATTERY);
 c.charging=1; T(sw_ota_may_trigger(&c)==SW_OTA_OK);
 c.charging=0; c.battery_pct=-1; T(sw_ota_may_trigger(&c)==SW_OTA_ERR_BATTERY);
 c.enabled=0; c.battery_pct=100; T(sw_ota_may_trigger(&c)==SW_OTA_ERR_DISABLED);
 /* install gate: truncation/power-loss, hash, signature */
 T(sw_ota_download_verdict(1000,1000,1,1,1)==SW_OTA_OK);
 T(sw_ota_download_verdict(1000,600,0,1,1)==SW_OTA_ERR_INCOMPLETE);
 T(sw_ota_download_verdict(1000,600,1,1,1)==SW_OTA_ERR_INCOMPLETE);
 T(sw_ota_download_verdict(1000,1001,1,1,1)==SW_OTA_ERR_SIZE);
 T(sw_ota_download_verdict(1000,1000,1,0,1)==SW_OTA_ERR_HASH);
 T(sw_ota_download_verdict(1000,1000,1,1,0)==SW_OTA_ERR_SIGNATURE);
 printf("ota_logic: %d checks, %d failures\n",n,bad);
 return bad!=0;
}
