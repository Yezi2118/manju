/* 漫剧桌面端 · 前端逻辑（无框架，纯手写） */
'use strict';

const $ = (id) => document.getElementById(id);

const FIELDS = [
  'drama_name', 'genre', 'custom_genre', 'platform', 'shots', 'characters',
  'style_preset', 'style',
  'llm_base_url', 'llm_model', 'llm_api_key', 'llm_temperature',
  'storyboard_mode',
  'root', 'size', 'voice_backend', 'voice',
  'ckpt', 'vid_model', 'vid_mode', 'vid_duration',
  // ⭐ 本地出图的提速杠杆（像素量 / 采样步数）——详见 syncLocalSpeed
  'img_megapixels', 'img_steps',
  // ⭐ 云端 API 接口（生图 / 生视频 / 配音共用）
  'api_key', 'api_token',
  'tts_api_base', 'tts_api_key', 'tts_model', 'tts_voice',
];
const CHECKS = ['mock', 'image_local', 'video_local', 'reuse_csv'];

let BOOT = null;
let STYLE_MAP = {};
let polling = null;
let busy = false;

/* ── 皮肤 ─────────────────────────────────────────────────
   皮肤只是一组 CSS 变量（见 style.css 里的 [data-skin="…"]），
   所以切换 = 改 <html data-skin>，不重建 DOM。
   存在 localStorage 而不是 settings.json：
     · 立刻生效，不用等一次网络往返；
     · 不会被 /api/settings 顺手带进工作流参数里。
   首次绘制由 index.html 里的内联脚本负责，避免深色皮肤白闪。 */
const SKINS = ['light', 'dark', 'sepia', 'celadon'];
const SKIN_KEY = 'drama.skin';
const SKIN_NAMES = { light: '浅色', dark: '深色', sepia: '护眼米黄', celadon: '青瓷' };

/* ?skin=dark —— 临时预览用，不写入 localStorage */
function skinFromUrl() {
  const m = /[?&]skin=([a-zA-Z]+)/.exec(location.search);
  const s = m && m[1].toLowerCase();
  return SKINS.indexOf(s) >= 0 ? s : null;
}

function currentSkin() {
  return skinFromUrl() || (SKINS.indexOf(document.documentElement.getAttribute('data-skin')) >= 0
    ? document.documentElement.getAttribute('data-skin') : 'light');
}

function applySkin(name, persist) {
  if (SKINS.indexOf(name) < 0) name = 'light';
  const html = document.documentElement;
  // 切换时临时开启颜色过渡，避免生硬闪一下；动画结束后摘掉，
  // 否则之后所有 hover / 弹窗都会带上 .22s 的延迟，手感变钝。
  html.classList.add('skin-anim');
  clearTimeout(applySkin._t);
  applySkin._t = setTimeout(() => html.classList.remove('skin-anim'), 260);

  if (name === 'light') html.removeAttribute('data-skin');   // 默认皮肤不写属性
  else html.setAttribute('data-skin', name);
  if (persist !== false) {
    try { localStorage.setItem(SKIN_KEY, name); } catch (e) { /* 忽略 */ }
  }

  document.querySelectorAll('.skin-chip').forEach((b) => {
    const on = b.dataset.skin === name;
    b.classList.toggle('active', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
}

function initSkins() {
  const box = $('skins');
  if (box) {
    box.addEventListener('click', (e) => {
      const chip = e.target.closest('.skin-chip');
      if (chip) applySkin(chip.dataset.skin);
    });
  }
  applySkin(currentSkin(), !skinFromUrl());
}

/* ── 工具 ─────────────────────────────────────────────── */
async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: { 'Content-Type': 'application/json' } }, opts || {}));
  let j = null;
  try { j = await r.json(); } catch (e) { j = { ok: false, error: '返回不是 JSON（HTTP ' + r.status + '）' }; }
  if (!r.ok || j.ok === false) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
}

/* ⭐ 「生图模型」专用下拉：过滤掉视频模型 + 显示风格标注。
   opts = [{value,label,kind}]（后端 _ckpt_options 产出）；
   拿不到就退回纯字符串列表（向后兼容旧后端）。 */
function fillCkptSelect(opts, fallback) {
  const sel = $('ckpt');
  if (!sel) return;
  const cur = sel.value;
  let items = [];
  if (Array.isArray(opts) && opts.length) {
    items = opts.filter((o) => o && o.kind !== 'video');
  }
  if (!items.length) {
    items = (fallback || []).map((v) => ({ value: v, label: v }));
  }
  sel.innerHTML = '';
  items.forEach((o) => {
    const el = document.createElement('option');
    el.value = o.value;
    el.textContent = o.label || o.value;
    sel.appendChild(el);
  });
  // 保持原选择；若原选择是视频模型（已被过滤掉），回落到第一项
  if (cur && items.some((o) => o.value === cur)) sel.value = cur;
  else if (items.length) sel.value = items[0].value;
}

function fillSelect(sel, items, keep) {
  const cur = keep != null ? keep : sel.value;
  sel.innerHTML = '';
  (items || []).forEach((v) => {
    const o = document.createElement('option');
    o.value = v; o.textContent = v;
    sel.appendChild(o);
  });
  if (cur != null && items && items.indexOf(cur) >= 0) sel.value = cur;
}

/* ── 出图厂商面板 ─────────────────────────────────────────
   厂商清单和每家的参数**不是前端写死的**：后端按工作流的接线
   （ImpactSwitch 的 input1..inputN）现场生成，随 /api/bootstrap 一起发过来。
   工作流里加一家厂商，界面上就自动多一个选项 —— 前端不用改。

   两个关键细节：
     · 每个参数带 `options_by_model`。同一家的不同档位参数并不一样
       （Gemini 的 Lite 只支持 1K；Seedream 各档位的尺寸预设不同），
       所以换「厂商模型」时要重画下面的字段。
     · 参数名是**点号全名**（model.aspect_ratio）。写成裸名 ComfyUI 不报错、
       直接丢值 —— 界面上改了却毫无效果。后端会拦，前端也照全名发。 */
let VENDORS = [];
// 只存「用户真的改过」的值。没改过的不发，工作流保持原样。
let vendorVals = {};

/* ⭐ 引擎分组（2026-09-27 扩充）：
   后端按「接线拓扑 + 上游输出类型」自动发现**多组**引擎选择器：
     img  出图（IMAGE）/ t2v 文生视频（VIDEO）/ i2v 图生视频（VIDEO）/ edit 图像编辑（IMAGE）
   每组 = 一个下拉 + 该组成员各自的参数。下面所有渲染都按组走，
   `img` 组同时兼容旧的 img_vendor / vendorModel / vendorFields 三个元素 id。 */
let ENGINE_GROUPS = [];

function groupById(gid) {
  if (gid === 'img') return ENGINE_GROUPS.filter((g) => g.prefix === 'img')[0] || null;
  return ENGINE_GROUPS.filter((g) => g.prefix === gid)[0] || null;
}

function vendorsOf(g) { return (g && g.vendors) || []; }

function vendorByN(list, n) {
  return list.filter((v) => v.n === n)[0] || null;
}

function vendorCur(key, dflt) {
  if (Object.prototype.hasOwnProperty.call(vendorVals, key)) return vendorVals[key];
  const c = (BOOT && BOOT.current) || {};
  if (c[key] !== undefined && c[key] !== null) return c[key];
  return dflt;
}

/* 每个组的元素 id：
   ⚠️ img 组沿用**旧元素 id**（img_vendor / vendorModel / vendorFields / vendorNote），
   因为 index.html 里就是这几个 —— 早期写成了 `eg_sel_img`，
   导致出图下拉渲染到一个不存在的元素上、`img_vendor` 永远空。
   其余组用 eg_*_<prefix>。 */
function selIdOf(g) { return g.prefix === 'img' ? 'img_vendor' : 'eg_sel_' + g.prefix; }
function modelIdOf(g) { return g.prefix === 'img' ? 'vendorModel' : 'eg_model_' + g.prefix; }
function fieldsIdOf(g) { return g.prefix === 'img' ? 'vendorFields' : 'eg_fields_' + g.prefix; }
function noteIdOf(g) { return g.prefix === 'img' ? 'vendorNote' : 'eg_note_' + g.prefix; }

/* 每个组的当前选中项 —— 从它自己的下拉读 */
function activeVendorOf(g) {
  const list = vendorsOf(g);
  const sel = $(selIdOf(g));
  if (!list.length) return null;
  if (!sel) return list[0];
  return vendorByN(list, Number(sel.value)) || list[0];
}

function renderEngineSelector(g) {
  const list = vendorsOf(g);
  const sel = $(selIdOf(g));
  if (!sel) return;
  if (!list.length) { sel.innerHTML = ''; sel.disabled = true; return; }
  sel.disabled = false;
  fillSelect(sel, list.map((v) => String(v.n)), String(list[0].n));
  list.forEach((v, i) => { sel.options[i].textContent = `${v.n}. ${(v.label || v.class_type)}`; });
  const cur = Number(vendorCur(g.switch_key, list[0].n));
  sel.value = String(vendorByN(list, cur) ? cur : list[0].n);
}

function fieldOptions(f, modelKey) {
  const obm = f.options_by_model || {};
  if (Object.keys(obm).length && obm[modelKey]) return obm[modelKey];
  return f.options || [];
}

/* 该档位是否声明了这个参数。
   ⚠ 不能用「options_by_model 里有没有这个 key」来判断：数值型参数的选项列表
   本来就是空的（Flux 的 width/height），会被误判成「这一档没这个参数」而把
   整个控件藏起来。后端专门给了 models_with。 */
function fieldVisible(f, modelKey) {
  const mw = f.models_with || [];
  if (!mw.length) return true;              // 顶层参数，跟档位无关
  return mw.indexOf(modelKey) >= 0;
}

/* 渲染某组的「档位下拉 + 该档位的参数」。
   旧元素 id（vendorModel / vendorFields / vendorNote）只归 img 组用，
   其余组用 eg_model_<prefix> / eg_fields_<prefix> / eg_note_<prefix>。 */
function renderEngineFields(g) {
  const box = $(fieldsIdOf(g));
  const msel = $(modelIdOf(g));
  const note = $(noteIdOf(g));
  if (!box || !msel || !note) return;

  const v = activeVendorOf(g);
  if (!v) {
    box.innerHTML = ''; msel.innerHTML = ''; msel.disabled = true;
    note.textContent = g.prefix + '：这一组没找到对应的工作流节点，不会生效。';
    note.className = 'meta warn-text';
    return;
  }
  msel.disabled = false;

  // 档位下拉：它决定下面显示哪些字段、每个字段有哪些选项。
  // 没有 model 的节点（Kling 只有 model_name；Flux3 连都没有）：
  // 后端此时不会给 model 字段，models 也空 ⇒ 这里直接跳过档位下拉，
  // 只渲染它真正有的参数。⚠️ 别硬造一个 model 下拉，那会指向不存在的控件。
  const mkey = v.model_key;
  const mfield = (v.fields || []).filter((f) => f.name === 'model')[0];
  const models = (v.models && v.models.length)
    ? v.models : ((mfield && mfield.options) || []);
  if (models.length) {
    const curModel = vendorCur(mkey, models[0]);
    fillSelect(msel, models, models.indexOf(curModel) >= 0 ? curModel : models[0]);
    msel.style.display = '';
    vendorVals[mkey] = msel.value;   // 模型一定发，否则子参数会对不上档位
  } else {
    msel.innerHTML = '';
    msel.style.display = 'none';
  }

  if (v.needs_login) {
    note.textContent = '⚠ 这家要登录 Comfy 官方账号；没登录时一运行就报 '
      + '「Unauthorized: Please login first」。没登录请换别家。';
    note.className = 'meta warn-text';
  } else {
    note.textContent = '';
    note.className = 'meta';
  }

  const curModel = models.length ? msel.value : '';
  box.innerHTML = '';
  (v.fields || []).forEach((f) => {
    if (f.name === 'model') return;          // 已单独渲染成档位下拉
    if (curModel && !fieldVisible(f, curModel)) return; // 该档位没这个参数
    const opts = fieldOptions(f, curModel);

    const lab = document.createElement('label');
    lab.className = 'field';
    const sp = document.createElement('span');
    sp.textContent = f.label;
    if (f.hint) sp.title = f.hint;
    lab.appendChild(sp);
    // 提示直接显示出来，别只藏在 title 里 —— 像「宽/高只在尺寸预设选 Custom 时
    // 生效」这种，看不见就等于没有，用户会改了没反应还不知道为什么。
    if (f.hint) {
      const tip = document.createElement('span');
      tip.className = 'tip';
      tip.textContent = f.hint;
      lab.appendChild(tip);
    }

    let el;
    if (f.kind === 'combo') {
      el = document.createElement('select');
      opts.forEach((o) => {
        const op = document.createElement('option');
        op.value = o; op.textContent = o;
        el.appendChild(op);
      });
      const cur = vendorCur(f.key, opts[0]);
      el.value = opts.indexOf(cur) >= 0 ? cur : opts[0];
    } else if (f.kind === 'bool') {
      el = document.createElement('input');
      el.type = 'checkbox';
      el.checked = !!vendorCur(f.key, !!f.default);
      lab.classList.add('field-check');
    } else {
      el = document.createElement('input');
      el.type = 'number';
      if (f.min != null) el.min = f.min;
      if (f.max != null) el.max = f.max;
      if (f.step != null) el.step = f.step;
      if (f.min != null && f.max != null) sp.title = `${f.hint || ''} 范围 ${f.min}~${f.max}`.trim();
      const cur = vendorCur(f.key, f.default);
      el.value = (cur === null || cur === undefined) ? '' : cur;
    }
    el.id = f.key;
    el.addEventListener('change', () => {
      if (el.type === 'checkbox') vendorVals[f.key] = el.checked;
      else if (el.type === 'number') vendorVals[f.key] = (el.value === '' ? null : Number(el.value));
      else vendorVals[f.key] = el.value;
      autosave();
    });
    lab.appendChild(el);
    box.appendChild(lab);
  });
}

/* 兼容旧调用点（只关心出图那组） */
function renderVendorSelector() {
  const g = groupById('img');
  if (g) renderEngineSelector(g);
}
function renderVendorFields() {
  const g = groupById('img');
  if (g) renderEngineFields(g);
}

/* 渲染全部引擎组：在卡片 5 里为每组建一个「下拉 + 字段区」 */
function renderEngineGroups() {
  const host = $('engineGroups');
  if (!host) return;
  host.innerHTML = '';
  const extra = ENGINE_GROUPS.filter((g) => g.prefix !== 'img');
  extra.forEach((g) => {
    const card = document.createElement('div');
    card.className = 'engine-group';

    const h = document.createElement('h3');
    h.textContent = (g.group_label || g.prefix) + '（可选）';
    card.appendChild(h);

    const selRow = document.createElement('label');
    selRow.className = 'field';
    const selLab = document.createElement('span');
    selLab.textContent = '引擎';
    selRow.appendChild(selLab);
    const sel = document.createElement('select');
    sel.id = 'eg_sel_' + g.prefix;
    selRow.appendChild(sel);
    card.appendChild(selRow);

    const mRow = document.createElement('label');
    mRow.className = 'field';
    const mLab = document.createElement('span');
    mLab.textContent = '档位 / 模型';
    mRow.appendChild(mLab);
    const msel = document.createElement('select');
    msel.id = 'eg_model_' + g.prefix;
    mRow.appendChild(msel);
    card.appendChild(mRow);

    const note = document.createElement('p');
    note.id = 'eg_note_' + g.prefix;
    note.className = 'meta';
    card.appendChild(note);

    const fields = document.createElement('div');
    fields.id = 'eg_fields_' + g.prefix;
    card.appendChild(fields);

    host.appendChild(card);

    renderEngineSelector(g);
    renderEngineFields(g);

    sel.addEventListener('change', () => {
      vendorVals[g.switch_key] = Number(sel.value);
      renderEngineFields(g);
      autosave();
    });
    msel.addEventListener('change', () => {
      const v = activeVendorOf(g);
      if (v) vendorVals[v.model_key] = msel.value;
      renderEngineFields(g);
      autosave();
    });
  });
}

function setBanner(msg, kind) {
  let b = $('banner');
  if (!b) {
    b = document.createElement('div');
    b.id = 'banner';
    document.querySelector('main').prepend(b);
  }
  if (!msg) { b.className = 'banner hidden'; return; }
  b.className = 'banner' + (kind ? ' ' + kind : '');
  b.textContent = msg;
}

/* ── 参数收集 ─────────────────────────────────────────── */
function collect() {
  const p = {};
  FIELDS.forEach((k) => {
    const el = $(k);
    if (!el) return;
    if (el.type === 'number') p[k] = el.value === '' ? null : Number(el.value);
    else p[k] = el.value;
  });
  CHECKS.forEach((k) => { const el = $(k); if (el) p[k] = el.checked; });
  p.script = $('script').value;
  // 出图厂商：只带「用户改过的」值（+ 当前档位），没碰过的保持工作流原样
  Object.keys(vendorVals).forEach((k) => { p[k] = vendorVals[k]; });
  return p;
}

let saveTimer = null;
function autosave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    try { await api('/api/settings', { method: 'POST', body: JSON.stringify(collect()) }); }
    catch (e) { /* 静默：设置保存失败不打断操作 */ }
  }, 600);
}

/* ── 缺失控件提示 ───────────────────────────────────────
   工作流是另一个 agent 在改的，节点可能被改名/删掉。找不到控件的后果不一样：
   普通的（如「画风串」）只是少个高级选项；但「本地⇄云端」开关丢了会让用户
   以为选了本地、实际跑云端 —— 真花钱。所以这里必须显式告诉用户。 */
const CRITICAL_ROLES = { image_local: 1, video_local: 1 };

function renderMissingRoles(list) {
  const miss = list || [];
  if (!miss.length) return;

  // 逐项禁用对应控件，并在 label 上打标
  miss.forEach((m) => {
    const el = $(m.key);
    if (!el) return;
    el.disabled = true;
    el.title = '当前工作流里找不到这个节点（' + (m.type || '?') + '），此项不会生效';
    // 控件可能在 <label class="field"> 里，也可能在 <div class="switch"> 里，
    // 两种都不是 for= 关联，所以用 closest + 父元素兜底
    const host = el.closest('label') || el.parentElement;
    const head = host && (host.querySelector('span.lab') || host.querySelector('span') || host);
    if (head && !head.querySelector('.miss-tag')) {
      const tag = document.createElement('span');
      tag.className = 'miss-tag';
      tag.textContent = '（工作流里没有）';
      head.appendChild(tag);
    }
  });

  const crit = miss.filter((m) => CRITICAL_ROLES[m.key]);
  if (!crit.length) return '';
  return '⚠ 工作流里找不到「' + crit.map((m) => m.label).join('」「')
    + '」——这两个开关决定走本地还是云端，现在会按工作流自带的默认值执行，'
    + '可能直接消耗云端额度。请先确认工作流。';
}

/* ── 初始化 ───────────────────────────────────────────── */
async function boot() {
  initSkins();                       // 先上皮肤，后面的渲染都在正确的配色下进行
  BOOT = await api('/api/bootstrap');
  STYLE_MAP = BOOT.style_map || {};
  const s = BOOT.settings || {};
  const cur = BOOT.current || {};

  // ⚠️ 顺序很重要：先把所有下拉框的选项灌进去，再赋具体值。
  // 反过来的话，给一个还没有 option 的 <select> 赋值会被丢掉。
  const P = BOOT.presets || {};
  fillSelect($('genre'), P.genres);
  fillSelect($('platform'), P.platforms);
  fillSelect($('style_preset'), P.styles);
  fillSelect($('storyboard_mode'), P.storyboard_modes);
  fillSelect($('size'), P.sizes);
  fillSelect($('voice_backend'), P.voice_backends);
  fillSelect($('voice'), P.voices);
  // ⭐ 「生图模型」下拉：优先用后端整理过的 ckpt_opts（已标注 + 过滤视频模型）。
  //    直接 fillSelect(P.ckpts) 会把 LTX 等视频模型混进来，用户误选后
  //    报的是「channel mismatch」，根本看不出是选错了模型（实测坑）。
  fillCkptSelect(P.ckpt_opts, P.ckpts);
  fillSelect($('vid_model'), P.vid_models);
  fillSelect($('vid_mode'), P.vid_modes);
  fillSelect($('vid_duration'), P.vid_durations);
  VENDORS = P.vendors || [];
  ENGINE_GROUPS = P.engine_groups || [];
  if (!ENGINE_GROUPS.length && VENDORS.length) {
    // 兜底：后端没给 engine_groups（旧版）时，用 vendors 造一个 img 组
    ENGINE_GROUPS = [{ prefix: 'img', switch_key: 'img_vendor',
                       group_label: '出图引擎', vendors: VENDORS }];
  }
  renderEngineSelector(groupById('img') || { prefix: 'img' });
  renderVendorFields();
  renderEngineGroups();

  // 值来源优先级：本地保存的设置 → 工作流里的当前值 → 默认值
  FIELDS.forEach((k) => {
    const el = $(k);
    if (!el) return;
    let v = s[k];
    if (v === undefined || v === '' || v === null) v = cur[k];
    if (v === undefined || v === null) return;
    if (el.tagName === 'SELECT' && !Array.prototype.some.call(el.options,
        (o) => o.value === String(v))) {
      return;                       // 选项里没有这个值（版本不同步）→ 保留原样
    }
    el.value = v;
  });
  CHECKS.forEach((k) => { const el = $(k); if (el) el.checked = !!s[k]; });

  // 剧名等若为空，用工作流当前值兜底
  if (!$('drama_name').value) $('drama_name').value = cur.drama_name || '我的漫剧';
  if (!$('style').value) syncStyle();
  if (!$('shots').value) $('shots').value = cur.shots || 24;

  renderComfy(!!BOOT.comfy.ok, BOOT.comfy.desc);
  renderWorkflow(BOOT.workflow);
  renderStages(BOOT.stages);
  renderEpisode();
  syncImgBox();
  // 提示条：缺控件（尤其花钱开关）比一般的读取警告更要紧，放前面
  const msgs = [];
  const critMsg = renderMissingRoles(BOOT.missing_roles);
  if (critMsg) msgs.push(critMsg);
  if (BOOT.warn) msgs.push('⚠ ' + BOOT.warn);
  if (msgs.length) setBanner(msgs.join('　'), 'err');
  updateScriptMeta();
  renderCloudApi(BOOT.cloud);      // ⭐ 云端 API 配置状态

  // 事件绑定
  FIELDS.forEach((k) => {
    const el = $(k);
    if (!el) return;
    el.addEventListener('change', autosave);
    if (el.tagName === 'INPUT' && el.type !== 'number') el.addEventListener('input', autosave);
  });
  CHECKS.forEach((k) => { const el = $(k); if (el) el.addEventListener('change', autosave); });
  $('script').addEventListener('input', () => { updateScriptMeta(); autosave(); });

  $('style_preset').addEventListener('change', syncStyle);
  $('image_local').addEventListener('change', syncImgBox);
  // ⭐ 本地出图的耗时估算随输入实时刷新（改像素量/步数/镜数都要跟着变）
  ['img_megapixels', 'img_steps', 'shots'].forEach((k) => {
    const el = $(k);
    if (el) el.addEventListener('input', syncLocalSpeed);
  });
  $('drama_name').addEventListener('input', renderEpisode);
  $('root').addEventListener('input', renderEpisode);
  // ⭐ 云端 API Key 一改就刷新状态灯（不等一次 bootstrap 往返）
  ['api_key', 'api_token', 'tts_api_base', 'tts_api_key'].forEach((k) => {
    const el = $(k);
    if (el) el.addEventListener('input', () => renderCloudApi(null));
  });

  // 换厂商 → 重画那一家的参数；换厂商模型 → 重画该档位的参数
  $('img_vendor').addEventListener('change', () => {
    vendorVals.img_vendor = Number($('img_vendor').value);
    renderVendorFields();
    autosave();
  });
  $('vendorModel').addEventListener('change', () => {
    const g = groupById('img');
    const v = g ? activeVendorOf(g) : null;
    if (v) vendorVals[v.model_key] = $('vendorModel').value;
    renderVendorFields();
    autosave();
  });

  // 分镜工作台：首屏就灌入已有分镜（后端 bootstrap 顺带返回，省一次请求）
  const sd = BOOT.shot_data || {};
  SHOTS = sd.shots || [];
  SB_EPISODE = sd.episode_dir || '';
  CAMERA_VOCAB = BOOT.camera_vocab || CAMERA_VOCAB;   // 运镜下拉选项（来自 nodes.py）
  markShotsDirty(false);
  renderShots();
  // ⭐ 参考素材库（已上传的图/视频 + 已生成片段）是异步拉的：
  //    拿到后重画一次卡片，下拉框才有选项（拉不到就静默降级，不挡上传）。
  loadRefLib().then(() => renderShots());

  if (BOOT.busy) startPolling();
}

function syncStyle() {
  const name = $('style_preset').value;
  if (STYLE_MAP && STYLE_MAP[name]) {
    $('style').value = STYLE_MAP[name];
    autosave();
  }
}

function syncImgBox() {
  const local = $('image_local').checked;
  $('cloudImgBox').classList.toggle('hidden', local);
  $('localImgBox').classList.toggle('hidden', !local);
  const vLocal = $('video_local').checked;
  $('cloudVidBox').classList.toggle('hidden', vLocal);
  syncLocalSpeed();
}

/* ⭐ 本地出图的耗时提示。
   ── 为什么要有 ──────────────────────────────────────────────
   本机没有 GPU，本地出图是纯 CPU 采样。用户把「像素量 / 采样步数」拉高
   之后，点下去就是几小时——**点之前必须让他看见这个数字**。

   ── 模型怎么来的（2026-10-10/11 实测，SD1.5 / dpmpp_2m / karras / 8 线程）──
     0.527 MP → 47.4 s/步（12 步实测 569.3s，节点真实 544×968）
     0.379 MP → 26.7 s/步（12 步实测 319.9s，节点真实 464×816）
     2.098 MP → 约 525 s/步（按公式外推；实况约 498 s/步）
   拟合 每步秒数 ≈ 146 × MP^1.74（**超线性**：像素一大就超出可用内存、开始换页）。
   同像素下 `--use-split-cross-attention` **更慢**，已实测排除。
   这只是**估算**，用于让用户有个量级感；换机器/换模型都会变。 */
function syncLocalSpeed() {
  const note = $('localSpeedNote');
  if (!note) return;
  const mpEl = $('img_megapixels');
  const stEl = $('img_steps');
  const mp = mpEl ? parseFloat(mpEl.value) : NaN;
  const steps = stEl ? parseInt(stEl.value, 10) : NaN;
  if (!isFinite(mp) || mp <= 0 || !isFinite(steps) || steps <= 0) {
    note.textContent = '填「像素量」和「采样步数」后会在这里估算单镜耗时。';
    return;
  }
  // ⭐ 与 ResolutionSelector **完全同算法**（comfy_extras/nodes_resolution.py）：
  //    total = megapixels × 1024²（**不是 10⁶**）
  //    w = round(ratio_w × scale / multiple) × multiple
  //    以前这里按 10⁶ + 9:16 硬算 → 显示 1064×1888，而实际出 1088×1928。
  //    界面显示错的尺寸就是「界面在骗人」，所以比例/multiple 由后端下发。
  const LRES = (BOOT && BOOT.local_img) || {};
  const arM = String(LRES.aspect_ratio || '9:16').match(/(\d+)\s*:\s*(\d+)/);
  const wr = arM ? parseInt(arM[1], 10) : 9;
  const hr = arM ? parseInt(arM[2], 10) : 16;
  const mult = parseInt(LRES.multiple, 10) || 8;
  const scale = Math.sqrt(mp * 1024 * 1024 / (wr * hr));
  const w = Math.round(wr * scale / mult) * mult;
  const h = Math.round(hr * scale / mult) * mult;
  // 用「实际像素」估算：取整到 multiple 后与用户填的 MP 会差几个百分点
  const realMp = (w * h) / 1e6;
  // ⭐ 系数由**实测**反推（2026-10-11）：
  //    544×968(0.527MP) x12步 → 569.3s = 47.4 s/步
  //    464×816(0.379MP) x12步 → 319.9s = 26.7 s/步
  //    ⇒ k=146, p=1.74（原 130/1.75 在低像素档偏乐观约 11%）
  const perStep = 146 * Math.pow(realMp, 1.74);
  const shot = perStep * steps;
  const fmt = (s) => s < 90 ? (Math.round(s) + ' 秒')
    : s < 5400 ? ((s / 60).toFixed(1) + ' 分钟') : ((s / 3600).toFixed(1) + ' 小时');
  const nShots = parseInt(($('shots') || {}).value, 10) || 0;
  const total = shot * nShots;
  note.innerHTML = '预计输出 <b>' + w + '×' + h + '</b>　·　'
    + '约 <b>' + fmt(perStep) + '/步</b>　·　'
    + '单镜约 <b>' + fmt(shot) + '</b>'
    + (total ? '　·　全部 ' + nShots + ' 镜约 <b>' + fmt(total) + '</b>' : '')
    // 建议只在「当前比推荐档更重」时给，否则是无效噪音
    + '<br><span class="sub">按本机（无 GPU / CPU 采样）实测估算，仅供参考。'
    + (realMp > 0.6 || steps > 14
        ? '要快很多就把像素量降到 0.5、步数降到 12。'
        : '这已经接近本机（无 GPU）的实用下限了。') + '</span>';
  if (shot > 1800) note.classList.add('warn'); else note.classList.remove('warn');
}

/* ⭐ 云端 API 配置状态
   为什么值得一个专门的状态灯：云端引擎（partner/*）拿不到 Key 时**不是**
   立刻报错，而是在跑了几十秒后失败 —— 用户会以为是工作流坏了。
   这里提前把「未配置」摆出来。

   传 cloud=null 表示「刚从输入框读的本地值」（用户正在打字，还没保存），
   此时只看输入框，不看 bootstrap 的旧快照。 */
function renderCloudApi(cloud) {
  const dot = $('cloudApiDot');
  const state = $('cloudApiState');
  const hint = $('cloudApiHint');
  if (!dot || !state) return;

  let ready, n, ttsReady;
  if (cloud) {
    ready = !!cloud.ready;
    n = cloud.billing_nodes || 0;
    ttsReady = !!cloud.tts_ready;
  } else {
    ready = !!($('api_key') && $('api_key').value.trim())
         || !!($('api_token') && $('api_token').value.trim());
    n = (BOOT && BOOT.cloud && BOOT.cloud.billing_nodes) || 0;
    ttsReady = !!($('tts_api_base') && $('tts_api_base').value.trim()
               && $('tts_api_key') && $('tts_api_key').value.trim());
  }

  dot.className = 'dot ' + (ready ? 'on' : 'off');
  state.textContent = ready ? '已配置' : '未配置';

  if (hint) {
    if (ready) {
      hint.className = 'meta';
      hint.innerHTML = '已注入提交请求，' + n + ' 个云端引擎会自动带上鉴权。';
    } else {
      hint.className = 'meta warn';
      hint.innerHTML = n
        ? '⚠ 未配置 —— 选中的云端引擎会跑到一半失败。当前工作流里有 <b>' + n
          + '</b> 个计费节点。'
        : '未配置。选了云端引擎再填。';
    }
  }

  const th = $('ttsHint');
  if (th) {
    th.className = 'meta' + (ttsReady ? '' : '');
    th.innerHTML = ttsReady
      ? '已启用云端配音，将走 <code>POST /audio/speech</code>。'
      : '走 OpenAI 兼容的 <code>POST /audio/speech</code>。填了地址与 Key 才启用；'
        + '不填则用 edge-tts / 系统 SAPI。';
  }
}

function renderComfy(ok, desc) {
  $('comfyDot').className = 'dot ' + (ok ? 'on' : 'off');
  $('comfyText').textContent = (ok ? '已连接 · ' : '未连接 · ') + (desc || '');
}

function renderWorkflow(w) {
  if (!w || !w.path) { $('wfPill').textContent = '工作流 读取失败'; return; }
  $('wfPill').textContent = `工作流 ${w.nodes} 节点 · ${w.mtime}`;
}

function renderStages(stages) {
  const box = $('stageBtns');
  box.innerHTML = '';
  (stages || []).forEach((st) => {
    const b = document.createElement('button');
    b.className = 'stage-btn';
    b.textContent = st.name;
    b.title = st.desc + (st.loop ? '（会按镜头数循环）' : '');
    b.onclick = () => runStage(st);
    box.appendChild(b);
  });
}

function renderEpisode() {
  const root = ($('root').value || '').replace(/\\/g, '/').replace(/\/+$/, '');
  const name = $('drama_name').value || '我的漫剧';
  const dir = root + '/' + name;
  const shots = BOOT && BOOT.episode ? BOOT.episode.shots : 0;
  $('episodeInfo').innerHTML =
    `剧集目录：<code>${dir}</code><br>分镜表：<code>${dir}/分镜表.csv</code><br>` +
    (shots > 0 ? `已有 <b>${shots}</b> 个镜头` : '还没有分镜表（先跑「区一」）');
}

function updateScriptMeta() {
  const n = $('script').value.length;
  $('scriptMeta').textContent = n.toLocaleString() + ' 字';
  $('scriptHint').textContent = n === 0 ? '还没输入内容'
    : (n < 300 ? '偏短，分镜可能不够展开' : (n > 20000 ? '很长，建议分批' : '长度合适'));
}

/* ── 上传 ─────────────────────────────────────────────── */
function readFile(f) {
  const fr = new FileReader();
  fr.onload = async () => {
    const b64 = String(fr.result).split(',')[1] || '';
    try {
      const j = await api('/api/upload', { method: 'POST', body: JSON.stringify({ name: f.name, b64 }) });
      $('script').value = j.text;
      updateScriptMeta(); autosave();
      setBanner(`已读入 ${j.name}（${j.chars.toLocaleString()} 字）`, 'ok');
      setTimeout(() => setBanner(''), 4000);
    } catch (e) { setBanner('读取失败：' + e.message, 'err'); }
  };
  fr.readAsDataURL(f);
}

/* ── 执行 ─────────────────────────────────────────────── */
async function runFull() {
  if ($('script').value.trim() === '' && !$('reuse_csv').checked) {
    setBanner('请先粘贴或上传剧本', 'err'); return;
  }
  await doRun({ mode: 'full', params: collect() });
}

async function runStage(st) {
  let shots = 'all';
  if (st.loop) {
    const total = BOOT && BOOT.episode ? BOOT.episode.shots : 0;
    const ans = prompt(`「${st.name}」一次只做一镜，会自动循环。\n\n要跑哪些镜头？\n  all = 全部（共 ${total} 镜）\n  3   = 只跑第 3 镜\n  1-5 = 跑第 1~5 镜`, 'all');
    if (ans === null) return;
    const a = ans.trim().toLowerCase();
    if (a === 'all' || a === '') shots = 'all';
    else if (/^\d+$/.test(a)) shots = [Number(a)];
    else if (/^\d+\s*-\s*\d+$/.test(a)) {
      const m = a.match(/^(\d+)\s*-\s*(\d+)$/);
      const lo = Number(m[1]), hi = Number(m[2]);
      shots = []; for (let i = lo; i <= hi; i++) shots.push(i);
    } else { setBanner('镜头范围写法不对，请用 all / 3 / 1-5', 'err'); return; }
  }
  await doRun({ mode: 'stage', stage: st.key, shots, params: collect() });
}

/* ── 成本护栏（P0-1）─────────────────────────────────────
   云端出图/生视频是**真金白银**。这里在提交前问一次后端：
   「这一个阶段会执行几个计费节点、会不会按镜循环放大」，
   有花费就必须用户明确点「继续」。后端算不准也**不阻断**（护栏不能变成故障点）。 */
async function confirmCost(payload) {
  // 全流程：没有单一 stage，逐个问后端把「会花钱的阶段」汇总起来
  if (!payload.stage) {
    const totals = { count: 0, times: 0, billing: [], stages: [] };
    let epShots = (BOOT.episode && BOOT.episode.shots) || 0;
    for (const key of ['zone0', 'zone1', 'zone2', 'i2v', 'voice', 'srt', 'compose']) {
      let rep = null;
      try {
        rep = await api('/api/cost?stage=' + key + '&shots=' + epShots);
      } catch (e) { continue; }
      if (rep && rep.count) {
        totals.count += rep.count;
        totals.times += (rep.times || 0);
        totals.stages.push(key + '×' + (rep.count));
        (rep.billing || []).forEach((h) => totals.billing.push(h));
      }
    }
    if (!totals.count) return true;
    const lines = totals.billing.map((h) =>
      '· ' + h.class_type + (h.drivers && h.drivers.length
        ? '（' + h.drivers.join('，') + '）' : ''));
    const uniq = Array.from(new Set(lines));
    const txt = '⚠ 全流程会依次跑到这些**云端计费**阶段：\n'
      + totals.stages.join('、') + '\n\n' + uniq.join('\n')
      + '\n\n出图/生视频按镜循环累计，会消耗你的 Comfy 额度。\n确定继续吗？';
    return window.confirm(txt);
  }

  let rep = null;
  try {
    const shots = Array.isArray(payload.shots) ? payload.shots.length
      : (payload.shots === 'all'
        ? ((BOOT.episode && BOOT.episode.shots) || 0) : 0);
    const q = 'stage=' + encodeURIComponent(payload.stage) + '&shots=' + shots;
    rep = await api('/api/cost?' + q);
  } catch (e) {
    return true;              // 查不到就算了，别挡用户
  }
  if (!rep || !rep.count) return true;       // 本阶段不花钱 → 直接放行

  const lines = (rep.billing || []).map((h) =>
    '· ' + h.class_type + (h.drivers && h.drivers.length
      ? '（' + h.drivers.join('，') + '）' : ''));
  const head = rep.times > 1
    ? `⚠ 本次会跑 ${rep.count} 个云端计费节点，并按镜循环 ×${rep.times} 次：`
    : `⚠ 本次会跑 ${rep.count} 个云端计费节点：`;
  const txt = head + '\n\n' + lines.join('\n')
    + '\n\n云端调用会消耗你的 Comfy 额度。\n确定继续吗？';
  return window.confirm(txt);
}

async function doRun(payload) {
  if (busy) { setBanner('已有任务在跑', 'err'); return; }
  setBanner('');
  const ok = await confirmCost(payload);
  if (!ok) { setBanner('已取消（成本确认未通过）'); return; }
  try {
    const j = await api('/api/run', { method: 'POST', body: JSON.stringify(payload) });
    $('drawerTitle').textContent = '执行中 · 共 ' + j.steps + ' 步';
    startPolling();
  } catch (e) { setBanner('启动失败：' + e.message, 'err'); }
}

function startPolling() {
  if (polling) return;
  busy = true;
  $('btnStop').classList.remove('hidden');
  $('btnFull').disabled = true;
  document.querySelectorAll('.stage-btn').forEach((b) => (b.disabled = true));
  poll();                       // 立刻出一帧，别等 1 秒才显示 0%
  polling = setInterval(poll, 1000);
}

function stopPolling() {
  if (polling) clearInterval(polling);
  polling = null;
  busy = false;
  $('btnStop').classList.add('hidden');
  $('btnFull').disabled = false;
  document.querySelectorAll('.stage-btn').forEach((b) => (b.disabled = false));
}

const STATE_LABEL = {
  idle: '空闲', running: '执行中', done: '已完成', error: '出错', stopped: '已停止',
  starting: '启动中',
};

/* ⭐ 把底栏**实测高度**写进 CSS 变量 --actionbar-h。
   main 的 padding-bottom 用 `calc(var(--actionbar-h) + 18px)` ——
   底栏高度是动态的（实测 57px 宽屏 → 206px 窄屏），原来 main 硬编码 120px，
   窄视口下底栏比预留还高 46~86px ⇒ **最后一块内容被永久遮住**（滚到底也看不全）。
   这里量真实高度写回变量；换行 / 进度块展开收起都会触发重新量。 */
function syncActionbarHeight() {
  const ab = document.querySelector('.actionbar');
  if (!ab) return;
  const h = Math.round(ab.getBoundingClientRect().height);
  if (h > 0) {
    document.documentElement.style.setProperty('--actionbar-h', h + 'px');
  }
}

/* ⭐ 用 ResizeObserver 盯住底栏 —— 只在 DOMContentLoaded 量一次是不够的：
   那时布局还没稳定（量到 57px），之后窄屏换行把底栏撑到 102px 却没人重量
   ⇒ main 的 padding-bottom 仍按 57px 算 ⇒ **内容仍被遮 27~109px**（实测）。
   RO 在开始观察时会立即回调一次（拿到初始尺寸），
   之后换行 / 进度块展开收起 / 字体加载 / 窗口缩放都会触发，一并覆盖。 */
function watchActionbarHeight() {
  const ab = document.querySelector('.actionbar');
  if (!ab) return;
  if (typeof ResizeObserver === 'function') {
    if (window.__abRO) { try { window.__abRO.disconnect(); } catch (e) { /* */ } }
    window.__abRO = new ResizeObserver(() => syncActionbarHeight());
    window.__abRO.observe(ab);
  }
  syncActionbarHeight();
}

/* ⭐ 全局进度的**唯一计算源**。
   原来这段只写在 poll() 里、且只喂给抽屉那一根进度条 —— 抽屉默认收起，
   跑任务时屏幕上没有任何百分比（实测反馈）。抽出来给「顶栏 / 底栏 /
   分镜卡 / 抽屉」四处共用，保证显示的是同一个数，不会两处不一致。 */
function jobProgressPct(s) {
  if (!s) return 0;
  const total = s.plan_total || 0, done = s.plan_done || 0;
  let pct = total > 0 ? (done / total) * 100 : 0;
  const j = s.job;
  if (j && j.progress && j.progress.max) {
    pct = Math.min(99, pct + (j.progress.value / j.progress.max) * (100 / Math.max(total, 1)));
  }
  if (s.pipeline_state === 'done') pct = 100;
  return Math.max(0, Math.min(100, pct));
}

/* ⭐ 把进度同步到**常驻**的几处（抽屉之外）。
   抽屉高 62vh，会把分镜卡和底栏盖住 —— 光有它等于没有进度显示。 */
function renderRunProgress(s, pct) {
  const total = s.plan_total || 0, done = s.plan_done || 0;
  const j = s.job, st = s.pipeline_state;
  const running = st === 'running';
  const pctTxt = Math.round(pct) + '%';
  const w = pct.toFixed(1) + '%';

  // 阶段名（当前跑到哪一步）
  let stageTxt = '执行中';
  if (s.current_step) {
    stageTxt = s.current_step.stage_name
      + (s.current_step.shot ? ' · 第 ' + s.current_step.shot + ' 镜' : '');
  } else if (st === 'done') { stageTxt = '全部完成'; }
  else if (st === 'error') { stageTxt = '出错'; }
  else if (st === 'stopped') { stageTxt = '已停止'; }

  // 明细行
  const sub = [];
  if (total) sub.push('步骤 ' + done + '/' + total);
  if (s.shots_total) {
    sub.push('镜头 ' + Math.min(s.shots_done || 0, s.shots_total) + '/' + s.shots_total);
  }
  if (j) {
    sub.push('耗时 ' + j.elapsed + 's');
    if (j.progress && j.progress.max) sub.push('采样 ' + j.progress.value + '/' + j.progress.max);
    if (j.current_label) sub.push(j.current_label);
  }

  // ① 顶栏 pill
  const pill = $('runPill');
  if (pill) {
    pill.hidden = !running;
    if (running) {
      const pb = $('runPillBar'), pp = $('runPillPct'), pt = $('runPillText');
      if (pb) pb.style.width = w;
      if (pp) pp.textContent = pctTxt;
      if (pt) {
        pt.textContent = s.current_step
          ? s.current_step.stage_name
            + (s.current_step.shot ? ' · 第 ' + s.current_step.shot + ' 镜' : '')
          : '执行中';
      }
    }
  }

  // ② 底栏进度条（跑完保留一会儿再收）
  const box = $('runProg');
  if (box) {
    const show = running || st === 'done';
    box.hidden = !show;
    if (show) {
      const a = $('rpStage'), b = $('rpPct'), c = $('rpBar'), d = $('rpSub');
      if (a) a.textContent = stageTxt;
      if (b) b.textContent = pctTxt;
      if (c) c.style.width = w;
      if (d) d.textContent = sub.join('　·　');
      box.classList.toggle('warn', !running && st !== 'done');
    }
  }

  // ③ 抽屉里的大号百分比
  const dp = $('drawerPct');
  if (dp) dp.textContent = pctTxt;

  // ④ 正在生成的那张分镜卡（单镜重生成时最需要）
  const card = document.querySelector('.sb-card.generating');
  if (card) {
    let pb = card.querySelector('.sb-prog');
    if (!pb) {
      pb = document.createElement('div');
      pb.className = 'sb-prog';
      pb.innerHTML = '<div class="spp-head"><span class="spp-stage">生成中</span>'
        + '<span class="spp-pct">0%</span></div><div class="rp-bar"><i></i></div>';
      const thumb = card.querySelector('.sb-thumb');
      if (thumb && thumb.parentNode) thumb.parentNode.insertBefore(pb, thumb.nextSibling);
      else card.appendChild(pb);
    }
    const sp = pb.querySelector('.spp-stage');
    const sc = pb.querySelector('.spp-pct');
    const sb = pb.querySelector('.rp-bar > i');
    if (sp) sp.textContent = (j && j.current_label) ? j.current_label : stageTxt;
    if (sc) sc.textContent = pctTxt;
    if (sb) sb.style.width = w;
  }

  // 底栏高度可能刚变了（进度块显示/隐藏）→ 同步给 main 的底部留白
  syncActionbarHeight();
}

async function poll() {
  let s;
  try { s = await api('/api/job'); }
  catch (e) { return; }

  const st = s.pipeline_state;
  const stateEl = $('drawerState');
  stateEl.textContent = STATE_LABEL[st] || st;
  // 用 class 而不是内联颜色 —— 内联色会写死浅色皮肤，深色/护眼皮肤下就瞎了
  stateEl.className = 'pill state'
    + (st === 'error' ? ' err' : st === 'done' ? ' ok' : '');

  // 进度：**只在这里算一次**，再同步到抽屉 / 底栏 / 顶栏 / 分镜卡
  const pct = jobProgressPct(s);
  $('barFill').style.width = pct.toFixed(1) + '%';
  renderRunProgress(s, pct);

  const j = s.job;
  const parts = [];
  if (total) parts.push(`步骤 ${done}/${total}`);
  if (s.current_step) {
    parts.push('当前：' + s.current_step.stage_name +
      (s.current_step.shot ? ` · 第 ${s.current_step.shot} 镜` : ''));
  }
  if (j) {
    parts.push(`耗时 ${j.elapsed}s`);
    if (j.current_label) parts.push('节点：' + j.current_label);
    if (j.progress) parts.push(`采样 ${j.progress.value}/${j.progress.max}`);
  }
  $('progressText').textContent = parts.join('　·　') || '空闲';

  // 日志（合并流水线日志与当前任务日志）
  const lines = [];
  (s.pipeline_log || []).forEach((l) => lines.push({ t: '', level: l.level, text: l.text }));
  if (j && j.log) j.log.forEach((l) => lines.push(l));
  const box = $('log');
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.innerHTML = lines.slice(-300).map((l) =>
    `<div class="l ${l.level || ''}"><span class="t">${l.t || ''}</span>${escapeHtml(l.text)}</div>`
  ).join('');
  if (atBottom) box.scrollTop = box.scrollHeight;

  // 产物：文件 + 文本（分镜表预览、提示词等）
  const outs = (j && j.outputs) || [];
  const html = [];
  outs.forEach((o, oi) => {
    (o.files || []).forEach((f) => {
      const isAbs = f.type === 'abs';
      const label = isAbs ? f.filename : f.filename;
      html.push(`<div class="o"><b>${escapeHtml(o.label)}</b>` +
        `<span class="nm" title="${escapeHtml(label)}">${escapeHtml(label)}</span>` +
        `<button data-oi="${oi}" data-fi="${escapeHtml(f.filename)}" data-abs="${isAbs ? 1 : 0}"` +
        ` data-sub="${escapeHtml(f.subfolder || '')}">打开</button></div>`);
    });
    (o.texts || []).forEach((t, ti) => {
      const short = t.length > 90 ? t.slice(0, 90) + '…' : t;
      html.push(`<div class="o"><b>${escapeHtml(o.label)}</b>` +
        `<span class="nm" title="${escapeHtml(t.slice(0, 800))}">${escapeHtml(short)}</span>` +
        `<button data-txt="${oi}:${ti}">查看</button>` +
        `<button data-copy="${oi}:${ti}">复制</button></div>`);
    });
  });
  $('outputs').innerHTML = html.join('');
  $('outputs').querySelectorAll('button[data-fi]').forEach((b) => {
    b.onclick = async () => {
      let p;
      if (b.dataset.abs === '1') {
        p = b.dataset.fi;
      } else {
        const root = ($('root').value || '').replace(/\\/g, '/').replace(/\/+$/, '');
        const name = $('drama_name').value || '我的漫剧';
        const sub = b.dataset.sub ? b.dataset.sub + '/' : '';
        // 图片落在 shots/，视频落在 clips/，按文件名粗判一下
        const fn = b.dataset.fi;
        const folder = /\.(mp4|webm|gif)$/i.test(fn) ? 'clips/' : 'shots/';
        p = `${root}/${name}/${folder}${sub}${fn}`;
      }
      await openPath(p);
    };
  });
  $('outputs').querySelectorAll('button[data-txt]').forEach((b) => {
    b.onclick = () => {
      const [oi, ti] = b.dataset.txt.split(':').map(Number);
      const o = outs[oi];
      const t = (o && o.texts && o.texts[ti]) || '';
      $('dlgHead').textContent = (o ? o.label : '') + ' · 文本输出';
      $('dlgBody').innerHTML = '<pre style="white-space:pre-wrap">' + escapeHtml(t) + '</pre>';
      $('dlg').showModal();
    };
  });
  $('outputs').querySelectorAll('button[data-copy]').forEach((b) => {
    b.onclick = async () => {
      const [oi, ti] = b.dataset.copy.split(':').map(Number);
      const t = (outs[oi] && outs[oi].texts && outs[oi].texts[ti]) || '';
      try { await navigator.clipboard.writeText(t); setBanner('已复制到剪贴板', 'ok');
        setTimeout(() => setBanner(''), 2500); } catch (e) { /* 忽略 */ }
    };
  });

  if (s.job_errors && s.job_errors.length) {
    setBanner('✘ ' + s.job_errors[s.job_errors.length - 1], 'err');
  }

  if (st !== 'running') {
    stopPolling();
    refreshEpisode();
    if (st === 'done') setBanner('✔ 全部完成', 'ok');
    // 跑完把底栏进度条留 5 秒（让人看到 100%），再收起
    setTimeout(() => {
      const b = $('runProg');
      if (b && !busy) b.hidden = true;
    }, 5000);
    // ⭐ 跑完自动刷新分镜：区一产出的提示词 / 区二产出的画面必须**立刻显示在分镜卡里**，
    //    否则用户以为「跑完了但什么都没发生」（实测反馈）。
    //    完成 / 出错 / 停止都刷 —— 部分成功也要能看见。
    //    ⚠️ 有未保存改动时不覆盖（避免丢掉用户正在编辑的内容）。
    if (!SHOTS_DIRTY) await reloadShots(true);
  }
}

function escapeHtml(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

async function refreshEpisode() {
  try {
    const b = await api('/api/bootstrap');
    BOOT.episode = b.episode; BOOT.workflow = b.workflow;
    renderEpisode(); renderWorkflow(b.workflow); renderComfy(!!b.comfy.ok, b.comfy.desc);
  } catch (e) { /* ignore */ }
}

async function openPath(p) {
  try { await api('/api/open', { method: 'POST', body: JSON.stringify({ path: p }) }); }
  catch (e) { setBanner('打开失败：' + e.message, 'err'); }
}

/* ── 抽屉 ─────────────────────────────────────────────── */
function openDrawer() { $('drawer').classList.add('open'); }

/* ── 自检 / 预览 ──────────────────────────────────────── */
async function checkWorkflow() {
  const head = $('dlgHead'), body = $('dlgBody');
  head.textContent = '工作流自检';
  body.innerHTML = '检查中…';
  $('dlg').showModal();
  try {
    const j = await api('/api/workflow/check');
    const r = j.report || {};
    const errs = (j.errors || []).filter((e) => e.severity !== 'warn');
    const warns = (j.errors || []).filter((e) => e.severity === 'warn');
    let html = '';
    html += j.ok
      ? `<div class="banner ok">✔ 转换 + 校验通过（${j.nodes} 个节点，ComfyUI 会接受）</div>`
      : `<div class="banner err">✘ 发现 ${errs.length} 个阻塞问题，工作流可能无法执行</div>`;
    if (errs.length) {
      html += '<pre>' + escapeHtml(errs.map((e) =>
        `#${e.node} ${e.class_type} [${e.kind}] ${e.detail}`).join('\n')) + '</pre>';
    }
    if (warns.length) {
      html += `<div class="banner">⚠ ${warns.length} 条提醒（不影响执行，ComfyUI 也不拦）</div>`;
      html += '<pre>' + escapeHtml(warns.slice(0, 12).map((e) =>
        `#${e.node} ${e.class_type} [${e.kind}] ${e.detail}`).join('\n')) + '</pre>';
    }
    html += `<p>控件名来源：inputs[] ${r.widget_source_inputs || 0} 个 / object_info ${r.widget_source_object_info || 0} 个<br>` +
      `动态输入改名 ${(r.renamed_dynamic || []).length} 处 · 补默认值 ${(r.filled_defaults || []).length} 处 · ` +
      `丢弃尾部控件值 ${(r.dropped_widget_values || []).length} 个节点</p>`;
    html += '<p class="meta">「丢弃尾部控件值」是正常现象（ComfyUI 前端的按钮类控件不是 API 输入）。</p>';
    body.innerHTML = html;
  } catch (e) {
    body.innerHTML = '<div class="banner err">' + escapeHtml(e.message) + '</div>';
  }
}

async function previewStage() {
  const head = $('dlgHead'), body = $('dlgBody');
  head.textContent = '本步会跑什么';
  body.innerHTML = '计算中…';
  $('dlg').showModal();
  const key = (BOOT.stages && BOOT.stages[0]) ? BOOT.stages[0].key : 'zone1';
  try {
    const j = await api('/api/preview?stage=' + encodeURIComponent(key));
    body.innerHTML = `<p>阶段「${escapeHtml(j.stage)}」需要执行 <b>${j.count}</b> 个节点（整个工作流 ${j.total} 个）。</p>` +
      '<pre>' + escapeHtml(j.nodes.map((n) => `#${n.id}  ${n.type}\n      ${n.title}`).join('\n')) + '</pre>';
  } catch (e) { body.innerHTML = '<div class="banner err">' + escapeHtml(e.message) + '</div>'; }
}

/* ══════════════════════════════════════════════════════════════
   分镜工作台（本项目新增）
   —— 分镜级可干预 + 单镜重生成。
   设计要点：
     · 每镜一张卡片，直接改提示词/台词/运镜/时长/生成方式；
     · 单镜「重生成」只跑那一镜（后端靠 cache_bust 指纹保证不误伤其他镜）；
     · 卡片可拖拽排序、可增删合并；
     · 任何改动先落在本地数组，点「保存」才写盘（避免误改就落盘）。
   ══════════════════════════════════════════════════════════════ */
let SHOTS = [];                 // 本地分镜数组（唯一编辑源）
let SHOTS_DIRTY = false;        // 有未保存改动
let SB_EPISODE = '';            // 当前剧集目录（用于产物预览）
let sbDragFrom = -1;
let CAMERA_VOCAB = ['推近', '拉远', '固定', '横移'];   // 由 /api/bootstrap 下发

const GEN_MODES = [
  { v: 't2i', label: '文生图' },
  { v: 'i2i', label: '图生图' },
  { v: 't2v', label: '文生视频' },
  { v: 'i2v', label: '图生视频' },
];
const GEN_MODE_LABEL = { t2i: '文生图', i2i: '图生图', t2v: '文生视频', i2v: '图生视频' };

/* 该生成方式对应的工作流阶段 key（决定单镜重跑跑哪一段） */
function stageOfMode(m) {
  if (m === 't2v' || m === 'i2v') return 'i2v';
  return 'zone2';
}

/* 产物文件的浏览器可访问地址（经 /api/artifact 代理，限制在输出根目录内） */
function artifactUrl(p) {
  return p ? '/api/artifact?path=' + encodeURIComponent(p) : '';
}

function markShotsDirty(on) {
  SHOTS_DIRTY = on !== false;
  const b = $('sbSave');
  if (b) b.textContent = SHOTS_DIRTY ? '保存 ●' : '保存';
  if (b) b.classList.toggle('primary', true);
}

/* ⭐ 运镜下拉框：选项来自后端 CAMERA_VOCAB（读 nodes.py，单一事实来源）。
   当前值若不在词表里（比如手改过 CSV），临时补一个选项，避免静默改成第一项。 */
function cameraOptions(cur) {
  const v = (cur || '').trim();
  const list = CAMERA_VOCAB.slice();
  if (v && list.indexOf(v) < 0) list.unshift(v);
  if (!list.length) list.push('推近');
  return list.map((c) =>
    `<option value="${escapeHtml(c)}"${c === v ? ' selected' : ''}>${escapeHtml(c)}</option>`).join('');
}

/* ⭐ 节奏估算：一集多少秒。
   ⚠️ 成片里「每镜时长 = 该镜配音音频长度」（见 nodes.py shot_seconds）——
   有配音时 CSV 的「时长」列会被忽略，所以台词字数才是真正的时长决定因素。
   这里按「台词字数 ÷ 语速」估，给用户一个可判断的量级。 */
function estimateEpisodeSeconds(shots, cps) {
  const rate = cps > 0 ? cps : 4.5;
  return (shots || []).reduce((acc, s) => {
    const n = ((s && s.dialogue) || '').replace(/\s/g, '').length;
    return acc + Math.max(1.2, n / rate + 0.6);
  }, 0);
}

function updateShotsHint() {
  const el = $('shotsHint');
  const n = Number($('shots').value) || 0;
  if (!el || !n) { if (el) el.textContent = ''; return; }
  const hasDialogue = SHOTS.some((s) => ((s && s.dialogue) || '').trim());
  const perShot = 60 / n;
  let txt = `一集约 ${n} 镜 × 平均 ${perShot.toFixed(1)} 秒 ≈ 60 秒`;
  if (hasDialogue && SHOTS.length) {
    const est = estimateEpisodeSeconds(SHOTS, BOOT && BOOT.cps);
    txt += `｜按当前台词估：约 ${est.toFixed(0)} 秒（台词越短、镜越多 → 节奏越快）`;
  }
  el.textContent = txt;
}

/* ⭐ 60 秒竖屏漫剧的节奏档：把「镜头数」和「每镜大概多长」绑在一起。
   ⚠️ 成片每镜时长 = 该镜配音音频长度，所以真正的时长杠杆是**台词字数**。
   后端（nodes.py）会按「60 秒 ÷ 镜数」自动推出每镜台词上限，
   这里的 per 值与之一致，只作界面展示。 */
const PACE_PRESETS = [
  { n: 20, per: 3.0, label: '20 镜 · 慢节奏' },
  { n: 25, per: 2.4, label: '25 镜 · 标准' },
  { n: 30, per: 2.0, label: '30 镜 · 快节奏' },
];

function applyPacePreset(i) {
  const p = PACE_PRESETS[i];
  if (!p) return;
  $('shots').value = p.n;
  updateShotsHint();
  autosave();
  setBanner(`已设为「${p.label}」：${p.n} 镜，每镜约 ${p.per} 秒 → 一集约 60 秒`, 'ok');
  setTimeout(() => setBanner(''), 5000);
}

function initShotsPace() {
  const sel = $('pacePreset');
  if (sel) sel.addEventListener('change', () => {
    applyPacePreset(Number(sel.value));
    sel.value = '';               // 复位成占位项，可重复点同一档
  });
  const sc = $('shots');
  if (sc) {
    sc.addEventListener('input', updateShotsHint);
    updateShotsHint();
  }
}

/* ── 模块导航（首屏总览 + 吸顶快捷条）────────────────────────
   需求：各模块集中在首页，点哪个就跳到哪个。
   做法：一张「模块总览」网格卡 + 一条 sticky 快捷条，
        点击 → 平滑滚动到目标卡片 + 高亮闪一下。
   顺序按流水线来（先剧本、再分镜、后设定、最后输出），
   与卡片标题里的序号一致，避免用户对不上号。 */
const MODULES = [
  { id: 'scriptCard', num: '1', name: '剧本 / 小说', desc: '粘贴或拖入剧本，整条流水线的起点' },
  { id: 'shotboard',  num: '★', name: '分镜工作台',   desc: '逐镜改提示词 / 运镜，单镜重生成' },
  { id: 'cardSetup',  num: '2', name: '基本设定',     desc: '剧名、题材、分镜数、角色设定' },
  { id: 'cardStyle',  num: '3', name: '画面风格',     desc: '43 种画风预设 + 画风串' },
  { id: 'cardLlm',    num: '4', name: '文本解析模型', desc: '剧本 → 分镜表用的大模型' },
  { id: 'cardImage',  num: '5', name: '生图 / 生视频', desc: '出图厂商、引擎与云端 API' },
  { id: 'cardOutput', num: '6', name: '输出与配音',   desc: '输出目录、成片尺寸、配音' },
  { id: 'cardEpisode', num: '▤', name: '当前剧集',    desc: '打开剧集目录与分镜表' },
];

/* 顶栏高度 + 吸顶条高度：滚动定位时要留出这两段，
   否则标题会被吸顶条盖住（看起来像「跳错位置」）。 */
function modNavOffset() {
  const top = document.querySelector('.topbar');
  const bar = $('modNavBar');
  return (top ? top.offsetHeight : 0) + (bar ? bar.offsetHeight : 0) + 8;
}

function scrollToModule(id) {
  const el = $(id);
  if (!el) return false;
  const main = document.querySelector('main');
  const y = el.getBoundingClientRect().top
    - (main ? main.getBoundingClientRect().top : 0)
    + (main ? main.scrollTop : 0) - modNavOffset();
  if (main) main.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
  else el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  // 高亮闪一下，明确「跳到了这里」
  el.classList.remove('mod-flash');
  void el.offsetWidth;                 // 强制重排，让动画能重复触发
  el.classList.add('mod-flash');
  setTimeout(() => el.classList.remove('mod-flash'), 1200);
  setActiveModule(id);
  return true;
}

function setActiveModule(id) {
  const bar = $('modNavBarList');
  if (!bar) return;
  [...bar.children].forEach((b) => b.classList.toggle('active', b.dataset.mod === id));
}

/* 滚动时高亮「当前所在模块」——取最靠近吸顶条下沿的那个 */
function initModNavSpy() {
  const main = document.querySelector('main');
  if (!main) return;
  let ticking = false;
  const onScroll = () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => {
      ticking = false;
      const line = main.getBoundingClientRect().top + modNavOffset() + 4;
      let cur = MODULES[0].id;
      for (const m of MODULES) {
        const el = $(m.id);
        if (el && el.getBoundingClientRect().top <= line) cur = m.id;
      }
      setActiveModule(cur);
    });
  };
  main.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}

function initModNav() {
  const grid = $('modNavGrid');
  const list = $('modNavBarList');
  if (!grid && !list) return;
  MODULES.forEach((m) => {
    if (grid) {
      const b = document.createElement('button');
      b.className = 'modnav-item';
      b.type = 'button';
      b.dataset.mod = m.id;
      b.innerHTML = `<span class="mn-num">${escapeHtml(m.num)}</span>`
        + `<span class="mn-t">${escapeHtml(m.name)}</span>`
        + `<span class="mn-d">${escapeHtml(m.desc)}</span>`;
      b.onclick = () => scrollToModule(m.id);
      grid.appendChild(b);
    }
    if (list) {
      const b = document.createElement('button');
      b.className = 'mnb-item';
      b.type = 'button';
      b.dataset.mod = m.id;
      b.innerHTML = `<span class="mn-num">${escapeHtml(m.num)}</span>${escapeHtml(m.name)}`;
      b.onclick = () => scrollToModule(m.id);
      list.appendChild(b);
    }
  });
  initModNavSpy();
}

function renderShots() {
  const grid = $('sbGrid');
  if (!grid) return;
  $('sbCount').textContent = SHOTS.length + ' 镜';
  grid.innerHTML = '';
  if (!SHOTS.length) {
    grid.innerHTML = '<div class="sb-empty">还没有分镜。<br>'
      + '先在上面填剧本、点「剧本 → 分镜」，或直接点「＋ 新增一镜」手动写。</div>';
    return;
  }
  SHOTS.forEach((s, i) => grid.appendChild(shotCard(s, i)));
}

function shotCard(s, i) {
  const el = document.createElement('div');
  el.className = 'sb-card';
  el.dataset.idx = i;
  const art = s.artifact || {};
  const mode = s.gen_mode || 't2i';
  const st = s.status || (art.has_image ? 'done' : 'empty');
  const stLabel = { empty: '未生成', done: '已完成', generating: '生成中', failed: '失败' }[st] || st;
  // ⭐ 按钮文案随状态变：没画面 = 首次「生成」，有画面才是「重生成」——
  //    否则新镜只有「重生成此镜」，用户以为没有生成入口（实测反馈）。
  const hasArt = !!(art.has_image || art.has_video);

  const thumb = art.image
    ? `<img src="${artifactUrl(art.image)}" alt="镜${i + 1}" loading="lazy">`
    : (art.video ? `<span class="ph">已生成视频<br>（无静图）</span>` : `<span class="ph">还没有画面</span>`);
  const verTag = (art.versions && art.versions.length > 1)
    ? `<span class="ver">v${art.versions[art.versions.length - 1].v}</span>` : '';

  el.innerHTML = `
    <div class="sb-card-head">
      <span class="sb-no" draggable="true" title="拖我排序">镜 ${i + 1}</span>
      <span class="sb-badges">
        <span class="sb-badge">${GEN_MODE_LABEL[mode] || mode}</span>
        ${art.has_voice ? '<span class="sb-badge">配音</span>' : ''}
        ${consBadgeFor(s)}
        <span class="sb-badge ${st === 'done' ? 'ok' : (st === 'failed' ? 'err' : (st === 'generating' ? 'warn' : ''))}">${stLabel}</span>
      </span>
    </div>
    <div class="sb-thumb">${thumb}${verTag}</div>
    ${consNoteFor(s)}
    <div class="sb-body">
      <label class="sb-field"><span>画面提示词</span>
        <textarea data-k="prompt" rows="3">${escapeHtml(s.prompt || '')}</textarea></label>
      <label class="sb-field"><span>台词</span>
        <input type="text" data-k="dialogue" value="${escapeHtml(s.dialogue || '')}"></label>
      <div class="sb-row3">
        <label class="sb-field"><span>运镜</span>
          <select data-k="camera">${cameraOptions(s.camera)}</select></label>
        <label class="sb-field"><span>时长(秒)</span>
          <input type="number" data-k="seconds" step="0.1" min="0.5" max="60" value="${s.seconds || 4}"></label>
        <label class="sb-field"><span>方式</span>
          <select data-k="gen_mode">${GEN_MODES.map((m) =>
            `<option value="${m.v}"${m.v === mode ? ' selected' : ''}>${m.label}</option>`).join('')}</select></label>
      </div>
      ${refImageField(s, i, mode)}
    </div>
    <div class="sb-actions">
      <button class="sb-gen grow" data-act="gen"
        title="${hasArt ? '只重跑这一镜，其余镜不受影响' : '按上面的提示词生成这一镜的画面（只跑这一镜）'}"
        >${hasArt ? '重生成此镜' : '▶ 生成此镜'}</button>
      <button data-act="add" title="在后面插入一镜">＋</button>
      <button data-act="split" title="从中间拆成两镜">拆分</button>
      <button data-act="merge" title="与下一镜合并">合并</button>
      <button data-act="up" title="上移">↑</button>
      <button data-act="down" title="下移">↓</button>
      <button class="sb-del" data-act="del" title="删除此镜">✕</button>
    </div>`;

  // 字段改动 → 写回本地数组（不立即落盘）
  el.querySelectorAll('[data-k]').forEach((f) => {
    f.addEventListener('input', () => {
      const k = f.dataset.k;
      SHOTS[i][k] = (k === 'seconds') ? Number(f.value) : f.value;
      markShotsDirty(true);
      if (k === 'gen_mode') { /* 重画角标 */ renderShots(); }
    });
  });

  // 操作按钮
  el.querySelectorAll('[data-act]').forEach((b) => {
    b.addEventListener('click', () => shotAction(b.dataset.act, i));
  });

  // ⭐ 参考素材（定妆照多槽 / 场景图 / 参考视频）：选择 / 素材库 / 片段 / 清除 / 增删
  //    写回 SHOTS[i][refKey]（用闭包里的 i，不依赖 dataset）。
  el.querySelectorAll('[data-ref-act="pick"]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const file = el.querySelector(
        '.sb-ref-file[data-ref-key="' + btn.dataset.refKey + '"]'
        + '[data-slot-index="' + (btn.dataset.slotIndex || '') + '"]');
      if (file) file.click();
    });
  });
  el.querySelectorAll('.sb-ref-file').forEach((file) => {
    file.addEventListener('change', () => {
      const f = file.files && file.files[0];
      file.value = '';                    // 允许连续选同一个文件
      if (!f) return;
      const kind = file.dataset.refKind || 'char';
      const si = file.dataset.slotIndex;
      if (kind === 'char') {
        // 定妆照：有槽位号 → 替换该槽；没有 → 追加新角色
        if (si === undefined || si === '') uploadRefImage(i, f, 'char', { append: true });
        else uploadRefImage(i, f, 'char', { index: Number(si) });
      } else {
        uploadRefImage(i, f, kind, {});
      }
    });
  });
  el.querySelectorAll('[data-ref-act="clear"]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.refKey;
      const si = btn.dataset.slotIndex;
      if (key === 'ref_image') {
        const arr = charNames(SHOTS[i]);
        arr[Number(si)] = '';             // 只清这一槽（留空槽，不塌陷）
        SHOTS[i].ref_image = arr;
      } else {
        SHOTS[i][key] = '';
      }
      markShotsDirty(true);
      renderShots();
    });
  });
  el.querySelectorAll('[data-ref-act="addchar"]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const arr = charNames(SHOTS[i]);
      arr.push('');                       // 新增一个空角色槽
      SHOTS[i].ref_image = arr;
      markShotsDirty(true);
      renderShots();
    });
  });
  el.querySelectorAll('[data-ref-act="delchar"]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const arr = charNames(SHOTS[i]);
      arr.splice(Number(btn.dataset.slotIndex), 1);
      SHOTS[i].ref_image = arr.length ? arr : [''];   // 至少留一个空槽
      markShotsDirty(true);
      renderShots();
    });
  });
  // 素材库下拉：选中已有素材 → 直接挂到该槽（不重复上传）
  el.querySelectorAll('[data-ref-act="lib"]').forEach((sel) => {
    sel.addEventListener('change', () => {
      const n = sel.value;
      sel.value = '';
      if (!n) return;
      const key = sel.dataset.refKey;
      if (key === 'ref_image') {
        const arr = charNames(SHOTS[i]);
        const si = sel.dataset.slotIndex;
        if (si === undefined || si === '') arr.push(n); else arr[Number(si)] = n;
        SHOTS[i].ref_image = arr;
      } else {
        SHOTS[i][key] = n;
      }
      markShotsDirty(true);
      renderShots();
      setBanner(`镜 ${i + 1} 已挂载素材：${n}`, 'ok');
    });
  });
  // 已生成片段 → 注册为该镜参考视频（后端建硬链接，不复制大文件）
  el.querySelectorAll('[data-ref-act="clip"]').forEach((sel) => {
    sel.addEventListener('change', () => {
      const n = sel.value;
      sel.value = '';
      if (n) pickClipRefVideo(i, n);
    });
  });

  // 拖拽排序
  const handle = el.querySelector('.sb-no');
  handle.addEventListener('dragstart', (e) => {
    sbDragFrom = i; el.classList.add('dragging');
    try { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(i)); } catch (err) { /* */ }
  });
  handle.addEventListener('dragend', () => { el.classList.remove('dragging'); sbDragFrom = -1; });
  el.addEventListener('dragover', (e) => { e.preventDefault(); el.classList.add('drop-target'); });
  el.addEventListener('dragleave', () => el.classList.remove('drop-target'));
  el.addEventListener('drop', (e) => {
    e.preventDefault(); el.classList.remove('drop-target');
    const from = sbDragFrom >= 0 ? sbDragFrom : Number(e.dataTransfer.getData('text/plain'));
    if (!isNaN(from) && from !== i) { moveShotLocal(from, i); }
  });
  return el;
}

/* ⭐ 逐镜参考素材控件（一致性「链路打通」的最后一环）
   · 定妆照（**可增删**，一个场景多个人物）→ 取镜 ref_image → 出图引擎主图槽
   · 场景图（单张）                        → 取镜 ref_scene → Gemini image_2
   · 参考视频（单条）                      → 取镜 ref_video → D 组参考生视频引擎
   仅对图生图 / 图生视频 / 参考生视频有实际意义 —— 文生模式下留空即可，
   但允许先选好，等用户把方式切过去时立刻生效。 */
const REF_IMG_EXTS = ['.png', '.jpg', '.jpeg', '.webp', '.bmp'];
const REF_VID_EXTS = ['.mp4', '.mov', '.webm', '.mkv', '.avi', '.m4v'];

/* 本剧集的参考素材库（已上传的图/视频 + 已生成的片段）。
   ⚠️ 拉不到必须静默降级：素材库只是「省一次上传」的便利，不能挡住上传。 */
const REF_LIB = { character: [], scene: [], video: [], clips: [] };
let REF_LIB_LOADED = false;

async function loadRefLib() {
  try {
    const j = await api('/api/ref/list');
    REF_LIB.character = j.character || [];
    REF_LIB.scene = j.scene || [];
    REF_LIB.video = j.video || [];
    REF_LIB.clips = (j.clips || []).map((c) => (c && c.name) || c).filter(Boolean);
    REF_LIB_LOADED = true;
  } catch (e) { /* 静默降级 */ }
  return REF_LIB;
}

/* 该镜的定妆照名字列表。
   ⚠️ **恒返回至少一个元素**（空时是 ['']）—— 界面在没有定妆照时也会渲染
   1 个空槽（见 charSlotsHtml 的 fallback）。如果这里返回 []，模型与视图就
   不一致：点「＋ 新增角色」把 [] 变成 ['']，界面仍是 1 行 → 看起来点了没反应。
   （实测踩到，D 层 DOM 测试断言「槽数 +1」时暴露。）
   ⚠️ 保留空串 —— 空槽是有意义的占位，落盘时（saveShots）再过滤。
   ⚠️ 兼容三种历史形态：数组 / "a|b|c" 字符串 / 单个文件名。 */
function charNames(s) {
  const v = s && s.ref_image;
  if (Array.isArray(v)) return v.length ? v.map((x) => String(x == null ? '' : x)) : [''];
  if (typeof v === 'string' && v) return v.split('|').map((x) => x.trim());
  return v ? [String(v)] : [''];
}

function refImageField(s, i, mode) {
  const needed = (mode === 'i2i' || mode === 'i2v');
  const hint = needed
    ? '图生图/视频建议至少给定妆照，否则人物会漂；一个场景多个人物就加多个角色槽'
    : '文生模式下留空即可；切成图生图/视频后自动启用';
  return `
    <div class="sb-refbox${needed ? ' needed' : ''}">
      ${charSlotsHtml(s, i)}
      ${plainSlotHtml(s, i, { key: 'ref_scene', kind: 'scene', sub: 'scene',
                              label: '场景图', em: '（锁环境）', media: 'image' })}
      ${plainSlotHtml(s, i, { key: 'ref_video', kind: 'video', sub: 'video',
                              label: '参考视频', em: '（参考生视频）', media: 'video' })}
      <div class="sb-ref-hint">${hint}</div>
    </div>`;
}

/* 素材库下拉选项（当前值不重复列出） */
function refLibOptions(list, cur) {
  return (list || []).filter((n) => n && n !== cur)
    .map((n) => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join('');
}

/* ── 定妆照：可增删的角色槽列表 ── */
function charSlotsHtml(s, i) {
  const names = charNames(s);                 // 恒 ≥1 个元素
  const slots = names;
  const canDel = slots.length > 1;
  const rows = slots.map((n, k) => charSlotHtml(i, k, n, canDel)).join('');
  const filled = names.filter(Boolean).length;
  return `
    <div class="sb-ref-head">
      <span>定妆照<em>（锁人物 · 一个场景可多人）</em></span>
      <span class="sb-ref-state">${filled ? filled + ' 个角色' : '未选'}</span>
    </div>
    <div class="sb-char-list">${rows}</div>
    <div class="sb-ref-row sb-char-foot">
      <button class="ghost sb-ref-add" data-ref-act="addchar" data-idx="${i}">＋ 新增角色</button>
    </div>`;
}

function charSlotHtml(i, k, name, canDel) {
  const cur = name || '';
  const thumb = cur
    ? `<img class="sb-ref-thumb" src="${artifactUrl(SB_EPISODE ? joinPath(SB_EPISODE, 'refs', 'character', cur) : cur)}" alt="角色${k + 1}" loading="lazy" onerror="this.style.display='none'">`
    : '';
  const opts = refLibOptions(REF_LIB.character, cur);
  return `
    <div class="sb-ref-row sb-char-row">
      ${thumb}
      <span class="sb-char-no">角色 ${k + 1}</span>
      <button class="ghost sb-ref-pick" data-ref-act="pick" data-ref-key="ref_image"
              data-ref-kind="char" data-slot-index="${k}" data-idx="${i}">选择图片…</button>
      <select class="sb-ref-lib" data-ref-act="lib" data-ref-key="ref_image"
              data-ref-kind="char" data-slot-index="${k}" data-idx="${i}"${opts ? '' : ' disabled'}>
        <option value="">素材库…</option>${opts}
      </select>
      <button class="ghost sb-ref-clr" data-ref-act="clear" data-ref-key="ref_image"
              data-slot-index="${k}" data-idx="${i}"${cur ? '' : ' disabled'}>清除</button>
      <button class="ghost sb-ref-del" data-ref-act="delchar" data-slot-index="${k}" data-idx="${i}"
              title="删除此角色槽"${canDel ? '' : ' disabled'}>✕</button>
      <input type="file" class="hidden sb-ref-file" data-ref-key="ref_image"
             data-ref-kind="char" data-slot-index="${k}" data-idx="${i}"
             accept=".png,.jpg,.jpeg,.webp,.bmp,image/*">
    </div>`;
}

/* ── 场景图 / 参考视频：单槽 ── */
function plainSlotHtml(s, i, slot) {
  const cur = s[slot.key] || '';
  const isVideo = slot.media === 'video';
  const src = cur
    ? artifactUrl(SB_EPISODE ? joinPath(SB_EPISODE, 'refs', slot.sub, cur) : cur)
    : '';
  const thumb = !cur ? '' : (isVideo
    ? `<video class="sb-ref-thumb" src="${src}" muted playsinline preload="metadata" onerror="this.style.display='none'"></video>`
    : `<img class="sb-ref-thumb" src="${src}" alt="${slot.label}" loading="lazy" onerror="this.style.display='none'">`);
  const opts = refLibOptions(isVideo ? REF_LIB.video : REF_LIB[slot.sub], cur);
  const clips = isVideo ? REF_LIB.clips.filter((n) => n && n !== cur) : [];
  const clipSel = clips.length
    ? `<select class="sb-ref-lib" data-ref-act="clip" data-idx="${i}">
         <option value="">从已生成片段选…</option>${clips.map((n) => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join('')}
       </select>`
    : '';
  return `
    <div class="sb-ref-head">
      <span>${slot.label}<em>${slot.em}</em></span>
      <span class="sb-ref-state">${cur ? escapeHtml(cur) : '未选'}</span>
    </div>
    <div class="sb-ref-row">
      ${thumb}
      <button class="ghost sb-ref-pick" data-ref-act="pick" data-ref-key="${slot.key}"
              data-ref-kind="${slot.kind}" data-idx="${i}">${isVideo ? '上传视频…' : '选择图片…'}</button>
      ${clipSel}
      ${opts ? `<select class="sb-ref-lib" data-ref-act="lib" data-ref-key="${slot.key}"
                 data-ref-kind="${slot.kind}" data-idx="${i}"><option value="">素材库…</option>${opts}</select>` : ''}
      <button class="ghost sb-ref-clr" data-ref-act="clear" data-ref-key="${slot.key}"
              data-idx="${i}"${cur ? '' : ' disabled'}>清除</button>
      <input type="file" class="hidden sb-ref-file" data-ref-key="${slot.key}"
             data-ref-kind="${slot.kind}" data-idx="${i}"
             accept="${isVideo ? '.mp4,.mov,.webm,.mkv,.avi,.m4v,video/*' : '.png,.jpg,.jpeg,.webp,.bmp,image/*'}">
    </div>`;
}

/* 拼接剧集目录与子路径（统一成 /，避免 Windows 反斜杠在 URL 里出问题）。
   ⚠️ 必须支持**任意段数**：双槽参考图是 4 段（剧集目录/refs/<kind>/文件名），
   早期 3 参签名会把第 4 段（文件名）静默丢掉 → 缩略图 URL 指向目录、图片永远不显示。 */
function joinPath(...parts) {
  return parts.filter((x) => x !== undefined && x !== null && x !== '')
              .join('/').replace(/\\/g, '/').replace(/\/{2,}/g, '/');
}

/* 把选中的素材读成 base64 传给后端，落到 <剧集目录>/refs/<kind>/ 并记进该镜元数据。
   kind: 'char'=定妆照（多张）/ 'scene'=场景图 / 'video'=参考视频。
   opts.index  → 定妆照替换第 n 个角色槽
   opts.append → 定妆照追加一个新角色槽 */
async function uploadRefImage(idx, file, kind, opts) {
  const s = SHOTS[idx];
  if (!s || !file) return;
  opts = opts || {};
  const isVideo = (kind === 'video');
  const label = isVideo ? '参考视频' : (kind === 'char' ? '定妆照' : '场景图');
  const exts = isVideo ? REF_VID_EXTS : REF_IMG_EXTS;
  const capMB = isVideo ? 200 : 24;
  const ext = (file.name.match(/\.[^.]+$/) || [''])[0].toLowerCase();
  if (exts.indexOf(ext) < 0) {
    setBanner((isVideo ? '不支持的视频格式：' : '不支持的图片格式：') + (ext || '无扩展名'), 'err');
    return;
  }
  if (file.size > capMB * 1024 * 1024) {
    setBanner((isVideo ? '视频' : '图片') + '超过 ' + capMB + ' MB', 'err');
    return;
  }
  try {
    const b64 = await fileToBase64(file);
    const body = { shot: idx + 1, name: file.name, b64, kind };
    if (opts.index !== undefined && opts.index !== null) body.index = opts.index;
    if (opts.append) body.append = true;
    const j = await api('/api/ref/upload', { method: 'POST', body: JSON.stringify(body) });
    if (kind === 'char') {
      // 后端返回该镜定妆照列表（可能是多张）→ 直接用它的顺序回写，避免与后端错位
      const arr = Array.isArray(j.value) ? j.value.slice() : (j.value ? [j.value] : []);
      s.ref_image = arr.length ? arr : [''];
    } else {
      s[kind === 'video' ? 'ref_video' : 'ref_scene'] = j.name || file.name;
    }
    REF_LIB_LOADED = false;               // 素材库已变，重新拉一次让下拉框更新
    markShotsDirty(true);
    renderShots();
    loadRefLib().then(() => renderShots());
    setBanner(`镜 ${idx + 1} ${label}已上传：${j.name || file.name}`, 'ok');
  } catch (e) {
    setBanner(label + '上传失败：' + e.message, 'err');
  }
}

/* 已生成片段 → 该镜参考视频（后端把片段硬链接到 refs/video/ 并记元数据） */
async function pickClipRefVideo(idx, clipName) {
  const s = SHOTS[idx];
  if (!s || !clipName) return;
  try {
    const j = await api('/api/ref/pick_clip', { method: 'POST', body: JSON.stringify({
      shot: idx + 1, name: clipName,
    }) });
    s.ref_video = j.name || clipName;
    REF_LIB_LOADED = false;
    markShotsDirty(true);
    renderShots();
    setBanner(`镜 ${idx + 1} 参考视频 ← 已生成片段：${s.ref_video}`, 'ok');
  } catch (e) {
    setBanner('挂载片段失败：' + e.message, 'err');
  }
}

/* FileReader → base64（去掉 data:...;base64, 前缀，后端只认纯 base64） */
function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => {
      const v = String(r.result || '');
      const k = v.indexOf('base64,');
      resolve(k >= 0 ? v.slice(k + 7) : v);
    };
    r.onerror = () => reject(new Error('读取文件失败'));
    r.readAsDataURL(file);
  });
}

/* ══════════════════════════════════════════════════════════════════════
   ⭐ 剧情结构体检（NTS）—— 情绪曲线 + 节奏诊断 + 角色出场
      学习竞品 StoryHub 的 `nts/emotion_curve`、`nts/character/relation_graph`。
      定位：**生成画面之前**的骨架体检。短剧成败在情绪节奏，不在画面质量 ——
      出完 20 张图才发现节奏是平的，返工成本是这里的几十倍。
      ⚠️ 只提示，不阻断：没有情绪数据时给出「怎么产生」的指引，不报错。
   ══════════════════════════════════════════════════════════════════════ */
let NTS = null;                      // 最近一次体检结果

async function runNts() {
  const btn = $('sbNts');
  if (btn) { btn.disabled = true; btn.textContent = '体检中…'; }
  try {
    const rep = await api('/api/nts');
    NTS = rep;
    renderNts(rep);
    const e = (rep && rep.emotion) || {};
    if (!rep || !rep.available) {
      setBanner('剧情体检：' + (e.summary || '暂无情绪数据'), 'warn');
    } else if (e.ok) {
      setBanner('剧情体检通过：' + (e.summary || ''), 'ok');
    } else {
      setBanner('剧情体检：' + (e.summary || '有建议待处理'), 'warn');
    }
    renderShots();     // 卡片上的情绪角标要重画
  } catch (err) {
    setBanner('剧情体检失败：' + err.message, 'err');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '剧情体检'; }
  }
}

/* 情绪曲线 SVG。x = 镜序，y = 情绪强度(1~5)。
   ⭐ 颜色全部从 CSS 变量取（跟随明暗主题），不写死 —— 否则换肤后曲线看不清。 */
function emotionCurveSvg(pts) {
  if (!pts || !pts.length) return '';
  const W = 620, H = 118, PL = 30, PR = 12, PT = 12, PB = 22;
  const iw = W - PL - PR, ih = H - PT - PB;
  const n = pts.length;
  const cs = getComputedStyle(document.documentElement);
  const v = (k, d) => (cs.getPropertyValue(k) || d).trim() || d;
  const cLine = v('--accent', '#3b6ef5');
  const cPeak = v('--err', '#d64545');
  const cDip = v('--dim', '#6b7488');
  const cGrid = v('--line', '#e2e6ee');
  const cTxt = v('--dim-2', '#9aa3b5');
  const cBg = v('--panel-3', '#f7f9fd');
  const x = (i) => PL + (n === 1 ? iw / 2 : (iw * i) / (n - 1));
  const y = (e) => PT + ih - ((Math.max(1, Math.min(5, e)) - 1) / 4) * ih;
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" preserveAspectRatio="none" role="img" aria-label="情绪曲线">`;
  s += `<rect x="0" y="0" width="${W}" height="${H}" rx="6" fill="${cBg}"/>`;
  // 网格：1~5 五条水平线
  for (let e = 1; e <= 5; e++) {
    s += `<line x1="${PL}" y1="${y(e).toFixed(1)}" x2="${W - PR}" y2="${y(e).toFixed(1)}" stroke="${cGrid}" stroke-width="1"/>`;
    s += `<text x="${PL - 6}" y="${(y(e) + 3.5).toFixed(1)}" font-size="9" fill="${cTxt}" text-anchor="end">${e}</text>`;
  }
  // 面积 + 折线
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.emotion).toFixed(1)}`).join(' ');
  s += `<path d="${line} L${x(n - 1).toFixed(1)},${(PT + ih).toFixed(1)} L${x(0).toFixed(1)},${(PT + ih).toFixed(1)} Z" fill="${cLine}" opacity=".10"/>`;
  s += `<path d="${line}" fill="none" stroke="${cLine}" stroke-width="2" stroke-linejoin="round"/>`;
  // 数据点：高潮红、低谷灰、普通蓝
  pts.forEach((p, i) => {
    const col = p.is_peak ? cPeak : (p.is_dip ? cDip : cLine);
    const r = (p.is_peak || p.is_dip) ? 4 : 2.6;
    s += `<circle cx="${x(i).toFixed(1)}" cy="${y(p.emotion).toFixed(1)}" r="${r}" fill="${col}">`
      + `<title>镜 ${p.idx}｜情绪 ${p.emotion}${p.is_peak ? '（爆点）' : ''}${p.is_dip ? '（低谷）' : ''}\n${escapeHtml(p.text || '')}</title></circle>`;
  });
  // 镜号（点太密时抽稀，避免糊成一团）
  const step = Math.max(1, Math.ceil(n / 14));
  pts.forEach((p, i) => {
    if (i % step) return;
    s += `<text x="${x(i).toFixed(1)}" y="${H - 7}" font-size="9" fill="${cTxt}" text-anchor="middle">${p.idx}</text>`;
  });
  s += '</svg>';
  return s;
}

function renderNts(rep) {
  const panel = $('sbNtsPanel');
  if (!panel) return;
  if (!rep) { panel.hidden = true; panel.innerHTML = ''; return; }
  const e = rep.emotion || {};
  const ppl = rep.people || {};
  panel.hidden = false;

  if (!rep.available) {
    panel.innerHTML = `<div class="nts-head"><span class="cons-tag">暂无数据</span>
      <span class="cons-title">${escapeHtml(e.summary || '还没有情绪数据')}</span>
      <span class="cons-close" data-nts="close">✕</span></div>
      <div class="cons-note">情绪/角色数据由「剧本 → 分镜表」自动产出。先跑一次区一，这里就会显示这一集的节奏曲线。</div>`;
    panel.querySelector('[data-nts="close"]').onclick = () => { panel.hidden = true; };
    return;
  }

  const sc = e.score == null ? null : e.score;
  const tagCls = e.ok ? 'ok' : 'warn';
  const bits = [];
  if (e.peak != null) bits.push(`峰值 ${e.peak}`);
  if (e.dip != null) bits.push(`低谷 ${e.dip}`);
  if (e.peaks) bits.push(`${e.peaks} 个爆点`);
  if (e.total) bits.push(`${e.covered}/${e.total} 镜有标注`);

  let html = `<div class="nts-head">
      <span class="cons-tag ${tagCls}">节奏${sc == null ? '' : ' ' + sc}</span>
      <span class="cons-title">情绪曲线</span>
      <span class="nts-meta">${bits.map(escapeHtml).join(' · ')}</span>
      <span class="cons-close" data-nts="close">✕</span>
    </div>`;
  html += `<div class="nts-curve">${emotionCurveSvg(e.points)}</div>`;

  const warns = (e.issues || []).filter((x) => x.level === 'warn');
  const infos = (e.issues || []).filter((x) => x.level !== 'warn');
  if (warns.length) {
    html += '<div class="cons-outliers"><b>节奏建议</b><ul class="nts-list">'
      + warns.map((x) => `<li>${escapeHtml(x.text)}</li>`).join('') + '</ul></div>';
  } else if (e.points && e.points.length) {
    html += '<div class="cons-meta">✔ 节奏没有明显问题：有钩子、有爆点、有起伏。</div>';
  }
  if (infos.length) {
    html += '<div class="cons-meta">' + infos.map((x) => escapeHtml(x.text)).join('<br>') + '</div>';
  }

  // 角色出场
  const list = ppl.people || [];
  if (list.length) {
    const chips = list.map((p) =>
      `<span class="nts-chip" title="出场镜：${p.shots.join('、')}">${escapeHtml(p.name)}<b>${p.count}</b></span>`).join('');
    html += `<div class="nts-people"><span class="nts-people-t">角色出场</span>${chips}</div>`;
  }
  if ((rep.missing || []).length) {
    html += `<div class="cons-note">角色设定里写了但本集没出现：<b>${rep.missing.map(escapeHtml).join('、')}</b>`
      + ` —— 可能是拆镜漏了人，也可能是这个角色还没到出场的时候。</div>`;
  }
  panel.innerHTML = html;
  panel.querySelector('[data-nts="close"]').onclick = () => { panel.hidden = true; };
}

/* ⭐ 一致性检查（P2-1 生成后校验）
   把后端算出的「哪几镜可能漂了」直接标到卡片上 + 顶部汇总。
   ⚠️ 定位是**路标不是判决**：绝不据此阻断任何操作，只提示该看哪几张。 */
let CONS = null;                 // 最近一次校验结果

async function runConsistency() {
  const btn = $('sbCheck');
  if (btn) { btn.disabled = true; btn.textContent = '检查中…'; }
  try {
    const rep = await api('/api/consistency');
    CONS = rep;
    renderConsistency(rep);
    // ⚠️ 必须重画卡片：角标/说明是画在卡片上的，不重画的话
    //    面板显示了「1 镜差异较大」但卡片上一个标记都没有（实测踩到）。
    //    重画是安全的：卡片内容全部来自 SHOTS（唯一编辑源），
    //    用户已输入的内容早已写回 SHOTS，不会丢。
    renderShots();
    const s = (rep && rep.summary) || {};
    if (!rep || !rep.available) {
      setBanner('一致性检查不可用：' + ((rep && rep.reason) || '未知原因'), 'warn');
    } else if (s.verdict === 'skip') {
      setBanner(s.headline || '没有可校验的镜', 'warn');
    } else if (s.verdict === 'ok') {
      setBanner(s.headline || '各镜与参考图一致', 'ok');
    } else {
      setBanner(s.headline || '有镜需要复核', 'warn');
    }
  } catch (e) {
    setBanner('一致性检查失败：' + e.message, 'err');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '一致性检查'; }
  }
}

const CONS_LEVEL_LABEL = { ok: '一致', warn: '有偏差', bad: '差异大', skip: '未校验' };

function renderConsistency(rep) {
  const panel = $('sbConsPanel');
  if (!panel) return;
  if (!rep) { panel.hidden = true; panel.innerHTML = ''; return; }
  if (!rep.available) {
    panel.hidden = false;
    panel.innerHTML = `<div class="cons-head"><span class="cons-tag warn">不可用</span>
      <span class="cons-title">${escapeHtml(rep.reason || '环境不支持')}</span></div>`;
    return;
  }
  const s = rep.summary || {};
  const v = s.verdict || 'skip';
  const th = rep.thresholds || {};
  const bits = [];
  if (s.checked) bits.push(`校验 ${s.checked} 镜`);
  if (s.ok) bits.push(`${s.ok} 一致`);
  if (s.warn) bits.push(`${s.warn} 有偏差`);
  if (s.bad) bits.push(`${s.bad} 差异大`);
  if (s.skipped) bits.push(`${s.skipped} 未校验`);
  const stats = [];
  if (s.median != null) stats.push(`中位 ${s.median.toFixed(3)}`);
  if (s.min != null) stats.push(`最低 ${s.min.toFixed(3)}`);
  if (s.max != null) stats.push(`最高 ${s.max.toFixed(3)}`);
  if (s.pairwise) stats.push(`跨镜均值 ${s.pairwise.avg.toFixed(3)}`);

  let outHtml = '';
  if (s.outliers && s.outliers.length) {
    outHtml = `<div class="cons-outliers">同集里明显偏低：
      ${s.outliers.map((o) => `<b>镜${o.index}</b>（${o.score.toFixed(3)}）`).join('、')}
      —— 最可能角色不一致，建议优先复核</div>`;
  }

  panel.hidden = false;
  panel.innerHTML = `
    <div class="cons-head">
      <span class="cons-tag ${v}">${CONS_LEVEL_LABEL[v] || v}</span>
      <span class="cons-title">${escapeHtml(s.headline || '')}</span>
      <span class="cons-close" title="收起">✕</span>
    </div>
    ${outHtml}
    <div class="cons-meta">
      ${bits.length ? bits.join('｜') : ''}
      ${stats.length ? '<br>' + stats.join('｜') : ''}
      <br>判据：色相 0.62 ＋ 结构 0.24 ＋ 明度 0.14；通过线 ${th.ok}，告警线 ${th.warn}
    </div>
    <div class="cons-note">${escapeHtml(s.disclaimer || '')}</div>`;
  const close = panel.querySelector('.cons-close');
  if (close) close.addEventListener('click', () => { panel.hidden = true; });
}

/* 单镜校验结果（画在卡片上的角标 + 说明） */
function consBadgeFor(s) {
  if (!CONS || !CONS.available) return '';
  const rec = (CONS.shots || []).find((x) => x.sid === String(s.sid));
  if (!rec || rec.level === 'skip' || rec.level === 'ok') return '';
  const label = rec.level === 'bad' ? '一致性告警' : '一致性提示';
  return `<span class="sb-badge consistency-warn" title="${escapeHtml(rec.note || '')}">${label}</span>`;
}

function consNoteFor(s) {
  if (!CONS || !CONS.available) return '';
  const rec = (CONS.shots || []).find((x) => x.sid === String(s.sid));
  if (!rec || rec.level === 'skip' || rec.level === 'ok') return '';
  const sc = (rec.score == null) ? '' : `（相似度 ${rec.score.toFixed(3)}）`;
  return `<div class="sb-consistency"><b>${rec.level === 'bad' ? '⚠ 一致性告警' : '一致性提示'}</b>${sc}：${escapeHtml(rec.note || '')}</div>`;
}

function moveShotLocal(from, to) {
  if (from < 0 || from >= SHOTS.length || to < 0 || to >= SHOTS.length) return;
  const item = SHOTS.splice(from, 1)[0];
  SHOTS.splice(to, 0, item);
  renumberShots();
  markShotsDirty(true);
  renderShots();
}

function renumberShots() {
  SHOTS.forEach((s, i) => { s.shot_no = String(i + 1); s.sid = String(i + 1); });
}

async function shotAction(act, i) {
  const s = SHOTS[i];
  if (!s) return;
  if (act === 'del') {
    if (!confirm(`删除镜 ${i + 1}？`)) return;
    SHOTS.splice(i, 1); renumberShots(); markShotsDirty(true); renderShots();
    return;
  }
  if (act === 'add') {
    SHOTS.splice(i + 1, 0, { shot_no: '', prompt: '', dialogue: '', seconds: s.seconds || 4,
                             camera: s.camera || '推近', gen_mode: s.gen_mode || 't2i', artifact: {} });
    renumberShots(); markShotsDirty(true); renderShots();
    return;
  }
  if (act === 'split') {
    const half = Math.round((Number(s.seconds) || 4) / 2 * 10) / 10;
    s.seconds = half;
    SHOTS.splice(i + 1, 0, { shot_no: '', prompt: '', dialogue: '', seconds: half,
                             camera: s.camera || '推近', gen_mode: s.gen_mode || 't2i', artifact: {} });
    renumberShots(); markShotsDirty(true); renderShots();
    return;
  }
  if (act === 'merge') {
    if (i >= SHOTS.length - 1) { setBanner('已是最后一镜，没有下一镜可合并', 'warn'); return; }
    const b = SHOTS[i + 1];
    const pa = (s.prompt || '').trim().replace(/[。，,.]+$/, '');
    const pb = (b.prompt || '').trim();
    if (pb) s.prompt = pa ? (pa + '；' + pb) : pb;
    const la = (s.dialogue || '').trim(), lb = (b.dialogue || '').trim();
    s.dialogue = la && lb ? (la + lb) : (la || lb);
    s.seconds = Math.round(((Number(s.seconds) || 4) + (Number(b.seconds) || 4)) * 10) / 10;
    SHOTS.splice(i + 1, 1);
    renumberShots(); markShotsDirty(true); renderShots();
    return;
  }
  if (act === 'up' || act === 'down') {
    const to = act === 'up' ? i - 1 : i + 1;
    if (to < 0 || to >= SHOTS.length) return;
    moveShotLocal(i, to);
    return;
  }
  if (act === 'gen') {
    await genOneShot(i);
    return;
  }
}

/* ⭐ 单镜重生成：只跑这一镜。
   先保存（否则后端读到的是旧提示词），再调 /api/run 指定 stage + shots=[该镜]。 */
async function genOneShot(i) {
  const s = SHOTS[i];
  if (!s) return;
  if (busy) { setBanner('已有任务在跑，请等它结束', 'warn'); return; }
  const stage = stageOfMode(s.gen_mode || 't2i');
  const stageName = stage === 'i2v' ? '生视频' : '出图';

  // 保存当前编辑（分镜表是后端的输入源）
  try { await saveShots(true); } catch (e) { setBanner('保存分镜表失败：' + e.message, 'err'); return; }

  // 成本确认（单镜，按 1 镜算）
  try {
    const rep = await api('/api/cost?stage=' + stage + '&shots=1');
    if (rep && rep.billing && rep.billing.length) {
      const lines = rep.billing.map((h) => '· ' + (h.title || h.class_type) + '（' + h.count + ' 次）');
      if (!confirm(`重生成「镜 ${i + 1}」（${stageName}）预计会产生费用：\n\n${lines.join('\n')}\n\n继续？`)) return;
    }
  } catch (e) { /* 成本查不到就放行 —— 护栏不该变成故障点 */ }

  const card = document.querySelector(`.sb-card[data-idx="${i}"]`);
  if (card) card.classList.add('generating');
  s.status = 'generating';
  try {
    await api('/api/run', { method: 'POST', body: JSON.stringify({
      mode: 'stage', stage, shots: [i + 1], params: collect(),
    }) });
    // ⭐ 不再自动弹抽屉：抽屉高 62vh，会把这张分镜卡和底栏进度条盖住。
    //    进度现在常驻在「分镜卡内 + 底栏 + 顶栏」，日志可手动点「进度 / 日志」。
    startPolling();
  } catch (e) {
    setBanner('重生成失败：' + e.message, 'err');
    s.status = 'failed';
    if (card) card.classList.remove('generating');
  }
}

async function saveShots(silent) {
  const payload = {
    params: collect(),
    shots: SHOTS.map((s, i) => ({
      sid: String(i + 1), shot_no: String(i + 1),
      prompt: s.prompt || '', dialogue: s.dialogue || '',
      seconds: Number(s.seconds) || 4, camera: s.camera || '推近',
      gen_mode: s.gen_mode || 't2i', engine: s.engine || '',
      // ⭐ 定妆照可能是多张：落盘统一成 "a|b|c"（空槽剔除）；
      //    没有定妆照时传 ''（显式清空，后端据此删除旧值）。
      ref_image: charNames(s).map((x) => x.trim()).filter(Boolean).join('|'),
      ref_scene: s.ref_scene || '',
      ref_video: s.ref_video || '',
      status: s.status || '',
    })),
  };
  const j = await api('/api/shots', { method: 'POST', body: JSON.stringify(payload) });
  markShotsDirty(false);
  if (!silent) setBanner(`已保存 ${j.count} 镜${j.backup ? '（旧表已备份）' : ''}`, 'ok');
  return j;
}

async function reloadShots(silent) {
  if (!silent && SHOTS_DIRTY && !confirm('有未保存的改动，重新读取会丢失。继续？')) return;
  try {
    const j = await api('/api/shots');
    const before = SHOTS.length;
    SHOTS = j.shots || [];
    SB_EPISODE = j.episode_dir || '';
    markShotsDirty(false);
    renderShots();
    // ⭐ 分镜从「0 镜」变成「有镜」= 刚跑完区一 → 把工作台滚进视野，
    //    否则用户在页面顶部，看不到新生成的提示词。
    if (silent && before === 0 && SHOTS.length > 0) {
      const sb = $('shotboard');
      if (sb) sb.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  } catch (e) { setBanner('读分镜失败：' + e.message, 'err'); }
}

/* 批量：生成全部 / 只补缺失 */
async function genManyShots(onlyMissing) {
  if (busy) { setBanner('已有任务在跑', 'warn'); return; }
  try { await saveShots(true); } catch (e) { setBanner('保存失败：' + e.message, 'err'); return; }
  const idxs = [];
  SHOTS.forEach((s, i) => {
    const has = (s.artifact || {}).has_image || (s.artifact || {}).has_video;
    if (!onlyMissing || !has) idxs.push(i + 1);
  });
  if (!idxs.length) { setBanner(onlyMissing ? '所有镜都已有画面' : '没有分镜', 'warn'); return; }
  try {
    const rep = await api('/api/cost?stage=zone2&shots=' + idxs.length);
    if (rep && rep.billing && rep.billing.length) {
      const lines = rep.billing.map((h) => '· ' + (h.title || h.class_type) + '（' + h.count + ' 次）');
      if (!confirm(`将生成 ${idxs.length} 镜，预计产生费用：\n\n${lines.join('\n')}\n\n继续？`)) return;
    }
  } catch (e) { /* 放行 */ }
  try {
    await api('/api/run', { method: 'POST', body: JSON.stringify({
      mode: 'stage', stage: 'zone2', shots: idxs, params: collect(),
    }) });
    openDrawer(); startPolling();
  } catch (e) { setBanner('生成失败：' + e.message, 'err'); }
}

/* ── 剧本 → 分镜（公共入口：顶部按钮与分镜工作台按钮都走这里）── */
function scriptToShots() {
  if (!$('script').value.trim()) {
    setBanner('请先在上方「剧本 / 小说」里填入或上传剧本', 'warn');
    // 把剧本卡滚到视野里，别再让用户满屏找
    const sc = $('scriptCard');
    if (sc) sc.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return;
  }
  runStage({ key: 'zone1', name: '区一 · 剧本 → 分镜表' });
}

/* ⭐ 批量粘贴提示词
   痛点：分镜一多，逐镜点文本框粘贴极慢。这里一次性把整批提示词贴进来，
   每行一镜，直接覆盖前 N 镜的「画面提示词」。
   支持两种写法（都很宽容）：
     1) 纯文本，每行一镜          —— 第 1 行给镜1，第 2 行给镜2 …
     2) 带镜号前缀，如 "3. 提示词" / "镜3：提示词" / "3|提示词" —— 按号落到对应镜
   以空行分隔的「多行一镜」暂不自动合并（提示词里通常没有换行需求）。 */
function batchPastePrompts() {
  if (!SHOTS.length) { setBanner('还没有分镜，先点「剧本 → 分镜」', 'warn'); return; }
  const head = $('dlgHead'), body = $('dlgBody'), foot = document.querySelector('.dlg-foot');
  head.textContent = `批量粘贴提示词（共 ${SHOTS.length} 镜）`;
  const sample = SHOTS.slice(0, 2).map((s, i) => `镜${i + 1}的提示词…`).join('\n');
  body.innerHTML = `
    <div class="meta" style="margin-bottom:8px">
      每行一镜，第 1 行 → 镜 1，第 2 行 → 镜 2，依次覆盖。<br>
      也可带镜号前缀指定：<code>3. 提示词</code> / <code>镜3：提示词</code> / <code>3|提示词</code>。
    </div>
    <textarea id="batchBox" class="batch-box" spellcheck="false"
      placeholder="${escapeHtml(sample)}"></textarea>
    <div class="meta" id="batchInfo"></div>`;
  // 记住原本的按钮，用完恢复（对话框是全局复用的）
  const oldFoot = foot.innerHTML;
  foot.innerHTML = '<button id="batchCancel">取消</button> <button class="primary" id="batchApply">应用</button>';

  const box = $('batchBox');
  const info = $('batchInfo');
  const refresh = () => {
    const n = box.value.split('\n').filter((x) => x.trim()).length;
    info.textContent = n ? `将覆盖 ${Math.min(n, SHOTS.length)} 镜` +
      (n > SHOTS.length ? `（多余 ${n - SHOTS.length} 行被忽略）` : '') : '还没有内容';
  };
  box.addEventListener('input', refresh);
  box.value = SHOTS.map((s) => s.prompt || '').join('\n');   // 预填现有提示词，方便增量改
  refresh();
  $('dlg').showModal();

  const close = () => { foot.innerHTML = oldFoot; $('dlgClose').onclick = () => $('dlg').close(); $('dlg').close(); };
  // ESC / 点遮罩关闭时也要把底部按钮恢复成原样（否则下次开对话框还是「取消/应用」）
  $('dlg').addEventListener('close', function once() {
    $('dlg').removeEventListener('close', once);
    foot.innerHTML = oldFoot;
    $('dlgClose').onclick = () => $('dlg').close();
  });
  $('batchCancel').onclick = close;
  $('batchApply').onclick = () => {
    const lines = box.value.split('\n');
    let applied = 0, byIdx = 0;
    lines.forEach((raw, k) => {
      const line = raw.trim();
      if (!line) return;
      // 带镜号前缀 → 落到指定镜；否则按出现顺序逐镜
      const m = /^(?:镜\s*)?(\d+)\s*[.、|:：)）]\s*(.+)$/.exec(line);
      let target = -1, text = line;
      if (m) { target = Number(m[1]) - 1; text = m[2].trim(); byIdx++; }
      else { target = applied; }
      if (target >= 0 && target < SHOTS.length && text) { SHOTS[target].prompt = text; applied++; }
    });
    markShotsDirty(true);
    renderShots();
    setBanner(`已批量写入 ${applied} 镜提示词${byIdx ? `（其中 ${byIdx} 行按镜号定位）` : ''}，点「保存」落盘`, 'ok');
    close();
  };
}

/* 把全部镜头的提示词复制到剪贴板（每行一镜），便于在外部编辑器里改完再贴回来 */
async function copyAllPrompts() {
  if (!SHOTS.length) { setBanner('还没有分镜', 'warn'); return; }
  const txt = SHOTS.map((s) => s.prompt || '').join('\n');
  try {
    await navigator.clipboard.writeText(txt);
    setBanner(`已复制 ${SHOTS.length} 镜提示词到剪贴板`, 'ok');
  } catch (e) {
    // 剪贴板 API 在非安全上下文可能被拒 → 退化成对话框让用户手动复制
    $('dlgHead').textContent = '全部提示词（手动复制）';
    $('dlgBody').innerHTML = '<textarea class="batch-box" spellcheck="false">' + escapeHtml(txt) + '</textarea>';
    $('dlg').showModal();
  }
}

function initShotboard() {
  if (!$('sbGrid')) return;
  $('sbReload').onclick = reloadShots;
  const _ntsBtn = $('sbNts');
  if (_ntsBtn) _ntsBtn.onclick = runNts;
  $('sbSave').onclick = () => saveShots(false).catch((e) => setBanner('保存失败：' + e.message, 'err'));
  $('sbGenAll').onclick = () => genManyShots(false);
  $('sbGenMiss').onclick = () => genManyShots(true);
  $('sbCheck').onclick = runConsistency;
  $('sbCompose').onclick = async () => {
    if (busy) { setBanner('已有任务在跑', 'warn'); return; }
    if (!confirm('合成成片：只用现有产物拼接，不会重新生成画面。继续？')) return;
    try {
      await api('/api/run', { method: 'POST', body: JSON.stringify({
        mode: 'stage', stage: 'compose', params: collect(),
      }) });
      openDrawer(); startPolling();
    } catch (e) { setBanner('合成失败：' + e.message, 'err'); }
  };
  $('sbFromScript').onclick = scriptToShots;
  $('sbBatchPaste').onclick = batchPastePrompts;
  $('sbCopyAll').onclick = copyAllPrompts;
  window.addEventListener('beforeunload', (e) => {
    if (SHOTS_DIRTY) { e.preventDefault(); e.returnValue = ''; }
  });
}

/* ── 绑定 ─────────────────────────────────────────────── */
window.addEventListener('resize', syncActionbarHeight);

window.addEventListener('DOMContentLoaded', () => {
  $('btnStop').onclick = async () => {
    try { await api('/api/stop', { method: 'POST', body: '{}' }); } catch (e) { /* */ }
  };
  $('btnDrawer').onclick = () => $('drawer').classList.toggle('open');
  $('btnDrawerClose').onclick = () => $('drawer').classList.remove('open');
  $('btnCheck').onclick = checkWorkflow;
  $('btnPreview').onclick = previewStage;
  $('dlgClose').onclick = () => $('dlg').close();
  $('btnClearScript').onclick = () => { $('script').value = ''; updateScriptMeta(); autosave(); };
  // 顶部剧本卡的「下一步：剧本 → 分镜」（与分镜工作台里的同名按钮共用逻辑）
  const bss = $('btnScriptToShots');
  if (bss) bss.onclick = scriptToShots;
  $('btnOpenDir').onclick = () => {
    const root = ($('root').value || '').replace(/\\/g, '/').replace(/\/+$/, '');
    openPath(root + '/' + ($('drama_name').value || '我的漫剧'));
  };
  $('btnOpenCsv').onclick = () => {
    const root = ($('root').value || '').replace(/\\/g, '/').replace(/\/+$/, '');
    openPath(root + '/' + ($('drama_name').value || '我的漫剧') + '/分镜表.csv');
  };

  const drop = $('drop');
  drop.onclick = () => $('file').click();
  $('file').onchange = (e) => { if (e.target.files[0]) readFile(e.target.files[0]); };
  ['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => {
    e.preventDefault(); drop.classList.add('hot');
  }));
  ['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => {
    e.preventDefault(); drop.classList.remove('hot');
  }));
  drop.addEventListener('drop', (e) => {
    const f = e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) readFile(f);
  });

  initShotboard();
  initShotsPace();   // 分镜工作台按钮绑定（不依赖数据，先绑上）
  watchActionbarHeight();  // ⭐ 盯住底栏高度（main 的底部留白靠它，见函数注释）
  initModNav();      // 模块总览 + 吸顶快捷条（首屏导航）
  boot().catch((e) => setBanner('初始化失败：' + e.message, 'err'));
});
