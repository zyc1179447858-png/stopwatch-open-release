#pragma once
/* Local (1.2.37): a picture in Muse's reply, on the watch. Why one never
 * showed: the chat stream's reader keeps only "text" blocks (reply_block in
 * muse_chat_session.cpp), and nothing here can draw a server's attachment.
 * Now a reply that carries one says so ("@photo seen <kind>" on the cable,
 * "有图片，请在手机上看" on the face) and, with STOPWATCH_PHOTO_ENABLE, asks the
 * home gateway for it already made for this screen: GET /sw/photo/latest,
 * 466 x 466 RGB565 big-endian, black outside the circle, 434,312 bytes
 * (tools/sw_photo_frame.py makes it, tools/sw_photo_gateway_min.py serves
 * it). The gateway getting the picture from Muse is the server-side part
 * this change cannot do. Never while locked; never a URL or a byte of the
 * picture in a log. */
#include <stdbool.h>
#ifndef STOPWATCH_PHOTO_ENABLE
#define STOPWATCH_PHOTO_ENABLE 0   /* the wearer's call: 1 once the gateway serves /sw/photo/latest */
#endif
#define SW_PHOTO_SHOW_MS 30000     /* then the face again; a tap or a press sooner */
#ifdef __cplusplus
extern "C" {
#endif
/* Starts one fetch in its own task. False: off, one under way, locked or
 * not set up; the caller then says "Photo on phone". */
bool stopwatch_photo_fetch(void);
#ifdef __cplusplus
}
#endif
