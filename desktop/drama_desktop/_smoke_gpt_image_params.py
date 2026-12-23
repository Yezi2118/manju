# -*- coding: utf-8 -*-
import sys
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop")
import app as dapp

# size mapping
assert dapp._img_size_for("9:16", "gpt-image-2") == "1024x1536", dapp._img_size_for("9:16", "gpt-image-2")
assert dapp._img_size_for("16:9", "gpt-image-2") == "1536x1024"
assert dapp._img_size_for("1:1", "gpt-image-2") == "1024x1024"
assert dapp._img_size_for("9:16", "dall-e-3") == "1024x1792"
assert dapp._img_size_for("9:16") == "1024x1792"
assert dapp._is_gpt_image_model("gpt-image-2")
assert dapp._is_gpt_image_model("gpt-image-1")
assert dapp._is_gpt_image_model("gpt-image-2.5-sunburst")
assert not dapp._is_gpt_image_model("dall-e-3")
assert not dapp._is_gpt_image_model("")
print("OK size mapping")

# extras fallback
ex = dapp._gpt_image_extra_fields({})
assert ex == {"quality": "high", "background": "opaque", "output_format": "png"}, ex
ex2 = dapp._gpt_image_extra_fields({"img_v5_quality": "medium", "img_v5_background": "auto"})
assert ex2["quality"] == "medium" and ex2["background"] == "auto"
ex3 = dapp._gpt_image_extra_fields({"img_api_quality": "low", "img_v5_quality": "high", "img_api_output_format": "jpg"})
assert ex3 == {"quality": "low", "background": "opaque", "output_format": "jpeg"}, ex3
print("OK extra fields")

# resolve_direct_size uses GPT map when no explicit size
sz, ar = dapp.resolve_direct_size({"img_aspect": "9:16", "img_api_model": "gpt-image-2"})
assert (sz, ar) == ("1024x1536", "9:16"), (sz, ar)
sz2, ar2 = dapp.resolve_direct_size({"img_aspect": "9:16", "img_api_model": "gpt-image-2", "img_direct_size": "1024x1536"})
assert sz2 == "1024x1536"
sz3, _ = dapp.resolve_direct_size({"img_aspect": "9:16", "img_api_model": "some-other"})
assert sz3 == "1024x1792", sz3
print("OK resolve_direct_size")

print("ALL_PASS")
