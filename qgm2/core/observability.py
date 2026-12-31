"""Bounded log buffer with basic sanitization."""
from __future__ import annotations

from collections import deque
from threading import Lock
import queue
import re
import time
from .timeutil import now_str, now_iso

_URL_QUERY = re.compile(r"(https?://[^\s?]+)\?[^\s]+")
_OPENID = re.compile(r"\b[A-F0-9]{32}\b", re.I)


def sanitize_log_message(message: str) -> str:
    text = str(message or "").replace("\r", " ").replace("\n", " ")
    text = _URL_QUERY.sub(r"\1?[redacted]", text)
    text = _OPENID.sub(lambda m: "***" + m.group(0)[-4:], text)
    return text[:500]


# 日志中文化字典：功能模块、级别、动作、结果全部统一成中文展示
LEVEL_LABELS = {"DEBUG": "调试", "INFO": "信息", "WARN": "警告", "WARNING": "警告", "ERROR": "错误", "CRITICAL": "严重"}
MODULE_LABELS = {
    "moderation": "内容审核", "qq_events": "QQ事件", "approval": "入群审批", "auto_approval": "自动审批",
    "command": "命令执行", "templates": "通知模板", "template": "通知模板", "rules": "群规管理",
    "lexicon": "词库管理", "lexicons": "词库管理", "members": "成员管理", "member": "成员管理",
    "backup": "备份管理", "system": "系统运行", "settings": "系统设置", "web/settings": "系统设置",
    "web/group_settings": "群设置", "web/templates": "通知模板", "web/approval": "入群审批",
    "web/members": "成员管理", "web/member": "成员管理", "web/rules": "群规管理", "web/lexicons": "词库管理",
    "web/groups": "群管理", "web_api": "网页接口", "logs": "日志管理", "audit": "审计日志",
    "evidence": "证据库", "appeals": "申诉处理", "verdicts": "审核记录", "penalties": "处罚记录",
    "todo": "待办处理", "maintenance": "系统维护", "stats": "数据统计", "reports": "举报处理",
    "report": "举报处理", "notification": "通知发送", "reply": "消息回复", "permission": "权限校验",
    "cleanup": "定时清理", "api": "网页接口", "config": "配置加载", "model": "模型审核",
    "vision": "图片审核", "stt": "语音转写", "media": "媒体处理", "rules/rejoin": "退群复入",
    "group": "群管理", "groups": "群管理", "message": "群消息", "logger": "日志系统",
    "action": "审核处罚", "appeal": "申诉处理", "approvals": "入群审批", "report": "举报处理",
    "reports": "举报处理", "autoapproval": "自动审批",
}
OP_LABELS = {
    "receive": "收到消息", "send": "发送消息", "reply": "回复消息", "recv": "收到消息",
    "poll": "查询入群申请", "poll_start": "开始轮询", "join_request": "收到入群申请",
    "approve": "通过入群申请", "reject": "拒绝入群申请", "decline": "拒绝入群申请",
    "model": "模型审核", "vision": "图片审核", "stt": "语音转写", "report": "处理举报",
    "cleanup": "清理数据", "backup": "备份", "restore": "恢复备份", "export": "导出", "import": "导入",
    "create": "创建", "update": "修改", "delete": "删除", "clear": "清空", "reset": "重置",
    "toggle": "切换状态", "enable": "启用", "disable": "停用", "set": "设置", "add": "新增", "remove": "移除",
    "list": "查看列表", "get": "查询", "save": "保存", "test": "测试", "run": "执行", "execute": "执行",
    "notify": "发送通知", "notify_admins": "提醒管理员", "admin_check": "权限检查", "audit": "审计记录",
    "retry_install": "重试安装事件钩子", "install": "安装事件钩子", "seed": "初始化", "sync": "同步",
    "refresh": "刷新", "mark_left": "标记退群", "purge": "清理群数据", "rename": "重命名", "revoke": "撤销处罚",
    "resolve": "处理", "dismiss": "忽略", "prune": "清理过期数据", "repair": "自检修复", "selfcheck": "自检",
    "apply_template": "套用模板", "transfer": "复制群规", "whitelist": "白名单操作", "save_rule": "保存群规",
    "logger_init": "日志初始化", "start": "开始", "finish": "完成", "error": "异常处理",
    "group_name": "获取群名", "fetch": "获取", "seed_lexicon": "初始化词库", "upsert": "保存词库",
    "revoke_penalty": "撤销处罚", "create_appeal": "提交申诉", "resolve_appeal": "处理申诉",
    "save_evidence": "保存证据", "prune_old": "清理过期数据", "auto_create": "自动创建",
    "delete_all": "全部清理", "delete_file": "删除日志文件", "clear_all": "全部清空",
    "button": "按钮点击", "notify_admins": "提醒管理员", "poll_notify": "审批通知", "daily_send": "发送日报",
    "approval_daily_send": "发送审批日报", "smart_plan": "计算智能处罚", "auto_skip": "跳过自动审核",
    "auto_plan": "生成处罚方案", "recall": "撤回消息", "mute": "禁言成员", "unmute": "解除禁言",
    "kick": "移出成员", "text_review": "文本审核", "review": "审核", "active_send": "主动发送消息",
    "image_send": "发送图片模板", "image_fallback": "图片模板降级", "markdown_send": "发送Markdown模板",
    "markdown_fallback": "Markdown模板降级", "handle": "处理消息", "admin_check": "权限检查",
    "auto_create": "自动创建备份", "run": "执行", "start": "开始", "seed": "初始化",
    "upstream_auto": "自动同步上游词库", "auto_bind": "自动绑定", "sync": "同步",
    "receive": "收到群消息", "receive_msg": "收到群消息", "message": "处理消息",
    "violation": "判定违规", "verdict": "生成审核判定", "approve": "通过申请", "reject": "拒绝申请",
    "remind": "提醒成员", "fallback": "降级处理", "disabled": "功能未启用",
}
RESULT_LABELS = {
    "ok": "成功", "success": "成功", "done": "完成", "start": "开始", "failed": "失败", "fail": "失败",
    "error": "失败", "skip": "已跳过", "skipped": "已跳过", "denied": "已拒绝", "timeout": "超时",
    "fetched": "已获取", "cached": "已命中缓存", "not_found": "未找到", "warn": "警告",
    "allowed": "通过", "new": "有新记录", "test_mode": "测试模式", "fallback": "已降级",
    "rate_limited": "触发限流", "received": "已接收", "retry": "重试中", "canceled": "已取消",
}
_ACTION_WORDS = [
    ("update", "修改"), ("set", "设置"), ("create", "创建"), ("created", "创建"), ("delete", "删除"),
    ("deleted", "删除"), ("clear", "清空"), ("export", "导出"), ("exported", "导出"), ("import", "导入"),
    ("imported", "导入"), ("toggle", "切换"), ("approve", "通过入群申请"), ("reject", "拒绝入群申请"),
    ("decline", "拒绝入群申请"), ("add", "新增"), ("remove", "移除"), ("resolve", "处理"), ("dismiss", "忽略"),
    ("prune", "清理过期记录"), ("restore", "恢复备份"), ("save", "保存"), ("repair", "修复"),
    ("sync", "同步"), ("refresh", "刷新"), ("reset", "重置"), ("rename", "重命名"), ("revoke", "撤销"),
    ("mark_left", "标记退群"), ("purge", "清理群数据"), ("seed", "初始化"), ("install", "安装"),
    ("retry_install", "重试安装事件钩子"), ("cleanup", "清理"), ("apply_template", "套用模板"),
    ("transfer", "复制群规"), ("whitelist", "白名单操作"), ("execute", "执行"), ("run", "执行"),
    ("restore", "恢复备份"), ("rollback", "回滚"), ("upsert", "保存"), ("import", "导入"),
    ("delete all", "全部删除"), ("delete file", "删除日志文件"), ("clear all", "全部清空"),
]
_KV_LABELS = {
    "keys": "修改字段", "key": "模板标识", "group": "群", "gid": "群", "tail": "成员尾号",
    "count": "数量", "total": "总数", "sid": "策略ID", "id": "记录ID", "name": "名称",
    "size": "大小", "type": "类型", "scope": "作用域", "result": "结果", "error": "错误",
    "ms": "耗时毫秒", "replies": "回复数", "source": "来源", "filename": "文件名", "from": "来源",
    "targets": "目标数量", "removed": "移除数量", "added": "新增数量", "imported": "导入数量",
    "updated": "更新数量", "copied": "复制数量", "enabled": "启用", "ok": "成功", "operator": "操作人",
    "user": "成员", "uid": "成员", "content": "内容", "version": "版本", "instances": "实例数",
    "attempt": "尝试次数", "action": "动作", "method": "方法", "code": "错误码", "message": "信息",
    "reason": "原因", "days": "天数", "max_records": "最大记录数", "keep_days": "保留天数",
    "op": "动作", "sender": "发送者", "args": "参数", "revoke": "撤销结果", "minutes": "分钟",
    "lines": "行数", "files": "文件数", "sha": "校验值", "stored": "已保存", "stage": "阶段",
}
_MODULE_LABEL_ALIASES = {"audit/": "", "web/": ""}


def level_label(level: str) -> str:
    return LEVEL_LABELS.get(str(level or "INFO").upper(), str(level or "信息"))


def module_label(module: str) -> str:
    """把内部模块代码转成用户看得懂的中文功能名。"""
    raw = str(module or "").strip()
    low = raw.lower()
    if not raw or raw == "-":
        return "未知功能"
    # audit/web/foo 是审计写入缓冲时的包装前缀，去掉后映射真实功能
    clean = low
    for prefix in ("audit/", "web/"):
        if clean.startswith(prefix):
            clean = clean[len(prefix):]
    for key in (low, clean, raw):
        if key in MODULE_LABELS:
            return MODULE_LABELS[key]
    # 前缀/包含匹配，覆盖 web/xxx 或动态模块名
    for key, val in sorted(MODULE_LABELS.items(), key=lambda kv: -len(kv[0])):
        if key in clean:
            return val
    return raw


def op_label(op: str) -> str:
    raw = str(op or "").strip()
    if not raw or raw == "-":
        return "记录事件"
    low = raw.lower()
    # 命令 label 是中文，直接保留；path 形式取最后一段再查
    if any('\u4e00' <= ch <= '\u9fff' for ch in raw):
        return raw
    if low in OP_LABELS:
        return OP_LABELS[low]
    tail = low.rstrip('/').split('/')[-1]
    if tail in OP_LABELS:
        return OP_LABELS[tail]
    return raw


def result_label(result: str) -> str:
    raw = str(result or "").strip()
    if not raw or raw == "-":
        return "-"
    return RESULT_LABELS.get(raw.lower(), raw)


def _translate_tokens(text: str) -> str:
    """把 detail 里常见的 key=value 英文片段转成中文，同时保留原始值。"""
    out = str(text or "")
    # 值翻译（true/false 等）
    out = out.replace("enabled=true", "启用：是").replace("enabled=false", "启用：否")
    out = out.replace("ok=true", "成功：是").replace("ok=false", "成功：否")
    # 按已知 key 替换 key=value（非贪婪到空白/分号）
    def repl(m):
        k, v = m.group(1), m.group(2)
        label = _KV_LABELS.get(k.lower())
        if not label:
            return m.group(0)
        if k.lower() == "enabled":
            v = "是" if str(v).lower() in ("true", "1", "yes") else "否" if str(v).lower() in ("false", "0", "no") else v
        if k.lower() == "ok":
            v = "是" if str(v).lower() in ("true", "1") else "否" if str(v).lower() in ("false", "0") else v
        return f"{label}：{v}"
    # 只匹配 ASCII key=value；值为非空白（避免吞中文标点）
    out = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)=([^\s,，;；]+)", repl, out)
    out = out.replace(" | ", "；").replace("; ", "；")
    return out


def translate_audit_message(module: str, message: str) -> tuple[str, str]:
    """返回 (中文动作, 中文内容)。旧英文审计消息在此统一翻译，未知消息保留内容但补中文动作前缀。"""
    raw = sanitize_log_message(message)
    low = raw.strip().lower()
    # 常见完整消息（按长度优先）
    exact = [
        ("clear count=", "清空审计日志"),
        ("delete all files", "删除全部日志文件"),
        ("delete file", "删除日志文件"),
        ("create", "创建"),
    ]
    action = ""
    rest = raw.strip()
    for prefix, cn in _ACTION_WORDS:
        if low.startswith(prefix):
            action = cn
            rest = rest[len(prefix):].strip()
            break
    if not action:
        # 根据模块给一个合理的默认中文动作
        ml = module_label(module)
        action = f"{ml}操作" if ml else "操作记录"
    body = _translate_tokens(rest) if rest else _translate_tokens(raw)
    # 清理残留的英文连接词
    body = re.sub(r"\b(ok|done|success)$", "", body, flags=re.I).strip(" ：:;；")
    if not body:
        body = "无补充说明"
    content = body if action in body else f"{action}：{body}"
    return action[:60], content[:500]


def format_log_line(level: str, feature: str, message: str, *, bot: str = "-", group: str = "-",
                    op: str = "-", result: str = "-", actor: str = "-", content: str = "") -> str:
    """统一中文日志行：包含时间/级别/功能模块/机器人/群/人员/动作/内容/结果。"""
    ts = now_str()
    lv = level_label(level)
    mod = module_label(feature)
    who = str(actor or "-")[:60] or "-"
    bot_v = str(bot or "-")[:60] or "-"
    grp_v = str(group or "-")[:60] or "-"
    action = op_label(op)
    if content:
        body = sanitize_log_message(content)
    else:
        # 若 message 仍是旧英文 detail，统一转中文（未知 token 保留）
        try:
            act2, body2 = translate_audit_message(feature, message)
            if action in ("记录事件", "-") and act2:
                action = act2
            body = body2
        except Exception:
            body = sanitize_log_message(message)
    res = result_label(result)
    return (f"[{ts}] [{lv}] [功能：{mod}] [机器人：{bot_v}] [群：{grp_v}] [人员：{who}] "
            f"操作：{action} | 内容：{body} | 结果：{res}")


class LogBuffer:
    """类 LogBuffer：observability 模块的数据/业务对象。"""
    def __init__(self, maxlen: int = 1000):
        self._items = deque(maxlen=max(50, min(int(maxlen), 5000)))
        self._lock = Lock()

    def subscribe(self):
        q = queue.Queue(maxsize=500)
        with self._lock:
            if not hasattr(self, "_subscribers"): self._subscribers = set()
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q) -> None:
        with self._lock:
            if hasattr(self, "_subscribers"): self._subscribers.discard(q)

    def add(self, level: str, module: str, message: str, *, bot: str = "-", group: str = "-",
            op: str = "-", result: str = "-", actor: str = "-", content: str = "") -> None:
        clean = sanitize_log_message(message)
        with self._lock:
            self._seq = int(getattr(self, "_seq", 0)) + 1
            _idx = self._seq
        entry = {
            "index": _idx,
            "ts": now_iso(),
            "level": str(level or "INFO").upper()[:8],
            "module": str(module or "")[:40],
            "message": clean,
            "bot": str(bot or "-")[:60], "group": str(group or "-")[:60],
            "op": str(op or "-")[:60], "result": str(result or "-")[:40],
            "actor": str(actor or "-")[:80], "content": sanitize_log_message(content) if content else "",
            "module_label": module_label(module), "level_label": level_label(level),
            "action_label": op_label(op), "result_label": result_label(result),
            "text": format_log_line(level, module, message, bot=bot, group=group, op=op, result=result,
                                    actor=actor, content=content),
        }
        with self._lock:
            self._items.append(entry)
            subs = list(getattr(self, "_subscribers", set()) or set())
        for q in subs:
            try: q.put_nowait(dict(entry))
            except Exception: pass

    @property
    def last_index(self) -> int:
        with self._lock:
            return int(getattr(self, "_seq", 0))

    def get_since(self, index: int, limit: int = 200) -> list[dict]:
        limit = max(1, min(int(limit), 500))
        with self._lock:
            items = [dict(x) for x in self._items if int(x.get("index", 0)) > int(index)][:limit]
        for x in items:
            if "text" not in x:
                x["text"] = format_log_line(x.get("level", "INFO"), x.get("module", ""), x.get("message", ""),
                                            bot=x.get("bot", "-"), group=x.get("group", "-"),
                                            op=x.get("op", "-"), result=x.get("result", "-"),
                                            actor=x.get("actor", "-"), content=x.get("content", ""))
            x.setdefault("actor", "-"); x.setdefault("module_label", module_label(x.get("module", "")))
            x.setdefault("level_label", level_label(x.get("level", ""))); x.setdefault("result_label", result_label(x.get("result", "-")))
        return items

    def query(self, level: str = "ALL", q: str = "", limit: int = 100, feature: str = "",
              bot: str = "", group: str = "") -> list[dict]:
        limit = max(1, min(int(limit), 200))
        level = str(level or "ALL").upper(); q = str(q or "").lower()
        feature = str(feature or "").lower(); bot = str(bot or "").lower(); group = str(group or "").lower()
        with self._lock:
            items = [dict(x) for x in self._items]
        out = []
        for x in items:
            if "text" not in x:
                x["text"] = format_log_line(x.get("level", "INFO"), x.get("module", ""), x.get("message", ""),
                                            bot=x.get("bot", "-"), group=x.get("group", "-"),
                                            op=x.get("op", "-"), result=x.get("result", "-"),
                                            actor=x.get("actor", "-"), content=x.get("content", ""))
            x.setdefault("actor", "-"); x.setdefault("module_label", module_label(x.get("module", "")))
            x.setdefault("level_label", level_label(x.get("level", ""))); x.setdefault("result_label", result_label(x.get("result", "-")))
            text = str(x.get("text", "")).lower()
            if level != "ALL" and x.get("level") != level: continue
            if q:
                hay = " ".join(str(x.get(k, "")) for k in ("text", "message", "module", "module_label", "op", "action_label", "content", "actor", "result", "result_label")).lower()
                if q not in hay: continue
            if feature and feature not in str(x.get("module", "")).lower(): continue
            if bot and bot not in str(x.get("bot", "")).lower(): continue
            if group and group not in str(x.get("group", "")).lower(): continue
            out.append(x)
        return out[-limit:]

    def clear(self) -> int:
        with self._lock:
            n = len(self._items); self._items.clear(); return n

    def stats(self) -> dict:
        with self._lock:
            return {"size": len(self._items), "maxlen": self._items.maxlen}
