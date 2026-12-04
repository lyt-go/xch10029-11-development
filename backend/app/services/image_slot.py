"""原图处理时段领域服务。

一个班、一个区域的原图只有一个可处理时段；时段只能被一个小组占用，
占用时必须能说明「谁使用这个时段、何时开始」。
时段占用由调查影像领用单的签用流程在同一写事务内驱动，保证先到先得。
"""
from __future__ import annotations

from datetime import datetime

from app.services.base import BaseModuleService
from app.store import store


class ImageSlotService(BaseModuleService):
    MODULE = "image_slot"
    ENTITY = "原图处理时段"
    OPERATION_TERM = "编排时段"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "时段编号", "关联架次", "调查区域", "班次", "占用小组",
        "开始时间", "结束时间", "关联领用单", "备注说明",
    ]
    REQUIRED_FIELDS = ["时段编号", "关联架次", "调查区域", "班次"]
    STATUS_ORDER = ["待占用", "已占用", "已释放"]
    ACTION_RULES = {
        "编排时段": "待占用",
        "释放时段": "已释放",
    }
    NEGATIVE_ACTIONS = []

    def open_slot(self, sortie: str, area: str, shift: str) -> dict | None:
        """找到本班该区域唯一可处理时段。"""
        return next(
            (
                row for row in store.rows(self.MODULE)
                if row.get("关联架次") == sortie
                and row.get("调查区域") == area
                and row.get("班次") == shift
            ),
            None,
        )

    def reserve(
        self,
        slot: dict,
        team: str,
        requisition_id: int,
        start_time: str | None = None,
    ) -> tuple[bool, str]:
        """在领用单事务内占用时段；已被其他小组占用则拒绝。"""
        if slot.get("status") == "已占用":
            holder = slot.get("占用小组", "其他小组")
            return (
                False,
                f"时段 {slot.get('时段编号')} 已被 {holder} 占用（开始时间 "
                f"{slot.get('开始时间') or '待开工'}），{team} 无法再取得本班原图处理时段",
            )
        slot["status"] = "已占用"
        slot["pending"] = False
        slot["abnormal"] = False
        slot["占用小组"] = team
        slot["开始时间"] = start_time or datetime.now().strftime("%Y-%m-%d %H:%M")
        slot["关联领用单"] = f"image_requisition-{requisition_id}"
        store.save_rows(self.MODULE, store.rows(self.MODULE))
        return True, (
            f"时段 {slot.get('时段编号')} 已由 {team} 占用，开始时间 {slot['开始时间']}"
        )
