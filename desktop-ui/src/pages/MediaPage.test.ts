/* ══════════════════════════════════════════════════════════════════
   「云服务器地址是不是本机」判定。
   ⭐ 为什么必须测：选了「④ 云服务器 ComfyUI」但地址栏留着默认的
      http://127.0.0.1:8188 时，界面一切正常、通道标签也写「云服务器」，
      实际却在本机 CPU 上跑 SDXL —— 卡死且**不报错**。
      用户完全想不到是地址指错了。这个判定就是那条警告的开关。
   ══════════════════════════════════════════════════════════════════ */
import { describe, it, expect } from 'vitest';
import { isLocalHostUrl } from './MediaPage';

describe('isLocalHostUrl', () => {
  it('识别 127.0.0.1', () => {
    expect(isLocalHostUrl('http://127.0.0.1:8188')).toBe(true);
    expect(isLocalHostUrl('127.0.0.1:8188')).toBe(true);
  });

  it('识别 localhost', () => {
    expect(isLocalHostUrl('http://localhost:8188')).toBe(true);
    expect(isLocalHostUrl('localhost:8188')).toBe(true);
    expect(isLocalHostUrl('https://LOCALHOST:8188')).toBe(true);
  });

  it('识别 ::1 / 0.0.0.0', () => {
    expect(isLocalHostUrl('http://[::1]:8188')).toBe(true);
    expect(isLocalHostUrl('http://0.0.0.0:8188')).toBe(true);
  });

  it('识别 *.localhost', () => {
    expect(isLocalHostUrl('http://comfy.localhost:8188')).toBe(true);
  });

  it('公网地址不误判', () => {
    expect(isLocalHostUrl('http://1.2.3.4:8188')).toBe(false);
    expect(isLocalHostUrl('https://comfy.example.com')).toBe(false);
    expect(isLocalHostUrl('http://10.0.0.5:8188')).toBe(false);
    // ⚠️ 127.0.0.1 出现在路径里，不是 host
    expect(isLocalHostUrl('http://1.2.3.4/127.0.0.1')).toBe(false);
  });

  it('空值不报错、不误判', () => {
    expect(isLocalHostUrl('')).toBe(false);
    expect(isLocalHostUrl('   ')).toBe(false);
  });

  it('脏值不抛异常', () => {
    expect(() => isLocalHostUrl('http://')).not.toThrow();
    expect(() => isLocalHostUrl('不是网址')).not.toThrow();
  });
});

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const mediaSrc = readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), 'MediaPage.tsx'),
  'utf8',
);

describe('官方通道密钥卡片位置', () => {
  const showVid = mediaSrc.indexOf('{/* 静转动 / 生视频通道：只在「生视频」页露出 */}');

  it('生图页能直接看到 Qwen-Image 2.1 密钥卡片', () => {
    const card = mediaSrc.indexOf('<SectionCard title="Qwen-Image 2.1"');
    expect(showVid).toBeGreaterThan(0);
    expect(card).toBeGreaterThan(0);
    expect(card).toBeLessThan(showVid);
    expect(mediaSrc).toContain('百炼 API Key');
  });

  it('MiniMax H3 密钥卡片在生视频通道提示下方、高级折叠之前', () => {
    const card = mediaSrc.indexOf('<SectionCard title="MiniMax H3"');
    const warn = mediaSrc.indexOf('请到下方「MiniMax H3」卡片填写');
    const adv = mediaSrc.indexOf('header="高级 · 运动参数 / 引擎与厂商"');
    expect(card).toBeGreaterThan(showVid);
    expect(card).toBeGreaterThan(warn);
    expect(card).toBeLessThan(adv);
    expect(mediaSrc).toContain('tip="minimax_api_key"');
  });
});
