# 改了什么

底子是 Meta 的 Muse Gadgets SDK，固定在提交 `32258a9ad96e25523be1d6b36817df13ce5606a6`（Apache-2.0，全文在 `LICENSE-Apache-2.0`）。这里不带它的完整源码，安装时从官方仓库取。

- `patches/0001-stopwatch.patch`：改过的上游文件，共 60 个。文件里都写了 “Modified for the StopWatch edition”，原来的版权声明都在。
- `overlay/`：新加的文件，共 378 个，其中 193 个是表情图。

## 大的改动

- 圆屏排版、大字回复、中文字库、缺字从闪存补、繁体转简体。
- 表盘：自带两个人物，在 Settings > Watch face 里选：一直会动的吕布（28 帧循环，六种状态各有表情和配色，分针是方天画戟），和两只小猫（三种图，点一下在这三种里换，分针是鱼骨头）。可换成自己的图。还有太阳、月亮和电量标记。
- 按住说话先转成文字再发；回复可以念出来（默认关）。
- 左键：经家里网关控灯。
- 按住说话可以不给 Muse，改给家里网关接的 AI（默认关，试验；真手表配假厂商通过，真钥匙没连起来试）。
- 名字、时区、日出日落可以经 USB 改，不用重新编译：`./install.sh me`。只换图：`./install.sh pictures`。
- 对时多了两个后备服务器：`ntp.aliyun.com` 和 `pool.ntp.org`；连上 Wi-Fi 就马上对一次。
- 充到 100% 时只写 `100%`，不带加号：五个字放不进那一格。
- 修了一个会死机的毛病：回复里第一次出现内置字库没有的生僻字时，手表会自己重启并上锁。2026-12-13 在真表上试出来的；现在补充字库开机时就准备好，修完同样的话在真表上试了三次，没再死机。
- AI 额度页：不写死哪一家，网关里放了谁的钥匙就显示谁。地图卡片、应用列表。
- 温度里的 `°` 照样显示，不再变成字母 o。
- 走远自动上锁（默认关）。
- 分区：程序区只留一格，10 MB，没有备用的第二格。所以不能无线升级，也不会自动退回上一版，新旧版本都用 USB 刷。另有 2 MB 的 `faces` 区放吕布；小猫放在 `apps` 区。`files` 区前半放自己换的表情图，后半放补充字库。
- 签名守卫：公开的开发钥匙签的固件刷不进去。
- 刷机前钥匙核对（2026-12-23 加）：每次写之前先整块备份并让芯片核对，再从备份里读正在运行的程序末尾的签名块、算出钥匙指纹，和本包要用的钥匙比。同一把才继续；是别的钥匙、或签名块坏了认不出，就停下、什么都不写，也没有跳过这道核对的开关。恢复（restore）写回之前同样先备份现在的样子。

## 和作者自己手表上那版不一样的地方

- 名字、时区、日出日落、更新地址改成配置，默认是占位值。
- 走远上锁和自动更新默认关。
- 灯的名字换成通用说法，网关协议里的几个字段名也跟着换了，所以要配这里的网关。
- 不带猫的照片，只有画的；不带生成好的字库。
- 走动信号的测试数据是编的。
- 不带“手表当电脑话筒”：作者自己在用，没有逐项验收。代码里只剩几个什么都不做的空接口。

所以版本号虽然是 1.2.43，这一份公开版没有逐项验收。2026-12-13 在作者那块已经刷过本项目的表上更新过多次，试过哪些、没试哪些，见 [docs/06](docs/06-复现到哪一步.md)。

## 改过的上游文件

- `esp32/.gitignore`
- `esp32/cmake/validate_config.cmake`
- `esp32/components/muse/CMakeLists.txt`
- `esp32/components/muse/Kconfig`
- `esp32/components/muse/boards/board_m5stack_stopwatch.c`
- `esp32/components/muse/muse_app.c`
- `esp32/components/muse/muse_board.h`
- `esp32/components/muse/muse_chat.c`
- `esp32/components/muse/muse_chat.h`
- `esp32/components/muse/muse_chat_priv.h`
- `esp32/components/muse/muse_chat_session.cpp`
- `esp32/components/muse/muse_chat_text.c`
- `esp32/components/muse/muse_clock.c`
- `esp32/components/muse/muse_clock.h`
- `esp32/components/muse/muse_home_ui.h`
- `esp32/components/muse/muse_input.c`
- `esp32/components/muse/muse_input.h`
- `esp32/components/muse/muse_latest_reply.c`
- `esp32/components/muse/muse_latest_reply.h`
- `esp32/components/muse/muse_mic_ring.c`
- `esp32/components/muse/muse_options_ui.c`
- `esp32/components/muse/muse_options_ui.h`
- `esp32/components/muse/muse_passcode.c`
- `esp32/components/muse/muse_passcode.h`
- `esp32/components/muse/muse_passcode_esp.c`
- `esp32/components/muse/muse_passcode_ui.c`
- `esp32/components/muse/muse_passcode_ui.h`
- `esp32/components/muse/muse_review.c`
- `esp32/components/muse/muse_review.h`
- `esp32/components/muse/muse_settings_ui.c`
- `esp32/components/muse/muse_text.c`
- `esp32/components/muse/muse_text.h`
- `esp32/components/muse/muse_theme_lvgl.c`
- `esp32/components/muse/muse_ui.c`
- `esp32/components/muse/muse_ui.h`
- `esp32/components/muse/muse_voice.c`
- `esp32/components/muse/muse_voice.h`
- `esp32/components/muse/muse_voice_call.cpp`
- `esp32/components/muse_apps/CMakeLists.txt`
- `esp32/components/muse_restart/muse_local_press.c`
- `esp32/devices/sdkconfig.muse-m5stack-stopwatch`
- `esp32/main/CMakeLists.txt`
- `esp32/main/app.c`
- `esp32/main/app.h`
- `esp32/main/main.c`
- `esp32/main/noise_control.cpp`
- `esp32/main/ota.c`
- `esp32/main/ota.h`
- `esp32/main/sdk_token_console.c`
- `esp32/partitions_muse.csv`
- `esp32/simulator/lv_conf.h`
- `esp32/tests/link_fakes/esp_http_client.h`
- `esp32/tests/link_fakes/esp_partition.h`
- `esp32/tests/link_ota_harness.c`
- `esp32/tests/muse_ptt_frame_harness.c`
- `esp32/tests/test_link_ota.py`
- `esp32/tests/test_muse_markdown_captions.py`
- `esp32/tests/test_muse_passcode.py`
- `esp32/tests/test_stopwatch_power.py`
- `esp32/version.txt`
