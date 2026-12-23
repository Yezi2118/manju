# -*- coding: utf-8 -*-
"""P1-1 smoke: asset approval gate, no live Comfy."""
from __future__ import print_function
import os, sys, json, shutil, tempfile, traceback

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop"
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import storyboard
import refbind

EP = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\ComfyUI\output\漫剧\旧花轿"
CSV = os.path.join(EP, "分镜表.csv")

fails = 0

def check(name, cond, detail=""):
    global fails
    if cond:
        print("PASS", name, detail)
    else:
        fails += 1
        print("FAIL", name, detail)

# --- unit: is_asset_approved ---
check("approved_literal", refbind.is_asset_approved({"asset_status": "approved"}))
check("approved_ready", refbind.is_asset_approved({"asset_status": "ready"}))
check("approved_case", refbind.is_asset_approved({"asset_status": "Approved"}))
check("unapproved_empty", not refbind.is_asset_approved({}))
check("unapproved_draft", not refbind.is_asset_approved({"asset_status": "draft"}))
check("unapproved_none", not refbind.is_asset_approved(None))

# --- temp episode meta ---
tmpdir = tempfile.mkdtemp(prefix="p1-1-gate-")
try:
    csv_t = os.path.join(tmpdir, "分镜表.csv")
    shutil.copy2(CSV, csv_t)
    meta = storyboard.read_meta(csv_t) or {}
    # clear all approvals
    for sid, slot in list(meta.items()):
        if isinstance(slot, dict):
            slot = dict(slot)
            slot.pop("asset_status", None)
            meta[sid] = slot
    storyboard.write_meta(csv_t, meta)

    # single shot bypass
    g = refbind.asset_approval_gate(csv_t, [2], stage="zone2")
    check("single_bypass", g.get("bypassed") is True, g)

    # batch refuse
    raised = None
    try:
        refbind.asset_approval_gate(csv_t, [1, 2, 3], stage="zone2")
    except refbind.AssetGateError as e:
        raised = str(e)
    check("batch_refuse", raised is not None and "资产批准门闸" in raised and "1" in raised, raised)

    # approve 1,2,3 then batch ok
    meta = storyboard.read_meta(csv_t) or {}
    for sid in ("1", "2", "3"):
        slot = dict(meta.get(sid) or {})
        slot["asset_status"] = "approved"
        meta[sid] = slot
    storyboard.write_meta(csv_t, meta)
    g2 = refbind.asset_approval_gate(csv_t, [1, 2, 3], stage="i2v")
    check("batch_ok_when_approved", g2.get("ok") is True and g2.get("checked") == 3, g2)

    # partial: 4 unapproved in batch with 1-4
    raised2 = None
    try:
        refbind.asset_approval_gate(csv_t, [1, 2, 3, 4], stage="zone2")
    except refbind.AssetGateError as e:
        raised2 = str(e)
    check("partial_refuse", raised2 is not None and "4" in raised2 and "1、2、3" not in raised2.replace("第 ", ""), raised2)
    # at least 4 is listed and ideally 1-3 are not the problem — check 4 in message
    check("partial_lists_4", raised2 is not None and "第 4 镜" in raised2 or (raised2 and "4" in raised2), raised2)

    # empty ids
    g0 = refbind.asset_approval_gate(csv_t, [], stage="zone2")
    check("empty_ids", g0.get("checked") == 0, g0)

    # save_shots roundtrip via App helpers if importable lightly
    # Direct meta write_meta already tested; also simulate keep list semantics
    meta3 = storyboard.read_meta(csv_t)
    check("meta_persisted_approved", (meta3.get("2") or {}).get("asset_status") == "approved")

finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

# --- py_compile ---
import py_compile
for fn in ("refbind.py", "app.py"):
    try:
        py_compile.compile(os.path.join(ROOT, fn), doraise=True)
        check("compile_"+fn, True)
    except Exception as e:
        check("compile_"+fn, False, e)

# --- import gate symbols from app path without starting server ---
# Don't import app.py fully (starts heavy); just re-import refbind
check("AssetGateError_export", hasattr(refbind, "AssetGateError"))
check("gate_fn_export", callable(getattr(refbind, "asset_approval_gate", None)))

# --- optional: dry call assert via minimal stub ---
class _Dummy(object):
    settings = {}
    def csv_path(self, params=None):
        return CSV
    def assert_asset_approval(self, params=None, shot_ids=None, stage="zone2"):
        try:
            return refbind.asset_approval_gate(self.csv_path(params), shot_ids or [], stage=stage or "zone2")
        except refbind.AssetGateError as e:
            raise RuntimeError(str(e))

d = _Dummy()
# live 旧花轿 currently has no asset_status → batch must fail
try:
    d.assert_asset_approval({}, [1, 2], stage="zone2")
    check("live_batch_unapproved", False, "should have raised")
except RuntimeError as e:
    check("live_batch_unapproved", "资产批准门闸" in str(e), str(e)[:120])

try:
    r = d.assert_asset_approval({}, [2], stage="zone2")
    check("live_single_bypass", r.get("bypassed") is True, r)
except Exception as e:
    check("live_single_bypass", False, e)

print("----")
print("PASS", "FAIL", fails)
sys.exit(1 if fails else 0)