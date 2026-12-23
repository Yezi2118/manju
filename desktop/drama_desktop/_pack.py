# -*- coding: utf-8 -*-
"""打包「漫剧工作流」部署包 —— 用于上传到仙宫云 GPU 实例。

打包内容（**排除用户数据与备份**）：
  · custom_nodes/comfyui_drama_pipeline/   自研节点（核心）
  · custom_nodes/comfyui_novel_writer/     小说转剧本节点（可选，存在则带上）
  · user/default/workflows/漫剧/            工作流 JSON
  · drama_desktop/                          桌面端（只带代码与 ui/，**不含 data/**）

**刻意排除**：
  · drama_desktop/data/    用户数据（settings.json 含 API Key！）
  · *.bak-* / *.snapshot-* 历史备份（几十个，纯噪音）
  · __pycache__
  · models/                模型不进包（云端镜像通常已预装；且 88GB 上传不现实）

产出：E:/漫剧工作流/部署包/漫剧部署包-YYYYmmdd-HHMMSS.zip
"""
import hashlib
import os
import sys
import time
import zipfile

SRC = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2"
OUTDIR = r"E:\漫剧工作流\部署包"

# (源目录, 包内前缀, 排除规则)
ITEMS = [
    (os.path.join(SRC, r"ComfyUI\custom_nodes\comfyui_drama_pipeline"),
     "custom_nodes/comfyui_drama_pipeline",
     ("__pycache__", ".bak-", ".snapshot-")),
    (os.path.join(SRC, r"ComfyUI\custom_nodes\comfyui_novel_writer"),
     "custom_nodes/comfyui_novel_writer",
     ("__pycache__", ".bak-", ".snapshot-")),
    (os.path.join(SRC, r"ComfyUI\user\default\workflows\漫剧"),
     "user/default/workflows/漫剧",
     (".bak-", ".snapshot-")),
    (os.path.join(SRC, r"drama_desktop"),
     "drama_desktop",
     ("__pycache__", ".bak-", ".snapshot-", "data", "_t_", "_dl_", "_run", "_web", "_sh_", "_xgy")),
    # ⭐ 部署脚本与说明：**放在包根目录**，方便 `bash deploy.sh` 直接执行
    (os.path.join(SRC, r"drama_desktop\_deploy"),
     "",
     ("__pycache__", ".bak-")),
]


def skip(name, rules):
    low = name.lower()
    for r in rules:
        if r in low:
            return True
    # ⚠️ `__init__.py` 是 ComfyUI 加载自定义节点的必需文件，
    #    绝不能被「下划线开头」规则误杀（实测踩到：只打包了 nodes.py）
    if name == "__init__.py":
        return False
    # 测试/临时脚本一律不带
    if name.startswith("_") and name.endswith((".py", ".out", ".log", ".html", ".png", ".json")):
        return True
    # 备份文件（.bak / .bak2 / .old）
    if ".bak" in low or name.endswith((".old", ".out", ".log", ".pyc")):
        return True
    # 源目录里的测试脚本（中文名，如「测试接口.py」「批量写章.py」）
    if name.startswith(("测试", "调试")) or name.endswith(".bat"):
        return True
    return False


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    zip_path = os.path.join(OUTDIR, "漫剧部署包-%s.zip" % stamp)

    total_files = 0
    total_bytes = 0
    manifest = []

    print("=" * 84)
    print("打包漫剧部署包")
    print("=" * 84)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for src, prefix, rules in ITEMS:
            if not os.path.isdir(src):
                print("  ⚠ 跳过（不存在）: %s" % src)
                continue
            n = 0
            b = 0
            for root, dirs, files in os.walk(src):
                dirs[:] = [d for d in dirs if not skip(d, rules)]
                for f in files:
                    if skip(f, rules):
                        continue
                    fp = os.path.join(root, f)
                    rel = os.path.relpath(fp, src).replace("\\", "/")
                    arc = "%s/%s" % (prefix, rel)
                    try:
                        z.write(fp, arc)
                    except OSError as e:
                        print("     ✘ %s: %s" % (rel, e))
                        continue
                    n += 1
                    b += os.path.getsize(fp)
                    manifest.append((arc, os.path.getsize(fp)))
            print("  ✔ %-46s %3d 个文件  %7.2f MB" % (prefix, n, b / 1048576))
            total_files += n
            total_bytes += b

    size = os.path.getsize(zip_path)
    md5 = hashlib.md5(open(zip_path, "rb").read()).hexdigest()

    # 清单文件
    mf = os.path.join(OUTDIR, "部署包清单-%s.txt" % stamp)
    with open(mf, "w", encoding="utf-8") as f:
        f.write("漫剧部署包清单\n生成时间: %s\n\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
        f.write("包内文件 %d 个，原始 %d 字节\n" % (total_files, total_bytes))
        f.write("压缩包 %s（%d 字节）\nmd5 %s\n\n" % (os.path.basename(zip_path), size, md5))
        f.write("=" * 70 + "\n")
        for arc, sz in sorted(manifest):
            f.write("%9d  %s\n" % (sz, arc))

    print()
    print("=" * 84)
    print("打包完成")
    print("  %d 个文件，原始 %.2f MB" % (total_files, total_bytes / 1048576))
    print("  压缩包: %s" % zip_path)
    print("  大小:   %.2f MB" % (size / 1048576))
    print("  md5:    %s" % md5)
    print("  清单:   %s" % mf)
    print("=" * 84)

    # 安全自检：绝不能带出用户数据
    with zipfile.ZipFile(zip_path) as z:
        bad = [n for n in z.namelist()
               if "/data/" in n or n.endswith("settings.json")
               or "api_key" in n.lower() or ".bak-" in n]
    if bad:
        print("\n⚠️⚠️ 安全检查未通过，包内含有不该带的文件：")
        for x in bad[:20]:
            print("   ", x)
        return 1
    print("✔ 安全检查通过：包内无用户数据 / 备份 / 密钥文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
