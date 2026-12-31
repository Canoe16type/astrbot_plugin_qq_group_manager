/* fieldsets.js —— 设置表单的字段目录（纯元数据：无 DOM、无请求、无业务逻辑）。
 * 本群设置 GROUP_FIELDS 与 qgm2/core/settings.py 的 GROUP_SCHEMA / GROUP_DEFAULTS 一一对应（51 项）：
 *   key / type / min / max / options / maxlen / def 全部取自后端真源，本文件只补中文标签、说明与分组，不新增任何后端不存在的字段。
 * 全局设置字段由 /config/schema（_conf_schema.json 的 57 项）在运行时提供；
 *   本文件只保留「常用项」清单与分组标题兜底，供全局表单做快捷筛选与分组排序。
 */

/* 本群设置分组（顺序即页面阅读顺序） */
export const GROUP_GROUPS = [
  { id: "auto", title: "审核开关与处置", hint: "本群自动审核的开关、来源、处置动作与试运行" },
  { id: "kw", title: "关键词 · 词库 · 白名单", hint: "本群专属的关键词、启用的全局词库与豁免名单" },
  { id: "variant", title: "变体检测", hint: "识别形近字、缩写、模糊写法等绕过方式" },
  { id: "report", title: "人工举报", hint: "举报入口、复核、限流、汇总与管理员提醒" },
  { id: "approval", title: "入群审批（本群）", hint: "本群入群申请提醒、按钮权限与每日汇总" },
  { id: "member", title: "成员与证据", hint: "成员档案、语音/文件限制、退群提醒与证据保留" },
  { id: "appeal", title: "申诉与入群欢迎", hint: "申诉开关、次数限制与欢迎/回归提醒" },
];

/* 本群设置字段（51 项，与 GROUP_SCHEMA 一一对应） */
export const GROUP_FIELDS = [
  { key: "audit_enabled", group: "auto", label: "自动审核总开关", hint: "关闭后本群不做自动审核，只有手动指令与举报流程生效", type: "bool", def: false },
  { key: "enable_keyword", group: "auto", label: "关键词 / 词库审核", hint: "命中本群关键词或已启用词库即判定违规", type: "bool", def: true },
  { key: "enable_model", group: "auto", label: "模型语义审核", hint: "调用对话模型判断语义是否违规", type: "bool", def: false },
  { key: "enable_vision", group: "auto", label: "图片视觉审核", hint: "图片消息交给视觉模型审核", type: "bool", def: false },
  { key: "enable_voice_text", group: "auto", label: "语音转写审核", hint: "语音先转文字再审核", type: "bool", def: false },
  { key: "enable_file_text", group: "auto", label: "文件文本审核", hint: "读取文件文本内容参与审核", type: "bool", def: false },
  { key: "dry_run", group: "auto", label: "试运行（只记录不处罚）", hint: "出判定但不禁言、不撤回，适合先观察", type: "bool", def: true },
  { key: "audit_auto_action", group: "auto", label: "自动执行处置", hint: "关闭后只记录判定，由管理员手动处理", type: "bool", def: false },
  { key: "moderation_action", group: "auto", label: "默认处置动作", hint: "命中后执行的动作：notice 仅提醒 / recall 撤回 / mute 禁言 / recall_mute 撤回并禁言", type: "enum", options: ["mute", "notice", "recall", "recall_mute"], def: "notice" },
  { key: "mute_minutes", group: "auto", label: "默认禁言时长（分钟）", hint: "1-43200 分钟", type: "int", min: 1, max: 43200, def: 10 },
  { key: "reply_when_clean", group: "auto", label: "判定正常也回复", hint: "群里测试/观察时有用，正式运行建议关闭", type: "bool", def: true },
  { key: "store_normal_verdicts", group: "auto", label: "记录“正常”判定", hint: "关闭时只保留违规判定，节省存储", type: "bool", def: false },
  { key: "keywords", group: "kw", label: "本群关键词", hint: "每行一条，命中即判定违规", type: "str_list", def: [] },
  { key: "enabled_lexicons", group: "kw", label: "启用的词库", hint: "勾选本群启用的全局词库（图形化多选）", type: "str_list", def: [] },
  { key: "whitelist", group: "kw", label: "白名单成员", hint: "每行一个 openid，名单内成员跳过自动审核", type: "str_list", def: [] },
  { key: "context_size", group: "kw", label: "上下文消息条数", hint: "送审时附带的历史消息条数（0-50）", type: "int", min: 0, max: 50, def: 6 },
  { key: "variant_enabled", group: "variant", label: "变体检测总开关", hint: "识别形近字、缩写等绕过写法", type: "bool", def: false },
  { key: "variant_confusable", group: "variant", label: "形近字 / 混淆字检测", hint: "例如 0 与 O、繁简替换", type: "bool", def: true },
  { key: "variant_abbr", group: "variant", label: "缩写 / 拼音检测", hint: "例如 缩写、全拼、首字母", type: "bool", def: true },
  { key: "variant_fuzzy", group: "variant", label: "模糊匹配", hint: "允许少量编辑距离", type: "bool", def: false },
  { key: "variant_min_chars", group: "variant", label: "变体检测最短字数", hint: "2-12，太短容易误判", type: "int", min: 2, max: 12, def: 3 },
  { key: "report_enabled", group: "report", label: "启用人工举报", hint: "成员可用举报指令提交待复核内容", type: "bool", def: true },
  { key: "report_manual_review", group: "report", label: "举报一律人工复核", hint: "不自动下处罚，只进待办", type: "bool", def: false },
  { key: "report_allow_appeal", group: "report", label: "举报处罚可申诉", hint: "允许对举报产生的处罚发起申诉", type: "bool", def: true },
  { key: "report_notify_admins", group: "report", label: "举报通知管理员", hint: "新举报时提醒本群管理员名单", type: "bool", def: false },
  { key: "report_ack_enabled", group: "report", label: "举报受理回执", hint: "收到举报后回执举报人", type: "bool", def: true },
  { key: "report_daily_enabled", group: "report", label: "每日举报汇总", hint: "按天汇总本群举报情况", type: "bool", def: false },
  { key: "report_time", group: "report", label: "每日汇总时间", hint: "形如 21:00；留空则不推送", type: "str", maxlen: 20, def: "" },
  { key: "report_group", group: "report", label: "汇总推送目标群", hint: "群号或 openid；留空推到本群", type: "str", maxlen: 80, def: "" },
  { key: "report_daily_limit", group: "report", label: "每日举报处理上限", hint: "0=不限", type: "int", min: 0, max: 1000, def: 0 },
  { key: "report_limit_per_hour", group: "report", label: "每小时举报处理上限", hint: "0=不限", type: "int", min: 0, max: 1000, def: 0 },
  { key: "report_cooldown_seconds", group: "report", label: "同一举报人冷却（秒）", hint: "0=不冷却", type: "int", min: 0, max: 3600, def: 0 },
  { key: "approval_notify_group", group: "approval", label: "入群申请通知到群", hint: "有新申请时在本群提示", type: "bool", def: false },
  { key: "approval_notify_buttons", group: "approval", label: "审批消息带按钮", hint: "群内可直接点“通过 / 拒绝”", type: "bool", def: true },
  { key: "approval_button_permission", group: "approval", label: "按钮可用身份", hint: "admin=仅管理员；everyone=所有人", type: "enum", options: ["admin", "everyone"], def: "admin" },
  { key: "approval_button_max_requests", group: "approval", label: "每人最多待审批申请数", hint: "1-5 条，超出不再提醒", type: "int", min: 1, max: 5, def: 3 },
  { key: "approval_report_enabled", group: "approval", label: "审批每日汇总", hint: "按天汇总本群入群申请", type: "bool", def: false },
  { key: "approval_report_time", group: "approval", label: "审批汇总时间", hint: "形如 09:00；留空则不推送", type: "str", maxlen: 20, def: "" },
  { key: "approval_report_group", group: "approval", label: "审批汇总推送群", hint: "群号或 openid；留空推到本群", type: "str", maxlen: 80, def: "" },
  { key: "member_registry_enabled", group: "member", label: "成员档案登记", hint: "记录本群成员进出与活跃信息", type: "bool", def: true },
  { key: "member_record_on_message", group: "member", label: "发言时更新活跃时间", hint: "关闭后只在进出群时更新", type: "bool", def: true },
  { key: "evidence_enabled", group: "member", label: "自动审核证据保留", hint: "自动审核图片证据保存开关；举报图片证据始终保存", type: "bool", def: true },
  { key: "voice_max_seconds", group: "member", label: "语音最长转写秒数", hint: "1-600 秒，超长语音不转写", type: "int", min: 1, max: 600, def: 60 },
  { key: "file_max_mb", group: "member", label: "文件审核最大体积（MB）", hint: "1-50 MB，超大文件跳过", type: "int", min: 1, max: 50, def: 5 },
  { key: "member_leave_notify", group: "member", label: "成员退群群内通知", hint: "成员退群时往群里发送退群模板；不依赖成员档案是否已有记录", type: "bool", def: false },
  { key: "member_remove_notify", group: "member", label: "成员退群通知管理员", hint: "退群时 @提醒本群管理员名单（需已登记管理员）", type: "bool", def: false },
  { key: "rejoin_notify", group: "member", label: "退群后重新入群提醒管理员", hint: "开启后在重新入群欢迎消息末尾 @管理员；未开启欢迎语时单独提醒管理员；关闭不影响欢迎语", type: "bool", def: false },
  { key: "appeal_enabled", group: "appeal", label: "启用申诉", hint: "成员可对处罚发起申诉", type: "bool", def: false },
  { key: "appeal_allow_mute", group: "appeal", label: "允许申诉禁言处罚", hint: "关闭后禁言不可申诉", type: "bool", def: true },
  { key: "appeal_allow_recall", group: "appeal", label: "允许申诉撤回处罚", hint: "关闭后撤回不可申诉", type: "bool", def: true },
  { key: "appeal_max_per_day", group: "appeal", label: "每人每日申诉次数", hint: "1-100", type: "int", min: 1, max: 100, def: 5 },
  { key: "welcome_enabled", group: "appeal", label: "入群欢迎语", hint: "新成员入群时发送欢迎模板", type: "bool", def: false },
  { key: "rejoin_copy", group: "appeal", label: "多次进/退群专用文案", hint: "开启：多次入群用 msg_welcome_rejoin，多次退群用 msg_member_leave_rejoin；关闭：改用普通欢迎/退群模板，消息仍会发送", type: "bool", def: true },
];

/* 全局设置里惯用的 14 项（系统页「常用项」快捷筛选；字段本身仍由 /config/schema 提供） */
export const GLOBAL_COMMON_KEYS = ['log_level', 'default_model', 'model_timeout_seconds', 'model_cache_ttl_hours',
  'log_retention_days', 'backup_retention_days', 'backup_max_count', 'storage_max_mb', 'verdict_retention_days', 'audit_retention_days',
  'approval_poll_seconds', 'confidence_threshold',
  'model_cache_enabled', 'enable_test_mode', 'auto_backup', 'log_to_file'];

/* schema 分组中文标题兜底（schema 自带 description 时优先用 schema 的） */
/* 枚举值中文显示：设置页下拉与设置总览统一使用，避免只显示英文 value */
export const ENUM_LABELS = {
  moderation_action: { mute: '禁言', notice: '仅提醒', recall: '撤回', recall_mute: '撤回并禁言' },
  approval_button_permission: { admin: '仅管理员', everyone: '所有人' },
  admin_mode: { any: '任一条件满足', all: '全部条件满足' },
  log_level: { DEBUG: '调试', INFO: '信息', WARN: '警告', ERROR: '错误' },
};
export function enumLabel(key, value) {
  const v = String(value ?? '');
  const map = ENUM_LABELS[key] || {};
  return map[v] ? `${map[v]}（${v}）` : v;
}

export const GLOBAL_GROUP_TITLES = { admin: '权限判定', log: '日志与审计', model: '模型', storage: '存储与调度', compat: '通用功能与限制', lexicon: '词库上游' };
