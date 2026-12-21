# -*- coding: utf-8 -*-
"""前端：场景设定 + 生成场景图按钮（对齐定妆照）。"""
from __future__ import annotations

import os
import shutil
import time

ROOT = r"E:\漫剧工作流\desktop-ui\src"


def backup(path: str) -> str:
    ts = time.strftime("%Y%m%d-%H%M%S")
    bak = path + ".bak-before-scenesheet-%s" % ts
    shutil.copy2(path, bak)
    return bak


def patch_fields():
    path = os.path.join(ROOT, "store", "fields.ts")
    s = open(path, encoding="utf-8").read()
    if "'scenes'" in s.split("TEXT_FIELDS", 1)[1][:400]:
        print("fields.ts already has scenes")
        return
    backup(path)
    s2 = s.replace(
        "'drama_name', 'genre', 'custom_genre', 'platform', 'shots', 'characters',",
        "'drama_name', 'genre', 'custom_genre', 'platform', 'shots', 'characters', 'scenes',",
        1,
    )
    if s2 == s:
        raise SystemExit("fields.ts: characters line not found")
    open(path, "w", encoding="utf-8", newline="\n").write(s2)
    print("OK fields.ts")


API_BLOCK = '''
/** 按「场景设定」生成场景图，落盘到剧集 refs/scene/。
 *  走区二同一条出图通道（remote=仙宫云 / local=本机）。 */
export interface SceneSheetItem {
  name: string;
  path?: string;
  url?: string;
  skipped?: boolean;
}
export interface SceneSheetsResult {
  ok: boolean;
  items?: SceneSheetItem[];
  errors?: { name?: string; error?: string }[];
  dir?: string;
  genre?: string;
  error?: string;
}
export const generateSceneSheets = (body: {
  scenes?: string;
  names?: string | string[];
  overwrite?: boolean;
}) => post<SceneSheetsResult>('/api/scenes/sheets', body, 900000);

'''


def patch_api():
    path = os.path.join(ROOT, "api", "index.ts")
    s = open(path, encoding="utf-8").read()
    if "generateSceneSheets" in s:
        print("api/index.ts already has generateSceneSheets")
        return
    backup(path)
    anchor = "export const generateCharacterSheets = (body: {"
    i = s.find(anchor)
    if i < 0:
        raise SystemExit("api anchor missing")
    # insert after the generateCharacterSheets declaration ends (next export)
    j = s.find("\n\nexport const getShots", i)
    if j < 0:
        j = s.find("\nexport const getShots", i)
    if j < 0:
        raise SystemExit("getShots anchor missing")
    s2 = s[:j] + "\n" + API_BLOCK + s[j:]
    open(path, "w", encoding="utf-8", newline="\n").write(s2)
    print("OK api/index.ts")


PAGE_HANDLER = r'''
  /** 按场景设定一键生成场景图 → 落盘剧集 refs/scene/，并刷新素材库。 */
  const handleGenerateScenes = useCallback(async () => {
    const text = String(settings.scenes ?? '').trim();
    if (!text) {
      say('请先填写场景设定（格式「场景名：环境描述」，每行一个）', 'warn');
      return;
    }
    if (!window.confirm(
      '将按当前场景设定生成场景图（走当前出图通道，remote 时用仙宫云）。\n'
      + '已有同名文件会覆盖。继续吗？')) {
      return;
    }
    setSceneSheeting(true);
    try {
      try { await saveSettings(); } catch { /* 仍继续 */ }
      const r = await api.generateSceneSheets({
        scenes: text,
        overwrite: true,
      });
      const items = r.items || [];
      const errs = r.errors || [];
      const made = items.filter((it) => !it.skipped).length;
      const skipped = items.filter((it) => it.skipped).length;
      if (!r.ok && items.length === 0) {
        say(r.error || (errs[0] && errs[0].error) || '场景图生成失败', 'err', 12000);
        return;
      }
      let msg = `场景图：新生成 ${made} 张`;
      if (skipped) msg += `，跳过 ${skipped} 张`;
      if (errs.length) msg += `，失败 ${errs.length}：${errs.map((e) => (e.name || '') + (e.error ? '(' + e.error.slice(0, 60) + ')' : '')).join('；')}`;
      say(msg, errs.length && made === 0 ? 'err' : (errs.length ? 'warn' : 'ok'), 12000);
      try { await reloadRefLib(); } catch { /* ignore */ }
    } catch (e) {
      say('场景图生成失败：' + ((e as Error).message || '未知错误'), 'err', 12000);
    } finally {
      setSceneSheeting(false);
    }
  }, [settings.scenes, saveSettings, reloadRefLib, say]);

'''

SCENE_CARD = r'''
      {/* ── 场景设定 ── */}
      <SectionCard
        title="场景设定"
        hint="写清环境，出图场景一致性会好很多"
        actions={
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Button
              size="small"
              theme="solid"
              type="primary"
              loading={sceneSheeting}
              disabled={extracting || sheeting || busy}
              onClick={() => void handleGenerateScenes()}
            >
              生成场景图
            </Button>
          </div>
        }
      >
        <Field
          label="场景设定（可留空）"
          tip="每行一个场景，格式「场景名：环境描述」。点「生成场景图」会出环境参考图并落到本剧 refs/scene/，供分镜卡当场景参考。"
        >
          <TextArea
            value={String(settings.scenes ?? '')}
            onChange={(v) => setSetting('scenes', v)}
            autosize={{ minRows: 4, maxRows: 12 }}
            placeholder={'沈府后巷小门：雨夜青石巷，旧花轿停在掉漆小门前，红灯笼，轿顶漏水\n沈府破败小院：墙塌一角用破缸堵着，窗纸透黄灯，雨水从豁口打进空院'}
          />
        </Field>
      </SectionCard>

'''


def patch_page():
    path = os.path.join(ROOT, "pages", "ScriptSetupPage.tsx")
    s = open(path, encoding="utf-8").read()
    if "handleGenerateScenes" in s and "生成场景图" in s:
        print("ScriptSetupPage already patched")
        return
    backup(path)

    # 1) state: setSheeting twin
    if "sceneSheeting" not in s:
        if "const [sheeting, setSheeting] = useState(false);" not in s:
            # try alternate
            if "setSheeting" not in s:
                raise SystemExit("sheeting state not found")
        s = s.replace(
            "const [sheeting, setSheeting] = useState(false);",
            "const [sheeting, setSheeting] = useState(false);\n"
            "  const [sceneSheeting, setSceneSheeting] = useState(false);",
            1,
        )

    # 2) handler after handleGenerateSheets block
    if "handleGenerateScenes" not in s:
        needle = "  }, [settings.characters, saveSettings, reloadRefLib, say]);"
        idx = s.find(needle)
        if idx < 0:
            raise SystemExit("handleGenerateSheets deps anchor missing")
        end = idx + len(needle)
        s = s[:end] + "\n" + PAGE_HANDLER + s[end:]

    # 3) disable char button while sceneSheeting
    s = s.replace(
        "disabled={extracting || busy}\n              onClick={() => void handleGenerateSheets()}",
        "disabled={extracting || busy || sceneSheeting}\n              onClick={() => void handleGenerateSheets()}",
        1,
    )
    s = s.replace(
        "disabled={sheeting}\n              onClick={handleExtract}",
        "disabled={sheeting || sceneSheeting}\n              onClick={handleExtract}",
        1,
    )

    # 4) insert scene card after character SectionCard closing
    if "生成场景图" not in s:
        # Find the character SectionCard end: after its closing </SectionCard> that follows characters TextArea
        marker = "placeholder={'沈知微：冲喜的新娘，抱着小包袱，双手冻得通红\\n青禾：贴身丫鬟，替她拂去肩上的雪'}"
        i = s.find(marker)
        if i < 0:
            # softer
            i = s.find("settings.characters")
        if i < 0:
            raise SystemExit("characters textarea not found")
        # next </SectionCard>
        j = s.find("</SectionCard>", i)
        if j < 0:
            raise SystemExit("SectionCard close not found")
        j = j + len("</SectionCard>")
        s = s[:j] + "\n" + SCENE_CARD + s[j:]

    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print("OK ScriptSetupPage.tsx")


def main():
    if not os.path.isdir(ROOT):
        raise SystemExit("desktop-ui src missing: " + ROOT)
    patch_fields()
    patch_api()
    patch_page()
    print("UI_PATCH_DONE")


if __name__ == "__main__":
    main()
