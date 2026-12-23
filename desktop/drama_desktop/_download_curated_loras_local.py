# -*- coding: utf-8 -*-
"""本机可选下载 curated LoRA 到 ComfyUI models/loras（不碰仙宫云）。
用法: python _download_curated_loras_local.py [--large] [--catalog] [--dry-run]
"""
from __future__ import annotations
import argparse, json, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JSON_PATH = ROOT / "data" / "curated_loras.json"
DEST = ROOT.parent / "ComfyUI" / "models" / "loras"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--large", action="store_true")
    ap.add_argument("--catalog", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", nargs="*", help="仅下载指定 id")
    args = ap.parse_args()
    doc = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    DEST.mkdir(parents=True, exist_ok=True)
    for it in doc.get("items") or []:
        pri = it.get("install_priority") or "optional"
        if args.only and it.get("id") not in args.only:
            continue
        if pri == "catalog_only" and not args.catalog:
            print("skip catalog", it.get("id")); continue
        if pri == "large" and not args.large:
            print("skip large", it.get("id")); continue
        fname = it["file"]
        dest = DEST / fname
        min_b = max(1_000_000, int(float(it.get("size_mb") or 5) * 1024 * 1024 * 0.5))
        if dest.exists() and dest.stat().st_size >= min_b:
            print("exists", fname, dest.stat().st_size); continue
        urls = [it.get("download_url")] + list(it.get("alt_urls") or [])
        urls = [u for u in urls if u]
        print("want", it.get("id"), fname, "MB~", it.get("size_mb"), "urls", len(urls))
        if args.dry_run:
            continue
        ok = False
        for u in urls:
            tmp = dest.with_suffix(dest.suffix + ".part")
            try:
                print("GET", u)
                req = urllib.request.Request(u, headers={
                    "User-Agent": "Mozilla/5.0 (compatible; DramaDesktop/1.0)",
                    "Accept": "*/*",
                })
                with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as out:
                    while True:
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                if tmp.stat().st_size >= min_b:
                    tmp.replace(dest); ok = True; print("OK", dest.stat().st_size); break
                print("too small", tmp.stat().st_size); tmp.unlink(missing_ok=True)
            except Exception as e:
                print("fail", type(e).__name__, e)
                tmp.unlink(missing_ok=True)
        if not ok:
            print("FAIL", it.get("id"))

if __name__ == "__main__":
    main()
