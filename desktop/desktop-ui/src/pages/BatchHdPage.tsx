/* ══════════════════════════════════════════════════════════════════
   批量超清 —— 创客式多图上传 / 保存路径 / 倍率与并行 / 状态表
   后端暂无独立超清 API（ShotCard「超清」亦为暂未接入），本页可完整操作；
   「开始高清」在无 API 时走诚实 stub（状态标注暂未接入），有接口后可接。
   不做仙宫云开机、不改工作流 JSON、不触碰密钥。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useMemo, useRef, useState, type ChangeEvent, type DragEvent } from 'react';
import { Button, Input, Select, Table, Typography, Toast } from '@douyinfe/semi-ui';
import { IconFolderOpen, IconDelete, IconPlay, IconPlus, IconUpload } from '@douyinfe/semi-icons';
import * as api from '../api';
import { useApp } from '../store/AppContext';

const { Text } = Typography;

type HdRow = {
  key: string;
  name: string;
  /** object URL for preview (optional) */
  preview?: string;
  outPath: string;
  status: '待处理' | '处理中' | '完成' | '失败' | '暂未接入';
};

const SCALE_OPTS = [
  { value: '2', label: '2倍高清' },
  { value: '4', label: '4倍高清' },
];
const PARALLEL_OPTS = [
  { value: '1', label: '并行1任务' },
  { value: '2', label: '并行2任务' },
  { value: '4', label: '并行4任务' },
];

let _seq = 0;
function nextKey() {
  _seq += 1;
  return `hd-${Date.now()}-${_seq}`;
}

export function BatchHdPage() {
  const { settings, say } = useApp();
  const fileRef = useRef<HTMLInputElement>(null);
  const [rows, setRows] = useState<HdRow[]>([]);
  const [savePath, setSavePath] = useState(() => String(settings.root ?? '').trim());
  const [scale, setScale] = useState('2');
  const [parallel, setParallel] = useState('2');
  const [picking, setPicking] = useState(false);
  const [running, setRunning] = useState(false);
  const [dragOver, setDragOver] = useState(false);

  const addFiles = useCallback((files: FileList | File[]) => {
    const list = Array.from(files).filter((f) => /^image\//i.test(f.type) || /\.(png|jpe?g|webp|bmp|gif)$/i.test(f.name));
    if (!list.length) {
      Toast.info('请选择图片文件');
      return;
    }
    setRows((prev) => {
      const next = [...prev];
      for (const f of list) {
        const preview = URL.createObjectURL(f);
        next.push({
          key: nextKey(),
          name: f.name,
          preview,
          outPath: savePath ? `${savePath.replace(/[\\/]+$/, '')}\\${f.name.replace(/(\.[^.]+)?$/, '_hd$1')}` : '',
          status: '待处理',
        });
      }
      return next;
    });
  }, [savePath]);

  const onPickFiles = (e: ChangeEvent<HTMLInputElement>) => {
    if (e.target.files?.length) addFiles(e.target.files);
    e.target.value = '';
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files?.length) addFiles(e.dataTransfer.files);
  };

  const pickSave = useCallback(async () => {
    setPicking(true);
    try {
      const r = await api.pickDir(savePath || String(settings.root ?? ''));
      const path = String(r.path || '').trim();
      if (path) {
        setSavePath(path);
        setRows((prev) => prev.map((row) => ({
          ...row,
          outPath: `${path.replace(/[\\/]+$/, '')}\\${row.name.replace(/(\.[^.]+)?$/, '_hd$1')}`,
          status: row.status === '完成' ? row.status : '待处理',
        })));
      } else if (r.ok === false) {
        say('未选择路径', 'info', 2500);
      }
    } catch (err) {
      say('选择目录失败：' + (err as Error).message, 'err', 8000);
    } finally {
      setPicking(false);
    }
  }, [savePath, settings.root, say]);

  const clearList = () => {
    setRows((prev) => {
      prev.forEach((r) => { if (r.preview) URL.revokeObjectURL(r.preview); });
      return [];
    });
  };

  const startHd = useCallback(async () => {
    if (!rows.length) {
      Toast.info('尚未选择任何需要高清的图片');
      return;
    }
    if (!savePath.trim()) {
      Toast.warning('请先选择高清图片保存路径');
      return;
    }
    setRunning(true);
    /* 诚实 stub：产品内暂无 /api/upscale；与 ShotCard「超清放大暂未接入」一致 */
    setRows((prev) => prev.map((r) => ({ ...r, status: '暂未接入', outPath: r.outPath || `${savePath}\\${r.name}` })));
    say(`批量超清暂未接入后端（已选 ${rows.length} 张 · ${scale}x · 并行${parallel}）。保存路径已记录。`, 'info', 6000);
    Toast.info('超清放大暂未接入后端 API');
    setRunning(false);
  }, [rows, savePath, scale, parallel, say]);

  const columns = useMemo(() => [
    { title: '序号', dataIndex: 'idx', width: 72, render: (_: unknown, __: HdRow, i: number) => i + 1 },
    { title: '图片名', dataIndex: 'name', render: (v: string) => <Text ellipsis={{ showTooltip: true }}>{v}</Text> },
    { title: '高清路径', dataIndex: 'outPath', render: (v: string) => <Text type="tertiary" size="small" ellipsis={{ showTooltip: true }}>{v || '—'}</Text> },
    { title: '状态', dataIndex: 'status', width: 110 },
  ], []);

  const tableData = rows.map((r) => ({ ...r }));

  return (
    <div className="drama-batch-hd">
      <div
        className={`drama-batch-hd-drop${dragOver ? ' is-over' : ''}`}
        onClick={() => fileRef.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') fileRef.current?.click(); }}
      >
        <IconUpload size="extra-large" style={{ color: 'var(--semi-color-primary)' }} />
        <div className="drama-batch-hd-drop-title">点击或拖入需要高清放大的图片，支持选择多张图片</div>
        <Text type="tertiary" size="small">PNG / JPG / WEBP 等常见格式</Text>
        <input ref={fileRef} type="file" accept="image/*" multiple hidden onChange={onPickFiles} />
      </div>

      <div className="drama-batch-hd-bar">
        <div className="drama-batch-hd-path">
          <span className="drama-batch-hd-label">高清图片保存路径</span>
          <Input
            value={savePath}
            onChange={(v) => setSavePath(String(v))}
            placeholder="选择或粘贴保存目录"
            style={{ flex: 1, minWidth: 180 }}
            suffix={
              <Button
                theme="borderless"
                type="tertiary"
                icon={<IconFolderOpen />}
                loading={picking}
                onClick={(e) => { e.stopPropagation(); void pickSave(); }}
              />
            }
          />
        </div>
        <Select value={scale} optionList={SCALE_OPTS} onChange={(v) => setScale(String(v))} style={{ width: 120 }} />
        <Select value={parallel} optionList={PARALLEL_OPTS} onChange={(v) => setParallel(String(v))} style={{ width: 130 }} />
        <Button type="danger" theme="light" icon={<IconDelete />} onClick={clearList} disabled={!rows.length || running}>
          清空列表
        </Button>
        <Button type="primary" theme="solid" icon={<IconPlay />} loading={running} onClick={() => void startHd()}>
          开始高清
        </Button>
      </div>

      <div className="drama-batch-hd-table">
        <Table
          columns={columns}
          dataSource={tableData}
          pagination={false}
          empty={
            <div className="drama-batch-hd-empty">
              <IconPlus size="large" style={{ opacity: 0.35 }} />
              <div>尚未选择任何需要高清的图片</div>
            </div>
          }
          size="small"
        />
      </div>
    </div>
  );
}
