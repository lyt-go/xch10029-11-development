"""影像材料领域服务。

同一架次（DR-748）按调查区域、按版本（低清工作副本 / 预览图 / 原图）拆成
独立片段，每个片段有独立影像编号（FIL-331 系列）。片段能否查看或下载，
只看申请小组是否持有该区域当前有效的授权或已签用的领用单；
仅凭编号（即使编号正确）不通过权限确认。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.image_grant import ImageGrantService
from app.store import store


class ImageMaterialService(BaseModuleService):
    MODULE = "image_material"
    ENTITY = "影像材料"
    OPERATION_TERM = "归档材料"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "影像编号", "关联架次", "调查区域", "影像版本", "片段名称",
        "清晰度", "归档位置", "归档日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["影像编号", "关联架次", "调查区域", "影像版本"]
    STATUS_ORDER = ["可领取", "已撤回", "已归档"]
    ACTION_RULES = {
        "归档材料": "可领取",
        "撤回片段": "已撤回",
        "封存归档": "已归档",
    }
    NEGATIVE_ACTIONS = ["撤回片段"]

    # ── 权限校验 ───────────────────────────────────────────────
    def check_access(self, material_id: int, team: str) -> tuple[bool, str, dict | None]:
        """共享页权限确认：查看/下载片段前的统一校验。

        校验顺序：片段存在 → 片段未被撤回 → 区域授权有效 →
        原图额外校验处理时段占用（谁使用、何时开始）。
        相邻项目即使查到影像编号，没有本区域授权也一律拒绝。
        """
        material = store.find(self.MODULE, material_id)
        if material is None:
            return False, f"影像材料 {material_id} 不存在或已归档", None

        sortie = material.get("关联架次", "")
        area = material.get("调查区域", "")
        version = material.get("影像版本", "")

        if material.get("status") == "已撤回":
            return False, f"{area}片段{material.get('影像编号')}已撤回，无法查看或下载", material

        grant_service = ImageGrantService()
        if not grant_service.is_granted(sortie, area, team):
            return (
                False,
                f"小组 {team} 未取得 {sortie} {area} 的有效共享授权，"
                f"仅凭影像编号 {material.get('影像编号')} 不能通过权限确认",
                material,
            )

        if version == "原图":
            slot = self._team_slot(sortie, area, team)
            if slot is None and not self._signed_requisition(sortie, area, team, version):
                return (
                    False,
                    f"{area}原图需要本班处理时段占用资格；{team} 未占用时段且无签用记录，拒绝下载",
                    material,
                )
            if slot is not None:
                return (
                    True,
                    f"权限确认通过：{team} 占用时段 {slot.get('时段编号')}，"
                    f"开始时间 {slot.get('开始时间') or '待开工'}，可下载{area}原图",
                    material,
                )
        return True, f"权限确认通过：{team} 持有 {area} 有效授权，可下载{version}", material

    def availability(self, sortie: str, team: str) -> list[dict]:
        """当前可取材料清单：逐片段给出权限状态，区分旧工作副本与现在可签材料。"""
        grant_service = ImageGrantService()
        result = []
        for material in store.rows(self.MODULE):
            if material.get("关联架次") != sortie:
                continue
            area = material.get("调查区域", "")
            has_grant = grant_service.is_granted(sortie, area, team)
            slot = self._team_slot(sortie, area, team) if has_grant else None
            ok, reason, _ = self.check_access(int(material["id"]), team)
            result.append({
                "影像编号": material.get("影像编号"),
                "调查区域": area,
                "影像版本": material.get("影像版本"),
                "清晰度": material.get("清晰度"),
                "片段状态": material.get("status"),
                "授权有效": has_grant,
                "时段占用": slot.get("时段编号") if slot else "",
                "可取用": ok,
                "权限说明": reason,
            })
        return result

    # ── 内部辅助 ───────────────────────────────────────────────
    @staticmethod
    def _team_slot(sortie: str, area: str, team: str) -> dict | None:
        for row in store.rows("image_slot"):
            if (
                row.get("关联架次") == sortie
                and row.get("调查区域") == area
                and row.get("占用小组") == team
                and row.get("status") == "已占用"
            ):
                return row
        return None

    @staticmethod
    def _signed_requisition(sortie: str, area: str, team: str, version: str) -> dict | None:
        for row in store.rows("image_requisition"):
            if (
                row.get("关联架次") == sortie
                and row.get("调查区域") == area
                and row.get("领用小组") == team
                and row.get("status") == "已签用"
                and version in str(row.get("签用版本", ""))
            ):
                return row
        return None
