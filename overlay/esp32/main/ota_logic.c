#include "ota_logic.h"
#include <stdio.h>
#include <string.h>

static bool dig(char c) { return c >= '0' && c <= '9'; }
static bool alpha(char c) { return (c>='a'&&c<='z') || (c>='A'&&c<='Z'); }

bool sw_ota_version_valid(const char *v) {
    if (!v || !*v || strlen(v) > 32) return false;
    const char *p = v;
    for (int i = 0; i < 3; i++) {
        if (!dig(*p)) return false;
        int n = 0; while (dig(*p)) { p++; if (++n > 6) return false; }
        if (i < 2) { if (*p != '.') return false; p++; }
    }
    if (!*p) return true;
    if (*p != '+' && *p != '-') return false;
    for (p++; *p; p++) if (!alpha(*p) && !dig(*p) && *p!='.' && *p!='-' && *p!='+') return false;
    return true;
}
static bool ver3(const char *v, long o[3]) {
    if (!sw_ota_version_valid(v)) return false;
    const char *p = v;
    for (int i = 0; i < 3; i++) { o[i]=0; while (dig(*p)) o[i]=o[i]*10+(*p++-'0'); if (*p=='.') p++; }
    return true;
}
bool sw_ota_version_newer(const char *cand, const char *current) {
    long a[3], b[3];
    if (!ver3(cand,a) || !ver3(current,b)) return false;
    for (int i=0;i<3;i++) if (a[i]!=b[i]) return a[i]>b[i];
    return false; /* equal numeric: never newer, suffix or not */
}

/* --- strict flat-JSON manifest parser --- */
typedef struct { const char *p, *end; } cur_t;
static void ws(cur_t *c){ while(c->p<c->end && (*c->p==' '||*c->p=='\n'||*c->p=='\r'||*c->p=='\t')) c->p++; }
static bool take(cur_t *c, char ch){ ws(c); if(c->p<c->end && *c->p==ch){c->p++;return true;} return false; }
static bool jstr(cur_t *c, char *out, size_t cap){
    ws(c); if(c->p>=c->end || *c->p!='"') return false; c->p++;
    size_t n=0;
    while(c->p<c->end && *c->p!='"'){
        unsigned char ch=(unsigned char)*c->p;
        if(ch<0x20||ch>0x7e||ch=='\\') return false; /* no escapes/controls */
        if(n+1>=cap) return false;
        out[n++]=(char)ch; c->p++;
    }
    if(c->p>=c->end) return false;
    c->p++; out[n]='\0'; return true;
}
static int hexv(char c){ if(dig(c))return c-'0'; if(c>='a'&&c<='f')return c-'a'+10; if(c>='A'&&c<='F')return c-'A'+10; return -1; }
static bool plain_bin(const char *s){
    size_t n=strlen(s);
    if(n<5||strcmp(s+n-4,".bin")||strstr(s,"..")) return false;
    for(size_t i=0;i<n;i++) if(!alpha(s[i])&&!dig(s[i])&&s[i]!='.'&&s[i]!='_'&&s[i]!='-') return false;
    return s[0]!='.';
}
bool sw_ota_parse_manifest(const char *json, size_t len, sw_ota_manifest_t *out){
    if(!json||!out||len==0||len>1024) return false;
    memset(out,0,sizeof(*out));
    cur_t c={json,json+len};
    if(!take(&c,'{')) return false;
    unsigned seen=0; /* bits: version file sha256 size board */
    for(int field=0; field<5; field++){
        char key[16];
        if(field && !take(&c,',')) return false;
        if(!jstr(&c,key,sizeof(key)) || !take(&c,':')) return false;
        int bit = !strcmp(key,"version")?0 : !strcmp(key,"file")?1 :
                  !strcmp(key,"sha256")?2 : !strcmp(key,"size")?3 :
                  !strcmp(key,"board")?4 : -1;
        if(bit<0 || (seen&(1u<<bit))) return false; /* unknown (incl. url) or duplicate */
        seen |= 1u<<bit;
        if(bit==3){
            ws(&c); if(c.p>=c.end||!dig(*c.p)) return false;
            uint64_t v=0; int n=0;
            while(c.p<c.end&&dig(*c.p)){ v=v*10+(unsigned)(*c.p++-'0'); if(++n>10||v>0xffffffffu) return false; }
            out->size=(uint32_t)v;
        } else {
            char *dst = bit==0?out->version : bit==1?out->file : bit==2?out->sha256_hex : out->board;
            size_t cap = bit==0?sizeof(out->version) : bit==1?sizeof(out->file) :
                         bit==2?sizeof(out->sha256_hex) : sizeof(out->board);
            if(!jstr(&c,dst,cap)) return false;
        }
    }
    if(seen!=31u || !take(&c,'}')) return false;
    ws(&c); if(c.p!=c.end) return false;
    if(!sw_ota_version_valid(out->version) || !plain_bin(out->file) || !out->board[0]) return false;
    if(strlen(out->sha256_hex)!=64) return false;
    for(int i=0;i<32;i++){
        int hi=hexv(out->sha256_hex[2*i]), lo=hexv(out->sha256_hex[2*i+1]);
        if(hi<0||lo<0) return false;
        out->sha256[i]=(uint8_t)(hi*16+lo);
    }
    return true;
}

sw_ota_result_t sw_ota_may_trigger(const sw_ota_conditions_t *c){
    if(!c||!c->enabled) return SW_OTA_ERR_DISABLED;
    if(c->locked) return SW_OTA_ERR_LOCKED;
    if(c->in_call) return SW_OTA_ERR_IN_CALL;
    if(!c->charging && c->battery_pct < SW_OTA_MIN_BATTERY_PCT) return SW_OTA_ERR_BATTERY;
    return SW_OTA_OK;
}
sw_ota_result_t sw_ota_validate(const sw_ota_manifest_t *m,const char *cur,const char *board){
    if(!m||!cur||!board) return SW_OTA_ERR_FORMAT;
    if(strcmp(m->board,board)) return SW_OTA_ERR_BOARD;
    if(m->size==0||m->size>SW_OTA_PARTITION_BYTES) return SW_OTA_ERR_SIZE;
    if(!sw_ota_version_newer(m->version,cur)) return SW_OTA_ERR_VERSION;
    return SW_OTA_OK;
}
static bool host_ok(const char *h){
    if(!h||!*h||strlen(h)>63||h[0]=='.'||h[0]=='-') return false;
    for(const char *p=h;*p;p++) if(!alpha(*p)&&!dig(*p)&&*p!='.'&&*p!='-') return false;
    return !strstr(h,"..");
}
bool sw_ota_build_url(const char *host,unsigned port,const char *path,char *out,size_t cap){
    if(!host_ok(host)||port==0||port>65535||!out||cap==0) return false;
    if(strcmp(path,SW_OTA_MANIFEST_PATH)&&strcmp(path,SW_OTA_DOWNLOAD_PATH)) return false;
    int n=snprintf(out,cap,"https://%s:%u%s",host,port,path);
    return n>0 && (size_t)n<cap;
}
bool sw_ota_url_allowed(const char *url,const char *host,unsigned port){
    char a[160],b[160];
    return url && sw_ota_build_url(host,port,SW_OTA_MANIFEST_PATH,a,sizeof(a))
        && sw_ota_build_url(host,port,SW_OTA_DOWNLOAD_PATH,b,sizeof(b))
        && (!strcmp(url,a)||!strcmp(url,b));
}
sw_ota_result_t sw_ota_download_verdict(uint32_t exp,uint32_t got,bool complete,
                                        bool hash_matches,bool signature_ok){
    if(!complete||got<exp) return SW_OTA_ERR_INCOMPLETE; /* power loss / truncation */
    if(got!=exp) return SW_OTA_ERR_SIZE;
    if(!hash_matches) return SW_OTA_ERR_HASH;
    if(!signature_ok) return SW_OTA_ERR_SIGNATURE;       /* esp_ota_end() said no */
    return SW_OTA_OK;
}
const char *sw_ota_result_text(sw_ota_result_t r){
    static const char *t[]={"ok","ota disabled","locked","in call","battery too low",
      "bad manifest","unconfigured source","version not newer","bad size","wrong board",
      "hash mismatch","signature rejected","incomplete download","no checked offer",
      "failed image in backoff","another setup operation is active",
      "updater could not start"};
    return (r>=SW_OTA_OK&&r<=SW_OTA_ERR_START_FAILED)?t[r]:"unknown";
}

bool sw_ota_conditions_ok_now(sw_ota_conditions_fn fn, void *user){
    if(!fn) return false;
    sw_ota_conditions_t c = fn(user);
    return sw_ota_may_trigger(&c) == SW_OTA_OK;
}

static bool sha_hex_ok(const char *h){
    if(!h || strlen(h)!=64) return false;
    for(int i=0;i<64;i++) if(hexv(h[i])<0) return false;
    return true;
}
uint32_t sw_ota_backoff_delay_s(uint32_t failures){
    if(failures==0) return 0;
    if(failures>=6) return 24u*3600u;
    return 3600u << (failures-1);   /* 1h 2h 4h 8h 16h */
}
bool sw_ota_backoff_allows(const sw_ota_backoff_t *s,const char *sha,int64_t now_s){
    if(!s || !sha_hex_ok(sha)) return false;
    if(s->failures==0 || strcmp(s->sha256_hex,sha)) return true;
    return now_s >= s->next_try_s;
}
void sw_ota_backoff_record_failure(sw_ota_backoff_t *s,const char *sha,int64_t now_s){
    if(!s || !sha_hex_ok(sha)) return;
    if(s->failures==0 || strcmp(s->sha256_hex,sha)){
        memset(s,0,sizeof(*s));
        memcpy(s->sha256_hex,sha,65);
    }
    if(s->failures<99) s->failures++;
    s->next_try_s = now_s + (int64_t)sw_ota_backoff_delay_s(s->failures);
}
bool sw_ota_backoff_format(const sw_ota_backoff_t *s,char *out,size_t cap){
    if(!s || !out || s->failures==0 || s->failures>99 || !sha_hex_ok(s->sha256_hex))
        return false;
    int n=snprintf(out,cap,"%s:%u",s->sha256_hex,(unsigned)s->failures);
    return n>0 && (size_t)n<cap;
}
bool sw_ota_backoff_parse(const char *text,sw_ota_backoff_t *out){
    if(!text || !out || strlen(text)<66 || strlen(text)>67 || text[64]!=':')
        return false;
    char sha[65]; memcpy(sha,text,64); sha[64]='\0';
    if(!sha_hex_ok(sha)) return false;
    uint32_t v=0;
    for(const char *p=text+65;*p;p++){
        if(!dig(*p)) return false;
        v=v*10u+(uint32_t)(*p-'0');
    }
    if(v==0 || v>99) return false;
    memset(out,0,sizeof(*out));
    memcpy(out->sha256_hex,sha,65);
    out->failures=v;
    return true;
}
