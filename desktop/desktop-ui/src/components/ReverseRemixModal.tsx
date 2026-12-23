/* ══════════════════════════════════════════════════════════════════
   「反推二创」创建框 —— 对齐截图：mp4 投放、字幕来源、项目名、保存路径、
   反推模式、开始反推。校验通过后诚实 Toast/stub，不伪造反推后端。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Input, Modal, Select, Toast, Typography } from '@douyinfe/semi-ui';
import { IconFolderOpen, IconPlay, IconVideo } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';

const { Text } = Typography;

const SUB_SOURCES = [
  { value: 'plugin', label: '系统插件提取' },
  { value: 'embedded', label: '视频内嵌字幕' },
  { value: 'upload', label: '手动上传字幕' },
] as const;

const REVERSE_MODES = [
  { value: 'fast', label: '极速反推' },
  { value: 'standard', label: '标准反推' },
  { value: 'detail', label: '精细反推' },
] as const;

function defaultProjectName(d = new Date()): string {
  return `${d.getMonth() + 1}月${d.getDate()}日${d.getHours()}时${d.getMinutes()}分`;
}

function extOf(name: string): string {
  const m = String(name || '').match(/\.[^.]+$/);
  return (m ? m[0] : '').toLowerCase();
}

export function ReverseRemixModal({
  visible,
  onClose,
}: {
  visible: boolean;
  onClose: () => void;
}) {
  const { settings, say } = useApp();
  const [hot, setHot] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [subSource, setSubSource] = useState<string>('plugin');
  const [mode, setMode] = useState<string>('fast');
  const [projectName, setProjectName] = useState(defaultProjectName);
  const [savePath, setSavePath] = useState('');
  const [picking, setPicking] = useState(false);
  const [starting, setStarting] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!visible) return;
    setFile(null);
    setSubSource('plugin');
    setMode('fast');
    setProjectName(defaultProjectName());
    setSavePath(String(settings.root ?? '').trim());
    setHot(false);
    setStarting(false);
  }, [visible, settings.root]);

  const fileLabel = useMemo(() => (file ? file.name : ''), [file]);

  const addFile = useCallback((list: FileList | File[] | null) => {
    if (!list || !list.length) return;
    const f = Array.from(list)[0];
    const ext = extOf(f.name);
    if (ext !== '.mp4') {
      Toast.warning({ content: '仅支持 .mp4 格式视频文件', duration: 3 });
      say('仅支持 .mp4 格式视频文件', 'warn', 4000);
      return;
    }
    setFile(f);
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

  const handleStart = useCallback(() => {
    if (starting) return;
    if (!file) {
      Toast.warning({ content: '请先选择原视频（.mp4）', duration: 3 });
      return;
    }
    if (extOf(file.name) !== '.mp4') {
      Toast.warning({ content: '仅支持 .mp4 格式视频文件', duration: 3 });
      return;
    }
    const name = projectName.trim() || defaultProjectName();
    const path = savePath.trim();
    if (!path) {
      Toast.warning({ content: '请先选择保存路径', duration: 3 });
      return;
    }
    const subLabel = SUB_SOURCES.find((x) => x.value === subSource)?.label || subSource;
    const modeLabel = REVERSE_MODES.find((x) => x.value === mode)?.label || mode;
    setStarting(true);
    try {
      // 诚实 stub：无独立反推管线，不伪造进度/结果
      Toast.info({
        content: `「反推二创」校验通过：${file.name} · ${subLabel} · ${modeLabel} · ${name}。暂无独立反推后端，未发起伪造任务。`,
        duration: 5,
      });
      say(`反推二创已校验（未接后端）：${file.name} → ${path}`, 'info', 6000);
      onClose();
    } finally {
      setStarting(false);
    }
  }, [starting, file, projectName, savePath, subSource, mode, say, onClose]);

  return (
    <Modal
      title="反推二创"
      visible={visible}
      onCancel={onClose}
      footer={null}
      width={520}
      centered
      className="drama-orig-modal drama-reverse-modal"
      maskClosable={!starting}
      closable={!starting}
    >
      <div className="drama-orig drama-reverse">
        <div className="drama-orig-field">
          <span className="drama-orig-label">文件选择</span>
          <div
            className={`drama-orig-drop drama-reverse-drop${hot ? ' is-hot' : ''}`}
            onClick={() => fileRef.current?.click()}
            onDragEnter={(e) => { e.preventDefault(); setHot(true); }}
            onDragOver={(e) => { e.preventDefault(); setHot(true); }}
            onDragLeave={(e) => { e.preventDefault(); setHot(false); }}
            onDrop={(e) => {
              e.preventDefault();
              setHot(false);
              addFile(e.dataTransfer.files);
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
            <div className="drama-reverse-drop-ico" aria-hidden="true">
              <IconVideo size="extra-large" style={{ color: 'var(--semi-color-primary)' }} />
            </div>
            <div className="drama-orig-drop-link">点击或拖入原视频文件</div>
            <Text type="tertiary" size="small" style={{ display: 'block', marginTop: 8 }}>
              仅支持.mp4格式视频文件
            </Text>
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
            accept=".mp4,video/mp4"
            onChange={(e) => {
              addFile(e.target.files);
              e.target.value = '';
            }}
          />
        </div>

        <div className="drama-orig-field drama-reverse-inline">
          <span className="drama-orig-label">字幕来源</span>
          <Select
            value={subSource}
            onChange={(v) => setSubSource(String(v))}
            optionList={SUB_SOURCES.map((x) => ({ value: x.value, label: x.label }))}
            style={{ width: '100%' }}
          />
        </div>

        <div className="drama-orig-field drama-reverse-inline">
          <span className="drama-orig-label">项目名称</span>
          <Input value={projectName} onChange={setProjectName} placeholder={defaultProjectName()} />
        </div>

        <div className="drama-orig-field drama-reverse-inline">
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

        <div className="drama-orig-field drama-reverse-inline">
          <span className="drama-orig-label">反推模式</span>
          <Select
            value={mode}
            onChange={(v) => setMode(String(v))}
            optionList={REVERSE_MODES.map((x) => ({ value: x.value, label: x.label }))}
            style={{ width: '100%' }}
          />
        </div>

        <div className="drama-orig-footer drama-reverse-footer">
          <Button
            theme="solid"
            type="primary"
            icon={<IconPlay />}
            className="drama-orig-create"
            loading={starting}
            onClick={handleStart}
          >
            开始反推
          </Button>
        </div>
      </div>
    </Modal>
  );
}
