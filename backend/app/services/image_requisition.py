"""调查影像领用单领域服务（本领域的聚合根）。

地质调查不直接从影像共享页拿可签材料，而是通过「调查影像领用单」取得
正式签用资格。领用单承载全部关键校验：

1. 提交领用：逐区域核验当前授权，已撤回/失效的区域不得记作本次采用，
   独立仍有效的区域可继续办理；
2. 申请时段：甲区原图本班只有一个处理时段，先到先得，占用即记录
   「谁使用这个时段、何时开始」；
3. 确认签用：复核时段与授权，留存实际采用范围、原授权编号和影像版本；
4. 驳回：未通过权限确认的领用单终止，不产生签用资格。

历史已出具调查的采用记录独立保存，授权事后撤回不影响其回查。
"""
from __future__ import annotations

from datetime import datetime

from app.services.base import BaseModuleService
from app.services.image_grant import ImageGrantService
from app.services.image_slot import ImageSlotService
from app.store import store


class ImageRequisitionService(BaseModuleService):
    MODULE = "image_requisition"
    ENTITY = "调查影像领用单"
    OPERATION_TERM = "新建领用"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "领用单编号", "关联架次", "调查区域", "领用小组", "申请版本",
        "处理班次", "关联地质调查", "原授权编号", "实际采用范围",
        "签用版本", "签用时间", "备注说明",
    ]
    REQUIRED_FIELDS = ["领用单编号", "关联架次", "调查区域", "领用小组", "申请版本"]
    STATUS_ORDER = ["待提交", "待领用", "待签用", "已签用", "已驳回"]
    ACTION_RULES = {
        "提交领用": "待领用",
        "申请时段": "待签用",
        "确认签用": "已签用",
        "驳回领用": "已驳回",
    }
    NEGATIVE_ACTIONS = ["驳回领用"]

    # ── 动作流转 ───────────────────────────────────────────────
    def _run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "提交领用":
            return self._submit(entry)
        if action == "申请时段":
            return self._apply_slot(entry)
        if action == "确认签用":
            return self._sign(entry)
        if action == "驳回领用":
            entry["status"] = "已驳回"
            entry["pending"] = False
            entry["abnormal"] = True
            entry["签用时间"] = _now()
            return entry, f"{self.ENTITY} {entry.get('领用单编号')} 已驳回，未取得签用资格"
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    def _submit(self, entry: dict) -> tuple[dict | None, str]:
        """提交领用：逐区域核验授权，剔除已失去资格的区域。"""
        if entry.get("status") == "已驳回":
            return None, f"领用单 {entry.get('领用单编号')} 已驳回，不能重新提交"
        sortie = entry.get("关联架次", "")
        team = entry.get("领用小组", "")
        requested_areas = _split_areas(entry.get("调查区域", ""))
        if not requested_areas:
            return None, "领用单未填写调查区域，无法提交"

        grant_service = ImageGrantService()
        valid_areas: list[str] = []
        valid_grant_nos: list[str] = []
        rejected: list[str] = []
        for area in requested_areas:
            grants = grant_service.valid_grants(sortie, area, team)
            if grants:
                valid_areas.append(area)
                valid_grant_nos.extend(g.get("授权编号", "") for g in grants)
            else:
                rejected.append(area)

        if not valid_areas:
            entry["status"] = "已驳回"
            entry["pending"] = False
            entry["abnormal"] = True
            entry["权限结论"] = "；".join(
                f"{area}无有效授权" for area in rejected
            )
            return None, (
                f"领用单 {entry.get('领用单编号')} 申请的 "
                f"{'、'.join(requested_areas)} 均无有效共享授权，不能领用"
            )

        entry["有效区域"] = "、".join(valid_areas)
        entry["原授权编号"] = "、".join(dict.fromkeys(n for n in valid_grant_nos if n))
        # 原图须先占用本班处理时段；低清副本/预览图无需时段，提交即可签用。
        if "原图" in str(entry.get("申请版本", "")):
            entry["status"] = "待领用"
        else:
            entry["status"] = "待签用"
        entry["pending"] = True
        entry["abnormal"] = False
        message = f"领用单 {entry.get('领用单编号')} 提交成功，有效区域：{'、'.join(valid_areas)}"
        if rejected:
            entry["剔除区域"] = "、".join(rejected)
            message += f"；已失去资格的 {'、'.join(rejected)} 不记作本次采用"
        return entry, message

    def _apply_slot(self, entry: dict) -> tuple[dict | None, str]:
        """申请原图处理时段：本班本区域唯一时段，先到先得。"""
        if entry.get("status") not in ("待领用", "待签用"):
            return None, f"领用单当前状态为{entry.get('status')}，不能申请处理时段"
        if "原图" not in str(entry.get("申请版本", "")):
            return None, "仅原图签用需要占用处理时段；低清副本/预览图无需申请时段"

        sortie = entry.get("关联架次", "")
        team = entry.get("领用小组", "")
        shift = entry.get("处理班次") or _default_shift()
        entry["处理班次"] = shift

        slot_service = ImageSlotService()
        # 一张领用单只处理一个有效区域（区域在提交时已收敛为有效区域）。
        valid_areas = _split_areas(entry.get("有效区域") or entry.get("调查区域", ""))
        if len(valid_areas) > 1:
            return None, "一份原图领用单仅能占用一个区域的处理时段，请按区域拆分领用"
        area = valid_areas[0] if valid_areas else ""
        slot = slot_service.open_slot(sortie, area, shift)
        if slot is None:
            return None, f"{shift} {area} 没有可安排的原图处理时段"

        # 幂等：本小组已占用该时段时，重复申请直接回执而不驳回领用单。
        if slot.get("status") == "已占用" and slot.get("占用小组") == team:
            entry["占用时段"] = slot.get("时段编号")
            entry["时段开始时间"] = slot.get("开始时间")
            entry["status"] = "待签用"
            return entry, f"时段 {slot.get('时段编号')} 已由本小组占用，无需重复申请"

        ok, reason = slot_service.reserve(slot, team, int(entry["id"]))
        if not ok:
            entry["status"] = "已驳回"
            entry["pending"] = False
            entry["abnormal"] = True
            entry["权限结论"] = reason
            return None, reason

        entry["占用时段"] = slot.get("时段编号")
        entry["时段开始时间"] = slot.get("开始时间")
        entry["status"] = "待签用"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, reason

    def _sign(self, entry: dict) -> tuple[dict | None, str]:
        """确认签用：复核授权与时段，留存采用范围、授权编号、影像版本。"""
        if entry.get("status") == "已签用":
            return None, f"领用单 {entry.get('领用单编号')} 已签用，不能重复签用"
        if entry.get("status") == "已驳回":
            return None, f"领用单 {entry.get('领用单编号')} 已驳回，不能签用"
        if entry.get("status") != "待签用":
            return None, f"领用单当前状态为{entry.get('status')}，需先完成提交与时段申请"

        sortie = entry.get("关联架次", "")
        team = entry.get("领用小组", "")
        area = _first_area(entry.get("有效区域") or entry.get("调查区域", ""))
        version = str(entry.get("申请版本", ""))

        # 授权复核：撤回发生在签用前时，签用必须失败。
        if not ImageGrantService().is_granted(sortie, area, team):
            entry["status"] = "已驳回"
            entry["pending"] = False
            entry["abnormal"] = True
            entry["权限结论"] = f"{area}授权已失效，签用前复核未通过"
            return None, f"{area}授权已被撤回或失效，领用单不能签用"

        # 原图必须能说明谁使用时段、何时开始。
        if "原图" in version:
            slot = ImageSlotService().open_slot(
                sortie, area, entry.get("处理班次") or _default_shift()
            )
            if slot is None or slot.get("status") != "已占用" or slot.get("占用小组") != team:
                return None, (
                    f"{area}原图签用需要本小组持有的处理时段；"
                    "当前无法说明谁使用该时段及开始时间，拒绝签用"
                )
            entry["签用人"] = team
            entry["时段开始时间"] = slot.get("开始时间")
            entry["占用时段"] = slot.get("时段编号")

        entry["status"] = "已签用"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["签用时间"] = _now()
        entry["实际采用范围"] = entry.get("有效区域") or area
        entry["签用版本"] = version
        # 原授权编号在提交时已固化；这里再次确认仍有效。
        entry["签用授权编号"] = entry.get("原授权编号", "")
        entry["材料快照"] = self._snapshot_materials(sortie, area, version)
        return entry, (
            f"领用单 {entry.get('领用单编号')} 已签用：采用 {entry['实际采用范围']}，"
            f"授权 {entry.get('原授权编号')}，版本 {version}"
        )

    def _snapshot_materials(self, sortie: str, area: str, version: str) -> list[dict]:
        """签用时固化实际拿到的材料编号与版本。"""
        snapshot = []
        for material in store.rows("image_material"):
            if (
                material.get("关联架次") == sortie
                and material.get("调查区域") == area
                and (version == "全部版本" or material.get("影像版本") in version)
            ):
                snapshot.append({
                    "影像编号": material.get("影像编号"),
                    "影像版本": material.get("影像版本"),
                    "清晰度": material.get("清晰度"),
                })
        return snapshot

    # ── 采用记录回查 ───────────────────────────────────────────
    def adoption_records(self, *, survey: str | None = None) -> list[dict]:
        """已出具调查的实际采用记录：范围、原授权编号、影像版本独立可查。"""
        records = [
            row for row in store.rows(self.MODULE)
            if row.get("status") == "已签用"
        ]
        if survey:
            records = [row for row in records if row.get("关联地质调查") == survey]
        return [
            {
                "领用单编号": row.get("领用单编号"),
                "关联地质调查": row.get("关联地质调查"),
                "关联架次": row.get("关联架次"),
                "实际采用范围": row.get("实际采用范围"),
                "原授权编号": row.get("原授权编号"),
                "签用授权编号": row.get("签用授权编号"),
                "签用版本": row.get("签用版本"),
                "领用小组": row.get("领用小组"),
                "签用人": row.get("签用人"),
                "签用时间": row.get("签用时间"),
                "材料快照": row.get("材料快照", []),
            }
            for row in records
        ]


def _split_areas(raw: str) -> list[str]:
    for sep in ("、", "，", ",", "/", " "):
        raw = raw.replace(sep, "|")
    return [part.strip() for part in raw.split("|") if part.strip()]


def _first_area(raw: str) -> str:
    areas = _split_areas(raw)
    return areas[0] if areas else raw.strip()


def _default_shift() -> str:
    return datetime.now().strftime("%Y-%m-%d") + " 夜班"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")
