/* ══════════════════════════════════════════════════════════════════
   设置「保存」按钮
   ⭐ 为什么需要：设置是 600ms 防抖自动保存的，但用户**看不到任何反馈** ——
      填完 Key 会怀疑「到底存了没有」，尤其填完就切页 / 关窗口时。
      给一个显式按钮，把「保存」变成可确认的动作。
   ⚠️ 这不是把自动保存换掉：自动保存仍在，这个按钮只是「立刻落盘 + 给反馈」。
      两者共用同一份 collectFrom 规则，不会出现两套口径。

   ⚠️⚠️ 状态判定为什么不用「界面值 vs 后端值」：
      自动保存会在 600ms 后把后端值刷成界面值，于是「未保存」永远为 false，
      按钮刚点亮就被熄灭（实测如此）。这里改为**记录上次手动保存的指纹**，
      只在「值变了且还没手动保存过」时点亮 —— 与自动保存互不干扰。
   ══════════════════════════════════════════════════════════════════ */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Button, Typography } from '@douyinfe/semi-ui';
import { IconSave } from '@douyinfe/semi-icons';
import { useApp } from '../store/AppContext';

const { Text } = Typography;

interface Props {
  /** 参与「是否改过」判断的字段。 */
  fields: readonly string[];
  /** 保存成功后的提示文案 */
  hint?: string;
  /** ⭐ 内联模式：放在别人（如测试按钮）那一行里，去掉自带的上边距。
   *  单独一行时保持默认（有 marginTop），避免和上面的控件贴太紧。 */
  inline?: boolean;
  /** 是否显示右侧的说明文字。内联时通常关掉，免得挤掉整行。 */
  showHint?: boolean;
  /** 保存状态变化时回调（父级可据此显示「未保存」角标）。
   *  ⚠️ 自动保存也会把值落盘，所以这里报告的是「**手动**保存后
   *     界面值是否又变了」，不能等同于「后端有没有存」。 */
  onChange?: (state: { changed: boolean; saved: boolean }) => void;
}

/** 取一组字段的指纹。导出供单测使用（纯函数，无副作用）。 */
export function fingerprint(settings: Record<string, unknown>, fields: readonly string[]): string {
  return JSON.stringify(fields.map((k) => settings[k] ?? null));
}

export function SaveSettingsButton({
  fields, hint = '已保存到本机设置', inline = false, showHint = true, onChange,
}: Props) {
  const { settings, saveSettings, say } = useApp();
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const [changed, setChanged] = useState(false);

  /* 上次「手动保存」那一刻的指纹。
     ⚠️ 初始值取首屏值：刚进页面不该显示「有改动」。 */
  const savedFpRef = useRef<string | null>(null);

  useEffect(() => {
    const fp = fingerprint(settings, fields);
    if (savedFpRef.current === null) {
      // 首屏第一次拿到设置：记为基线，不点亮
      savedFpRef.current = fp;
      return;
    }
    setChanged(fp !== savedFpRef.current);
  }, [settings, fields]);

  const onSave = useCallback(async () => {
    setSaving(true);
    try {
      // 先固定「本次提交的内容」：await 期间用户可能继续改，
      // 那属于**新的**未保存改动，不能被这次保存顺手清掉。
      const fpAtClick = fingerprint(settings, fields);
      await saveSettings();
      savedFpRef.current = fpAtClick;
      setChanged(fingerprint(settings, fields) !== fpAtClick);
      setSavedAt(Date.now());
      say(hint, 'ok', 3000);
    } catch (e) {
      say('保存失败：' + ((e as Error).message || '未知错误'), 'err', 8000);
    } finally {
      setSaving(false);
    }
  }, [settings, fields, saveSettings, say, hint]);

  /* 把状态抛给父级（角标用）。放在 effect 里而不是渲染中，避免父级 setState 报错。 */
  useEffect(() => {
    onChange?.({ changed, saved: savedAt !== null });
  }, [changed, savedAt, onChange]);

  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
      marginTop: inline ? 0 : 12,
    }}>
      <Button
        size={inline ? 'small' : 'default'}
        icon={<IconSave />}
        loading={saving}
        onClick={() => void onSave()}
        theme={changed ? 'solid' : 'light'}
        type={changed ? 'primary' : 'tertiary'}
      >
        {changed ? '保存 ●' : '保存'}
      </Button>
      {showHint && (
        <Text type="tertiary" size="small">
          {saving
            ? '保存中…'
            : savedAt
              ? `已保存（${new Date(savedAt).toLocaleTimeString()}）`
              : '填完点这里立即保存（不点也会自动保存）'}
        </Text>
      )}
    </div>
  );
}
