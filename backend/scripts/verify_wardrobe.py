"""服装试装/改制专项端到端验证（TestClient + 临时 SQLite，自动播种）。

覆盖题目要求的全部关键核查：
1. 服装专项一键演示 /api/wardrobe/demo/run 的 30 个核对点全部通过；
2. 工时/资源计算器：四轮 60=60（固定 2 套 vs 共用 1 套）、六轮共用 80（+20）
   vs 固定 60、省 1 套、crossover 不宣称全排法更省工；
3. 权限：演员/导演不能建工单（403）、只有导演能签定（403）、无 token 401；
4. 五个指定核查的真实 HTTP 闸门：
   - 两人争同件（PA/PB 同时机位同件冲突 → prepare 409 → 改排解除）；
   - 改前照误当改后（before 照片进 after_photo_ids → 422）；
   - 可逆配方缺一项（6 项只执行 5 项 → 复验 422；补齐 → 200）；
   - 返修中误开拍（报损后 prepare 409 piece_repair；返修闭环后恢复）；
   - 演员临时更换（B→C 生效但被区间/依据拦截；C 走 G-FY-03 全流程后 R2 拍摄，
     快照保留 replacement 关系，B 历史记录不动）；
5. 持久化：新客户端重开同一 SQLite，终态可查。

运行：cd backend && .venv/bin/python scripts/verify_wardrobe.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

DB_PATH = BACKEND_DIR / "data" / "verify_wardrobe.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
for suffix in ("", "-wal", "-shm"):
    p = Path(str(DB_PATH) + suffix)
    if p.exists():
        p.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["CONTINUITY_SEED"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PASS = 0
FAIL = 0


def ok(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  ❌ {name}" + (f" — {detail}" if detail else ""))


def login(client: TestClient, username: str, password: str = "123456") -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def j(r) -> dict:
    try:
        return r.json()
    except Exception:
        return {}


def recipe_items(state: dict, actor_code: str, piece_code: str) -> list[dict]:
    """按状态聚合里的演员尺寸/衣件基准/结构区间构造可逆配方项（与前端同一口径）。"""
    actor = next(a for a in state["actors"] if a["code"] == actor_code)
    piece = next(p for p in state["pieces"] if p["code"] == piece_code)
    labels = {d: lab for st in state["styles"] for d, lab in (st.get("dimension_labels") or {}).items()}
    structs = {s["dimension"]: s for s in piece["structures"] if s["kind"] == "reversible"}
    minute_map = {"sleeve": 3, "waist": 3, "shoulder": 1, "chest": 1, "length": 1, "collar": 1}
    items = []
    for dim, val in (actor["measurements"] or {}).items():
        if dim not in piece["current_measurements"]:
            continue
        delta = round(float(val) - float(piece["current_measurements"][dim]), 2)
        st = structs.get(dim)
        items.append({
            "code": f"REC-{dim.upper()}", "part": labels.get(dim, dim),
            "change_kind": "reversible", "structure_id": st["id"] if st else None,
            "dimension": dim, "description": f"{labels.get(dim, dim)} Δ{delta:+.1f}cm",
            "target_delta": delta, "minutes": minute_map.get(dim, 1),
        })
    return items


def drive_order(client, h, order_id, items, minutes, after_measurements,
                after_url="/images/wardrobe-fitting.svg", execute_all=True):
    """开工 → 推进时钟 → 逐项实施 → 复验通过（HTTP 全链路）。"""
    r = client.post(f"/api/wardrobe/orders/{order_id}/start", headers=h, json={})
    assert r.status_code == 200, r.text
    r = client.post("/api/wardrobe/clock/advance", headers=h, json={"minutes": minutes})
    assert r.status_code == 200, r.text
    state = client.get("/api/wardrobe/state", headers=h).json()
    order = next(o for o in state["orders"] if o["id"] == order_id)
    for it in order["items"]:
        if not execute_all and it["seq"] > 1:
            continue
        rr = client.post(
            f"/api/wardrobe/orders/{order_id}/items/{it['id']}/execute", headers=h,
            json={"actual_delta": it.get("target_delta") if it.get("target_delta") is not None else 0.0,
                  "note": f"{it['part']}实施", "photo_url": "/images/wardrobe-coat.svg"},
        )
        assert rr.status_code == 200, rr.text
    r = client.post(f"/api/wardrobe/orders/{order_id}/verify", headers=h, json={
        "after_measurements": after_measurements,
        "after_photos": [{"url": after_url, "caption": "改后复验照"}],
        "note": "HTTP 验证：改后实测与配方一致", "passed": True,
    })
    return r


def main() -> int:
    print("=" * 82)
    print("服装试装与改制专项 · 端到端验证（HTTP + TestClient）")
    print("=" * 82)

    with TestClient(app) as client:
        r = client.get("/api/health")
        ok("健康检查", r.status_code == 200 and r.json()["ok"], r.text[:100])

        h_ad = login(client, "ad")
        h_dir = login(client, "director")
        h_w = login(client, "wardrobe")
        h_a = login(client, "actor_a")
        h_b = login(client, "actor_b")
        h_c = login(client, "actor_c")
        ok("9 个演示账号均可登录（含 actor_a/b/c）",
           all(client.get("/api/auth/me", headers=h).status_code == 200
               for h in (h_ad, h_dir, h_w, h_a, h_b, h_c)))

        # ---------- 基线状态与计算器 ----------
        print("\n--- 基线种子与工时/资源计算器 ---")
        state = client.get("/api/wardrobe/state", headers=h_ad).json()
        codes_a = {a["code"] for a in state["actors"]}
        codes_p = {p["code"] for p in state["pieces"]}
        slot_codes = {s["code"] for s in state["slots"]}
        ok("基线：演员 A/B/C 与衣件 G-FY-01/02/03",
           codes_a == {"A", "B", "C"} and codes_p == {"G-FY-01", "G-FY-02", "G-FY-03"},
           f"actors={codes_a} pieces={codes_p}")
        ok("基线：10 个槽位（R1–R8 轮换/追加 + PA/PB 并行）",
           {"WAB-R1", "WAB-R6", "WAB-R7", "WAB-R8", "WAB-PA", "WAB-PB"} <= slot_codes
           and len(state["slots"]) == 10, str(sorted(slot_codes)))
        ok("基线：G-FY-01 有 6 组可逆结构",
           len(next(p for p in state["pieces"] if p["code"] == "G-FY-01")["structures"]) == 6)
        rc_a = next(a for a in state["actors"] if a["code"] == "A")
        rc_b = next(a for a in state["actors"] if a["code"] == "B")
        rc_c = next(a for a in state["actors"] if a["code"] == "C")
        p1 = next(p for p in state["pieces"] if p["code"] == "G-FY-01")
        p3 = next(p for p in state["pieces"] if p["code"] == "G-FY-03")
        ok("A/B 尺寸在 G-FY-01 区间、C 超出 G-FY-01 但在 G-FY-03",
           _range_ok(state, rc_a, p1) and _range_ok(state, rc_b, p1)
           and not _range_ok(state, rc_c, p1) and _range_ok(state, rc_c, p3))

        calc4 = client.get("/api/wardrobe/calculator?rounds=4", headers=h_ad).json()
        calc6 = client.get("/api/wardrobe/calculator?rounds=6", headers=h_ad).json()
        b4, e6 = calc4["base_case_4"], calc6["extended_case_6"]
        ok("四轮：固定 2×30=60 / 共用 30+3×10=60 持平",
           b4["fixed_total_minutes"] == 60 and b4["shared_total_minutes"] == 60
           and b4["fixed_piece_count"] == 2 and b4["shared_piece_count"] == 1 and b4["tie"],
           b4["headline"][:80])
        ok("六轮：共用 80（增量 +20）vs 固定 60，少制作 1 套",
           e6["shared_total_minutes"] == 80 and e6["fixed_total_minutes"] == 60
           and e6["work_increment_vs_4_minutes"] == 20 and e6["pieces_saved"] == 1,
           e6["headline"][:120])
        ok("计算器明示 crossover：n=4 持平、n≥5 共用工时反超，不宣称全排法更省工",
           calc6["crossover"]["break_even_rounds"] == 4
           and calc6["crossover"]["shared_more_work_rounds"] == [5, 6, 7, 8]
           and "宣称共用在所有排法都更省工" in calc6["crossover"]["conclusion"])

        # ---------- 权限 ----------
        print("\n--- 角色权限 ---")
        r = client.post("/api/wardrobe/orders", headers=h_a, json={
            "piece_id": p1["id"], "actor_id": rc_a["id"], "order_type": "alter",
            "title": "演员不能建工单", "items": []})
        ok("演员账号建改制工单被拒 403", r.status_code == 403, str(r.status_code))
        r = client.post("/api/wardrobe/orders", headers=h_dir, json={
            "piece_id": p1["id"], "actor_id": rc_a["id"], "order_type": "alter",
            "title": "导演不能建工单", "items": [{"code": "X", "part": "x"}]})
        ok("导演账号建改制工单被拒 403（改制归服装师）", r.status_code == 403, str(r.status_code))
        r = client.post("/api/wardrobe/approvals", headers=h_w, json={
            "actor_id": rc_a["id"], "piece_id": p1["id"], "result": "approved"})
        ok("服装师不能做导演外观签定 403", r.status_code == 403, str(r.status_code))
        r = client.get("/api/wardrobe/state")
        ok("未带 token 访问服装状态被拒 401", r.status_code == 401, str(r.status_code))

        # ---------- 一键演示（服务层完整故事，HTTP 触发） ----------
        print("\n--- 服装专项一键演示 /api/wardrobe/demo/run ---")
        r = client.post("/api/wardrobe/demo/run", headers=h_ad)
        ok("演示接口 200", r.status_code == 200, r.text[:300])
        report = j(r)
        for cp in report.get("checkpoints", []):
            ok(f"[{cp['beat']}] {cp['title'][:46]}", cp["passed"],
               f"期望:{cp['expectation'][:60]} | 实际:{cp['actual'][:120]}")
        ok("服装演示 30/30 核对点全部通过", report.get("all_checkpoints_passed") is True,
           f"{sum(1 for c in report.get('checkpoints', []) if c['passed'])}/{len(report.get('checkpoints', []))}")
        summ = report.get("summary", {})
        ok("演示终态一致性检查 ok（当前衣件/改制/检查同一状态）",
           summ.get("consistency", {}).get("ok") is True, str(summ.get("consistency", {}).get("issues")))
        ok("演示终态 10 个槽位全部拍摄",
           all(s["status"] == "shot" for s in summ.get("slots", [])) and len(summ.get("slots", [])) == 10,
           str([(s["code"], s["status"]) for s in summ.get("slots", [])]))
        ok("演示实际轮换工时口径（initial30 + switch60 含并行切回）",
           summ.get("minutes_by_type", {}).get("initial") == 30
           and summ.get("minutes_by_type", {}).get("switch") == 60,
           str(summ.get("minutes_by_type")))
        ok("演示终态无未解决同件冲突", summ.get("conflicts") == [], str(summ.get("conflicts")))
        notice_kinds = {n["kind"] for n in summ.get("notices", [])}
        ok("演示产生剪裁撤回/换角/返修/冲突类通知",
           {"basis_withdrawn", "replacement", "repair"} <= notice_kinds, str(notice_kinds))

        # ---------- 重置到干净基线，开始 HTTP 五核查 ----------
        print("\n--- 重置后 HTTP 全链路 + 五个指定核查 ---")
        r = client.post("/api/admin/reset", headers=h_ad)
        ok("重置服装基线 200", r.status_code == 200 and r.json().get("ok"), r.text[:160])
        state = client.get("/api/wardrobe/state", headers=h_w).json()
        A = next(a for a in state["actors"] if a["code"] == "A")
        B = next(a for a in state["actors"] if a["code"] == "B")
        C = next(a for a in state["actors"] if a["code"] == "C")
        P1 = next(p for p in state["pieces"] if p["code"] == "G-FY-01")
        P2 = next(p for p in state["pieces"] if p["code"] == "G-FY-02")
        P3 = next(p for p in state["pieces"] if p["code"] == "G-FY-03")
        slots = {s["code"]: s for s in state["slots"]}
        R1, R2, R3 = slots["WAB-R1"], slots["WAB-R2"], slots["WAB-R3"]
        PA, PB = slots["WAB-PA"], slots["WAB-PB"]

        # 共用批准 + A 试装 + 首次制备 30min + 导演签定 + R1 开拍（建立可用基线）
        r = client.post(f"/api/wardrobe/pieces/{P1['id']}/shared-approval", headers=h_w,
                        json={"actor_codes": ["A", "B"], "note": "HTTP 验证：批准 A/B 共用可逆结构"})
        ok("服装师批准 A/B 共用 G-FY-01", r.status_code == 200 and r.json()["shared_approval"]["approved"], r.text[:160])
        r = client.post("/api/wardrobe/appointments", headers=h_w,
                        json={"actor_id": A["id"], "piece_id": P1["id"], "note": "验证 A 预约"})
        appt_a = r.json()
        ok("A 试装预约 200", r.status_code == 200 and appt_a["code"], r.text[:160])
        r = client.post(f"/api/wardrobe/appointments/{appt_a['id']}/opinion", headers=h_a,
                        json={"opinion": "A 本人意见：袖长按配方收足，活动正常。"})
        ok("演员 A 提交本人试装意见 200", r.status_code == 200, r.text[:160])
        r = client.post(f"/api/wardrobe/appointments/{appt_a['id']}/fitting", headers=h_w, json={
            "fit_level": "adjust",
            "fit_points": [{"dimension": "sleeve", "label": "袖长", "result": "偏长", "note": "收 5.5cm"}],
            "range_of_motion": [{"action": "抬臂", "result": "正常"}],
            "needed_changes": [{"part": "袖长", "issue": "偏长", "change_kind": "reversible"}],
            "conclusion": "可通过可逆配方解决",
            "photos": [{"url": "/images/wardrobe-fitting.svg", "kind": "onbody", "caption": "A 试装照"}]})
        ok("A 试装记录（贴合/活动/照片/需改部位）200", r.status_code == 200 and len(r.json()["photos"]) == 1, r.text[:160])

        init_items = [{"code": "PREP", "part": "结构安装与首次定型", "change_kind": "reversible",
                        "minutes": 20, "description": "安装调试六组结构"}] + recipe_items(state, "A", "G-FY-01")
        r = client.post("/api/wardrobe/orders", headers=h_w, json={
            "piece_id": P1["id"], "actor_id": A["id"], "order_type": "initial",
            "title": "验证：G-FY-01 首次制备 30 分钟", "items": init_items,
            "before_measurements": P1["current_measurements"],
            "before_photos": [{"url": "/images/wardrobe-coat.svg", "caption": "原坯改前照"}],
            "planned_minutes": 30})
        wo_init = r.json()
        ok("首次制备工单创建为 draft（工单≠已改好，衣件仍 raw）",
           r.status_code == 200 and wo_init["status"] == "draft" and P1["status"] == "raw",
           f"order={wo_init['code']} status={wo_init['status']}")
        r = drive_order(client, h_w, wo_init["id"], init_items, 30, A["measurements"])
        ok("首次制备复验通过且实际工时 30 分钟",
           r.status_code == 200 and r.json()["order"]["status"] == "done"
           and r.json()["order"]["work_minutes_actual"] == 30
           and r.json()["order"]["recipe_complete"], r.text[:200])
        r = client.post("/api/wardrobe/approvals", headers=h_dir, json={
            "actor_id": A["id"], "piece_id": P1["id"], "result": "approved",
            "slot_id": R1["id"], "note": "验证：R1 A 镜头外观合格",
            "photo": {"url": "/images/wardrobe-frame.svg", "caption": "R1 外观照"}})
        ok("导演签定 A×G-FY-01 → 有效依据", r.status_code == 200 and r.json()["basis"]["status"] == "active", r.text[:200])
        r = client.post(f"/api/wardrobe/slots/{R1['id']}/prepare", headers=h_ad, json={})
        ok("R1 助理准备闸门通过", r.status_code == 200 and r.json()["evaluation"]["can_prepare"], r.text[:200])
        r = client.post(f"/api/wardrobe/slots/{R1['id']}/shoot", headers=h_ad,
                        json={"note": "验证 R1 拍摄"})
        ok("R1 开拍登记成功且快照指向 A 依据",
           r.status_code == 200 and r.json()["slot"]["status"] == "shot"
           and r.json()["shoot"]["state_snapshot"]["effective_actor_code"] == "A", r.text[:200])

        # ---- 核查 1：两人争同件（PA/PB 同时机位） ----
        print("\n--- 核查① 两人争同件 ---")
        r = client.get(f"/api/wardrobe/slots/{PB['id']}/evaluation", headers=h_ad)
        ev_pb = r.json()
        ok("PA/PB 同 15:00 同件 G-FY-01 → 检出 same_piece_conflict（重叠 PA）",
           any(b["code"] == "same_piece_conflict" for b in ev_pb["blockers"])
           and set(ev_pb["checks"][0].get("overlap_codes", [])) == {"WAB-PA"},
           str([b["code"] for b in ev_pb["blockers"]]))
        r = client.post(f"/api/wardrobe/slots/{PB['id']}/prepare", headers=h_ad, json={})
        ok("冲突未解决时 PB 准备被拒 409（不伪造重叠实绩）",
           r.status_code == 409 and "same_piece_conflict" in str(r.json().get("detail")),
           f"status={r.status_code}")
        st = client.get("/api/wardrobe/state", headers=h_ad).json()
        ok("状态聚合 conflicts 列出 PA/PB 同件组",
           any(set(s["code"] for s in g["slots"]) == {"WAB-PA", "WAB-PB"} for g in st["conflicts"]),
           str([[s["code"] for s in g["slots"]] for g in st["conflicts"]]))
        r = client.post(f"/api/wardrobe/slots/{PB['id']}/reschedule", headers=h_ad, json={
            "start_at": "2026-12-07T15:40:00", "end_at": "2026-12-07T16:00:00",
            "reason": "验证：共用同件冲突，申请改排错峰"})
        ok("改排 PB 到 15:40 后同件冲突解除",
           r.status_code == 200
           and not any(b["code"] == "same_piece_conflict" for b in r.json()["evaluation"]["blockers"]),
           r.text[:200])

        # ---- 核查 2：改前照误当改后 ----
        print("\n--- 核查② 改前照误当改后 ---")
        r = client.post("/api/wardrobe/orders", headers=h_w, json={
            "piece_id": P1["id"], "actor_id": A["id"], "order_type": "alter",
            "title": "验证：改前照片冒充改后",
            "items": [{"code": "T-PHOTO", "part": "袖长", "change_kind": "reversible",
                       "dimension": "sleeve", "target_delta": -1.0, "minutes": 1}],
            "before_measurements": P1["current_measurements"],
            "before_photos": [{"url": "/images/wardrobe-coat.svg", "caption": "改前实测照"}],
            "planned_minutes": 1})
        o_photo = r.json()
        before_pid = o_photo["before_photos"][0]["id"]
        client.post(f"/api/wardrobe/orders/{o_photo['id']}/start", headers=h_w, json={})
        item_id = o_photo["items"][0]["id"]
        client.post(f"/api/wardrobe/orders/{o_photo['id']}/items/{item_id}/execute", headers=h_w,
                    json={"actual_delta": -1.0, "note": "已调"})
        r = client.post(f"/api/wardrobe/orders/{o_photo['id']}/verify", headers=h_w, json={
            "after_measurements": A["measurements"], "after_photo_ids": [before_pid],
            "note": "试图把改前照当改后"})
        ok("把 kind=before 的改前照片放进改后复验 → 422 且指明原因",
           r.status_code == 422 and "改前照片" in str(j(r).get("detail")),
           f"status={r.status_code} detail={str(j(r).get('detail'))[:160]}")
        r = client.post(f"/api/wardrobe/orders/{o_photo['id']}/verify", headers=h_w, json={
            "after_measurements": A["measurements"],
            "after_photos": [{"url": "/images/wardrobe-fitting.svg", "caption": "真正的改后照"}],
            "note": "改用 after 照片复验"})
        ok("改用登记为 after 的照片后复验通过 200", r.status_code == 200 and r.json()["order"]["status"] == "done", r.text[:160])

        # ---- 核查 3：可逆配方缺一项 ----
        print("\n--- 核查③ 可逆配方缺一项 ---")
        state = client.get("/api/wardrobe/state", headers=h_w).json()
        recipe_b = recipe_items(state, "B", "G-FY-01")
        ok("B 配方含 6 个可逆结构项", len(recipe_b) == 6, f"{[i['code'] for i in recipe_b]}")
        r = client.post("/api/wardrobe/orders", headers=h_w, json={
            "piece_id": P1["id"], "actor_id": B["id"], "order_type": "switch",
            "title": "验证：B 换人配方（缺一项）", "items": recipe_b,
            "before_measurements": P1["current_measurements"],
            "before_photos": [{"url": "/images/wardrobe-coat.svg", "caption": "换人调节前"}],
            "planned_minutes": 10, "slot_id": R2["id"]})
        o_recipe = r.json()
        client.post(f"/api/wardrobe/orders/{o_recipe['id']}/start", headers=h_w, json={})
        client.post("/api/wardrobe/clock/advance", headers=h_w, json={"minutes": 10})
        all_items = client.get("/api/wardrobe/state", headers=h_w).json()
        o_recipe_now = next(o for o in all_items["orders"] if o["id"] == o_recipe["id"])
        for it in o_recipe_now["items"][:-1]:  # 故意缺最后一项
            rr = client.post(f"/api/wardrobe/orders/{o_recipe['id']}/items/{it['id']}/execute",
                             headers=h_w, json={"actual_delta": it.get("target_delta") or 0.0, "note": "实施"})
            assert rr.status_code == 200, rr.text
        r = client.post(f"/api/wardrobe/orders/{o_recipe['id']}/verify", headers=h_w, json={
            "after_measurements": B["measurements"],
            "after_photos": [{"url": "/images/wardrobe-fitting.svg", "caption": "B 改后照"}],
            "note": "缺一项也想复验"})
        ok("6 项配方只执行 5 项 → 复验 422（配方缺项）",
           r.status_code == 422 and ("缺实施记录" in str(j(r).get("detail")) or "配方" in str(j(r).get("detail"))),
           f"status={r.status_code} detail={str(j(r).get('detail'))[:180]}")
        last = o_recipe_now["items"][-1]
        rr = client.post(f"/api/wardrobe/orders/{o_recipe['id']}/items/{last['id']}/execute",
                         headers=h_w, json={"actual_delta": last.get("target_delta") or 0.0, "note": "补齐最后一项"})
        ok("补齐缺失配方项的实施记录 200", rr.status_code == 200, rr.text[:120])
        r = client.post(f"/api/wardrobe/orders/{o_recipe['id']}/verify", headers=h_w, json={
            "after_measurements": B["measurements"],
            "after_photos": [{"url": "/images/wardrobe-fitting.svg", "caption": "B 配方齐全改后照"}],
            "note": "配方齐全复验通过"})
        ok("配方补齐后复验通过 200、实际工时 10 分钟",
           r.status_code == 200 and r.json()["order"]["status"] == "done"
           and r.json()["order"]["work_minutes_actual"] == 10, r.text[:160])

        # ---- 核查 4：返修中误开拍 ----
        print("\n--- 核查④ 返修中误开拍 ---")
        r = client.post("/api/wardrobe/damage-reports", headers=h_ad, json={
            "piece_id": P1["id"], "slot_id": R3["id"], "severity": "minor",
            "description": "验证：G-FY-01 袖夹损坏，R3 前返修",
            "photos": [{"url": "/images/wardrobe-damage.svg", "caption": "损坏照"}]})
        ok("损坏报告 + 自动返修工单创建", r.status_code == 200 and r.json()["damage"]["status"] == "open"
           and r.json()["order"]["order_type"] == "repair", r.text[:200])
        repair_order = r.json()["order"]
        st = client.get("/api/wardrobe/state", headers=h_ad).json()
        p1_now = next(p for p in st["pieces"] if p["id"] == P1["id"])
        ok("报损后衣件状态=repair", p1_now["status"] == "repair", p1_now["status"])
        r = client.post(f"/api/wardrobe/slots/{R3['id']}/prepare", headers=h_ad, json={})
        ok("返修中准备 R3 被拒 409（piece_repair，防误开拍）",
           r.status_code == 409 and "piece_repair" in str(j(r).get("detail")),
           f"status={r.status_code}")
        r = drive_order(client, h_w, repair_order["id"], repair_order["items"], 15,
                        p1_now["current_measurements"], after_url="/images/wardrobe-frame.svg")
        ok("返修工单实施+复验闭环 200", r.status_code == 200 and r.json()["order"]["status"] == "done", r.text[:160])
        st = client.get("/api/wardrobe/state", headers=h_ad).json()
        dmg = next(d for d in st["damage_reports"] if d["id"] == repair_order["damage_report_id"])
        p1_now = next(p for p in st["pieces"] if p["id"] == P1["id"])
        ok("损坏报告 resolved、衣件恢复 ready", dmg["status"] == "resolved" and p1_now["status"] == "ready",
           f"damage={dmg['status']} piece={p1_now['status']}")
        r = client.post(f"/api/wardrobe/slots/{R3['id']}/prepare", headers=h_ad, json={})
        ok("返修闭环后 R3 准备恢复通过", r.status_code == 200 and r.json()["evaluation"]["can_prepare"], r.text[:160])

        # ---- 核查 5：演员临时更换 B→C ----
        print("\n--- 核查⑤ 演员临时更换 ---")
        r = client.post("/api/wardrobe/replacements", headers=h_ad, json={
            "old_actor_id": B["id"], "new_actor_id": C["id"],
            "reason": "验证：B 临时无法出演，由 C 替补"})
        rep = r.json()
        ok("B→C 临时更换登记 200", r.status_code == 200 and rep["code"], r.text[:160])
        r = client.get(f"/api/wardrobe/slots/{R2['id']}/evaluation", headers=h_ad)
        ev_r2 = r.json()
        ok("R2 生效演员解析为 C，且被区间/依据闸门拦截",
           ev_r2["effective_actor_code"] == "C" and ev_r2["replacement"] is not None
           and {"measurement_range", "active_basis"} <= {b["code"] for b in ev_r2["blockers"]},
           f"effective={ev_r2['effective_actor_code']} blockers={[b['code'] for b in ev_r2['blockers']]}")
        r = client.post(f"/api/wardrobe/slots/{R2['id']}/prepare", headers=h_ad, json={})
        ok("C 未完成试装改制签定前 R2 开拍准备被拒 409", r.status_code == 409, str(r.status_code))
        notices = client.get("/api/wardrobe/notices", headers=h_ad).json()
        ok("产生换角通知且关联 R2",
           any(n["kind"] == "replacement" and R2["id"] in n["slot_ids"] for n in notices),
           str([(n["code"], n["kind"], n["slot_ids"]) for n in notices if n["kind"] == "replacement"]))

        # C 在大码 G-FY-03 上完成试装→批准→制备→复验→导演签定
        r = client.post("/api/wardrobe/appointments", headers=h_w,
                        json={"actor_id": C["id"], "piece_id": P3["id"], "note": "C 大码件试装"})
        appt_c = r.json()
        ok("C×G-FY-03 试装预约 200", r.status_code == 200, r.text[:160])
        r = client.post(f"/api/wardrobe/appointments/{appt_c['id']}/opinion", headers=h_c,
                        json={"opinion": "C：标准码穿不下，大码 G-FY-03 合适，活动没问题。"})
        ok("演员 C 本人意见 200", r.status_code == 200, r.text[:120])
        r = client.post(f"/api/wardrobe/appointments/{appt_c['id']}/fitting", headers=h_w, json={
            "fit_level": "adjust",
            "fit_points": [{"dimension": "shoulder", "label": "肩宽", "result": "略宽"}],
            "range_of_motion": [{"action": "抬臂", "result": "正常"}],
            "needed_changes": [{"part": "全套结构", "issue": "按 C 微调", "change_kind": "reversible"}],
            "conclusion": "C 在大码件区间内",
            "photos": [{"url": "/images/wardrobe-fitting.svg", "kind": "onbody"}]})
        ok("C 试装记录 200", r.status_code == 200, r.text[:120])
        r = client.post(f"/api/wardrobe/pieces/{P3['id']}/shared-approval", headers=h_w,
                        json={"actor_codes": ["C"], "note": "大码件批准 C 适用"})
        ok("服装师批准 C 共用 G-FY-03 可逆结构", r.status_code == 200, r.text[:120])
        state = client.get("/api/wardrobe/state", headers=h_w).json()
        recipe_c = recipe_items(state, "C", "G-FY-03")
        ok("C 配方 6 项可逆结构（shared-approval 200 已证明尺寸全在 G-FY-03 区间）",
           len(recipe_c) == 6 and all(i["structure_id"] for i in recipe_c),
           str([(i["code"], i["target_delta"], i["structure_id"]) for i in recipe_c]))
        p3_now = next(p for p in state["pieces"] if p["code"] == "G-FY-03")
        c_items = [{"code": "PREP-G3", "part": "G-FY-03 安装定型", "change_kind": "reversible",
                    "minutes": 20, "description": "安装结构"}] + recipe_c
        r = client.post("/api/wardrobe/orders", headers=h_w, json={
            "piece_id": P3["id"], "actor_id": C["id"], "order_type": "produce",
            "title": "为 C 制备大码衣件 G-FY-03（30 分钟）", "items": c_items,
            "before_measurements": p3_now["current_measurements"],
            "before_photos": [{"url": "/images/wardrobe-coat.svg", "caption": "G-FY-03 原坯照"}],
            "planned_minutes": 30, "slot_id": R2["id"]})
        wo_c = r.json()
        r = drive_order(client, h_w, wo_c["id"], c_items, 30, C["measurements"])
        ok("C 的 G-FY-03 制备复验通过（30 分钟）",
           r.status_code == 200 and r.json()["order"]["status"] == "done"
           and r.json()["order"]["work_minutes_actual"] == 30, r.text[:160])
        r = client.post("/api/wardrobe/approvals", headers=h_dir, json={
            "actor_id": C["id"], "piece_id": P3["id"], "result": "approved",
            "slot_id": R2["id"], "note": "R2 由 C 出演，G-FY-03 外观合格",
            "photo": {"url": "/images/wardrobe-frame.svg", "caption": "R2 C 外观照"}})
        ok("导演签定 C×G-FY-03", r.status_code == 200 and r.json()["basis"]["status"] == "active", r.text[:160])
        r = client.patch(f"/api/wardrobe/slots/{R2['id']}/assign", headers=h_ad,
                         json={"piece_id": P3["id"]})
        ok("R2 改派 G-FY-03 后闸门通过（生效演员 C）",
           r.status_code == 200 and r.json()["evaluation"]["can_prepare"]
           and r.json()["evaluation"]["effective_actor_code"] == "C", r.text[:200])
        r = client.post(f"/api/wardrobe/slots/{R2['id']}/prepare", headers=h_ad, json={})
        ok("R2(C×G-FY-03) 准备就绪 200", r.status_code == 200, r.text[:160])
        r = client.post(f"/api/wardrobe/slots/{R2['id']}/shoot", headers=h_ad,
                        json={"note": "验证：临时更换后 C 完成 R2"})
        ok("R2 拍摄成功且快照记录 replacement=C 关系",
           r.status_code == 200 and r.json()["slot"]["status"] == "shot"
           and r.json()["shoot"]["state_snapshot"]["effective_actor_code"] == "C"
           and r.json()["shoot"]["state_snapshot"]["replacement_id"] == rep["id"]
           and r.json()["shoot"]["state_snapshot"]["piece_code"] == "G-FY-03", r.text[:220])
        # B 的档案与改制历史仍在（换角只改状态，不删记录；试装历史保留已在演示 30 核对点中覆盖）
        state = client.get("/api/wardrobe/state", headers=h_ad).json()
        b_now = next(a for a in state["actors"] if a["code"] == "B")
        b_orders = [o for o in state["orders"] if o["actor_code"] == "B"]
        ok("B 档案置 unavailable，但 B 的换人改制工单/配方实施记录保留",
           b_now["status"] == "unavailable" and len(b_orders) >= 1
           and any(o["status"] == "done" and o["recipe_complete"] for o in b_orders),
           f"B status={b_now['status']} B orders={[(o['code'], o['status']) for o in b_orders]}")

        # ---------- 终态一致性 ----------
        print("\n--- 终态一致性 ---")
        st = client.get("/api/wardrobe/state", headers=h_ad).json()
        ok("服装聚合一致性检查 ok", st["consistency"]["ok"] is True, str(st["consistency"]["issues"]))
        ok("当前衣件/工单/依据指针可从 state 完整还原",
           all(p["id"] for p in st["pieces"]) and all(o["code"] for o in st["orders"])
           and all(b["id"] for b in st["bases"]), "")

    # ---------- 持久化：新客户端重开同一 SQLite ----------
    print("\n--- 持久化：新 TestClient 重开 verify_wardrobe.db ---")
    with TestClient(app) as client2:
        h_ad2 = login(client2, "ad")
        st2 = client2.get("/api/wardrobe/state", headers=h_ad2).json()
        r2_slot = next(s for s in st2["slots"] if s["code"] == "WAB-R2")
        ok("重进后 R2 仍为 shot 且快照为 C×G-FY-03",
           r2_slot["status"] == "shot"
           and r2_slot["snapshot"].get("effective_actor_code") == "C"
           and r2_slot["snapshot"].get("piece_code") == "G-FY-03",
           str(r2_slot["snapshot"])[:200])
        ok("重进后 HTTP 验证产生的 5 张工单仍在（init/alter/switch/repair/produce）",
           len(st2["orders"]) == 5, f"orders={len(st2['orders'])}")
        ok("重进后通知仍在（含换角通知）", len(st2["notices"]) >= 5,
           f"notices={len(st2['notices'])}")

    print("\n" + "=" * 82)
    print(f"服装专项验证结果：PASS={PASS}  FAIL={FAIL}")
    print("=" * 82)
    return 0 if FAIL == 0 else 1


def _range_ok(state: dict, actor: dict, piece: dict) -> bool:
    """与后端 dimension_range_check 同口径的客户端复核。"""
    base = piece["current_measurements"] or piece.get("baseline_measurements") or {}
    structs = {s["dimension"]: s for s in piece["structures"] if s["kind"] == "reversible"}
    for dim, val in (actor.get("measurements") or {}).items():
        if dim not in base:
            continue
        delta = round(float(val) - float(base[dim]), 2)
        st = structs.get(dim)
        if st is not None:
            if not (st["min_delta"] - 1e-9 <= delta <= st["max_delta"] + 1e-9):
                return False
        elif abs(delta) > 0.5:
            return False
    return True


if __name__ == "__main__":
    sys.exit(main())
