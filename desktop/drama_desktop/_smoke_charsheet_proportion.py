# -*- coding: utf-8 -*-
"""Silent tests for character-sheet anatomical proportion locks."""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import charsheet as cs

FAILS = []

def ok(cond, msg):
    if cond:
        print("PASS", msg)
    else:
        FAILS.append(msg)
        print("FAIL", msg)

SHEN = {
    "name": "沈砚白",
    "desc": (
        "二十六七岁，身形清瘦挺拔，面庞清癯略显风霜，长发半束成简约文士髻，"
        "身着洗得发软的素青色粗布交领长衫，脚穿青布面白底布鞋，"
        "周身无玉佩香囊等富家配饰，禁止锦缎华服与贵重装饰"
    ),
}
SU = {
    "name": "苏小满",
    "desc": (
        "十六七岁，身形纤细匀亭，杏眼清亮眼神透着倔强感，长发梳成垂鬟双丫髻，"
        "身着洗得微微发白的月白色粗布交领短襦，下配藏青色粗布齐腰长裙，"
        "腰系洗得发软的灰布围裙，脚穿黑布面千层底粗布鞋，"
        "周身无多余绣纹与贵重配饰，禁止华丽绸缎装束"
    ),
}

# --- is_chibi_style ---
ok(not cs.is_chibi_style("semi-realistic live-action comic"), "realistic style is not chibi")
ok(not cs.is_chibi_style("not chibi, anti-chibi"), "negated chibi is not chibi")
ok(cs.is_chibi_style("Q版三头身"), "Q版三头身 is chibi")
ok(cs.is_chibi_style("", "", "chibi cute"), "bare chibi token is chibi")

# --- fill_look_defaults ---
filled = cs.fill_look_defaults(SHEN["desc"], name=SHEN["name"], genre="古风权谋")
ok("未提及" not in filled, "fill_look_defaults never outputs 未提及")
ok("七八头身" in filled, "fill_look_defaults adds 七八头身")
ok("腿长" in filled and "短腿圆柱" in filled, "fill_look_defaults mentions leg length / no short-leg column")
ok("长衫" in filled or "布鞋" in filled, "fill_look_defaults keeps clothing")

filled_q = cs.fill_look_defaults("约二十岁少年，青布短衫", name="小豆", style="Q版三头身")
ok("三头身" in filled_q, "Q style fill uses 三头身")
ok("七八头身" not in filled_q, "Q style fill does not force 七八头身")
ok("未提及" not in filled_q, "Q fill never outputs 未提及")

# --- sheet_prompt ---
p_shen = cs.sheet_prompt(SHEN, style="semi-realistic live-action comic", hint="古风权谋")
p_su = cs.sheet_prompt(SU, style="semi-realistic live-action comic", hint="古风权谋")
for name, p in (("沈砚白", p_shen), ("苏小满", p_su)):
    ok("about 7 to 8 heads tall" in p, "%s prompt has 7-8 heads lock" % name)
    ok("legs occupy roughly half" in p, "%s prompt has leg-length lock" % name)
    ok("hem at the ankles" in p, "%s prompt has ankle-hem lock" % name)
    ok("short-legged column" in p, "%s prompt forbids short-legged column" % name)
    ok("七八头身" in p, "%s prompt has Chinese proportion phrase" % name)
    ok("未提及" not in p, "%s prompt has no 未提及" % name)
    ok("three-heads-tall stylized" not in p, "%s adult prompt is not chibi lock" % name)

p_q = cs.sheet_prompt(SHEN, style="Q版三头身", hint="")
ok("three-heads-tall stylized proportions" in p_q, "Q style uses chibi proportion lock")
ok("about 7 to 8 heads tall" not in p_q, "Q style does not use adult 7-8 heads lock")

# --- sheet_negative ---
neg = cs.sheet_negative(SHEN, style="semi-realistic")
ok("short legs" in neg and "long torso" in neg, "adult negative has short-legs / long-torso")
ok("dwarf proportions" in neg or "stumpy" in neg, "adult negative has dwarf/stumpy")
neg_q = cs.sheet_negative(SHEN, style="Q版三头身")
ok("realistic 7-8 heads" in neg_q, "chibi negative blocks realistic adult proportions")
ok("short legs, stumpy legs, long torso" not in neg_q, "chibi negative does not use adult short-leg block")

# --- ancient lock prefers full body ---
# sheet of ancient char should mention full-body standing, not cropped 3/4 as the only option
ok("full-body standing on plain background" in p_shen or "entire figure head to feet" in p_shen,
   "ancient lock prefers full-body standing")
ok("full body or 3/4 portrait on plain background" not in p_shen,
   "old 3/4 portrait phrasing is gone")

# --- EXTRACT_LOOK_SPEC ---
ok("七八头身" in cs.EXTRACT_LOOK_SPEC, "EXTRACT_LOOK_SPEC mentions 七八头身")
ok("短腿圆柱" in cs.EXTRACT_LOOK_SPEC, "EXTRACT_LOOK_SPEC forbids 短腿圆柱")

if FAILS:
    print("RESULT FAIL", len(FAILS))
    for f in FAILS:
        print(" -", f)
    sys.exit(1)
print("RESULT OK", "all checks passed")
