"""服装试装/改制专项一键演示：在重置后的种子库上，用与 UI/验证脚本完全相同的
wardrobe 服务层编排题目要求的完整故事，并为每个核对点记录通过/失败与证据。

故事线（推进时钟 2026-12-07 08:30 起，实际改制/换人计时均由时钟+工单产生）：
1. 服装师登记 A/B/C 虚构尺寸、款式区间、衣件号与可逆结构；核对 A/B 在 G-FY-01
   获准区间、C 超出标准件；明确批准 A/B 共用可逆结构。
2. A/B 试装预约 + 演员意见 + 试装记录（贴合/活动范围/照片/需改部位）。
3. G-FY-01 首次制备工单 30 分钟（开工→推进时钟→逐项实施→改后复验），导演签定 A。
4. 四轮 A,B,A,B：R1(A) 直接用首次依据；R2/R3/R4 三次换人各 10 分钟实际调节、
   配方齐全、复验、导演重核签定后开拍 → 实际工时 30+3×10=60，与固定两套对照持平。
5. 再增加两次轮换 R5(A)/R6(B)：各一次 10 分钟换人 → 六轮共用合计 80 分钟（增量 20），
   少制作一套；计算器给出 n=4/n=6 与 crossover，不宣称共用全排法更省工。
6. 导演要求 A/B 同时不同机位（PA/PB 同 15:00）→ 系统指出 G-FY-01 同件冲突、
   准备被拒且无拍摄实绩；补制 G-FY-02（B 配方 30 分钟）+ PA 切回 A（10 分钟）后
   两件并行拍摄。
7. G-FY-01 后来做不可逆剪裁（双袖剪短锁边只合 A）→ 复验后撤回 B 在 G-FY-01 的
   有效依据、通知未拍的 R7(B) 并置 blocked；R7 准备被拒；R2/R4/R6 等已拍照片与
   过去合身事实、旧试装全部保留。
8. R8(A) 前 G-FY-01 夹扣损坏 → 报损+返修工单，返修中准备被拒（误开拍拦截）→
   返修实施+复验闭环后 R8 正常开拍。
9. B 临时更换为 C：C 尺寸超出 G-FY-01/02 可逆区间 → R7 阻断；领取大码 G-FY-03，
   为 C 试装/批准/30 分钟制备/复验/导演签定后改派 R7→G-FY-03，由 C 完成拍摄；
   B 的历史记录保留。
最后输出状态聚合与一致性检查（当前衣件/实际改制/连续性检查指向同一状态）。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import wardrobe as wd
from .models import User, WardrobeSlot
from .seed import reset_and_seed

COAT_IMG = "/images/wardrobe-coat.svg"
FIT_IMG = "/images/wardrobe-fitting.svg"
FRAME_IMG = "/images/wardrobe-frame.svg"
DAMAGE_IMG = "/images/wardrobe-damage.svg"


def _recipe_items(db: Session, actor, piece) -> list[dict]:
    """根据演员虚构尺寸与衣件结构区间生成可逆配方项（每项对应一个结构）。"""
    rc = wd.dimension_range_check(db, actor, piece)
    struct_by_dim = {s.dimension: s for s in piece.structures if s.kind == "reversible"}
    minute_map = {"sleeve": 3, "waist": 3, "shoulder": 1, "chest": 1, "length": 1, "collar": 1}
    items = []
    for it in rc["items"]:
        st = struct_by_dim.get(it["dimension"])
        items.append({
            "code": f"REC-{it['dimension'].upper()}",
            "part": it["label"],
            "change_kind": "reversible",
            "structure_id": st.id if st else None,
            "dimension": it["dimension"],
            "description": (
                f"按 {actor.code} 尺寸把{it['label']}从成衣基准 {it['garment_base']}cm "
                f"调到目标 {it['actor_value']}cm（Δ{it['delta']:+.1f}cm；{it['range_text']}）"
            ),
            "target_delta": it["delta"],
            "minutes": minute_map.get(it["dimension"], 1),
        })
    return items


def _drive_order(db: Session, order, user, minutes: int, after_measurements: dict,
                 after_caption: str, after_url: str = FIT_IMG, execute_notes: bool = True):
    """开工 → 推进时钟 minutes → 逐项登记实施 → 改后复验通过（真实计时）。"""
    wd.start_order(db, order, user)
    wd.advance_clock(db, minutes, user)
    for item in sorted(order.items, key=lambda x: x.seq):
        wd.execute_item(
            db, item, user,
            actual_delta=item.target_delta if item.target_delta is not None else 0.0,
            note=f"{item.part}实施：{item.description}",
            photo_url=COAT_IMG if execute_notes else None,
        )
    result = wd.verify_order(
        db, order, user,
        after_measurements=after_measurements,
        after_photos=[{"url": after_url, "kind": "after", "caption": after_caption}],
        note="改后实测与配方目标逐项核对一致，复验通过；照片为改后实拍示意。",
        passed=True,
    )
    return result


def run_wardrobe_demo(db: Session) -> dict:
    reset_and_seed(db)
    db.commit()

    users = {u.username: u for u in db.scalars(select(User)).all()}
    ad = users["ad"]
    director = users["director"]
    wardrobe_user = users["wardrobe"]
    actor_a_user = users.get("actor_a")
    actor_b_user = users.get("actor_b")
    actor_c_user = users.get("actor_c")

    actors = {a.code: a for a in db.scalars(select(wd.WardrobeActor)).all()}
    pieces = {p.code: p for p in db.scalars(select(wd.CostumePiece)).all()}
    slots = {s.code: s for s in db.scalars(select(WardrobeSlot)).all()}
    A, B, C = actors["A"], actors["B"], actors["C"]
    P1, P2, P3 = pieces["G-FY-01"], pieces["G-FY-02"], pieces["G-FY-03"]

    checkpoints: list[dict] = []

    def check(beat: str, title: str, passed: bool, expectation: str, actual: str,
              extra: dict | None = None) -> dict:
        cp = {"beat": beat, "title": title, "passed": bool(passed),
              "expectation": expectation, "actual": actual, "extra": extra or {}}
        checkpoints.append(cp)
        return cp

    def expect_reject(beat: str, title: str, fn, expected_status: int = 409) -> bool:
        try:
            fn()
        except Exception as e:  # WardrobeError / HTTPException
            status = getattr(e, "status_code", None)
            ok = status == expected_status
            check(beat, title, ok, f"应被 {expected_status} 拒绝并给出原因",
                  f"实际 HTTP {status}：{getattr(e, 'detail', e)}"[:300])
            return ok
        check(beat, title, False, f"应被 {expected_status} 拒绝", "操作竟然成功，闸门未生效")
        return False

    # ============ 1. 尺寸/区间/衣件/结构登记 + 共用批准 ============
    rc_a = wd.dimension_range_check(db, A, P1)
    rc_b = wd.dimension_range_check(db, B, P1)
    rc_c_p1 = wd.dimension_range_check(db, C, P1)
    rc_c_p3 = wd.dimension_range_check(db, C, P3)
    check("1 尺寸与区间", "A、B 本题虚构尺寸均在 G-FY-01 可逆结构获准区间内",
          rc_a["in_range"] and rc_b["in_range"],
          "A/B 全部维度 ok=true",
          f"A={rc_a['in_range']}（{len(rc_a['items'])} 维）；B={rc_b['in_range']}")
    check("1 尺寸与区间", "C 尺寸超出标准原坯 G-FY-01 可逆区间，但在大码 G-FY-03 区间内",
          (not rc_c_p1["in_range"]) and rc_c_p3["in_range"],
          "C×G-FY-01 至少一维越界；C×G-FY-03 全部在区间",
          f"C×G-FY-01 越界维度={[i['label'] for i in rc_c_p1['items'] if not i['ok']]}；"
          f"C×G-FY-03={rc_c_p3['in_range']}")

    wd.advance_clock(db, 5, wardrobe_user)
    wd.approve_shared(db, P1, ["A", "B"], wardrobe_user,
                      note="服装师明确批准：G-FY-01 的肩/胸/腰/袖/下摆/领口六组可逆结构在 A、B 尺寸区间内均适用，"
                           "两人可共用本件并各存配方；换人必须实际调节、复验并重核画面。")
    db.commit()
    check("1 共用批准", "服装师明确批准 A/B 共用 G-FY-01 可逆结构（带区间核对留痕）",
          bool(P1.shared_approval and P1.shared_approval.get("approved")
               and set(P1.shared_approval["actor_codes"]) == {"A", "B"}),
          "shared_approval.approved=true 且 actor_codes=[A,B]",
          f"approval={P1.shared_approval is not None}；range_checks="
          f"{(P1.shared_approval or {}).get('range_checks')}")

    # ============ 2. 试装预约 + 演员意见 + 试装记录 ============
    appt_a = wd.create_appointment(db, A, P1, wardrobe_user,
                                   scheduled_at=datetime(2026, 12, 7, 8, 40),
                                   note="R1/R3/R5 A 轮指定衣件 G-FY-01")
    if actor_a_user:
        wd.submit_actor_opinion(
            db, appt_a, actor_a_user,
            "我是 A（主演）。试穿 G-FY-01：肩线位置正；抬臂时袖内夹扣略有牵引，"
            "袖长希望按我尺寸收足；转身与坐下时腰侧夹扣不勒。整体可接受，需按配方调好。")
    fit_a = wd.record_fitting(db, appt_a, wardrobe_user, {
        "fit_level": "adjust",
        "fit_points": [
            {"dimension": "shoulder", "label": "肩宽", "result": "略宽", "note": "肩缝夹扣收 1.8cm 后贴合"},
            {"dimension": "sleeve", "label": "袖长", "result": "偏长", "note": "袖长超 A 实测 5.5cm，袖夹收短"},
            {"dimension": "waist", "label": "腰围", "result": "偏松", "note": "腰夹+抽绳收至 A 尺寸"},
        ],
        "range_of_motion": [
            {"action": "抬臂", "result": "正常", "note": "夹扣调节后腋下无牵扯"},
            {"action": "转身", "result": "正常", "note": "腰位调节后旋转自如"},
            {"action": "坐下", "result": "正常", "note": "下摆调节袢不翘"},
        ],
        "needed_changes": [
            {"part": "袖长", "issue": "偏长 5.5cm", "change_kind": "reversible",
             "structure_code": "STR-SLEEVE-CLIP", "detail": "袖长夹扣+调节带可逆收短"},
            {"part": "腰围", "issue": "偏松 8cm", "change_kind": "reversible",
             "structure_code": "STR-WAIST-CORD", "detail": "腰侧夹扣+抽绳收腰"},
            {"part": "肩/胸/衣长/领", "issue": "各有小幅余量", "change_kind": "reversible",
             "structure_code": "多结构", "detail": "按 A 配方逐项设定"},
        ],
        "conclusion": "A 试装总体可穿，所有需改部位均可用可逆结构吸收；完成配方改制并复验、导演看画面后可用于 A 轮。",
        "photos": [{"url": FIT_IMG, "kind": "onbody", "caption": "A 在 G-FY-01 镜前试装（正面/活动）示意"}],
    })

    appt_b = wd.create_appointment(db, B, P1, wardrobe_user,
                                   scheduled_at=datetime(2026, 12, 7, 8, 45),
                                   note="R2/R4/R6 B 轮指定同一衣件 G-FY-01（共用）")
    if actor_b_user:
        wd.submit_actor_opinion(
            db, appt_b, actor_b_user,
            "我是 B（动作替身）。同款风衣外观和 A 的一致，但我肩背略宽、袖略长；"
            "做抬臂、踢腿动作时需要袖夹和腰夹都到位。请按我的尺寸另存配方，换人时实际调。")
    fit_b = wd.record_fitting(db, appt_b, wardrobe_user, {
        "fit_level": "adjust",
        "fit_points": [
            {"dimension": "shoulder", "label": "肩宽", "result": "略宽", "note": "肩夹收 1.0cm"},
            {"dimension": "sleeve", "label": "袖长", "result": "偏长", "note": "袖夹收 3.5cm"},
            {"dimension": "chest", "label": "胸围", "result": "略松", "note": "胸夹收 3.0cm"},
        ],
        "range_of_motion": [
            {"action": "抬臂", "result": "正常", "note": "动作戏所需幅度满足"},
            {"action": "跨步/踢腿", "result": "正常", "note": "下摆调节袢固定后不上窜"},
            {"action": "转身", "result": "正常", "note": "腰部无束缚"},
        ],
        "needed_changes": [
            {"part": "袖长", "issue": "偏长 3.5cm", "change_kind": "reversible",
             "structure_code": "STR-SLEEVE-CLIP", "detail": "B 配方袖夹设定与 A 不同"},
            {"part": "腰围", "issue": "偏松 5cm", "change_kind": "reversible",
             "structure_code": "STR-WAIST-CORD", "detail": "腰夹收至 B 尺寸"},
            {"part": "肩/胸/衣长/领", "issue": "小幅余量", "change_kind": "reversible",
             "structure_code": "多结构", "detail": "按 B 配方逐项设定"},
        ],
        "conclusion": "B 试装可穿且活动范围满足动作替身；可逆结构区间覆盖 B 尺寸，配方单独保存。",
        "photos": [{"url": FIT_IMG, "kind": "onbody", "caption": "B 在 G-FY-01 镜前试装（动作幅度）示意"}],
    })
    db.commit()
    check("2 演员试装", "A/B 试装预约、演员意见与试装记录（贴合/活动/照片/需改部位）齐全",
          appt_a.status == "fitted" and appt_b.status == "fitted"
          and bool(appt_a.actor_opinion) and bool(appt_b.actor_opinion)
          and len(fit_a.range_of_motion) == 3 and len(fit_a.needed_changes) >= 2
          and len(fit_a.photo_ids) == 1 and len(fit_b.photo_ids) == 1,
          "两份预约均 fitted；意见非空；各含活动项/需改项/上身照片",
          f"appt={appt_a.code}/{appt_b.code}；fitA 活动 {len(fit_a.range_of_motion)} 项、"
          f"需改 {len(fit_a.needed_changes)} 项；照片 {len(fit_a.photo_ids)+len(fit_b.photo_ids)} 张")

    # ============ 3. 首次制备工单（30 分钟，时钟+工单产生真实改制） ============
    init_items = [{
        "code": "PREP-INSTALL", "part": "原坯复测与可逆结构安装/首次定型",
        "change_kind": "reversible", "structure_id": None, "dimension": "",
        "description": "复测 G-FY-01 原坯尺寸，安装/调试六组可逆调节结构，并按 A 配方首次定型。",
        "target_delta": None, "minutes": 20,
    }] + _recipe_items(db, A, P1)
    wo_init = wd.create_order(
        db, piece=P1, actor=A, order_type="initial",
        title="G-FY-01 首次制备：安装可逆结构并按 A 配方定型（30 分钟）",
        reason="共用机制首件制备：题目口径首次做 30 分钟。",
        items=init_items, before_measurements=dict(P1.current_measurements),
        before_photos=[{"url": COAT_IMG, "caption": "G-FY-01 原坯改前实测照（基准袖长 64.0cm 等）"}],
        planned_minutes=30, user=wardrobe_user,
    )
    db.commit()
    check("3 工单≠改好", "仅提交改制工单时：工单 draft、衣件仍 raw，不产生“已改好”状态",
          wo_init.status == "draft" and P1.status == "raw",
          "draft + piece.raw", f"order={wo_init.code} status={wo_init.status}；piece={P1.status}")

    res_init = _drive_order(
        db, wo_init, wardrobe_user, 30,
        after_measurements=dict(A.measurements),
        after_caption="G-FY-01 按 A 配方改后复验照（夹扣设定到位）",
    )
    db.commit()
    db.refresh(wo_init)
    check("3 首次改制复验", "首次制备开工→推进 30 分钟→逐项实施→改后复验通过，实际工时 30",
          wo_init.status == "done" and wo_init.work_minutes_actual == 30
          and wo_init.verification_passed and all(i.executed for i in wo_init.items)
          and P1.status == "ready" and "A" in (P1.fit_scope or {}).get("actor_codes", []),
          "done / actual=30 / 配方项全 executed / piece ready 且适用 A",
          f"{wo_init.code} status={wo_init.status} actual={wo_init.work_minutes_actual}min；"
          f"items={len(wo_init.items)} all_executed={all(i.executed for i in wo_init.items)}；"
          f"piece={P1.status} scope={P1.fit_scope.get('actor_codes')}")

    # 导演 A 外观签定（R1）
    ap_a_r1 = wd.create_approval(
        db, director, actor=A, piece=P1, result="approved", slot_id=slots["WAB-R1"].id,
        note="导演看 R1 镜头外观：A 穿上 G-FY-01 后肩线、袖长、腰位贴合，动作自然；"
             "深灰双排扣外观与设定一致，批准作为 R1 当前场次服装准备依据。",
        photo={"url": FRAME_IMG, "caption": "R1 A 镜头外观签定照"})
    db.commit()
    basis_a = ap_a_r1["basis"]
    check("4 导演签定", "导演确认 A×G-FY-01 镜头外观 → 建立有效依据（指向试装+工单+签定同一状态）",
          basis_a is not None and basis_a.status == "active"
          and basis_a.fitting_id == fit_a.id and basis_a.order_id == wo_init.id
          and basis_a.recipe_snapshot.get("complete") is True,
          "basis active 且三指针一致",
          f"basis=#{basis_a.id} approval={ap_a_r1['approval'].code}；"
          f"fitting=#{basis_a.fitting_id} order={basis_a.order_id} recipe_complete={basis_a.recipe_snapshot.get('complete')}")

    # ============ 4/5. 四轮 + 两轮轮换（每次换人 10 分钟真实调节） ============
    def run_rotation(slot_code: str, actor, approval_note: str, *, switch_minutes: int = 10):
        slot = slots[slot_code]
        before_meas = dict(P1.current_measurements)
        wo = wd.create_order(
            db, piece=P1, actor=actor, order_type="switch",
            title=f"换人调节：G-FY-01 切到 {actor.code} 配方（{switch_minutes} 分钟）· {slot_code}",
            reason=f"共用衣件换人：{slot.label}；须实际调节全部配方项并改后复验、重核画面。",
            items=_recipe_items(db, actor, P1),
            before_measurements=before_meas,
            before_photos=[{"url": COAT_IMG, "caption": f"{slot_code} 换人调节前：衣件保持上一演员配方状态"}],
            planned_minutes=switch_minutes, user=wardrobe_user, slot_id=slot.id,
        )
        slot.linked_order_id = wo.id
        db.flush()
        wd_result = _drive_order(
            db, wo, wardrobe_user, switch_minutes,
            after_measurements=dict(actor.measurements),
            after_caption=f"{slot_code} 换人后 {actor.code} 配方改后复验照",
        )
        ap = wd.create_approval(
            db, director, actor=actor, piece=P1, result="approved", slot_id=slot.id,
            note=approval_note, photo={"url": FRAME_IMG, "caption": f"{slot_code} {actor.code} 画面重核照"})
        ev = wd.prepare_slot(db, slot, ad)
        shoot = wd.shoot_slot(db, slot, ad, note=f"{slot_code} 实际拍摄完成（共用机制轮换）")
        db.commit()
        return wo, ap, ev, shoot

    # R1 A：直接准备开拍（依据已在）
    ev_r1 = wd.prepare_slot(db, slots["WAB-R1"], ad)
    shoot_r1 = wd.shoot_slot(db, slots["WAB-R1"], ad, note="R1 第1轮 A 主演拍摄完成")
    db.commit()
    check("4 四轮 A,B,A,B", "R1(A) 准备闸门通过并登记拍摄，快照指向同一状态",
          ev_r1["can_prepare"] and slots["WAB-R1"].status == "shot"
          and shoot_r1["shoot"].state_snapshot["basis_id"] == basis_a.id,
          "R1 shot 且快照记录 basis/order/piece 指针",
          f"R1 status={slots['WAB-R1'].status}；snapshot basis={shoot_r1['shoot'].state_snapshot['basis_id']}")

    wo_r2, ap_r2, ev_r2, sh_r2 = run_rotation(
        "WAB-R2", B,
        "R2 画面重核：B 换上按其配方调节后的 G-FY-01，袖/腰/肩到位，动作替身幅度自然；"
        "与 A 轮外观一致但调节记录独立，批准 R2。")
    check("4 四轮 A,B,A,B", "R2(B) 第一次换人：10 分钟配方调节+复验+导演重核 → 开拍",
          wo_r2.status == "done" and wo_r2.work_minutes_actual == 10
          and all(i.executed for i in wo_r2.items) and ev_r2["can_prepare"]
          and slots["WAB-R2"].status == "shot",
          "switch done/actual=10/配方全执行/准备通过/已拍",
          f"{wo_r2.code} actual={wo_r2.work_minutes_actual}；R2={slots['WAB-R2'].status}；"
          f"阻断={[b['code'] for b in ev_r2['blockers']]}")

    wo_r3, ap_r3, ev_r3, _ = run_rotation(
        "WAB-R3", A, "R3 切回 A 配方后画面重核通过，外观与 R1 连续；批准 R3。")
    check("4 四轮 A,B,A,B", "R3(A) 第二次换人（B→A）实际调节 10 分钟后开拍",
          wo_r3.work_minutes_actual == 10 and slots["WAB-R3"].status == "shot",
          "10 分钟 + shot", f"{wo_r3.code} {wo_r3.work_minutes_actual}min；R3={slots['WAB-R3'].status}")

    wo_r4, ap_r4, ev_r4, _ = run_rotation(
        "WAB-R4", B, "R4 第三次换人（A→B）配方与画面重核通过；四轮 A,B,A,B 完成。")
    check("4 四轮 A,B,A,B", "R4(B) 第三次换人完成 → 四轮排法实际改制工时 60 分钟",
          wo_r4.work_minutes_actual == 10 and slots["WAB-R4"].status == "shot",
          "首次 30 + 三次换人 3×10 = 60",
          f"R4={slots['WAB-R4'].status}；"
          f"已完成工单工时合计={wd.work_summary(db)['actual_work_minutes_total']}（含后续分支前的阶段性口径见下）")

    calc4 = wd.rotation_comparison(4)
    check("4 工时对照(四轮)", "四轮口径：固定两套 2×30=60；共用 30+3×10=60，持平且共用少 1 套",
          calc4["base_case_4"]["tie"] and calc4["base_case_4"]["fixed_total_minutes"] == 60
          and calc4["base_case_4"]["shared_total_minutes"] == 60
          and calc4["base_case_4"]["shared_piece_count"] == 1
          and calc4["base_case_4"]["fixed_piece_count"] == 2,
          "both 60；pieces 2 vs 1", calc4["base_case_4"]["headline"])

    # 增加两次轮换 → R5(A)、R6(B)
    wo_r5, _, ev_r5, _ = run_rotation(
        "WAB-R5", A, "增加轮换① R5(A)：第四次换人调节后画面重核通过。")
    wo_r6, ap_r6, ev_r6, _ = run_rotation(
        "WAB-R6", B, "增加轮换② R6(B)：第五次换人调节后画面重核通过；六轮 A,B,A,B,A,B 完成。")
    db.commit()
    calc6 = wd.rotation_comparison(6)
    rotation_actual = (wo_init.work_minutes_actual
                       + sum(w.work_minutes_actual for w in (wo_r2, wo_r3, wo_r4, wo_r5, wo_r6)))
    check("5 增加两次轮换", "六轮共用实际轮换工时=30+5×10=80，较四轮增量 +20；仍少制作一套",
          rotation_actual == 80 and calc6["extended_case_6"]["shared_total_minutes"] == 80
          and calc6["extended_case_6"]["work_increment_vs_4_minutes"] == 20
          and calc6["extended_case_6"]["pieces_saved"] == 1
          and calc6["extended_case_6"]["fixed_total_minutes"] == 60,
          "实际 80；计算器 n=6 shared=80/Δ+20/省 1 套；固定仍 60",
          f"实际轮换工时={rotation_actual}；{calc6['extended_case_6']['headline']}")
    check("5 不夸大共用", "计算器明确 crossover：≤4 轮共用工时≤固定，≥5 轮共用换人工时反超",
          calc6["crossover"]["break_even_rounds"] == 4
          and calc6["crossover"]["shared_more_work_rounds"] == [5, 6, 7, 8]
          and "宣称共用在所有排法都更省工" in calc6["crossover"]["conclusion"],
          "break-even n=4；n≥5 shared 工时更高但资源省一套",
          calc6["crossover"]["conclusion"])

    # ============ 6. A/B 同时不同机位 → 同件冲突 → 补制 ============
    pa = slots["WAB-PA"]
    pb = slots["WAB-PB"]
    ev_pa_before = wd.evaluate_slot(db, pa)
    ev_pb_before = wd.evaluate_slot(db, pb)
    conflict_codes = {b["code"] for b in ev_pb_before["blockers"]}
    check("6 同时机位冲突", "导演要求 A/B 同时不同机位（PA/PB 同 15:00）：共用 G-FY-01 被检出同件时间重叠",
          (not ev_pb_before["can_prepare"]) and "same_piece_conflict" in conflict_codes
          and set(ev_pb_before["checks"][0].get("overlap_codes", [])) == {"WAB-PA"},
          "PB 阻断含 same_piece_conflict，重叠槽位 PA",
          f"PB blockers={[b['code'] for b in ev_pb_before['blockers']]}；"
          f"overlap={ev_pb_before['checks'][0].get('overlap_codes')}；"
          f"全局冲突组={[g['slots'] and [s['code'] for s in g['slots']] for g in wd.list_conflicts(db)]}")

    rejected_conflict = expect_reject(
        "6 同时机位冲突", "冲突未解决前助理准备 PB 被 409 拒绝（不修改拍摄实绩假装不重叠）",
        lambda: wd.prepare_slot(db, pb, ad), expected_status=409)
    check("6 同时机位冲突", "冲突状态下 PA/PB 均无拍摄记录（没有伪造实绩）",
          pa.shoot_record_id is None and pb.shoot_record_id is None and pa.status == "planned"
          and pb.status == "planned",
          "两槽位仍 planned、无 shoot record",
          f"PA={pa.status}/shoot={pa.shoot_record_id}；PB={pb.status}/shoot={pb.shoot_record_id}")

    # 解决方式：补制 G-FY-02 给 B（30 分钟），PB 改派 P2
    wd.assign_slot_piece(db, pb, P2.id, ad)
    appt_b2 = wd.create_appointment(db, B, P2, wardrobe_user,
                                   scheduled_at=datetime(2026, 12, 7, 14, 50),
                                   note="并行机位补制：B 使用第二件原坯 G-FY-02")
    wd.record_fitting(db, appt_b2, wardrobe_user, {
        "fit_level": "adjust",
        "fit_points": [{"dimension": "sleeve", "label": "袖长", "result": "偏长", "note": "同规格原坯，B 配方同样适用"}],
        "range_of_motion": [{"action": "抬臂", "result": "正常", "note": "与 G-FY-01 同结构"}],
        "needed_changes": [{"part": "全部调节结构", "issue": "按 B 配方设定", "change_kind": "reversible",
                            "structure_code": "全套", "detail": "复制 B 配方到 G-FY-02"}],
        "conclusion": "G-FY-02 与 G-FY-01 同规格同结构，B 试装通过。",
        "photos": [{"url": FIT_IMG, "kind": "onbody", "caption": "B 在补制衣件 G-FY-02 试装"}],
    })
    wd.approve_shared(db, P2, ["B"], wardrobe_user,
                      note="补制衣件 G-FY-02 同为全套可逆结构；服装师批准 B 适用，用于并行机位 PB。")
    wo_g2 = wd.create_order(
        db, piece=P2, actor=B, order_type="produce",
        title="补制 G-FY-02：按 B 配方制备第二套（30 分钟）· 并行机位",
        reason="A/B 同时不同机位时共用同件冲突；按题目允许的“补制”路径增加一套。",
        items=[{"code": "PREP-INSTALL-G2", "part": "G-FY-02 结构安装与首次定型",
                "change_kind": "reversible", "structure_id": None, "dimension": "",
                "description": "安装全套可逆结构并按 B 配方定型。", "target_delta": None, "minutes": 20}]
        + _recipe_items(db, B, P2),
        before_measurements=dict(P2.current_measurements),
        before_photos=[{"url": COAT_IMG, "caption": "G-FY-02 原坯改前实测照"}],
        planned_minutes=30, user=wardrobe_user, slot_id=pb.id,
    )
    pb.linked_order_id = wo_g2.id
    res_g2 = _drive_order(db, wo_g2, wardrobe_user, 30,
                          after_measurements=dict(B.measurements),
                          after_caption="G-FY-02 按 B 配方补制复验照")
    ap_b2_pb = wd.create_approval(
        db, director, actor=B, piece=P2, result="approved", slot_id=pb.id,
        note="PB 机位3 画面：B 使用补制 G-FY-02，外观与 A 的 G-FY-01 同款一致，批准并行拍摄。",
        photo={"url": FRAME_IMG, "caption": "PB(B×G-FY-02) 镜头外观照"})

    # PA 在 P1 上：R6 后 P1 停在 B 配方，A 需实际切回（10 分钟换人）并重核
    wo_pa_a = wd.create_order(
        db, piece=P1, actor=A, order_type="switch",
        title="并行机位 PA 前：G-FY-01 由 B 配方切回 A 配方（10 分钟）",
        reason="上一槽位 R6 为 B；PA 为 A，必须实际调节回 A 配方并重核。",
        items=_recipe_items(db, A, P1), before_measurements=dict(P1.current_measurements),
        before_photos=[{"url": COAT_IMG, "caption": "PA 切换前 P1 为 B 配方状态"}],
        planned_minutes=10, user=wardrobe_user, slot_id=pa.id,
    )
    pa.linked_order_id = wo_pa_a.id
    _drive_order(db, wo_pa_a, wardrobe_user, 10,
                 after_measurements=dict(A.measurements),
                 after_caption="PA 前切回 A 配方复验照")
    wd.create_approval(
        db, director, actor=A, piece=P1, result="approved", slot_id=pa.id,
        note="PA 机位2 画面重核：G-FY-01 已切回 A 配方，外观合格，批准与 PB 并行拍摄。",
        photo={"url": FRAME_IMG, "caption": "PA(A×G-FY-01) 镜头外观照"})
    db.commit()

    ev_pa_ok = wd.prepare_slot(db, pa, ad)
    sh_pa = wd.shoot_slot(db, pa, ad, note="并行机位 PA（A×G-FY-01，CAM-2）拍摄")
    ev_pb_ok = wd.prepare_slot(db, pb, ad)
    sh_pb = wd.shoot_slot(db, pb, ad, note="并行机位 PB（B×G-FY-02，CAM-3）拍摄；补制解决同件冲突")
    db.commit()
    check("6 冲突补制解决", "补制 G-FY-02 + PA 切回 A 后，PA/PB 在两件衣件上并行拍摄成功",
          ev_pa_ok["can_prepare"] and ev_pb_ok["can_prepare"]
          and pa.status == "shot" and pb.status == "shot"
          and sh_pa["shoot"].state_snapshot["piece_code"] == "G-FY-01"
          and sh_pb["shoot"].state_snapshot["piece_code"] == "G-FY-02"
          and wd.list_conflicts(db) == [],
          "PA→P1(A)、PB→P2(B) 均 shot；全局无同件时间冲突",
          f"PA snapshot piece={sh_pa['shoot'].state_snapshot['piece_code']}；"
          f"PB snapshot piece={sh_pb['shoot'].state_snapshot['piece_code']}；"
          f"剩余冲突组={len(wd.list_conflicts(db))}；补制工时 {wo_g2.work_minutes_actual}min")

    # ============ 7. 不可逆剪裁 → 撤回 B 依据 → 通知未拍 R7 ============
    r7 = slots["WAB-R7"]
    cut_effect = {
        "dimension": "sleeve", "cut_cm": 5.5,
        "before_value": 64.0, "after_value": 58.5,
        "result_fits_actor_codes": ["A"],
        "withdraw_reason": "剧情动作戏要求固定袖长，G-FY-01 双袖沿夹扣折叠线剪去多余 5.5cm 并锁边，"
                           "袖长永久为 A 的 58.5cm；剪裁不可逆，数据库无法恢复原长 64.0cm，复验只合 A。",
    }
    wo_cut = wd.create_order(
        db, piece=P1, actor=A, order_type="cut",
        title="不可逆剪裁：G-FY-01 双袖剪短 5.5cm 锁边，剪裁后只合 A",
        reason="题目指定：某件后来剪裁成只合 A；剪短的袖子不能靠改数据库恢复原长。",
        items=[{"code": "CUT-SLEEVE", "part": "双袖袖长（剪掉夹扣内多余面料并锁边）",
                "change_kind": "irreversible", "structure_id": None, "dimension": "sleeve",
                "description": "沿袖夹折叠线剪去 5.5cm 多余袖料，重新锁边；物理不可逆。",
                "target_delta": -5.5, "minutes": 20}],
        before_measurements={"shoulder": 45.0, "chest": 102.0, "waist": 90.0,
                              "sleeve": 64.0, "length": 114.0, "collar": 41.0},
        before_photos=[{"url": COAT_IMG, "caption": "剪裁前 G-FY-01 袖长原长 64.0cm（夹扣余量）改前照"}],
        planned_minutes=20, user=wardrobe_user,
        # 不可逆效果在开工前挂到工单上
    )
    wo_cut.irreversible_effect = cut_effect
    db.flush()
    res_cut = _drive_order(
        db, wo_cut, wardrobe_user, 20,
        after_measurements={"shoulder": A.measurements["shoulder"], "chest": A.measurements["chest"],
                           "waist": A.measurements["waist"], "sleeve": 58.5,
                           "length": A.measurements["length"], "collar": A.measurements["collar"]},
        after_caption="剪裁锁边后 G-FY-01 双袖永久 58.5cm（只合 A）改后复验照",
        after_url=FRAME_IMG,
    )
    db.commit()
    withdrawal = res_cut["withdrawal"]
    db.refresh(P1)
    b_basis_p1 = db.scalar(select(wd.CostumeBasis).where(
        wd.CostumeBasis.actor_id == B.id, wd.CostumeBasis.piece_id == P1.id
    ).order_by(wd.CostumeBasis.id.desc()))
    r7_notice = None
    for n in db.scalars(select(wd.WardrobeNotice).where(
            wd.WardrobeNotice.kind == "basis_withdrawn")).all():
        if r7.id in (n.slot_ids or []):
            r7_notice = n
            break
    check("7 剪裁撤回", "剪裁复验通过：P1=cut 且适用范围仅 A；B×P1 依据撤回并通知未拍 R7",
          wo_cut.status == "done" and P1.status == "cut"
          and P1.fit_scope.get("actor_codes") == ["A"]
          and b_basis_p1 is not None and b_basis_p1.status == "withdrawn"
          and r7.id in (withdrawal or {}).get("notified_slot_ids", [])
          and r7.status == "blocked" and r7_notice is not None,
          "cut/scope=[A]/B basis withdrawn/R7 blocked + notice",
          f"withdrawal={withdrawal and {k: v for k, v in withdrawal.items()}}；"
          f"B×P1 basis={b_basis_p1.id if b_basis_p1 else None}/{b_basis_p1.status if b_basis_p1 else None}；"
          f"R7={r7.status}；notice={r7_notice.code if r7_notice else None}")

    # 历史事实保留：已拍 B 轮的快照与旧试装
    r2 = slots["WAB-R2"]
    r4 = slots["WAB-R4"]
    r6 = slots["WAB-R6"]
    hist_ok = (
        r2.status == "shot" and r4.status == "shot" and r6.status == "shot"
        and r2.snapshot.get("basis_id")
        and r4.snapshot.get("basis_id")
        and r6.snapshot.get("basis_id")
        and appt_b.fitting is not None and appt_b.status == "fitted"
        and len(appt_b.fitting.photo_ids) >= 1
        and db.get(wd.WardrobePhoto, appt_b.fitting.photo_ids[0]) is not None
    )
    check("7 历史保留", "已拍 B 轮（R2/R4/R6）快照仍引用当时依据，B 旧试装与照片/过去合身事实保留",
          hist_ok,
          "shot 快照 basis 指针仍在；FittingRecord/照片不被剪裁改写",
          f"R2 snap basis={r2.snapshot.get('basis_id')}；R4={r4.snapshot.get('basis_id')}；"
          f"R6={r6.snapshot.get('basis_id')}；B fitting photos={appt_b.fitting.photo_ids}")

    expect_reject("7 剪裁撤回", "B 的旧试装不能让变形衣件继续显示适用：R7 准备被拒",
                  lambda: wd.prepare_slot(db, r7, ad), expected_status=409)
    ev_r7_after_cut = wd.evaluate_slot(db, r7)
    check("7 剪裁撤回", "R7 求值阻断码同时包含依据撤回与适用范围",
          {"active_basis", "fit_scope"} <= {b["code"] for b in ev_r7_after_cut["blockers"]},
          "blockers 含 active_basis + fit_scope",
          str([b["code"] for b in ev_r7_after_cut["blockers"]]))

    # ============ 8. 损坏返修中误开拍拦截 + 返修闭环 ============
    r8 = slots["WAB-R8"]
    dmg_res = wd.record_damage(
        db, ad, piece=P1, slot_id=r8.id, severity="minor",
        description="R5/PA 使用后整理发现 G-FY-01 右袖夹扣绷断一颗、袖内调节带脱线；"
                    "衣件已剪裁为只合 A，损坏发生在 A 轮补拍 R8 之前。",
        photos=[{"url": DAMAGE_IMG, "kind": "damage", "caption": "G-FY-01 右袖夹扣损坏照"}])
    db.commit()
    dmg = dmg_res["damage"]
    wo_repair = dmg_res["order"]
    ev_r8_repair = wd.evaluate_slot(db, r8)
    check("8 返修闸门", "报损后衣件返修中：R8 准备求值被 piece_repair 阻断",
          P1.status == "repair" and dmg.status == "open"
          and "piece_repair" in {b["code"] for b in ev_r8_repair["blockers"]},
          "piece=repair；blockers 含 piece_repair",
          f"damage={dmg.code}/{dmg.status}；repair order={wo_repair.code}/{wo_repair.status}；"
          f"R8 blockers={[b['code'] for b in ev_r8_repair['blockers']]}")
    expect_reject("8 返修闸门", "返修中误开拍：助理准备 R8 被 409 拒绝",
                  lambda: wd.prepare_slot(db, r8, ad), expected_status=409)

    _drive_order(db, wo_repair, wardrobe_user, 15,
                 after_measurements=dict(P1.current_measurements),
                 after_caption="夹扣更换、调节带重新缝固后返修复验照", after_url=FRAME_IMG)
    db.commit()
    db.refresh(dmg)
    check("8 返修闭环", "返修工单实施+复验通过 → 损坏报告 resolved、衣件回到 cut（仍只合 A）",
          wo_repair.status == "done" and dmg.status == "resolved"
          and P1.status == "cut" and P1.fit_scope.get("actor_codes") == ["A"],
          "repair done / damage resolved / piece=cut",
          f"{wo_repair.code} actual={wo_repair.work_minutes_actual}；damage={dmg.status}；piece={P1.status}")

    ev_r8_ok = wd.prepare_slot(db, r8, ad)
    sh_r8 = wd.shoot_slot(db, r8, ad, note="R8 A 剪裁后补拍：返修闭环、依据仍有效，正常开拍")
    db.commit()
    check("8 返修闭环", "返修闭环后 R8(A) 闸门恢复并拍摄成功",
          ev_r8_ok["can_prepare"] and r8.status == "shot" and sh_r8["shoot"].state_snapshot["piece_status"] == "cut",
          "R8 shot；快照 piece_status=cut",
          f"R8={r8.status}；snapshot piece_status={sh_r8['shoot'].state_snapshot['piece_status']}")

    # ============ 9. 演员临时更换 B→C：区间拦截 → G-FY-03 全流程 → R7 改派拍摄 ============
    rep = wd.create_replacement(
        db, old_actor=B, new_actor=C, user=ad,
        reason="B（韩策）临时因档期/身体原因无法完成剩余镜头，R7 起由临时替补 C（陶禾）出演同外观角色。")
    db.commit()
    ev_r7_repl = wd.evaluate_slot(db, r7)
    check("9 临时换角", "登记 B→C 临时更换：R7 生效演员变为 C，且 C 对 G-FY-01 无依据/超区间被拦",
          ev_r7_repl["effective_actor_code"] == "C"
          and ev_r7_repl["replacement"] is not None
          and {"active_basis", "measurement_range", "fit_scope"} <= {b["code"] for b in ev_r7_repl["blockers"]},
          "effective=C；blockers 含 active_basis/measurement_range/fit_scope",
          f"replacement={rep.code}；R7 effective={ev_r7_repl['effective_actor_code']}；"
          f"blockers={[b['code'] for b in ev_r7_repl['blockers']]}")
    expect_reject("9 临时换角", "未为 C 完成试装改制签定前 R7 仍不能开拍",
                  lambda: wd.prepare_slot(db, r7, ad), expected_status=409)

    # C 使用大码 G-FY-03：试装 → 批准 → 制备 30 → 复验 → 导演签定
    appt_c = wd.create_appointment(db, C, P3, wardrobe_user,
                                   scheduled_at=datetime(2026, 12, 7, 16, 30),
                                   note="临时替补 C 指定大码原坯 G-FY-03")
    if actor_c_user:
        wd.submit_actor_opinion(db, appt_c, actor_c_user,
                                "我是临时替补 C。标准码风衣我穿不下（肩袖都紧）；"
                                "大码 G-FY-03 试穿合适，夹扣调好后活动没问题，请按我的尺寸配方。")
    wd.record_fitting(db, appt_c, wardrobe_user, {
        "fit_level": "adjust",
        "fit_points": [{"dimension": "shoulder", "label": "肩宽", "result": "略宽", "note": "大码件肩夹收 1cm"},
                       {"dimension": "sleeve", "label": "袖长", "result": "略长", "note": "袖夹收 1cm"}],
        "range_of_motion": [{"action": "抬臂", "result": "正常", "note": "大码件活动余量充足"},
                           {"action": "转身", "result": "正常", "note": "腰夹调节后贴合"}],
        "needed_changes": [{"part": "全套结构", "issue": "按 C 尺寸微调", "change_kind": "reversible",
                            "structure_code": "全套", "detail": "大码件可逆配方"}],
        "conclusion": "C 在 G-FY-03 上尺寸全部落入可逆区间，试装通过。",
        "photos": [{"url": FIT_IMG, "kind": "onbody", "caption": "C 在大码 G-FY-03 试装"}],
    })
    wd.approve_shared(db, P3, ["C"], wardrobe_user,
                      note="服装师批准：大码 G-FY-03 的可逆结构覆盖 C 的本题虚构尺寸，供临时替补使用。")
    wo_g3 = wd.create_order(
        db, piece=P3, actor=C, order_type="produce",
        title="为临时替补 C 制备大码衣件 G-FY-03（30 分钟）",
        reason="演员临时更换且 C 尺寸超出标准件区间；领取第三件大码原坯并按 C 配方制备。",
        items=[{"code": "PREP-INSTALL-G3", "part": "G-FY-03 结构安装与首次定型",
                "change_kind": "reversible", "structure_id": None, "dimension": "",
                "description": "安装全套可逆结构并按 C 配方定型。", "target_delta": None, "minutes": 20}]
        + _recipe_items(db, C, P3),
        before_measurements=dict(P3.current_measurements),
        before_photos=[{"url": COAT_IMG, "caption": "G-FY-03 大码原坯改前实测照"}],
        planned_minutes=30, user=wardrobe_user, slot_id=r7.id,
    )
    r7.linked_order_id = wo_g3.id
    _drive_order(db, wo_g3, wardrobe_user, 30,
                 after_measurements=dict(C.measurements),
                 after_caption="C×G-FY-03 制备改后复验照")
    wd.create_approval(
        db, director, actor=C, piece=P3, result="approved", slot_id=r7.id,
        note="R7 画面：临时替补 C 穿 G-FY-03，经调节后外观与 A/B 同款戏服一致、贴合可活动，批准 R7。",
        photo={"url": FRAME_IMG, "caption": "R7 C×G-FY-03 镜头外观照"})
    wd.assign_slot_piece(db, r7, P3.id, ad)  # 槽位计划演员仍为 B，生效演员由 replacement 解析为 C
    db.commit()

    ev_r7_c = wd.prepare_slot(db, r7, ad)
    check("9 临时换角解决", "C 完成 G-FY-03 试装/批准/30 分钟制备/复验/签定，R7 改派后闸门通过",
          ev_r7_c["can_prepare"] and ev_r7_c["effective_actor_code"] == "C"
          and ev_r7_c["piece_code"] == "G-FY-03",
          "R7 prepare 通过；effective=C；piece=G-FY-03",
          f"blockers={[b['code'] for b in ev_r7_c['blockers']]}；"
          f"wo_g3 actual={wo_g3.work_minutes_actual}")
    sh_r7 = wd.shoot_slot(db, r7, ad, note="R7 由临时替补 C 穿 G-FY-03 完成拍摄（B 临时更换）")
    db.commit()
    check("9 临时换角拍摄", "R7 实际拍摄完成且快照记录更换关系；B 历史数据保留",
          r7.status == "shot" and r7.shoot_record_id is not None
          and sh_r7["shoot"].state_snapshot["effective_actor_code"] == "C"
          and sh_r7["shoot"].state_snapshot["replacement_id"] == rep.id
          and B.status == "unavailable" and appt_b.fitting is not None
          and db.get(wd.CostumeBasis, b_basis_p1.id).status == "withdrawn",
          "R7 shot 快照含 replacement；B 档案/试装/旧依据（withdrawn）保留",
          f"R7={r7.status}；snapshot={sh_r7['shoot'].state_snapshot.get('effective_actor_code')}"
          f"/rep={sh_r7['shoot'].state_snapshot.get('replacement_id')}；B.status={B.status}")

    # ============ 汇总：状态聚合 + 一致性 ============
    state = wd.wardrobe_state(db)
    all_passed = all(cp["passed"] for cp in checkpoints)
    report = {
        "title": "服装试装与改制专项 · A/B 同外观轮换规定场景演示报告",
        "all_checkpoints_passed": all_passed,
        "checkpoints": checkpoints,
        "summary": {
            "clock": state["clock"],
            "adopted_mechanism": state["adopted_mechanism"],
            "actors": [{"code": a["code"], "name": a["name"], "status": a["status"]} for a in state["actors"]],
            "pieces": [{"code": p["code"], "status": p["status"], "fit_scope": p["fit_scope"].get("actor_codes"),
                        "shared": bool(p["shared_approval"])} for p in state["pieces"]],
            "slots": [{"code": s["code"], "status": s["status"], "actor": s["actor_code"],
                       "effective_actor": s["evaluation"]["effective_actor_code"],
                       "piece": s["piece_code"], "can_prepare": s["evaluation"]["can_prepare"]}
                      for s in state["slots"]],
            "orders_done": state["work_summary"]["done_order_count"],
            "actual_work_minutes_total": state["work_summary"]["actual_work_minutes_total"],
            "minutes_by_type": state["work_summary"]["minutes_by_type"],
            "notices": [{"code": n["code"], "kind": n["kind"], "title": n["title"]} for n in state["notices"]],
            "conflicts": state["conflicts"],
            "consistency": state["consistency"],
            "calculator_headline_4": state["calculator"]["base_case_4"]["headline"],
            "calculator_headline_6": state["calculator"]["extended_case_6"]["headline"],
        },
    }
    db.commit()
    return report
