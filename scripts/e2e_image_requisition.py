#!/usr/bin/env python3
"""调查影像领用单 / 影像分区共享 端到端场景验证。

场景（题目要求）：
  DR-748 同架次含甲、乙两区；GS-882 持旧许可下载过两区低清工作副本，
  尚未向归档端领取可签材料。乙区 GRA-491 被撤回，另一组 GS-883 来申请
  仍有效的甲区原图处理时段。验证：
    1. 撤权前后共享页权限确认（相邻项目凭 FIL 编号也不能过校验）
    2. GS-882 凭原选材单领用，乙区不得记作本次采用，甲区独立有效
    3. 甲区原图本班唯一时段：谁占用、何时开始
    4. 原工作副本与当前可取材料的差别
    5. 历史已出具调查的采用记录独立回查
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8000/api"
PASS = 0
FAIL = 0


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"ok": False, "message": f"非 JSON 错误响应：{raw[:200]}"}


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name}  {detail}")


def find(items: list[dict], **kw) -> dict:
    for row in items:
        if all(str(row.get(k)) == str(v) for k, v in kw.items()):
            return row
    return {}


# ── 0. 初始数据确认 ─────────────────────────────────────────────
print("\n[0] 初始数据：DR-748 授权 / 材料 / 时段 / 历史采用")
_, grants = call("GET", "/image_grant?size=50")
_, mats = call("GET", "/image_material?size=50")
_, slots = call("GET", "/image_slot?size=50")
_, reqs = call("GET", "/image_requisition?size=50")
gra491 = find(grants["items"], 授权编号="GRA-491")
slot = slots["items"][0]
check("GRA-491 乙区授权初始为有效", gra491.get("status") == "有效", str(gra491.get("status")))
check("甲区原图时段初始待占用", slot.get("status") == "待占用", str(slot.get("status")))
check("历史领用单 REQ-25001 已签用", find(reqs["items"], 领用单编号="REQ-25001").get("status") == "已签用")

# ── 1. 撤权前：权限确认基线 ─────────────────────────────────────
print("\n[1] 撤权前共享页权限确认")
# FIL-331-B3 = 乙区原图 id=6；FIL-331-A3 = 甲区原图 id=3；FIL-331-B1 = 乙区低清 id=4
_, r = call("GET", "/image-sharing/access-check/4?team=" + urllib.parse.quote("GS-882"))
check("撤权前 GS-882 可过乙区低清权限确认（授权基线）", r["passed"] is True, r["message"])
_, r = call("GET", "/image-sharing/access-check/6?team=" + urllib.parse.quote("GS-882"))
check("撤权前 GS-882 乙区原图因无时段被拒（授权本身有效）",
      r["passed"] is False and "时段" in r["message"], r["message"])
_, r = call("GET", "/image-sharing/access-check/3?team=" + urllib.parse.quote("GS-882"))
check("撤权前 GS-882 甲区原图因无时段被拒", r["passed"] is False and "时段" in r["message"], r["message"])
_, r = call("GET", "/image-sharing/access-check/1?team=" + urllib.parse.quote("GS-882"))
check("GS-882 甲区低清副本可下载（授权有效）", r["passed"] is True, r["message"])
# 相邻项目 GS-884 无任何授权，即使知道 FIL-331-A3 编号
_, r = call("GET", "/image-sharing/access-check/3?team=" + urllib.parse.quote("GS-884"))
check("相邻项目 GS-884 凭编号不能过权限确认", r["passed"] is False and "授权" in r["message"], r["message"])
_, r = call("GET", "/image-sharing/access-check/6?team=" + urllib.parse.quote("GS-883"))
check("GS-883 无乙区授权，乙区片段被拒", r["passed"] is False, r["message"])

# ── 2. 撤回乙区 GRA-491 ─────────────────────────────────────────
print("\n[2] 撤回乙区授权 GRA-491")
code, r = call("POST", f"/image_grant/{gra491['id']}/actions", {"action": "撤回授权"})
check("撤回动作成功", code == 200 and r["ok"] is True, r.get("message", ""))
check("GRA-491 状态变已撤回", r["entry"]["status"] == "已撤回")
check("撤回留有撤回时间", bool(r["entry"].get("撤回时间")))
# 重复撤回应被拒绝
code, r = call("POST", f"/image_grant/{gra491['id']}/actions", {"action": "撤回授权"})
check("重复撤回被拒绝", r["ok"] is False, r.get("message", ""))

# ── 3. 撤权后：乙区下载失败，甲区独立有效 ───────────────────────
print("\n[3] 撤权后重新打开影像共享页")
_, r = call("GET", "/image-sharing/access-check/6?team=" + urllib.parse.quote("GS-882"))
check("乙区原图下载失败（权限确认不通过）", r["passed"] is False, r["message"])
_, r = call("GET", "/image-sharing/access-check/4?team=" + urllib.parse.quote("GS-882"))
check("乙区低清工作副本同样被拒", r["passed"] is False and "授权" in r["message"], r["message"])
_, r = call("GET", "/image-sharing/access-check/3?team=" + urllib.parse.quote("GS-882"))
check("甲区授权独立有效（仅卡在时段）", r["passed"] is False and "时段" in r["message"], r["message"])
_, r = call("GET", "/image-sharing/access-check/2?team=" + urllib.parse.quote("GS-882"))
check("甲区预览图可查原来源（授权内可下载）", r["passed"] is True, r["message"])

# ── 4. 原工作副本 vs 当前可取材料 差别 ──────────────────────────
print("\n[4] GS-882 当前可取材料清单（对比旧工作副本）")
_, r = call("GET", "/image-sharing/availability/DR-748?team=" + urllib.parse.quote("GS-882"))
items = {f"{x['调查区域']}-{x['影像版本']}": x for x in r["items"]}
check("清单覆盖 6 个片段", r["total"] == 6, str(r["total"]))
check("甲区低清副本仍可取", items["甲区-低清工作副本"]["可取用"] is True)
check("甲区预览图可取", items["甲区-预览图"]["可取用"] is True)
check("甲区原图待时段不可取", items["甲区-原图"]["可取用"] is False)
check("乙区低清副本已不可取（旧副本来源失效）", items["乙区-低清工作副本"]["可取用"] is False)
check("乙区原图已不可取", items["乙区-原图"]["可取用"] is False)
check("乙区条目授权有效标记为 False", items["乙区-原图"]["授权有效"] is False)

# ── 5. GS-882 凭原选材单新建领用单（甲、乙两区）────────────────
print("\n[5] GS-882 新建领用单 REQ-NEW（申请甲乙两区原图）")
code, r = call("POST", "/image_requisition", {"values": {
    "领用单编号": "REQ-NEW-GS882",
    "关联架次": "DR-748",
    "调查区域": "甲区、乙区",
    "领用小组": "GS-882",
    "申请版本": "原图",
    "处理班次": "2026-12-04 夜班",
    "关联地质调查": "geology_survey-2",
    "备注说明": "凭原选材单请求甲区签用",
}})
check("领用单登记成功", r["ok"] is True, r.get("message", ""))
req_id = r["entry"]["id"]
code, r = call("POST", f"/image_requisition/{req_id}/actions", {"action": "提交领用"})
check("提交领用成功（乙区被剔除）", r["ok"] is True, r.get("message", ""))
check("有效区域只保留甲区", r["entry"].get("有效区域") == "甲区", str(r["entry"].get("有效区域")))
check("乙区记入剔除区域", r["entry"].get("剔除区域") == "乙区", str(r["entry"].get("剔除区域")))
check("固化原授权编号 GRA-490", r["entry"].get("原授权编号") == "GRA-490", str(r["entry"].get("原授权编号")))
check("状态进入待领用", r["entry"]["status"] == "待领用")

# ── 6. 另一组 GS-883 先申请同一加工时段（GS-882 提交前）────────
print("\n[6] GS-883 就甲区原图申请同一处理时段")
code, r3 = call("POST", "/image_requisition", {"values": {
    "领用单编号": "REQ-NEW-GS883",
    "关联架次": "DR-748",
    "调查区域": "甲区",
    "领用小组": "GS-883",
    "申请版本": "原图",
    "处理班次": "2026-12-04 夜班",
    "备注说明": "另一组申请本班甲区原图处理时段",
}})
req3_id = r3["entry"]["id"]
call("POST", f"/image_requisition/{req3_id}/actions", {"action": "提交领用"})
code, r = call("POST", f"/image_requisition/{req3_id}/actions", {"action": "申请时段"})
check("GS-883 时段申请成功", r["ok"] is True, r.get("message", ""))
check("GS-883 进入待签用", r["entry"]["status"] == "待签用")
check("占用记录含占用小组 GS-883", r["entry"].get("占用时段") == "SLOT-DR748-A-夜1")
check("占用记录含开始时间", bool(r["entry"].get("时段开始时间")), str(r["entry"].get("时段开始时间")))
# 确认时段实体本身
_, slots2 = call("GET", "/image_slot?size=50")
s = slots2["items"][0]
check("时段实体状态已占用", s["status"] == "已占用" and s["占用小组"] == "GS-883", str(s))
check("时段实体写入开始时间与领用单", bool(s["开始时间"]) and s["关联领用单"] == f"image_requisition-{req3_id}")

# ── 7. GS-883 确认签用甲区原图 ──────────────────────────────────
print("\n[7] GS-883 确认签用甲区原图")
code, r = call("POST", f"/image_requisition/{req3_id}/actions", {"action": "确认签用"})
check("GS-883 签用成功", r["ok"] is True, r.get("message", ""))
entry3 = r.get("entry") or {}
check("签用留存实际采用范围=甲区", entry3.get("实际采用范围") == "甲区")
check("签用留存原授权编号=GRA-492", entry3.get("原授权编号") == "GRA-492")
check("签用留存影像版本=原图", entry3.get("签用版本") == "原图")
check("材料快照含 FIL-331-A3", any(x["影像编号"] == "FIL-331-A3" for x in entry3.get("材料快照", [])))
# 签用后共享页：GS-883 下载甲区原图应通过
_, r = call("GET", "/image-sharing/access-check/3?team=" + urllib.parse.quote("GS-883"))
check("签用后 GS-883 甲区原图权限确认通过", r["passed"] is True, r["message"])

# ── 8. GS-882 再申请同一时段 → 先到先得，失败 ──────────────────
print("\n[8] GS-882 随后申请同一时段（应失败）")
code, r = call("POST", f"/image_requisition/{req_id}/actions", {"action": "申请时段"})
check("GS-882 时段申请被拒（唯一时段）", r["ok"] is False and "GS-883" in r["message"], r.get("message", ""))
# 其领用单被驳回，不能签用
_, rr = call("GET", f"/image_requisition/{req_id}")
check("GS-882 领用单被驳回", rr.get("status") == "已驳回", str(rr.get("status")))
code, r = call("POST", f"/image_requisition/{req_id}/actions", {"action": "确认签用"})
check("被驳回领用单不能签用", r["ok"] is False, r.get("message", ""))
# 共享页 GS-882 甲区原图仍因无时段被拒
_, r = call("GET", "/image-sharing/access-check/3?team=" + urllib.parse.quote("GS-882"))
check("GS-882 甲区原图下载仍失败（无时段）", r["passed"] is False, r["message"])

# ── 9. 历史已出具调查采用记录独立回查 ──────────────────────────
print("\n[9] 历史调查采用记录回查（授权撤回后仍可查）")
_, r = call("GET", "/image-requisition/adoption")
check("回查返回 2 条已签用记录（REQ-25001 + GS-883 新单）", r["total"] == 2, str(r["total"]))
old = find(r["items"], 领用单编号="REQ-25001")
check("旧报告实际采用范围可查", old.get("实际采用范围") == "甲区")
check("旧报告原授权编号可查（GRA-480 已失效仍留痕）", old.get("原授权编号") == "GRA-480")
check("旧报告影像版本可查", old.get("签用版本") == "低清工作副本")
check("旧报告材料快照可查", any(x["影像编号"] == "FIL-331-A1" for x in old.get("材料快照", [])))
_, r = call("GET", "/image-requisition/adoption?survey=" + urllib.parse.quote("geology_survey-2"))
check("按地质调查编号过滤回查有效", r["total"] == 1 and r["items"][0]["领用单编号"] == "REQ-25001")

# ── 10. 附加：低清/预览领用无需时段，流程可独立办理 ───────────
print("\n[10] GS-882 甲区预览图领用（不需处理时段）")
code, r = call("POST", "/image_requisition", {"values": {
    "领用单编号": "REQ-PREVIEW-GS882",
    "关联架次": "DR-748",
    "调查区域": "甲区",
    "领用小组": "GS-882",
    "申请版本": "预览图",
    "关联地质调查": "geology_survey-2",
}})
pv_id = r["entry"]["id"]
code, r = call("POST", f"/image_requisition/{pv_id}/actions", {"action": "提交领用"})
check("预览图领用提交后直接进入待签用", r["ok"] and r["entry"]["status"] == "待签用", r.get("message", ""))
code, r = call("POST", f"/image_requisition/{pv_id}/actions", {"action": "申请时段"})
check("预览图申请时段被明确告知无需时段", r["ok"] is False and "时段" in r["message"], r.get("message", ""))
code, r = call("POST", f"/image_requisition/{pv_id}/actions", {"action": "确认签用"})
check("预览图领用单可直接签用", r["ok"] is True and r["entry"]["status"] == "已签用", r.get("message", ""))
check("预览签用留存版本与授权编号", r["entry"].get("签用版本") == "预览图" and r["entry"].get("原授权编号") == "GRA-490")

print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
