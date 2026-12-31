"""Read-only aggregate stats for future WebUI dashboards."""
from __future__ import annotations
import time
from datetime import datetime, timedelta, timezone
from .timeutil import now_local, now_iso, iso_from_datetime, today_str, sqlite_tz_modifier


class StatsService:
    """类 StatsService：stats 模块的数据/业务对象。"""
    def __init__(self, store):
        self.store = store

    def _one(self, sql: str, args=()):
        with self.store._connect() as conn:
            return conn.execute(sql, args).fetchone()[0]

    def overview(self) -> dict:
        with self.store._connect() as conn:
            groups = conn.execute("SELECT COUNT(*) FROM groups").fetchone()[0]
            members = conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]
            active_members = conn.execute("SELECT COUNT(*) FROM members WHERE status='active'").fetchone()[0]
            verdicts = conn.execute("SELECT COUNT(*) FROM verdicts").fetchone()[0]
            violations = conn.execute("SELECT COUNT(*) FROM verdicts WHERE result='violation'").fetchone()[0]
            penalties = conn.execute("SELECT COUNT(*) FROM penalties").fetchone()[0]
            pending_appeals = conn.execute("SELECT COUNT(*) FROM appeals WHERE status='pending'").fetchone()[0] if self._has_table(conn, "appeals") else 0
            evidence_count = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] if self._has_table(conn, "evidence") else 0
            evidence_bytes = conn.execute("SELECT COALESCE(SUM(size),0) FROM evidence").fetchone()[0] if self._has_table(conn, "evidence") else 0
            lexicons = conn.execute("SELECT COUNT(*) FROM lexicons").fetchone()[0] if self._has_table(conn, "lexicons") else 0
            rules = conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0] if self._has_table(conn, "rules") else 0
            today = today_str()
            messages_today = conn.execute("SELECT COALESCE(SUM(messages),0) FROM daily_traffic WHERE day=?", (today,)).fetchone()[0] if self._has_table(conn, "daily_traffic") else 0
            active_groups_today = conn.execute("SELECT COUNT(DISTINCT group_id) FROM daily_traffic WHERE day=? AND messages>0", (today,)).fetchone()[0] if self._has_table(conn, "daily_traffic") else 0
            pending_approvals = conn.execute("SELECT COUNT(*) FROM join_requests WHERE status='pending'").fetchone()[0] if self._has_table(conn, "join_requests") else 0
            pending_reviews = conn.execute("SELECT COUNT(*) FROM verdicts WHERE executed=0 AND dry_run=0 AND action IN ('pending','pending_review') AND COALESCE(skipped_reason,'') NOT IN ('unattributed','dry_run','manual_dismiss')").fetchone()[0]
        return {"groups": groups, "members": members, "active_members": active_members,
                "pending_approvals": int(pending_approvals), "pending_reviews": int(pending_reviews),
                "messages_today": int(messages_today), "active_groups_today": int(active_groups_today),
                "verdicts": verdicts, "violations": violations, "penalties": penalties,
                "pending_appeals": pending_appeals, "evidence_count": evidence_count,
                "evidence_bytes": evidence_bytes, "lexicons": lexicons, "rules": rules}

    def _has_table(self, conn, name: str) -> bool:
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None

    def group_overview(self, group_id: str) -> dict:
        gid = str(group_id)
        with self.store._connect() as conn:
            members = conn.execute("SELECT COUNT(*) FROM members WHERE group_id=?", (gid,)).fetchone()[0]
            active = conn.execute("SELECT COUNT(*) FROM members WHERE group_id=? AND status='active'", (gid,)).fetchone()[0]
            verdicts = conn.execute("SELECT COUNT(*) FROM verdicts WHERE group_id=?", (gid,)).fetchone()[0]
            violations = conn.execute("SELECT COUNT(*) FROM verdicts WHERE group_id=? AND result='violation'", (gid,)).fetchone()[0]
            settings = conn.execute("SELECT COUNT(*) FROM group_settings WHERE group_id=?", (gid,)).fetchone()[0]
            rules = conn.execute("SELECT COUNT(*) FROM rules WHERE group_id=?", (gid,)).fetchone()[0] if self._has_table(conn, "rules") else 0
            pending_approvals = conn.execute("SELECT COUNT(*) FROM join_requests WHERE group_id=? AND status='pending'", (gid,)).fetchone()[0] if self._has_table(conn, "join_requests") else 0
            pending_reviews = conn.execute("SELECT COUNT(*) FROM verdicts WHERE group_id=? AND executed=0 AND dry_run=0 AND action IN ('pending','pending_review') AND COALESCE(skipped_reason,'') NOT IN ('unattributed','dry_run','manual_dismiss')", (gid,)).fetchone()[0]
        return {"group_id": gid, "members": members, "active_members": active, "pending_approvals": int(pending_approvals), "pending_reviews": int(pending_reviews),
                "verdicts": verdicts, "violations": violations, "settings": settings, "rules": rules}


    def window_stats(self, days: int = 1, group_id: str = "") -> dict:
        days = max(1, min(int(days), 365))
        now = now_local()
        cutoff_iso = iso_from_datetime(now - timedelta(days=days))
        cutoff_epoch = time.time() - days * 86400
        gid = str(group_id or "")
        with self.store._connect() as conn:
            if gid:
                verdicts = conn.execute("SELECT COUNT(*) FROM verdicts WHERE group_id=? AND ts>=?", (gid, cutoff_iso)).fetchone()[0]
                violations = conn.execute("SELECT COUNT(*) FROM verdicts WHERE group_id=? AND result='violation' AND ts>=?", (gid, cutoff_iso)).fetchone()[0]
                penalties = conn.execute("SELECT COUNT(*) FROM penalties WHERE group_id=? AND created_at>=?", (gid, cutoff_epoch)).fetchone()[0]
            else:
                verdicts = conn.execute("SELECT COUNT(*) FROM verdicts WHERE ts>=?", (cutoff_iso,)).fetchone()[0]
                violations = conn.execute("SELECT COUNT(*) FROM verdicts WHERE result='violation' AND ts>=?", (cutoff_iso,)).fetchone()[0]
                penalties = conn.execute("SELECT COUNT(*) FROM penalties WHERE created_at>=?", (cutoff_epoch,)).fetchone()[0]
        return {"days": days, "group_id": gid, "verdicts": verdicts, "violations": violations, "penalties": penalties,
                "cutoff": cutoff_iso}


    def daily_stats(self, days: int = 7, group_id: str = "") -> list[dict]:
        """近 N 天统计：日期按 AstrBot 配置时区（本地时区）计算。"""
        days = max(1, min(int(days), 90)); gid = str(group_id or "")
        local_now = now_local()
        since_day = (local_now - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        since = since_day + "T00:00:00" + local_now.strftime("%z")
        cutoff_dt = local_now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
        cutoff_epoch = cutoff_dt.timestamp()
        with self.store._connect() as conn:
            if gid:
                vrows = conn.execute("SELECT substr(ts,1,10) d, COUNT(*) c, SUM(CASE WHEN result='violation' THEN 1 ELSE 0 END) v FROM verdicts WHERE group_id=? AND ts>=? GROUP BY d", (gid, since)).fetchall()
                _pr = conn.execute("SELECT created_at FROM penalties WHERE group_id=? AND created_at>=?", (gid, cutoff_epoch)).fetchall()
                trows = conn.execute("SELECT day, SUM(messages), COUNT(DISTINCT group_id) FROM daily_traffic WHERE group_id=? AND day>=? GROUP BY day", (gid, since_day)).fetchall()
            else:
                vrows = conn.execute("SELECT substr(ts,1,10) d, COUNT(*) c, SUM(CASE WHEN result='violation' THEN 1 ELSE 0 END) v FROM verdicts WHERE ts>=? GROUP BY d", (since,)).fetchall()
                _pr = conn.execute("SELECT created_at FROM penalties WHERE created_at>=?", (cutoff_epoch,)).fetchall()
                trows = conn.execute("SELECT day, SUM(messages), COUNT(DISTINCT group_id) FROM daily_traffic WHERE day>=? GROUP BY day", (since_day,)).fetchall()
        pmap = {}
        from .timeutil import iso_from_epoch
        for _r in _pr:
            try: _d = iso_from_epoch(float(_r[0]))[:10]
            except Exception: continue
            pmap[_d] = pmap.get(_d, 0) + 1
        tm = {r[0]: (int(r[1] or 0), int(r[2] or 0)) for r in trows}
        vm = {r[0]: (int(r[1] or 0), int(r[2] or 0)) for r in vrows}
        out = []
        for i in range(days - 1, -1, -1):
            d = (local_now - timedelta(days=i)).strftime("%Y-%m-%d")
            v, viol = vm.get(d, (0, 0)); msgs, active = tm.get(d, (0, 0))
            out.append({"date": d, "verdicts": v, "violations": viol, "penalties": pmap.get(d, 0),
                        "messages": msgs, "active_groups": active})
        return out

