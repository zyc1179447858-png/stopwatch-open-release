# 别人的东西

不是法律意见。编好的固件是你自己的；要把它给别人，先自己核一遍下面每一项。

## 在这个仓库里的

除了下表，其余都是作者自己写的，用 `LICENSE`（PolyForm Noncommercial 1.0.0，禁止商用）。

| 是什么 | 在哪 | 许可 |
|---|---|---|
| Muse Gadgets SDK 的改动片段，Meta | `patches/` | 原文是 Apache-2.0，见 `LICENSE-Apache-2.0`；作者加进去的行用 `LICENSE` |
| BMI270 运动传感器数据，Bosch Sensortec | `overlay/esp32/components/muse/stopwatch_bmi270_fw.h` | BSD-3-Clause，全文在文件头 |
| 繁简对照表，从 OpenCC 生成 | `overlay/esp32/components/muse/stopwatch_t2s_table.h` | Apache-2.0，版权在文件头 |

表盘上的吕布（`overlay/esp32/tools/muse/lvbu/`）和两只小猫（`overlay/esp32/tools/muse/cats/`）是作者自己的角色：原画由 AI 生成，抠图、火光和动作是程序做的。作者保留自己的全部权利，图也用 `LICENSE`：可以免费用、改、带署名转发，**不能拿去卖，也不能用在收费的东西里**。别的用法先问作者。

垫底的蓝脸和教程里的示意图是程序画的，没有用别人的图。

## 安装时由你的电脑去官方地址取的

| 是什么 | 许可 |
|---|---|
| Muse Gadgets SDK | Apache-2.0；里面的第三方文件见它的 README |
| ESP-IDF v6.0.3 | 主体 Apache-2.0，各组件和无线二进制库另有许可 |
| 霞鹜文楷 LXGW WenKai v1.522 | SIL OFL 1.1，有保留字体名，字体不能单独卖 |
| LVGL、Espressif 组件 | 见下 |

## 会编进固件的（按 1.2.43 的链接清单）

| 是什么 | 许可 | 给别人固件时要做的 |
|---|---|---|
| ESP-IDF 和它带的 lwIP、Mbed TLS、FreeRTOS、Newlib、wpa_supplicant、无线库等 | 各不相同 | 照 ESP-IDF 的版权清单附上 |
| LVGL 9.6 | MIT | 附版权和许可 |
| esp_codec_dev、esp_lvgl_adapter、esp_lcd_co5300、esp_lcd_touch | Apache-2.0 | 附许可 |
| cJSON | MIT | 附版权和许可 |
| libpng、zlib | 各自的宽松许可 | 附声明 |
| minimp3 | CC0-1.0 | 无 |
| micro-ecc | BSD-2-Clause | 附版权和许可 |
| BMI270 数据（只有打开“走远自动上锁”才会编进去） | BSD-3-Clause | 附版权和许可 |
| 霞鹜文楷生成的字 | SIL OFL 1.1 | 附许可全文；保留字体名的问题见 `docs/04` |
| Montserrat | SIL OFL 1.1 | 附许可全文 |
| 界面图标：Font Awesome 5 Free，经 LVGL | 字体 OFL 1.1，图标 CC BY 4.0 | 署名 |
| unscii | 公有领域 | 无 |

表情字（Twemoji，CC BY 4.0）默认关着，没有编进去。你打开 `CONFIG_MUSE_EMOJI` 的话，要署名并写明改过。

## 不带、也不要自己加进来的

- 官方 Jollybot 形象：上游写明 Apache 许可不覆盖它。
- 上游的 `web-flasher`：里面有 GPL 文件。

## 服务

Muse 和 Deepgram 是服务，各有条款，和源码许可是两回事。每个人用自己的账号和钥匙。
