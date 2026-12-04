"""启动时 AstrBot / botpy 兼容能力探针。

只做特征检测，不修改宿主；失败时明确告诉用户哪些能力会降级。
"""

from __future__ import annotations

import inspect

from ..kernel import observability as obs


def run(logger) -> dict:
    checks: dict[str, dict] = {}

    try:
        import botpy.message as bm
        from botpy.gateway import BotWebSocket

        base = bm.BaseMessage
        init_sig = inspect.signature(base.__init__)
        checks["quote_fields"] = {
            "ok": len(init_sig.parameters) >= 4 and "data" in init_sig.parameters,
            "detail": str(init_sig),
        }
        checks["gateway_hooks"] = {
            "ok": hasattr(BotWebSocket, "on_message") and hasattr(BotWebSocket, "ws_identify"),
            "detail": "BotWebSocket.on_message/ws_identify",
        }

    except Exception as e:
        checks["botpy"] = {"ok": False, "detail": f"{type(e).__name__}: {e}"}

    ok = all(x["ok"] for x in checks.values())
    for name, result in checks.items():
        level = obs.info if result["ok"] else obs.warning
        level(logger, "兼容", "探针", name=name, ok=result["ok"], detail=result["detail"])
    if ok:
        obs.info(logger, "兼容", "汇总", status="ok")
    else:
        obs.warning(logger, "兼容", "汇总", status="degraded",
                    failed=",".join(k for k, v in checks.items() if not v["ok"]))
    return {"ok": ok, "checks": checks}
