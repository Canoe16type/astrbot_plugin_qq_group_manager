/* state.js —— 全局状态 + 导航/作用域契约（唯一数据源，不涉及任何 DOM 与请求）。
 * 拆分目的：S / LOG_STATE / TPL_STATE / REC_STATE / EVD_STATE 集中导出，app.js、各页面模块与审计 SSE 回调
 * 共享同一份对象引用，切换页面、重连实时流后状态不丢失；本文件只导出常量与对象，避免与 ui/scope/pages 形成循环依赖。
 */

/* ---------- 全局状态：只有群/机器人作用域与数据缓存 ---------- */
export const S = { ctx: null, page: 'overview', groups: [], bots: [], groupId: '', botId: '', ready: false, cache: {}, theme: '' };

/* 导航页面表（顺序即阅读顺序；每项 [id, 显示名, 图标]）。未列入的页面不会出现在侧栏。 */
export const PAGES = [
  ['overview', '总览', '◈'],
  ['moderation', '内容审核', '◇'], ['records', '记录与申诉', '⚖'], ['evidence', '证据库', '▣'],
  ['members', '成员档案', '◎'], ['rules', '群规', '▤'],
  ['group', '群管理', '▦'], ['groupsettings', '群设置', '⚙'],
  ['approval', '入群审批', '⌁'], ['autoapproval', '自动审批', '⇄'],
  ['templates', '通知模板', '✉'],
  ['lexicons', '词库', '✦'], ['logs', '日志', '≡'], ['system', '系统', '⚙'],
  ['settings_summary', '设置总览', '⛭'], ['datafiles', '数据文件', '▤'],
  ['docs', '文档中心', '❐'],
];

/* 导航分组：按作用域归拢，顺序即阅读顺序（总览 → 本群 → 全局共享 → 当前机器人）。
 * 仅影响侧栏视觉分组，不改变路由与功能；PAGES 中未列入的页面会自动追加到末尾。
 * 旧 11 页的分组标签与页内顺序保持不变：group（群管理）追加在「本群」末尾，
 * autoapproval（自动审批）单独归入「机器人」分组（platform_id 作用域，不混进本群/全局）。 */
export const NAV_GROUPS = [
  { label: '工作台', ids: ['overview'] },
  { label: '本群', ids: ['moderation', 'records', 'evidence', 'approval', 'members', 'rules', 'group', 'groupsettings'] },
  { label: '全局', ids: ['lexicons', 'templates', 'logs', 'system', 'settings_summary', 'datafiles', 'docs'] },
  { label: '机器人', ids: ['autoapproval'] },
];

/* ---------- 页面作用域契约（每页只做一类事；作用域唯一且显式） ----------
 * 这是唯一的作用域真源：顶部选择器可见性、作用域徽标/条文案都由它推导（见 scope.js）。
 *  kind:
 *   'global'        全局（全部群共用），不随机器人/群选择变化：总览 / 词库 / 日志 / 系统
 *   'group'         当前群，随顶部「当前群」切换：内容审核 / 记录与申诉 / 证据库 / 成员档案 / 群规 / 群管理
 *   'bot'           当前机器人（platform_id），随顶部「机器人」切换：自动审批
 *   'global+group'  全局默认 + 当前群覆盖（页内显式二分）：通知模板
 *  注：原 'approval'（本群待审批 + 当前机器人自动审批的混合二分）已收口——入群审批页改为纯 'group' 作用域，
 *   自动审批策略/白名单只由独立的「自动审批」页（kind:'bot'）负责，不再重复。
 *  showBot / showGroup: 该选择器是否对本页数据产生作用；false 时在顶栏隐藏（DOM 保留，状态不丢），
 *  避免“看起来能过滤全页”的误解。overview 虽为全局页，群选择仍显示，但只驱动页面下方「当前群速览」只读块。
 *  注：已删除无入口的 backup 页面及其作用域配置；autoapproval 已作为独立页面（kind:'bot'）重新加入。
 */
export const SCOPE_CFG = {
  overview: { kind: 'global', showBot: true, showGroup: true, groupLabel: '当前群速览', hint: '全局汇总（全部群统计）', chipTitle: '全局（全部群）汇总；顶部群选择只切换下方「当前群速览」只读参考块' },
  moderation: { kind: 'group', showBot: true, showGroup: true, hint: '仅当前群生效' },
  records: { kind: 'group', showBot: true, showGroup: true, hint: '仅当前群生效' },
  evidence: { kind: 'group', showBot: true, showGroup: true, hint: '仅当前群生效（页内核定的全库统计/清理已单独标注）' },
  groupsettings: { kind: 'group', showBot: true, showGroup: true, hint: '仅当前群生效（GROUP_SCHEMA 全部真实群设置）' },
  approval: { kind: 'group', showBot: true, showGroup: true, hint: '仅本群待审批（当前群）', chipTitle: '入群审批只作用于当前群：待审批申请与管理员提醒名单随顶部「当前群」切换；自动审批见「自动审批」页（当前机器人）' },
  members: { kind: 'group', showBot: true, showGroup: true, hint: '仅当前群生效' },
  rules: { kind: 'group', showBot: true, showGroup: true, hint: '仅当前群生效' },
  group: { kind: 'group', showBot: true, showGroup: true, hint: '仅当前群生效' },
  autoapproval: { kind: 'bot', showBot: true, showGroup: false, hint: '仅当前机器人（platform_id）生效', chipTitle: '自动审批策略与白名单按当前机器人（platform_id）生效，影响该机器人下所有群，与顶部群选择无关' },
  lexicons: { kind: 'global', showBot: false, showGroup: false, hint: '全局词库，所有群共用', chipTitle: '全局词库：所有群共用，不受机器人/群选择影响' },
  templates: { kind: 'global+group', showBot: true, showGroup: true, groupLabel: '当前群覆盖', hint: '全局默认 + 本群覆盖（保存时二选一）', chipTitle: '默认展示全局（内置/全局自定义）内容；保存时二选一：本群覆盖 或 所有群生效' },
  logs: { kind: 'global', showBot: false, showGroup: false, hint: '全局日志', chipTitle: '全局审计/运行日志：不区分机器人或群' },
  system: { kind: 'global', showBot: false, showGroup: false, hint: '全局系统配置', chipTitle: '全局系统配置：不区分机器人或群' },
  // 设置总览：全局设置（/settings）+ 当前群设置（/group/settings）的只读汇总，两个选择器都保留（切机器人/群会重拉）
  settings_summary: { kind: 'global+group', showBot: true, showGroup: true, groupLabel: '当前群设置',
    chipShort: '全局 + 当前群', hint: '全局设置 + 当前群设置（只读汇总，不保存）',
    chipTitle: '设置总览：全局生效值（/settings）+ 当前群生效/覆盖值（/group/settings）；只读汇总，修改请点各字段「去修改」跳系统页/群设置页' },
  // 数据文件：插件 data_dir 内文件清单与清理，纯全局（与机器人/群选择无关，两个选择器都隐藏）
  datafiles: { kind: 'global', showBot: false, showGroup: false, hint: '全局数据文件（不区分机器人或群）',
    chipTitle: '数据文件：插件数据目录内的数据库/日志/备份/证据/模板文件，全局生效，不区分机器人或群' },
  // 文档中心：只读阅读插件内置指南（docs/GUIDE.md），与机器人/群选择无关，故两个选择器都隐藏
  docs: { kind: 'global', showBot: false, showGroup: false, hint: '全局文档（只读）', chipTitle: '文档中心：只读阅读插件内置指南 docs/GUIDE.md，不区分机器人或群' },
};

/* ---------- 日志页状态（模块级，切页保留筛选条件与实时流句柄） ----------
 * 职责分离（重要）：
 * - 审计实时流（audit_log/stream）：只订阅后端 audit/ 开头的审计事件，做增量插入 / “新审计日志”提示；
 * - 运行诊断（logs 静态查询）：运行日志不再使用 SSE，只在“运行诊断”折叠区展开时按 limit 拉取并前端过滤；
 * - 每日日志文件（logs/files、logs/file）：同样只按需查询，不做流式推送。
 */
export const LOG_STATE = {
  level: '', category: '', q: '', date: '', cats: new Set(),
  // 审计主区域：rows=服务端基线，live=实时流增量缓冲，newCount=未插入的新日志数（提示条）
  audit: { rows: [], total: 0, live: [], newCount: 0, loaded: false, seen: new Set() },
  // 审计 SSE 连接：active=已开启，paused=暂停（新事件进 pausedBuf），state=stopped/connected/reconnecting/error
  // gen=连接代次（忽略旧句柄回调），reconnectTimer=自动重连定时器（同一时刻只允许一个）
  // pending=非日志页/加载期间收到的审计事件缓冲，回到并加载完日志页后补放（不丢不重）
  live: { active: false, paused: false, handle: null, state: 'stopped', pausedBuf: [], pending: [], gen: 0, reconnectTimer: null },
  // 运行诊断：rows=已加载日志，limit=请求条数，level/q/onlyErr=前端过滤，open=展开的行索引
  run: { rows: [], limit: 120, level: 'ALL', q: '', onlyErr: false, loaded: false, open: new Set() },
};

/* 分类下拉种子值：来自后端 store.audit / _log 实际写入的 module 字段；运行中新出现的分类会动态并入。 */
export const LOG_CATS_SEED = ['audit', 'web/rules', 'web/members', 'web/templates', 'web/lexicons', 'web/group_settings',
  'web/groups', 'moderation', 'approval', 'backup', 'logs', 'rules', 'members', 'lexicons', 'template', 'cleanup', 'verdicts'];

/* ---------- 记录与申诉页状态（模块级，切页保留当前子页签与筛选；切群时由页面重置子页签） ----------
 * tab: verdicts / penalties / appeals / todo（只加载当前子页签，不一次拉全量）
 * verdictLimit / todoLimit: 传给 list 接口的 limit（后端无分页参数，不做前端假分页）
 * penStatus / appealStatus: 直接透传给 penalties / appeals 的 status 过滤字段
 * detailId: 判定详情面板当前打开的判定 id（0 = 收起）
 */
export const REC_STATE = {
  groupId: '', tab: 'verdicts', verdictLimit: 50, todoLimit: 50,
  penStatus: '', appealStatus: 'pending', detailId: 0,
};

/* ---------- 证据库页状态（模块级，切页保留显示条数与最近一次加载条数） ---------- */
export const EVD_STATE = { groupId: '', limit: 50, loaded: 0 };

/* ---------- 通知模板页状态（模块级，切页保留分类/搜索/预览缓存） ---------- */
export const TPL_STATE = {
  key: '', cat: 'join', q: '', list: [], vmap: {},
  loading: false, error: '', dirty: false, mobileDetail: false,
  adv: false, showRaw: false, previewText: '', previewNote: '', previewKey: '',
  pvSeq: 0, pvTimer: 0, snap: null,
};
