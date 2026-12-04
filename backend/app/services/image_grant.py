"""影像共享授权领域服务。

无人机影像的共享授权按「调查区域 + 申请小组（项目）」分别授予，
不再按整架次笼统开放。授权可被撤回，撤回后该区域片段即失去签用资格，
但撤回前已经出具的调查采用记录不受影响（仍可独立回查）。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.store import store


class ImageGrantService(BaseModuleService):
    MODULE = "image_grant"
    ENTITY = "影像共享授权"
    OPERATION_TERM = "登记授权"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "授权编号", "关联架次", "调查区域", "授权小组", "授权范围",
        "授权版本", "授权人", "授权日期", "失效日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["授权编号", "关联架次", "调查区域", "授权小组"]
    STATUS_ORDER = ["有效", "已撤回", "已过期"]
    ACTION_RULES = {
        "登记授权": "有效",
        "撤回授权": "已撤回",
        "标记过期": "已过期",
        "恢复授权": "有效",
    }
    NEGATIVE_ACTIONS = ["撤回授权", "标记过期"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "撤回授权":
            if entry["status"] == "已撤回":
                return None, f"授权 {entry.get('授权编号')} 已处于撤回状态，不能重复撤回"
            entry["撤回时间"] = _now()
            entry["撤回说明"] = "区域授权被撤回，未通过权限确认的取用请求一律拒绝"
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    # ── 领域查询 ───────────────────────────────────────────────
    def valid_grants(self, sortie: str, area: str, team: str) -> list[dict]:
        """某小组对某架次某区域当前仍有效的授权。"""
        return [
            row for row in store.rows(self.MODULE)
            if row.get("关联架次") == sortie
            and row.get("调查区域") == area
            and row.get("授权小组") == team
            and row.get("status") == "有效"
        ]

    def is_granted(self, sortie: str, area: str, team: str) -> bool:
        return bool(self.valid_grants(sortie, area, team))


def _now() -> str:
    from datetime import datetime

    return datetime.now().strftime("%Y-%m-%d %H:%M")
