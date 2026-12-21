/* ══════════════════════════════════════════════════════════════════
   设置字段清单 —— 与后端 DEFAULT_SETTINGS 逐字对齐（app.py:60-102）。
   ⚠️ 这些 key 是**前后端契约**，改名会让后端读不到设置。
   ══════════════════════════════════════════════════════════════════ */

/** 文本框 / 下拉框 / 数字框类设置 */
/** 成片尺寸兜底（与 nodes.COMPOSE_SIZE_CHOICES 对齐）。
 *  ComfyUI 未连接时 bootstrap.presets.sizes 可能为空 —— 下拉仍必须可选。 */
export const SIZE_OPTIONS = [
  '竖屏 1080x1920',
  '竖屏 720x1280',
  '横屏 1920x1080',
  '横屏 1280x720',
  '方屏 1080x1080',
] as const;

export const TEXT_FIELDS = [
  'drama_name', 'genre', 'custom_genre', 'platform', 'shots', 'characters',
  'scenes', 'script_summary', 'style_preset', 'style_pack', 'style_lora', 'i2v_engine', 'style',
  'llm_base_url', 'llm_model', 'llm_api_key', 'llm_temperature', 'storyboard_mode', 'person_action_gate',
  'root', 'size', 'voice_backend', 'voice', 'ckpt', 'vid_model',
  'vid_mode', 'vid_duration', 'img_megapixels', 'img_steps', 'img_seed', 'vid_seed',
  'img_cfg', 'img_sampler', 'negative_prompt', 'i2i_denoise', 'style_lora_strength', 'style_loras',
  'ipa_weight_char', 'ipa_weight_scene', 'randn_source', 'cn_type', 'cn_weight', 'cn_end',
  'cn_start', 'vid_fps', 'vid_num_frames', 'motion_strength', 'default_seconds', 'api_key',
  'api_token', 'tts_api_base', 'tts_api_key', 'tts_model', 'tts_voice', 'img_api_base',
  'img_api_key', 'img_api_model', 'img_aspect', 'img_direct_size', 'default_gen_mode', 'shot_default_gen_mode',
  'default_camera', 'consistency_anchor', 'vid_api_base', 'vid_api_key', 'vid_api_model', 'img_channel',
  'xgc_token', 'xgc_base', 'xgc_instance_id', 'comfy_url', 'workflow', 'doubao_api_key',
  'doubao_base_url', 'doubao_llm_model', 'doubao_img_model', 'doubao_vid_model', 'llm_provider', 'txt_channel',
  'video_channel', 'kling_access_key', 'kling_secret_key', 'kling_api_key', 'kling_base_url', 'kling_model',
  'kling_mode', 'kling_duration', 'jimeng_access_key', 'jimeng_secret_key', 'jimeng_base_url', 'jimeng_region',
  'jimeng_service', 'jimeng_img_req_key', 'jimeng_vid_req_key', 'jimeng_vid_frames', 'jimeng_vid_aspect_ratio', 'liblib_access_key',
  'liblib_secret_key', 'liblib_base_url', 'liblib_template_uuid',
  'qwen_img_api_key', 'qwen_img_base_url', 'qwen_img_model', 'qwen_img_protocol', 'qwen_img_local_endpoint',
  'minimax_api_key', 'minimax_base_url', 'minimax_h3_model', 'minimax_h3_local_endpoint', 'minimax_h3_resolution',
  'tts_channel', 'qwen_tts_api_key', 'qwen_tts_base_url', 'qwen_tts_model', 'qwen_tts_vc_model',
  'qwen_tts_voice', 'qwen_tts_language', 'qwen_tts_local_endpoint', 'qwen_tts_local_model_dir',
  'music_channel', 'minimax_music_api_key', 'minimax_music_base_url', 'minimax_music_local_endpoint',
  'minimax_music_model', 'minimax_music_prefer',
] as const;

/** 开关类设置（checkbox） */
export const CHECK_FIELDS = [
  'mock', 'image_local', 'video_local', 'reuse_csv',
  /* ⭐ 中转失败时用本地兜底：只烧 CPU 不花钱，所以允许自动回落；
     云端（扣 Comfy 额度）**不在此列**，必须用户自己切通道。 */
  'img_fallback_local',
  'doubao_dry_run',
  'kling_dry_run',
  'jimeng_dry_run',
  'liblib_dry_run',
  'qwen_img_dry_run',
  'minimax_h3_dry_run',
  'qwen_tts_dry_run',
  'minimax_music_dry_run',
  'vid_direct_enable',
  /* Phase-2 */
  'cn_enabled', 'camera_fixed',
] as const;

/** 数字型设置（提交前转 Number，空串转 null） */
export const NUMBER_FIELDS = new Set<string>([
  'shots', 'llm_temperature', 'img_megapixels', 'img_steps',
  'img_seed', 'vid_seed', 'img_cfg', 'i2i_denoise',
  'style_lora_strength', 'ipa_weight_char', 'ipa_weight_scene', 'randn_source',
  'cn_weight', 'cn_end', 'cn_start',
  'vid_fps', 'vid_num_frames', 'motion_strength',
]);

/** 敏感字段：不参与「工作流当前值兜底」以外的任何回显逻辑，且用密码框 */
export const SECRET_FIELDS = new Set<string>([
  'llm_api_key', 'api_key', 'api_token', 'tts_api_key',
  'img_api_key', 'vid_api_key',
  /* 仙宫云访问令牌等同于账号权限，必须用密码框、不参与回显 */
  'xgc_token',
  'doubao_api_key',
  'kling_access_key', 'kling_secret_key', 'kling_api_key',
  'jimeng_access_key', 'jimeng_secret_key',
  'liblib_access_key', 'liblib_secret_key',
  'qwen_img_api_key', 'minimax_api_key', 'qwen_tts_api_key', 'minimax_music_api_key',
]);

/** 60 秒节奏档：把「镜数」和「每镜时长」绑在一起。
 *  ⚠️ 成片每镜时长 = 该镜配音音频长度，所以真正的杠杆是**台词字数**；
 *     这里只做「一键设定镜数」，与 nodes.py 的 line_char_limit 一致。 */
export const PACE_PRESETS = [
  { n: 20, per: 3.0, label: '20 镜 · 慢节奏' },
  { n: 25, per: 2.4, label: '25 镜 · 标准' },
  { n: 30, per: 2.0, label: '30 镜 · 快节奏' },
] as const;

/** 4 种生成方式（每镜独立选择） */
export const GEN_MODES = [
  { v: 't2i', label: '文生图' },
  { v: 'i2i', label: '图生图' },
  { v: 't2v', label: '文生视频' },
  { v: 'i2v', label: '图生视频' },
  { v: 'r2v', label: '参考生视频' },
] as const;

export const GEN_MODE_LABEL: Record<string, string> = {
  t2i: '文生图', i2i: '图生图', t2v: '文生视频', i2v: '图生视频', r2v: '参考生视频',
};

/** 该生成方式对应的工作流阶段（决定单镜重跑跑哪一段）。
 *
 *  P0-D：stage=t2v 走真·文生视频落盘（Flux3/Seedance/Grok→clips/）。
 *     无厂商额度会诚实失败；显式 degrade/fallback 才降级 zone2→i2v。
 *  P1-6：r2v → 参考生视频落盘 refvid/；需每镜参考视频。 */
export function stageOfMode(mode?: string): 'zone2' | 'i2v' | 't2v' | 'r2v' {
  if (mode === 't2v') return 't2v';
  if (mode === 'r2v') return 'r2v';
  return mode === 'i2v' ? 'i2v' : 'zone2';
}
export const REF_IMG_EXTS = ['.png', '.jpg', '.jpeg', '.webp', '.bmp'];
export const REF_VID_EXTS = ['.mp4', '.mov', '.webm', '.mkv', '.avi', '.m4v'];
export const REF_IMG_MAX_MB = 24;
export const REF_VID_MAX_MB = 200;

/** 参考素材类型 → 元数据键 + 子目录 + 运行时角色名（与 app.py:REF_KINDS 对齐） */
export const REF_KINDS = {
  char: { metaKey: 'ref_image', sub: 'character', label: '定妆照' },
  scene: { metaKey: 'ref_scene', sub: 'scene', label: '场景图' },
  video: { metaKey: 'ref_video', sub: 'video', label: '参考视频' },
} as const;

/** 题材是否选了「自定义」。
 *
 *  ⚠️⚠️ 判定必须与后端 nodes.py 的语义一致，**不能只比 '自定义'**：
 *     后端下发的真实选项值是 `✎ 自定义（用下面的自定义题材）`
 *     （nodes.py:128 的 CUSTOM 常量），只比 '自定义' 恒为 false
 *     ⇒ 自定义题材输入框**永不出现**（真实踩过：预设为空时用户根本选不到
 *     题材，所以这个死分支一直没暴露；预设修好后才现形）。
 *     后端自己的判定是：`c == CUSTOM or c in ("", "自定义") or c.startswith("✎")`。
 *  ⚠️ 空值也算「自定义」：还没选题材时，用户可能想直接填一个自己的。 */
export function isCustomGenre(genre: unknown): boolean {
  const v = String(genre ?? '');
  return !v || v === '自定义' || v.startsWith('✎');
}

/** 把「题材下拉框」里用户输入/选择的值，翻译成 (genre, custom_genre) 两个设置项。
 *
 *  ⭐ 为什么要这层翻译：ComfyUI 的 `genre` 是**枚举控件**
 *     （`DRAMA_GENRE_CHOICES`，nodes.py:157）。往枚举里塞一个不在列表里的
 *     字符串，ComfyUI 会在提交时报「value not in list」而整条流水线失败。
 *     所以「用户手打的自定义题材」必须走独立的 `custom_genre` 文本框，
 *     `genre` 只放 `✎ 自定义…` 这个枚举值。
 *
 *  规则（与后端 resolve_genre 完全对齐）：
 *    · 输入命中已有预设 → genre = 预设, custom_genre = ''（清掉残留）
 *    · 输入为空         → genre = '',   custom_genre = ''（后端回落默认）
 *    · 其他（手打新词） → genre = CUSTOM 枚举, custom_genre = 输入
 *
 *  ⚠️ custom_genre 必须**显式清空**：用户先自定义「民国谍战」再改选「都市日常」，
 *     若不清空，后端 resolve_genre 虽然优先用 genre，但一旦以后回落到自定义
 *     就会读到旧词 —— 这类「看不见的残留」极难排查。
 */
export function genreSettingPatch(
  input: string,
  presets: readonly string[],
  customValue: string,
): { genre: string; custom_genre: string } {
  const v = String(input ?? '').trim();
  if (!v) return { genre: '', custom_genre: '' };
  // 直接选了「✎ 自定义」这一项：沿用下面文本框里已有的值
  if (v.startsWith('✎')) return { genre: v, custom_genre: String(customValue ?? '') };
  if (presets.indexOf(v) >= 0) return { genre: v, custom_genre: '' };
  // 手打的新题材 → 落到 custom_genre，genre 用枚举里的自定义值
  const customOption = presets.find((p) => p.startsWith('✎')) || '✎ 自定义（用下面的自定义题材）';
  return { genre: customOption, custom_genre: v };
}
