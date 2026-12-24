#!/usr/bin/env python3
"""(1.2.42) Two taps on the dark screen light it on the cats: the rule itself (stopwatch_knock.h, production code), the
board's own poll_knock/wait_buttons run against a made-up touch chip, and the wiring."""
import pathlib, re, subprocess, sys, tempfile
R = pathlib.Path(__file__).resolve().parents[1]; M = R / "components/muse"
bd, ui, inp = ((M/f).read_text() for f in ("boards/board_m5stack_stopwatch.c", "muse_ui.c", "muse_input.c"))
def fn(src, head):
    i = src.index(head); return src[i:src.index("\n}\n", i) + 3]
board = bd[bd.index("#define KNOCK_POLL_MS"):bd.index("/* LVGL polls this from its own task. The CST820")].replace("#endif", "")
C = r'''
#include <stdio.h>
#include <string.h>
#include <stdatomic.h>
#include "stopwatch_knock.h"
static int fails;
#define CK(n,c) do{ int _o=(c); printf("%s %s\n",_o?"PASS":"FAIL",n); fails+=!_o; }while(0)
#define MS 1000LL
/* the board around it */
typedef int esp_err_t; enum { ESP_OK, ESP_FAIL = -1 }; typedef int BaseType_t; typedef void *TaskHandle_t; enum { pdFALSE };
typedef struct { int gpio; bool pressed; } muse_gpio_button_t;
#define TP_INT_GPIO 13
#define TP_REG_POINTS 2
#define TP_REG_IRQ_PULSE 0xED
#define TP_REG_IRQ_CTL 0xFA
#define TP_REG_NO_AUTO_SLEEP 0xFE
#define TAG ""
#define ESP_LOGW(...) ((void)0)
#define MUSE_BTN_KNOCK 4u
#define PMIC_IRQ_GPIO 12
#define REST_KEY_POLL_MS 50
#define IRQ_SETTLE_MS 10
#define REST_FALLBACK_MS 250
#define REST_KEY_FIND_MS 1000
#define pdMS_TO_TICKS(x) (x)
static int64_t now; static int s_tp; static bool dead, s_power_pressed, s_power_candidate, s_click_pending, s_irq_stuck, s_pmic_irq = true;
static muse_gpio_button_t s_talk, s_speaker, s_irq_line;
static int64_t touch[16][2]; static int ntouch; static bool stuck; static int wakes; static int64_t awake_us;
static int finger_at(int64_t t){ for(int i=0;i<ntouch;i++) if(t>=touch[i][0]&&t<touch[i][1]) return 1; return 0; }
static int64_t esp_timer_get_time(void){ return now; }
/* the line: 5 ms low as a finger comes and as it goes, and, if the chip repeats, every 10 ms between */
static bool repeats, start_only, on13, note; static int deaf_reads;
static int low_at(int64_t t){ for(int i=0;i<ntouch;i++){ int64_t a=t-touch[i][0], z=t-touch[i][1];
  if((a>=0&&a<5*MS)||(!start_only&&z>=0&&z<5*MS)||(repeats&&a>=0&&z<0&&a%(10*MS)<5*MS)) return 1; } return 0; }
static int gpio_get_level(int g){ return g!=13 ? 1 : !(stuck||low_at(now)); }
static int gpio_intr_disable(int g){ if(g==13) on13=false; return ESP_OK; }
static int gpio_intr_enable(int g){ if(g==13) on13=true; return ESP_OK; }
enum { GPIO_INTR_LOW_LEVEL }; static int gpio_set_intr_type(int g,int t){ (void)g;(void)t; return ESP_OK; }
static void vTaskNotifyGiveFromISR(TaskHandle_t t, BaseType_t *w){ (void)t;(void)w; note=true; }
static void on_tp_line(void*);
static void pass(int64_t ms,bool awake){ while(ms-->0){ now+=MS; if(awake) awake_us+=MS; if(on13&&!gpio_get_level(13)) on_tp_line(NULL); } }
static int resets; static void tp_reset(void){ resets++; }
#define ESP_LOGI(...) ((void)0)
#define portYIELD_FROM_ISR(x) ((void)(x))
static TaskHandle_t xTaskGetCurrentTaskHandle(void){ return &s_tp; }
static int muse_gpio_button_init(muse_gpio_button_t *b,int g){ b->gpio=g; return ESP_OK; }
static int gpio_isr_handler_add(int g, void(*f)(void*), void *a){ (void)g;(void)f;(void)a; return ESP_OK; }
static int reg_write(int d,int r,uint8_t*v,int n){ (void)d;(void)r;(void)v;(void)n; return dead?ESP_FAIL:ESP_OK; }
static int failing; static int reg_read(int d,int r,uint8_t*v,int n){ (void)d;(void)r; if(failing) return ESP_FAIL; memset(v,0,(size_t)n); *v=(uint8_t)finger_at(now); return ESP_OK; }
static int i2c_master_transmit_receive(int d,const uint8_t*r,int a,uint8_t*v,int n,int ms){ (void)d;(void)r;(void)a;(void)n;(void)ms; if(deaf_reads){ deaf_reads--; return ESP_FAIL; } *v=(uint8_t)finger_at(now); return ESP_OK; }
static void vTaskDelay(int ms){ pass(ms,true); }
/* muse_board.c's, its early way out and its blind moments included */
static void muse_gpio_buttons_wait(muse_gpio_button_t *const *l,int n,int ms){
  bool tp=false; for(int i=0;i<n;i++) tp|=l[i]->gpio==13;
  pass(1,true);
  if(tp&&!gpio_get_level(13)){ vTaskDelay(10); return; }
  if(tp) on13=true;
  for(;ms>0&&!note;ms--) pass(1,false);
  if(note) wakes++;
  note=false; if(tp) on13=false; }
''' + board + fn(bd, "static void wait_buttons(int timeout_ms)").replace("#if CONFIG_MUSE_BOARD_M5STACK_STOPWATCH","").replace("#endif","") + r'''
typedef struct {int x,y;} lv_point_t; typedef int lv_indev_t; typedef struct { lv_point_t point; int state; } lv_indev_data_t; enum { LV_INDEV_STATE_RELEASED, LV_INDEV_STATE_PRESSED };
#define LCD_RES 466
#define CONFIG_MUSE_BOARD_M5STACK_STOPWATCH 1
''' + fn(bd, "static void tp_read(lv_indev_t *indev") + r'''
static int lv(int ms){ now+=ms*MS; lv_indev_data_t d={0}; tp_read(NULL,&d); return d.state; }
static int run(int64_t until){ int k=0; while(now<until){ pass(4,true); k+=poll_knock()==MUSE_BTN_KNOCK; pass(5,true); wait_buttons(10000); } return k; }
static void fresh(void){ now=100000*MS; ntouch=0; stuck=false; wakes=0; awake_us=0; on13=note=false; deaf_reads=0; atomic_store(&s_tp_swallow,false); tp_line_init(); tp_standby(); }
static void tap(int64_t at,int64_t len){ touch[ntouch][0]=100000*MS+at*MS; touch[ntouch++][1]=100000*MS+(at+len)*MS; }
#define END(ms) (100000*MS+(ms)*MS)
int main(void){
 sw_knock_t k={0};
 CK("down, up, down: at the second touch-down", !sw_knock_feed(&k,1,0)&&!sw_knock_feed(&k,0,100*MS)&&sw_knock_feed(&k,1,300*MS)&&!sw_knock_busy(&k));
 k=(sw_knock_t){0}; sw_knock_feed(&k,1,0); sw_knock_feed(&k,0,100*MS); CK("a flicker is one touch", !sw_knock_feed(&k,1,120*MS)&&k.down_at==0);
 k=(sw_knock_t){0}; sw_knock_feed(&k,1,0); sw_knock_feed(&k,-1,50*MS); CK("a failed read is not a finger gone", k.phase==SW_KNOCK_DOWN);
 sw_knock_feed(&k,-1,500*MS); CK("but time still passes", !sw_knock_busy(&k)&&k.misses==1);
 CK("held: nothing new until it has gone", sw_knock_held(&k)&&!sw_knock_feed(&k,1,900*MS)&&sw_knock_held(&k)&&k.misses==1&&!sw_knock_feed(&k,0,1000*MS)&&k.phase==SW_KNOCK_IDLE);
 k=(sw_knock_t){0}; for(int i=0;i<10;i++){ sw_knock_feed(&k,1,i*1000*MS); sw_knock_feed(&k,0,(i*1000+80)*MS); } sw_knock_feed(&k,0,9900*MS);
 CK("ten lone taps: not listened to, whoever asks", !sw_knock_feed(&k,1,11000*MS)&&!sw_knock_feed(&k,0,11080*MS)&&!sw_knock_feed(&k,1,11250*MS));
 CK("a minute later it is again", !sw_knock_feed(&k,1,71000*MS)&&!sw_knock_feed(&k,0,71080*MS)&&sw_knock_feed(&k,1,71250*MS));
 for(int rep=0;rep<3;rep++){ repeats=rep==1; start_only=rep==2; int got=0; for(int i=0;i<1100;i++){ fresh(); tap(1000+i,80); tap(1250+i,80); got+=run(END(3500))==1; }
  printf("chip %s: two taps seen %d/1100\n", rep==2?"pulses once a touch":rep?"pulses on":"pulses at a change only", got); CK("two taps, whenever they fall", got==1100); } start_only=false;
 fresh(); tap(1000,80); tap(1250,80); CK("board: two taps, one wake", run(END(3000))==1&&atomic_load(&s_tp_swallow));
 fresh(); tap(1000,80); CK("board: one tap leaves it dark", run(END(4000))==0 && !sw_knock_busy(&s_knock));
 fresh(); tap(1000,80); tap(1900,80); CK("board: two slow taps are two lone ones", run(END(4000))==0);
 fresh(); tap(1000,1500); CK("board: a resting palm leaves it dark", run(END(4000))==0);
 fresh(); tap(1000,80); tap(1900,80); tap(2150,80); CK("board: a late pair still counts", run(END(4000))==1);
 fresh(); stuck=true; tap(0,0); memset(touch,0,sizeof touch); tap(0,600000); CK("board: touched for ten minutes: dark", run(END(600000))==0);
 printf("awake %.1f%%\n", awake_us/6e8*100); CK("and the chip still rests most of it", awake_us<600000*MS/50);
 fresh(); tap(1000,30000); tap(33000,80); tap(33250,80); CK("a palm goes, then two taps: lit", run(END(36000))==1);
 fresh(); dead=true; resets=0; CK("board: a silent touch chip: reset, tried again, not armed (deep sleep, as before)", !tp_standby()&&resets==1&&poll_knock()==0); dead=false;
 fresh(); ntouch=0; tap(100,1000); now=END(0); CK("lit screen: a finger is a finger", !lv(50)&&lv(100));
 failing=1; CK("a read that fails is not a finger gone", lv(30)&&lv(30)&&lv(30)); failing=0; CK("still the same touch", lv(30)); failing=1; CK("half a second without an answer is", lv(30)&&!lv(600)); failing=0;
 fresh(); now=END(0); lv(1); now=END(60000); tap(60000,500); atomic_store(&s_tp_swallow,true); ntouch=0; CK("the tap that lit it: chip still starting, nothing", !lv(10)&&!lv(30)); tap(60000,500); CK("then its finger shows: still nothing", !lv(30)&&!lv(300)); now=END(60500); CK("gone", !lv(30)&&!lv(200)&&!atomic_load(&s_tp_swallow)); tap(61000,300); now=END(61000); CK("the next touch is the face's", lv(50));
 printf("fails=%d\n",fails); return fails!=0; }
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d/"t.c").write_text(C)
    r = subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-Wno-unused-variable","-Wno-unused-function","-fsanitize=address,undefined",f"-I{M}",str(d/"t.c"),"-o",str(d/"t")],capture_output=True,text=True)
    if r.returncode: print(r.stderr[:4000]); sys.exit(1)
    r = subprocess.run([str(d/"t")],capture_output=True,text=True); print(r.stdout, r.stderr[-2000:]); bad = r.returncode != 0
cover, pause = fn(ui, "static void on_cover_event(lv_event_t *e)"), fn(bd, "static void display_pause(bool pause)")
i = inp.index("if (own & MUSE_BTN_KNOCK)"); k = inp[i:i+260]
for n, ok in [
    ("the cats first, then the light", k.index("muse_ui_go_cats();") < k.index("set_asleep(false")),
    ("taken before any key logic sees it", i < inp.index("own = update_prompt_press(own);")),
    ("only while dark, and a key in the same look goes first", "if (!own && muse_state_asleep())" in k),
    ("it never unlocks", "passcode" not in k and "unlock" not in k and "passcode" not in cover),
    ("on USB the cover follows the same rule", cover.index("sw_knock_feed(") < cover.index("muse_ui_go_cats();") < cover.index("muse_state_set_asleep(false);")),
    ("deep sleep when standby can't be set", re.search(r"if \(!tp_standby\(\)\)\s*#endif\s*reg_write\(s_tp, TP_REG_SLEEP", pause)),
    ("the cats, not a picture or a kept reply", "muse_review_close();" in fn(ui, "void muse_ui_go_cats(void)") and "if (atomic_exchange(&s_go_cats, false)) image_hide_locked();" in ui),
    ("off and reset as the screen comes back", pause.index("s_tp_armed = false;") < pause.index("tp_reset();"))]:
    print(("PASS " if ok else "FAIL ")+n); bad |= not ok
sys.exit(1 if bad else 0)
