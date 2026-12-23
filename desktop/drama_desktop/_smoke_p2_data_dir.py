# -*- coding: utf-8 -*-
"""P2 smoke: --data-dir isolates settings / log / browser-profile; default unchanged."""
from __future__ import print_function
import argparse
import importlib.util
import json
import os
import shutil
import sys
import tempfile

DESK = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop"
APP = os.path.join(DESK, "app.py")
DEFAULT_DATA = os.path.join(DESK, "data")
DEFAULT_SETTINGS = os.path.join(DEFAULT_DATA, "settings.json")

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name, detail)


def load_app_module():
    spec = importlib.util.spec_from_file_location("drama_app_p2", APP)
    mod = importlib.util.module_from_spec(spec)
    # Avoid running main; just load module
    spec.loader.exec_module(mod)
    return mod


def main():
    print("=== P2 --data-dir smoke ===")
    check("app.py exists", os.path.isfile(APP))

    # argparse help
    import subprocess
    py = os.path.join(os.path.dirname(DESK), "python", "python.exe")
    if not os.path.isfile(py):
        py = sys.executable
    r = subprocess.run(
        [py, APP, "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    help_out = (r.stdout or "") + (r.stderr or "")
    check("argparse --help exit 0", r.returncode == 0, help_out[:200])
    check("help mentions --data-dir", "--data-dir" in help_out, help_out[:400])
    check("help mentions default data", "settings.json" in help_out or "<app>/data" in help_out
          or "data" in help_out.lower(), help_out[:400])

    # source markers
    src = open(APP, "r", encoding="utf-8").read()
    check("configure_data_dir present", "def configure_data_dir" in src)
    check("DEFAULT_DATA_DIR present", "DEFAULT_DATA_DIR" in src)
    check("main calls configure_data_dir", "configure_data_dir(args.data_dir)" in src)
    check("ping exposes data_dir", '"data_dir": DATA_DIR' in src)
    check("docstring documents --data-dir", "[--data-dir PATH]" in src)

    # default path unchanged when flag omitted
    mod = load_app_module()
    check("module default DATA_DIR == <app>/data",
          os.path.normcase(os.path.abspath(mod.DATA_DIR))
          == os.path.normcase(os.path.abspath(DEFAULT_DATA)),
          "%r vs %r" % (mod.DATA_DIR, DEFAULT_DATA))
    check("module SETTINGS_PATH under default data",
          os.path.normcase(os.path.abspath(mod.SETTINGS_PATH))
          == os.path.normcase(os.path.abspath(DEFAULT_SETTINGS)))

    # two conceptual data-dirs don't share settings / lock-ish files
    base = tempfile.mkdtemp(prefix="p2_data_dir_")
    d1 = os.path.join(base, "inst_a")
    d2 = os.path.join(base, "inst_b")
    try:
        p1 = mod.configure_data_dir(d1)
        check("configure A returns abs path", os.path.isabs(p1) and os.path.isdir(p1), p1)
        check("SETTINGS_PATH under A",
              os.path.normcase(mod.SETTINGS_PATH).startswith(os.path.normcase(p1) + os.sep)
              or os.path.normcase(os.path.dirname(mod.SETTINGS_PATH)) == os.path.normcase(p1))
        # write distinct settings via App.save_settings path
        app_a = mod.App()
        app_a.save_settings({"drama_name": "INST_A_ONLY"})
        settings_a = mod.SETTINGS_PATH
        log_a = os.path.join(mod.DATA_DIR, "app.log")
        with open(log_a, "w", encoding="utf-8") as f:
            f.write("log-A\n")
        profile_a = os.path.join(mod.DATA_DIR, "browser-profile")
        os.makedirs(profile_a, exist_ok=True)
        marker_a = os.path.join(profile_a, "marker_a.txt")
        open(marker_a, "w", encoding="utf-8").write("A")

        p2 = mod.configure_data_dir(d2)
        check("configure B different from A",
              os.path.normcase(p2) != os.path.normcase(p1), "%s vs %s" % (p1, p2))
        app_b = mod.App()
        # B should NOT see A's drama_name (no settings yet -> default)
        check("B settings not polluted by A before save",
              app_b.settings.get("drama_name") != "INST_A_ONLY",
              repr(app_b.settings.get("drama_name")))
        app_b.save_settings({"drama_name": "INST_B_ONLY"})
        settings_b = mod.SETTINGS_PATH
        log_b = os.path.join(mod.DATA_DIR, "app.log")
        with open(log_b, "w", encoding="utf-8") as f:
            f.write("log-B\n")
        profile_b = os.path.join(mod.DATA_DIR, "browser-profile")
        os.makedirs(profile_b, exist_ok=True)
        marker_b = os.path.join(profile_b, "marker_b.txt")
        open(marker_b, "w", encoding="utf-8").write("B")

        check("settings paths differ",
              os.path.normcase(settings_a) != os.path.normcase(settings_b),
              "%s | %s" % (settings_a, settings_b))
        check("A settings file exists", os.path.isfile(settings_a))
        check("B settings file exists", os.path.isfile(settings_b))
        ja = json.load(open(settings_a, encoding="utf-8"))
        jb = json.load(open(settings_b, encoding="utf-8"))
        check("A settings keep INST_A_ONLY", ja.get("drama_name") == "INST_A_ONLY", ja.get("drama_name"))
        check("B settings keep INST_B_ONLY", jb.get("drama_name") == "INST_B_ONLY", jb.get("drama_name"))
        check("A log not overwritten by B",
              open(log_a, encoding="utf-8").read().strip() == "log-A")
        check("B log independent",
              open(log_b, encoding="utf-8").read().strip() == "log-B")
        check("A browser-profile marker intact",
              os.path.isfile(marker_a) and open(marker_a, encoding="utf-8").read() == "A")
        check("B browser-profile marker independent",
              os.path.isfile(marker_b) and not os.path.isfile(
                  os.path.join(profile_b, "marker_a.txt")))

        # tmp lock-ish file during save stays under its own dir
        check("A has no settings.json under B",
              not os.path.isfile(os.path.join(p2, "settings.json"))
              or os.path.normcase(settings_b) == os.path.normcase(os.path.join(p2, "settings.json")))
        # re-read: ensure A file content still A after B save
        ja2 = json.load(open(settings_a, encoding="utf-8"))
        check("A settings untouched after B save",
              ja2.get("drama_name") == "INST_A_ONLY")

        # reset to default path
        pdef = mod.configure_data_dir(None)
        check("reset default DATA_DIR",
              os.path.normcase(os.path.abspath(pdef))
              == os.path.normcase(os.path.abspath(DEFAULT_DATA)), pdef)
        check("default settings.json path restored",
              os.path.normcase(os.path.abspath(mod.SETTINGS_PATH))
              == os.path.normcase(os.path.abspath(DEFAULT_SETTINGS)))
        # do NOT instantiate App() against real user settings in a way that writes —
        # just confirm path. Real settings file should still exist untouched.
        check("real default settings.json still present",
              os.path.isfile(DEFAULT_SETTINGS))
        # fingerprint: file mtime/size unchanged? We didn't write to it in this smoke.
        # Confirm A/B tokens not leaked into default settings
        real = json.load(open(DEFAULT_SETTINGS, encoding="utf-8"))
        check("default settings not INST_A_ONLY",
              real.get("drama_name") != "INST_A_ONLY")
        check("default settings not INST_B_ONLY",
              real.get("drama_name") != "INST_B_ONLY")

        # py_compile
        import py_compile
        try:
            py_compile.compile(APP, doraise=True)
            check("py_compile app.py", True)
        except Exception as e:
            check("py_compile app.py", False, str(e))

    finally:
        shutil.rmtree(base, ignore_errors=True)
        # best-effort restore module globals for any subsequent import in same process
        try:
            mod.configure_data_dir(None)
        except Exception:
            pass

    print("PASS %d  FAIL %d" % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
