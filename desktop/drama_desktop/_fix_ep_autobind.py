# -*- coding: utf-8 -*-
from pathlib import Path
p = Path(r"E:\漫剧工作流\desktop-ui\src\pages\EpisodePage.tsx")
text = p.read_text(encoding="utf-8")
old = '''  const handleAutobind = useCallback(async () => {
    setBinding(true);
    try {
      const r = await api.refsAutobind({});
      if (!r.ok) {
        say(r.error || '自动绑定失败', 'err', 10000);
        return;
      }
      const b = r.bind || {};
      const g = r.gate || {};
      const pct = (x?: number) => (typeof x === 'number' ? Math.round(x * 100) + '%' : '?');
      let msg = `自动绑定：定妆 /（）｜场景 /（）`;
      if (g.ok === false) msg += `；门闸：`;
      else if (g.ok) msg += '；门闸通过';
      say(msg, g.ok === false ? 'warn' : 'ok', 10000);
      try { await reloadShots({ silent: true, force: true }); } catch { /* ignore */ }
      try { await reloadRefLib(); } catch { /* ignore */ }
    } catch (e) {
      say('自动绑定失败：' + ((e as Error).message || '未知错误'), 'err', 10000);
    } finally {
      setBinding(false);
    }
  }, [say, reloadShots, reloadRefLib]);'''

# More robust: find by markers
start = text.find('  const handleAutobind = useCallback')
end = text.find('  const stats = useMemo')
if start < 0 or end < 0:
    raise SystemExit(f'markers not found start={start} end={end}')

new = r'''  const handleAutobind = useCallback(async () => {
    setBinding(true);
    try {
      const r = await api.refsAutobind({});
      if (!r.ok) {
        say(r.error || '自动绑定失败', 'err', 10000);
        return;
      }
      const b = r.bind || {};
      const g = r.gate || {};
      const pct = (x?: number) => (typeof x === 'number' ? `${Math.round(x * 100)}%` : '?');
      let msg = `自动绑定：定妆 ${b.bound_char ?? 0}/${b.shots ?? 0}（${pct(b.char_ratio)}）｜场景 ${b.bound_scene ?? 0}/${b.shots ?? 0}（${pct(b.scene_ratio)}）`;
      if (g.ok === false) msg += `；门闸：${g.error || '未通过'}`;
      else if (g.ok) msg += '；门闸通过';
      say(msg, g.ok === false ? 'warn' : 'ok', 10000);
      try { await reloadShots({ silent: true, force: true }); } catch { /* ignore */ }
      try { await reloadRefLib(); } catch { /* ignore */ }
    } catch (e) {
      say('自动绑定失败：' + ((e as Error).message || '未知错误'), 'err', 10000);
    } finally {
      setBinding(false);
    }
  }, [say, reloadShots, reloadRefLib]);

'''
text = text[:start] + new + text[end:]
p.write_text(text, encoding="utf-8")
print("fixed handler")
# verify
for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
    if "自动绑定" in line or "bound_char" in line or "门闸" in line:
        print(f"{i}: {line}")
