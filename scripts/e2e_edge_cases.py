#!/usr/bin/env python3
"""调查影像领用单边界场景验证（与主场景脚本互补，需对全新数据库运行）。"""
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
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"ok": False, "message": raw[:200]}


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name}  {detail}")


def create_requisition(no: str, area: str, team: str, version: str = "原图") -> dict:
    _, r = call("POST", "/image_requisition", {"values": {
        "领用单编号": no, "关联架次": "DR-748", "调查区域": area,
        "领用小组": team, "申请版本": version, "处理班次": "2026-12-04 夜班",
    }})
    assert r["ok"], r
    return r["entry"]


def grant_id(no: str) -> int:
    q = urllib.parse.urlencode({"size": "50"})
    _, rows = call("GET", f"/image_grant?{q}")
    return next(x["id"] for x in rows["items"] if x["授权编号"] == no)


# ── A. 申请区域全部失效 → 提交即驳回 ────────────────────────────
print("\n[A] GS-882 在 GRA-491 撤回后单独申请乙区原图")
call("POST", f"/image_grant/{grant_id('GRA-491')}/actions", {"action": "撤回授权"})
e = create_requisition("REQ-EDGE-A", "乙区", "GS-882")
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "提交领用"})
check("全区域无授权时提交失败", r["ok"] is False, r.get("message", ""))
_, e2 = call("GET", f"/image_requisition/{e['id']}")
check("领用单直接标记已驳回", e2.get("status") == "已驳回", str(e2.get("status")))
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "提交领用"})
check("已驳回领用单不能重新提交", r["ok"] is False and "驳回" in r["message"], r.get("message", ""))

# ── B. 时段占用后、签用前授权被撤回 → 签用失败 ─────────────────
print("\n[B] GS-883 占用时段后甲区授权被撤回，签用必须失败")
e = create_requisition("REQ-EDGE-B", "甲区", "GS-883")
call("POST", f"/image_requisition/{e['id']}/actions", {"action": "提交领用"})
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "申请时段"})
check("GS-883 占用时段成功", r["ok"] is True, r.get("message", ""))
call("POST", f"/image_grant/{grant_id('GRA-492')}/actions", {"action": "撤回授权"})
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "确认签用"})
check("撤权后签用被拒", r["ok"] is False, r.get("message", ""))
_, e2 = call("GET", f"/image_requisition/{e['id']}")
check("领用单转为已驳回", e2.get("status") == "已驳回", str(e2.get("status")))
# 恢复授权，验证恢复动作
call("POST", f"/image_grant/{grant_id('GRA-492')}/actions", {"action": "恢复授权"})
_, g = call("GET", f"/image_grant/{grant_id('GRA-492')}")
check("恢复授权后状态回到有效", g.get("status") == "有效", str(g.get("status")))

# ── C. 时段申请幂等：同一小组重复申请不驳回自己的单子 ──────────
print("\n[C] GS-883 新单再次申请同一时段（幂等）")
e = create_requisition("REQ-EDGE-C", "甲区", "GS-883")
call("POST", f"/image_requisition/{e['id']}/actions", {"action": "提交领用"})
_, r1 = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "申请时段"})
_, r2 = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "申请时段"})
check("首次申请成功", r1["ok"] is True, r1.get("message", ""))
check("重复申请幂等成功且不驳回", r2["ok"] is True and r2["entry"]["status"] == "待签用", r2.get("message", ""))
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "确认签用"})
check("幂等后仍可正常签用", r["ok"] is True and r["entry"]["status"] == "已签用", r.get("message", ""))
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "确认签用"})
check("重复签用被拒绝", r["ok"] is False, r.get("message", ""))

# ── D. 先到先得：GS-882 再申请仍被拒（时段已归 GS-883）────────
print("\n[D] GS-882 竞争同一时段失败")
e = create_requisition("REQ-EDGE-D", "甲区", "GS-882")
call("POST", f"/image_requisition/{e['id']}/actions", {"action": "提交领用"})
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "申请时段"})
check("竞争小组拿不到时段", r["ok"] is False and "GS-883" in r["message"], r.get("message", ""))

# ── E. 低清版本无需时段，撤权区域外仍可独立办理 ───────────────
print("\n[E] GS-882 甲区低清副本领用（乙区已失格不影响甲区）")
e = create_requisition("REQ-EDGE-E", "甲区、乙区", "GS-882", version="低清工作副本")
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "提交领用"})
check("混合区域提交后仅保留甲区", r["ok"] and r["entry"]["有效区域"] == "甲区", r.get("message", ""))
check("非原图版本提交即待签用", r["entry"]["status"] == "待签用")
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "确认签用"})
check("低清副本签用成功", r["ok"] and r["entry"]["签用版本"] == "低清工作副本", r.get("message", ""))

# ── F. 多区域原图领用：时段申请要求按区域拆分 ─────────────────
print("\n[F] 构造两区均有效后申请原图时段（应要求拆分）")
# 恢复 GRA-491，使 GS-882 在甲、乙两区同时持有有效授权
call("POST", f"/image_grant/{grant_id('GRA-491')}/actions", {"action": "恢复授权"})
e = create_requisition("REQ-EDGE-F", "甲区、乙区", "GS-882", version="原图")
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "提交领用"})
check("两区授权均有效，提交保留两区", r["ok"] and r["entry"]["有效区域"] == "甲区、乙区", r.get("message", ""))
_, r = call("POST", f"/image_requisition/{e['id']}/actions", {"action": "申请时段"})
check("多区域原图时段申请被要求拆分", r["ok"] is False and "拆分" in r["message"], r.get("message", ""))
# 单区域领用不受影响
e2 = create_requisition("REQ-EDGE-F2", "甲区", "GS-882", version="原图")
call("POST", f"/image_requisition/{e2['id']}/actions", {"action": "提交领用"})
_, r = call("POST", f"/image_requisition/{e2['id']}/actions", {"action": "申请时段"})
check("单区域原图时段申请正常（若空闲则成功）", r["ok"] is True or "GS-883" in r["message"], r.get("message", ""))

print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
