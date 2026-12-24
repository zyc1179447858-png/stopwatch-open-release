# StopWatch: the stock UI's fonts are LXGW WenKai (tools/muse/gen_stopwatch_ui_fonts.py).
# Each stock name means its WenKai stand-in, same line height and baseline, in
# the component that includes this; the pages themselves are unchanged. LVGL's
# own files are not touched. unscii_8 stays: only a bench overlay uses it.
target_compile_definitions(${COMPONENT_LIB} PRIVATE
    lv_font_montserrat_14=stopwatch_ui_14
    lv_font_montserrat_16=stopwatch_ui_16
    lv_font_montserrat_20=stopwatch_ui_20
    lv_font_montserrat_28=stopwatch_ui_28
    lv_font_unscii_16=stopwatch_ui_16
    muse_font_latin_16=stopwatch_ui_16
    muse_font_cjk_noto_16=stopwatch_font_a_20)
