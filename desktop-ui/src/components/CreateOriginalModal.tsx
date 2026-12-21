/* ══════════════════════════════════════════════════════════════════
   「开始原创」创建框 —— 对齐截图：字幕/文案投放、清除标点、自动分镜、
   项目名、保存路径、立即创建。走既有 upload / settings / zone1 / pickDir。
   剧本读入与「剧本与设定」共用 scriptIngest（同一扩展名 + /api/upload）。
   不做剪映 / Discord；.srt 在前端解析成台词文本后写入 script。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Input, Modal, Select, Switch, Toast, Typography } from '@douyinfe/semi-ui';
import { IconFolderOpen, IconTick } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';
import { useRunner } from '../hooks/useRunner';
import { genreSettingPatch, SIZE_OPTIONS } from '../store/fields';
import {
  SCRIPT_FILE_ACCEPT,
  extOf,
  ingestScriptFiles,
  isAcceptedScriptExt,
  scriptLinesToShots,
  stripPunctuation,
} from '../scriptIngest';
import { prepareAssetsAfterScript } from '../prepareAssets';
import { ScriptSummaryModal } from './ScriptSummaryModal';
import { sizeToImgAspect, PIPELINE_BANNER } from '../pipelineFlow';
import { dispatchOpenSettings } from '../hotkeys';
import { setSbChrome, setAwaitShotPromptPreview } from '../layout/pages';

const { Text } = Typography;

function defaultProjectName(d = new Date()): string {
  return `${d.getMonth() + 1}月${d.getDate()}日${d.getHours()}时${d.getMinutes()}分`;
}

export function CreateOriginalModal({
  visible,
  onClose,
}: {
  visible: boolean;
  onClose: () => void;
}) {
  const {
    boot, settings, setSetting, patchSettings, saveSettings, say, busy,
    replaceShots, reloadShots, collect, reloadRefLib,
  } = useApp();
  const { run } = useRunner();

  const [hot, setHot] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [clearPunct, setClearPunct] = useState(true);
  const [autoStoryboard, setAutoStoryboard] = useState(true);
  const [autoAssets, setAutoAssets] = useState(true);
  const [projectName, setProjectName] = useState(defaultProjectName);
  const [savePath, setSavePath] = useState('');
  const [genre, setGenre] = useState('');
  const [stylePack, setStylePack] = useState('');
  const [size, setSize] = useState('竖屏 1080x1920');
  const [picking, setPicking] = useState(false);
  const [creating, setCreating] = useState(false);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const [pendingScript, setPendingScript] = useState('');
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!visible) return;
    setFiles([]);
    setClearPunct(true);
    setAutoStoryboard(true);
    setAutoAssets(true);
    setProjectName(defaultProjectName());
    setSavePath(String(settings.root ?? '').trim());
    setGenre(String(settings.genre ?? '').trim());
    setStylePack(String(settings.style_pack ?? '').trim());
    setSize(String(settings.size ?? '').trim() || '竖屏 1080x1920');
    setHot(false);
    setCreating(false);
    setSummaryOpen(false);
    setPendingScript('');
  }, [visible, settings.root]);

  const fileLabel = useMemo(() => {
    if (!files.length) return '';
    return files.map((f) => f.name).join('、');
  }, [files]);

  const addFiles = useCallback((list: FileList | File[] | null) => {
    if (!list || !list.length) return;
    const next: File[] = [];
    const rejected: string[] = [];
    Array.from(list).forEach((f) => {
      const ext = extOf(f.name);
      if (isAcceptedScriptExt(ext)) next.push(f);
      else rejected.push(f.name || ext || '无扩展名');
    });
    if (rejected.length) {
      say(`已忽略不支持的文件：${rejected.join('、')}（认 .srt / .txt / .md / .docx / .pdf）`, 'warn', 6000);
    }
    if (!next.length) return;
    setFiles((prev) => {
      const map = new Map<string, File>();
      [...prev, ...next].forEach((f) => map.set(`${f.name}::${f.size}`, f));
      return Array.from(map.values());
    });
  }, [say]);

  const browsePath = useCallback(async () => {
    setPicking(true);
    try {
      const r = await api.pickDir(savePath || String(settings.root ?? ''));
      const path = (r.path || '').trim();
      if (path) setSavePath(path);
      else if (r.ok === false) say('未选择路径', 'info', 2500);
    } catch (e) {
      say('打开文件夹失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
    } finally {
      setPicking(false);
    }
  }, [savePath, settings.root, say]);

  /** 读入所选文件 → 合并为剧本纯文本（与剧本与设定同一 ingest） */
  const buildScript = useCallback(async (): Promise<string> => {
    if (!files.length) return '';
    const { text } = await ingestScriptFiles(files, {
      onWarn: (msg) => say(msg, 'warn', 5000),
    });
    return text;
  }, [files, say]);

  const hasFiles = files.length > 0;
  const pathOk = !!savePath.trim();
  const canCreate = hasFiles && pathOk && !creating;
  const gateHint = !hasFiles
    ? '请先上传剧本（srt / txt / md / docx / pdf），否则无法创建'
    : !pathOk
      ? '请先选择保存路径（可建在桌面任意空目录）'
      : busy
        ? '当前有任务在跑（出图/出视频/合成）。可稍候再创建，或点按钮查看提示'
        : '';

  const doCreateAfterConfirm = useCallback(async (confirmed: {
    title: string; summary: string; draft?: { estShots?: number };
  }) => {
    if (creating || busy) {
      say('请稍候，已有任务在进行', 'warn');
      return;
    }
    const script0 = pendingScript.trim();
    if (!script0) {
      Toast.warning({ content: '剧本内容为空', duration: 4 });
      return;
    }
    let script = script0;
    if (clearPunct) script = stripPunctuation(script);

    const name = (confirmed.title || projectName).trim() || defaultProjectName();
    const path = savePath.trim();
    if (!path) {
      Toast.warning({ content: '请先选择保存路径', duration: 3 });
      say('请先选择保存路径', 'warn');
      return;
    }

    setCreating(true);
    setSummaryOpen(false);
    try {
      const genres = boot?.presets?.genres || [];
      const genrePatch = genreSettingPatch(
        genre.trim(),
        genres,
        String(settings.custom_genre ?? ''),
      );
      const packVal = stylePack.trim();
      const sizeVal = size.trim() || '竖屏 1080x1920';
      const aspectVal = sizeToImgAspect(sizeVal);
      const summaryText = (confirmed.summary || '').trim();
      const rawEst = Number(confirmed.draft?.estShots);
      const estShots = Number.isFinite(rawEst) && rawEst > 0 ? Math.max(4, Math.min(120, Math.round(rawEst))) : 0;


      patchSettings({
        drama_name: name,
        root: path,
        script,
        script_summary: summaryText,
        size: sizeVal,
        ...(aspectVal ? { img_aspect: aspectVal } : {}),
        ...(genrePatch || {}),
        ...(packVal ? { style_pack: packVal } : {}),
        ...(estShots ? { shots: estShots } : {}),
      });
      await new Promise((r) => setTimeout(r, 0));
      try {
        setSetting('drama_name', name);
        setSetting('root', path);
        setSetting('script', script);
        setSetting('script_summary', summaryText);
        if (genrePatch) {
          setSetting('genre', genrePatch.genre);
          setSetting('custom_genre', genrePatch.custom_genre);
        }
        if (packVal) setSetting('style_pack', packVal);
        setSetting('size', sizeVal);
        if (aspectVal) setSetting('img_aspect', aspectVal);
        if (estShots) setSetting('shots', estShots);
        await saveSettings();
      } catch (e) {
        say('保存设定失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
        return;
      }

      const rows = scriptLinesToShots(script, autoStoryboard, estShots ? { targetShots: estShots } : undefined);
      if (!rows.length) {
        Toast.warning({ content: '未能从剧本生成分镜', duration: 4 });
        say('未能从剧本生成分镜', 'warn');
        return;
      }
      try {
        await api.saveShots({
          params: { ...collect(), drama_name: name, root: path, script },
          shots: rows,
        });
        replaceShots(rows as never);
        await reloadShots({ silent: true, force: true });
      } catch (e) {
        say('写入分镜表失败：' + ((e as Error).message || '未知错误'), 'err', 9000);
        return;
      }

      onClose();
      // 小云雀：摘要后先全局资产（定妆/无人场景），再进分镜出图
      setSbChrome('maker');
      dispatchOpenSettings({ tab: 'script' });
      say(
        autoAssets
          ? '已创建项目。请先确认「全局角色定妆 / 无人场景图」，资产齐后再去分镜出图。'
          : '已创建项目。可在「剧本与设定」补角色/场景，或直接去分镜精修。',
        'ok',
        9000,
      );

      if (autoStoryboard) {
        setAwaitShotPromptPreview(true);
        const ok = await run(
          { mode: 'stage', stage: 'zone1' },
          { costShots: 0 },
        );
        if (ok) {
          say(`已创建 ${rows.length} 镜并启动拆镜；完成后请预览画面提示词，认可再导入分镜台`, 'ok', 8000);
        } else {
          setAwaitShotPromptPreview(false);
          say(`已创建 ${rows.length} 镜（字幕/文案拆镜已就绪；可稍后点「剧本 → 分镜表」细化后再预览）`, 'ok', 7000);
        }
      } else {
        say(`已创建 ${rows.length} 镜（未开启自动分镜细化）。可在设定页点「预览分镜提示词」补画面描述后导入分镜台。`, 'ok', 7000);
      }

      if (autoAssets) {
        void prepareAssetsAfterScript({
          script,
          drama_name: name,
          genre: genrePatch?.genre || String(settings.genre ?? ''),
          custom_genre: genrePatch?.custom_genre || String(settings.custom_genre ?? ''),
          generateImages: true,
          say,
          setSetting,
          saveSettings,
          reloadRefLib,
        });
      }
    } catch (e) {
      say('创建失败：' + ((e as Error).message || '未知错误'), 'err', 9000);
    } finally {
      setCreating(false);
      setPendingScript('');
    }
  }, [
    creating, busy, pendingScript, clearPunct, projectName, savePath, genre, stylePack, size,
    patchSettings, setSetting, saveSettings, onClose, autoStoryboard, autoAssets, run, say,
    collect, replaceShots, reloadShots, boot, settings.custom_genre, settings.genre, reloadRefLib,
  ]);

  /** 先读入剧本 → 弹出确认摘要，确认后再真正创建 */
  const handleCreate = useCallback(async () => {
    if (creating || busy) {
      say('请稍候，已有任务在进行', 'warn');
      return;
    }
    if (!files.length) {
      Toast.warning({ content: '请先上传剧本，没有剧本无法创建', duration: 4 });
      say('请先上传剧本', 'warn', 5000);
      return;
    }
    const path = savePath.trim();
    if (!path) {
      Toast.warning({ content: '请先选择保存路径', duration: 3 });
      say('请先选择保存路径', 'warn');
      return;
    }
    setCreating(true);
    try {
      let script = await buildScript();
      if (!script.trim()) {
        Toast.warning({ content: '剧本内容为空，请检查上传的文件', duration: 4 });
        say('剧本内容为空，无法创建', 'warn', 5000);
        return;
      }
      setPendingScript(script);
      setSummaryOpen(true);
    } catch (e) {
      say('读取剧本失败：' + ((e as Error).message || '未知错误'), 'err', 9000);
    } finally {
      setCreating(false);
    }
  }, [creating, busy, files.length, savePath, buildScript, say]);

  const stylePackOpts = (boot?.presets?.style_packs || boot?.style_packs || []) as string[];

  return (
    <Modal
      title="开始原创"
      visible={visible}
      onCancel={onClose}
      footer={null}
      width={580}
      centered
      className="drama-orig-modal"
      maskClosable={!creating}
      closable={!creating}
    >
      <div className="drama-orig">
      <div className="drama-orig-body">
        <div
          className={`drama-orig-drop${hot ? ' is-hot' : ''}`}
          onClick={() => fileRef.current?.click()}
          onDragEnter={(e) => { e.preventDefault(); setHot(true); }}
          onDragOver={(e) => { e.preventDefault(); setHot(true); }}
          onDragLeave={(e) => { e.preventDefault(); setHot(false); }}
          onDrop={(e) => {
            e.preventDefault();
            setHot(false);
            addFiles(e.dataTransfer.files);
          }}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              fileRef.current?.click();
            }
          }}
        >
          <div className="drama-orig-drop-hint">
            支持 <b>srt / txt / md / docx / pdf</b>，与「剧本与设定」同一导入管道；可多选
          </div>
          <div className="drama-orig-drop-link">点击或拖入剧本文件</div>
          {fileLabel ? (
            <Text type="tertiary" size="small" className="drama-orig-files">
              已选：{fileLabel}
            </Text>
          ) : null}
        </div>
        <input
          ref={fileRef}
          type="file"
          hidden
          multiple
          accept={SCRIPT_FILE_ACCEPT}
          onChange={(e) => {
            addFiles(e.target.files);
            e.target.value = '';
          }}
        />

        <div className="drama-orig-row">
          <span className="drama-orig-label">清除标点</span>
          <div className="drama-orig-toggle">
            <span className={!clearPunct ? 'is-on' : ''}>否</span>
            <Switch
              checked={clearPunct}
              onChange={(v) => setClearPunct(Boolean(v))}
              aria-label="清除标点"
            />
            <span className={clearPunct ? 'is-on' : ''}>是</span>
          </div>
        </div>

        <div className="drama-orig-row">
          <span className="drama-orig-label">自动分镜</span>
          <div className="drama-orig-toggle">
            <span className={!autoStoryboard ? 'is-on' : ''}>否</span>
            <Switch
              checked={autoStoryboard}
              onChange={(v) => setAutoStoryboard(Boolean(v))}
              aria-label="自动分镜"
            />
            <span className={autoStoryboard ? 'is-on' : ''}>是</span>
          </div>
        </div>

        <div className="drama-orig-row">
          <span className="drama-orig-label">定妆+场景图</span>
          <div className="drama-orig-toggle">
            <span className={!autoAssets ? 'is-on' : ''}>否</span>
            <Switch
              checked={autoAssets}
              onChange={(v) => setAutoAssets(Boolean(v))}
              aria-label="定妆与无人场景图"
            />
            <span className={autoAssets ? 'is-on' : ''}>是</span>
          </div>
        </div>
        <Text type="tertiary" size="small" style={{ display: 'block', marginTop: -6, marginBottom: 8 }}>
          开：提取角色/场景并出定妆照与无人场景图（与题材无关；画面风格见下方风格包）
        </Text>

        <div className="drama-orig-field">
          <span className="drama-orig-label">项目名称（写入剧名）</span>
          <Input
            value={projectName}
            onChange={setProjectName}
            placeholder={defaultProjectName()}
          />
          <Text type="tertiary" size="small">创建后可在「系统设置 → 剧本与设定」改剧名 / 题材</Text>
        </div>

        <div className="drama-orig-field">
          <span className="drama-orig-label">题材（故事类型，可选）</span>
          <Select
            value={genre || undefined}
            onChange={(v) => setGenre(String(v ?? ''))}
            placeholder="留空＝按剧本自动判断"
            style={{ width: '100%' }}
            optionList={(boot?.presets?.genres || []).map((g) => ({ label: g, value: g }))}
            filter
            showClear
            allowCreate
          />
          <Text type="tertiary" size="small">
            留空＝按剧本自动判断（古装 / 现代）。题材只影响拆镜文案气质和定妆造型，不是画面风格
          </Text>
        </div>

        <div className="drama-orig-field">
          <span className="drama-orig-label">画面风格（漫剧风格包，可选）</span>
          <Select
            value={stylePack || undefined}
            onChange={(v) => setStylePack(String(v ?? ''))}
            placeholder="选视觉风格包，不是题材"
            style={{ width: '100%' }}
            optionList={stylePackOpts.map((g) => ({ label: g, value: g }))}
            filter
            showClear
          />
          <Text type="tertiary" size="small">与「题材」分开：风格包装 ckpt/LoRA；题材只进拆镜文案气质</Text>
        </div>

        <div className="drama-orig-field">
          <span className="drama-orig-label">成片比例（开始前必选）</span>
          <Select
            value={size || undefined}
            onChange={(v) => setSize(String(v ?? '') || '竖屏 1080x1920')}
            placeholder="竖屏 / 横屏 / 方屏"
            style={{ width: '100%' }}
            optionList={SIZE_OPTIONS.map((s) => ({ label: s, value: s }))}
          />
          <Text type="tertiary" size="small">
            对齐小云雀「项目设置」：比例写入成片尺寸；竖屏会顺带设出图 9:16
          </Text>
        </div>

        <Text type="tertiary" size="small" style={{ display: 'block', marginBottom: 10 }}>
          {PIPELINE_BANNER}
        </Text>

        <div className="drama-orig-field">
          <span className="drama-orig-label">保存路径</span>
          <div className="drama-orig-path">
            <Input
              value={savePath}
              onChange={setSavePath}
              placeholder="选择项目保存目录"
              style={{ flex: 1 }}
            />
            <Button
              icon={<IconFolderOpen />}
              onClick={() => void browsePath()}
              loading={picking}
              aria-label="浏览保存路径"
            />
          </div>
        </div>

      </div>{/* /.drama-orig-body */}
        <div className="drama-orig-footer" role="group" aria-label="创建操作">
          {gateHint ? (
            <Text type="tertiary" size="small" className="drama-orig-gate-hint">
              {gateHint}
            </Text>
          ) : null}
          <Button
            theme="solid"
            type="primary"
            icon={<IconTick />}
            className="drama-orig-create"
            loading={creating}
            disabled={!canCreate}
            onClick={() => void handleCreate()}
          >
            立即创建
          </Button>
        </div>
      </div>
      <ScriptSummaryModal
        visible={summaryOpen}
        script={pendingScript}
        titleHint={projectName}
        confirmText="确认摘要并创建"
        onCancel={() => { setSummaryOpen(false); setPendingScript(''); }}
        onConfirm={(c) => { void doCreateAfterConfirm(c); }}
      />
    </Modal>
  );
}
