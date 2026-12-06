"""服装试装与改制专项领域引擎。

本模块是服装域唯一的业务规则实现，路由(routers/wardrobe.py)与一键演示
(wardrobe_demo.py)、端到端验证(scripts/verify_wardrobe.py)共用同一套逻辑，
保证“页面操作 / 演示编排 / 验证脚本”走的是同一状态机与同一闸门。

只实现一种制作与分配机制（题目允许二选一）：
**共用可逆衣件机制**——服装师明确批准同款衣件上的夹扣/调节带等可逆结构
在 A、B 两人的虚构尺寸区间内均适用；全组只制作/准备一套主衣件 G-FY-01，
按演员保存调整配方(recipe)；每次换人必须实际执行配方调节、改后复验并经
导演重核画面签定。固定到人、各做一套的机制只出现在 `rotation_comparison`
的对照计算器中，不作为运行系统的第二套分配。

状态一致性主线：
    WardrobeActor(虚构尺寸) + CostumePiece(实际衣件号/结构/当前实测/fit_scope)
      → FittingAppointment/FittingRecord(试装：贴合/活动/照片/需改部位)
      → AlterationOrder/Item(改前实测 → 实施记录 → 改后复验；工单≠已改好)
      → CostumeApproval(导演镜头外观签定)
      → CostumeBasis(演员×衣件当前有效依据，指向同一试装+工单+签定)
      → WardrobeSlot 求值(冲突/返修/依据/配方/区间) → prepare → shoot 快照。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .continuity import log_event
from .models import (
    ActorReplacement,
    AlterationItem,
    AlterationOrder,
    CostumeApproval,
    CostumeBasis,
    CostumePiece,
    CostumeStructure,
    CostumeStyle,
    DamageReport,
    FittingAppointment,
    FittingRecord,
    WardrobeActor,
    WardrobeClock,
    WardrobeNotice,
    WardrobePhoto,
    WardrobeSlot,
    WardrobeShoot,
    User,
)

# ---------------- 题目给定的工时口径（演示模型，分钟） ----------------
CLOCK_START = datetime(2026, 12, 7, 8, 30)  # 服装专项推进时钟起点
INITIAL_PREP_MINUTES = 30      # 共用一套：首次改制/制备 30 分钟
SWITCH_ADJUST_MINUTES = 10     # 共用：每次换人实际调节+重核 10 分钟
FIXED_PIECE_MINUTES = 30       # 固定机制：每套各做 30 分钟改制
BASE_ROUNDS = 4                # 题目基准排法 A B A B
EXTENDED_ROUNDS = 6            # 再增加两次轮换 → A B A B A B


class WardrobeError(HTTPException):
    """业务规则错误；detail 可为字符串或 {message, evaluation...}（与 services.ServiceError 同形）。"""

    def __init__(self, status_code: int, detail: str | dict, payload: dict | None = None):
        super().__init__(status_code=status_code, detail=detail)
        self.payload = payload or {}


# ============================ 时钟 ============================

def get_clock(db: Session) -> WardrobeClock:
    clock = db.get(WardrobeClock, 1)
    if clock is None:
        clock = WardrobeClock(id=1, current_at=CLOCK_START)
        db.add(clock)
        db.flush()
    return clock


def now(db: Session) -> datetime:
    """服装域所有业务时间默认取自推进时钟；演示/验证也可显式传 at。"""
    return get_clock(db).current_at


def advance_clock(db: Session, minutes: int, actor: User | None = None) -> datetime:
    if minutes < 0:
        raise WardrobeError(422, "时钟只能向前推进")
    clock = get_clock(db)
    clock.current_at = clock.current_at + timedelta(minutes=int(minutes))
    clock.updated_at = datetime.now()
    log_event(
        db, "wardrobe_clock",
        f"服装推进时钟 +{minutes} 分钟 → {clock.current_at:%Y-%m-%d %H:%M}",
        actor_id=actor.id if actor else None,
        payload={"advance_minutes": minutes, "current_at": clock.current_at.isoformat()},
    )
    db.flush()
    return clock.current_at


# ============================ 工时/资源对比计算器 ============================

def rotation_comparison(rounds: int = EXTENDED_ROUNDS) -> dict:
    """A/B 严格交替、互不重叠的轮次排法下，两种制作分配机制的工时与资源对比。

    固定机制：A、B 各绑定一件并各做一次 30 分钟改制（共 60 分钟、2 套），
              之后轮换只换演员回各自衣件，无重调、无换人等待。
    共用机制：一套主衣件首次制备 30 分钟；n 轮有 n-1 次换人，每次实际
              调节配方并重新核画面 10 分钟。
    题目基准 n=4：固定 2×30=60；共用 30+3×10=60（工时持平，共用少占 1 套）。
    增加两次轮换 n=6：固定仍 60；共用 30+5×10=80（增量 +20 分钟换人调节），
              但仍少制作一套。结论随排法变化，不宣称共用在所有排法更省工。
    """
    n = max(1, int(rounds))
    switches = n - 1
    fixed_total = FIXED_PIECE_MINUTES * 2
    shared_initial = INITIAL_PREP_MINUTES
    shared_switch = SWITCH_ADJUST_MINUTES * switches
    shared_total = shared_initial + shared_switch

    rows = []
    for r in range(1, 9):
        sw = r - 1
        rows.append({
            "rounds": r,
            "switches": sw,
            "fixed": {
                "piece_count": 2,
                "production_minutes": FIXED_PIECE_MINUTES * 2,
                "switch_minutes": 0,
                "total_work_minutes": FIXED_PIECE_MINUTES * 2,
                "switch_wait_minutes": 0,
            },
            "shared": {
                "piece_count": 1,
                "initial_minutes": INITIAL_PREP_MINUTES,
                "switch_count": sw,
                "switch_minutes": SWITCH_ADJUST_MINUTES * sw,
                "total_work_minutes": INITIAL_PREP_MINUTES + SWITCH_ADJUST_MINUTES * sw,
                "switch_wait_minutes": SWITCH_ADJUST_MINUTES * sw,
            },
            "work_delta_shared_minus_fixed": (INITIAL_PREP_MINUTES + SWITCH_ADJUST_MINUTES * sw) - fixed_total,
        })

    base4 = next(r for r in rows if r["rounds"] == BASE_ROUNDS)
    ext6 = next(r for r in rows if r["rounds"] == EXTENDED_ROUNDS)
    added = EXTENDED_ROUNDS - BASE_ROUNDS
    return {
        "title": "A/B 同外观两演员轮换排法 · 两种制作分配机制工时/资源对比",
        "assumptions": {
            "sequence": "A,B,A,B,… 严格交替且槽位互不重叠",
            "base_rounds": BASE_ROUNDS,
            "extended_rounds": EXTENDED_ROUNDS,
            "added_rotations": added,
            "fixed_piece_minutes_each": FIXED_PIECE_MINUTES,
            "shared_initial_minutes": INITIAL_PREP_MINUTES,
            "shared_switch_minutes_each": SWITCH_ADJUST_MINUTES,
            "note": "工时为题目给定的演示口径（分钟）；两件原坯均可用。固定机制需各做一套并绑定演员；"
                    "共用机制需服装师明确批准可逆结构两人适用，且每次换人实际调节并重核画面。",
        },
        "mechanism_adopted": "shared_reversible",
        "base_case_4": {
            "rounds": BASE_ROUNDS,
            "fixed_total_minutes": base4["fixed"]["total_work_minutes"],
            "fixed_piece_count": 2,
            "shared_total_minutes": base4["shared"]["total_work_minutes"],
            "shared_piece_count": 1,
            "shared_switch_count": base4["shared"]["switch_count"],
            "tie": base4["fixed"]["total_work_minutes"] == base4["shared"]["total_work_minutes"] == 60,
            "headline": "四轮 A,B,A,B：固定两套各 30 分钟共 60；共用一套首次 30 + 三次换人各 10 共 60；"
                        "工时持平，共用少占一套，但每次回场要等 10 分钟实际调节。",
        },
        "extended_case_6": {
            "rounds": EXTENDED_ROUNDS,
            "fixed_total_minutes": ext6["fixed"]["total_work_minutes"],
            "fixed_piece_count": 2,
            "shared_total_minutes": ext6["shared"]["total_work_minutes"],
            "shared_piece_count": 1,
            "shared_switch_count": ext6["shared"]["switch_count"],
            "work_increment_vs_4_minutes": ext6["shared"]["total_work_minutes"] - base4["shared"]["total_work_minutes"],
            "fixed_increment_vs_4_minutes": ext6["fixed"]["total_work_minutes"] - base4["fixed"]["total_work_minutes"],
            "pieces_saved": ext6["fixed"]["piece_count"] - ext6["shared"]["piece_count"],
            "headline": (
                f"再增加 {added} 次轮换到六轮 A,B,A,B,A,B：共用机制换人 5 次，"
                f"工时 30+5×10={ext6['shared']['total_work_minutes']} 分钟，"
                f"较四轮增加 {ext6['shared']['total_work_minutes'] - base4['shared']['total_work_minutes']} 分钟（每次轮换 +10）；"
                f"固定机制仍为 60 分钟（两套一次性做好）。共用始终少制作 1 套衣件，"
                f"但轮次超过 4 后换人调节工时反超固定方式——不能宣称共用在所有排法都更省工。"
            ),
        },
        "crossover": {
            "break_even_rounds": BASE_ROUNDS,
            "shared_cheaper_or_tie_rounds": [1, 2, 3, 4],
            "shared_more_work_rounds": [5, 6, 7, 8],
            "resource_benefit_always": "共用机制在任何轮次都少占用/少制作 1 套同款衣件（资源收益恒定）。",
            "conclusion": "工时与资源是两个维度：四轮点两者工时持平（均 60 分钟）；轮次不超过 4 时共用机制工时不高于固定机制，"
                          "轮次超过 4（如六轮）后共用的换人调节工时反超固定方式——不能宣称共用在所有排法都更省工；"
                          "但共用在任何轮次都少制作/少占用 1 套衣件。若要求 A/B 同时不同机位拍摄，共用同件立即冲突，"
                          "必须补制第二套或申请改排。",
        },
        "rows": rows,
    }


# ============================ 序列化 ============================

def _user_name(db: Session, uid: int | None) -> str:
    if not uid:
        return ""
    u = db.get(User, uid)
    return u.display_name if u else f"用户{uid}"


def photo_out(p: WardrobePhoto, db: Session | None = None) -> dict:
    return {
        "id": p.id, "url": p.url, "kind": p.kind, "caption": p.caption,
        "actor_id": p.actor_id, "piece_id": p.piece_id, "order_id": p.order_id,
        "fitting_id": p.fitting_id, "slot_id": p.slot_id,
        "registered_by": p.registered_by,
        "registered_by_name": _user_name(db, p.registered_by) if db is not None else "",
        "created_at": p.created_at.isoformat(),
    }


def actor_out(db: Session, a: WardrobeActor) -> dict:
    u = db.get(User, a.user_id) if a.user_id else None
    return {
        "id": a.id, "code": a.code, "name": a.name, "role_label": a.role_label,
        "character_label": a.character_label, "user_id": a.user_id,
        "username": u.username if u else None,
        "measurements": a.measurements or {}, "measurement_note": a.measurement_note,
        "status": a.status, "measured_at": a.measured_at.isoformat() if a.measured_at else None,
        "registered_by": a.registered_by,
    }


def structure_out(s: CostumeStructure) -> dict:
    return {
        "id": s.id, "piece_id": s.piece_id, "code": s.code, "name": s.name,
        "kind": s.kind, "dimension": s.dimension, "min_delta": s.min_delta,
        "max_delta": s.max_delta, "seq": s.seq, "description": s.description,
    }


def piece_out(db: Session, p: CostumePiece) -> dict:
    style = db.get(CostumeStyle, p.style_id)
    return {
        "id": p.id, "code": p.code, "name": p.name, "style_id": p.style_id,
        "style_code": style.code if style else None, "style_name": style.name if style else None,
        "origin": p.origin, "status": p.status,
        "current_measurements": p.current_measurements or {},
        "baseline_measurements": (style.baseline_measurements if style else {}) or {},
        "fit_scope": p.fit_scope or {},
        "shared_approval": p.shared_approval,
        "note": p.note, "reference_image": p.reference_image,
        "structures": [structure_out(s) for s in sorted(p.structures, key=lambda x: x.seq)],
    }


def fitting_out(db: Session, f: FittingRecord) -> dict:
    return {
        "id": f.id, "appointment_id": f.appointment_id, "actor_id": f.actor_id, "piece_id": f.piece_id,
        "fit_level": f.fit_level, "fit_points": f.fit_points or [],
        "range_of_motion": f.range_of_motion or [], "needed_changes": f.needed_changes or [],
        "conclusion": f.conclusion, "photo_ids": f.photo_ids or [],
        "photos": [photo_out(p, db) for pid in (f.photo_ids or [])
                   if (p := db.get(WardrobePhoto, pid)) is not None],
        "recorded_by": f.recorded_by, "recorded_by_name": _user_name(db, f.recorded_by),
        "recorded_at": f.recorded_at.isoformat(),
    }


def appointment_out(db: Session, a: FittingAppointment) -> dict:
    actor = db.get(WardrobeActor, a.actor_id)
    piece = db.get(CostumePiece, a.piece_id)
    return {
        "id": a.id, "code": a.code, "actor_id": a.actor_id,
        "actor_code": actor.code if actor else None, "actor_name": actor.name if actor else None,
        "piece_id": a.piece_id, "piece_code": piece.code if piece else None,
        "piece_name": piece.name if piece else None,
        "scheduled_at": a.scheduled_at.isoformat() if a.scheduled_at else None,
        "status": a.status, "created_by": a.created_by,
        "created_by_name": _user_name(db, a.created_by),
        "actor_opinion": a.actor_opinion,
        "opinion_at": a.opinion_at.isoformat() if a.opinion_at else None,
        "note": a.note, "created_at": a.created_at.isoformat(),
        "fitting": fitting_out(db, a.fitting) if a.fitting else None,
    }


def item_out(i: AlterationItem) -> dict:
    return {
        "id": i.id, "order_id": i.order_id, "seq": i.seq, "code": i.code, "part": i.part,
        "change_kind": i.change_kind, "structure_id": i.structure_id, "dimension": i.dimension,
        "description": i.description, "target_delta": i.target_delta, "minutes": i.minutes,
        "executed": i.executed, "executed_by": i.executed_by,
        "executed_by_name": "", "executed_at": i.executed_at.isoformat() if i.executed_at else None,
        "actual_delta": i.actual_delta, "execution_note": i.execution_note,
        "execution_photo_id": i.execution_photo_id,
    }


def order_out(db: Session, o: AlterationOrder) -> dict:
    actor = db.get(WardrobeActor, o.actor_id)
    piece = db.get(CostumePiece, o.piece_id)
    return {
        "id": o.id, "code": o.code, "piece_id": o.piece_id,
        "piece_code": piece.code if piece else None, "piece_name": piece.name if piece else None,
        "actor_id": o.actor_id, "actor_code": actor.code if actor else None,
        "actor_name": actor.name if actor else None,
        "slot_id": o.slot_id, "damage_report_id": o.damage_report_id,
        "order_type": o.order_type, "title": o.title, "reason": o.reason, "status": o.status,
        "before_measurements": o.before_measurements or {},
        "before_photo_ids": o.before_photo_ids or [],
        "before_photos": [photo_out(p, db) for pid in (o.before_photo_ids or [])
                          if (p := db.get(WardrobePhoto, pid)) is not None],
        "created_by": o.created_by, "created_by_name": _user_name(db, o.created_by),
        "started_by": o.started_by, "started_by_name": _user_name(db, o.started_by),
        "started_at": o.started_at.isoformat() if o.started_at else None,
        "verified_at": o.verified_at.isoformat() if o.verified_at else None,
        "work_minutes_planned": o.work_minutes_planned, "work_minutes_actual": o.work_minutes_actual,
        "implementation_note": o.implementation_note,
        "after_measurements": o.after_measurements or {},
        "after_photo_ids": o.after_photo_ids or [],
        "after_photos": [photo_out(p, db) for pid in (o.after_photo_ids or [])
                         if (p := db.get(WardrobePhoto, pid)) is not None],
        "verified_by": o.verified_by, "verified_by_name": _user_name(db, o.verified_by),
        "verify_note": o.verify_note, "verification_passed": o.verification_passed,
        "irreversible_effect": o.irreversible_effect or {},
        "created_at": o.created_at.isoformat(),
        "items": [item_out(i) for i in sorted(o.items, key=lambda x: x.seq)],
        "recipe_complete": all(i.executed for i in o.items) if o.items else False,
    }


def approval_out(db: Session, a: CostumeApproval) -> dict:
    director = db.get(User, a.director_id)
    actor = db.get(WardrobeActor, a.actor_id)
    piece = db.get(CostumePiece, a.piece_id)
    photo = db.get(WardrobePhoto, a.appearance_photo_id) if a.appearance_photo_id else None
    return {
        "id": a.id, "code": a.code, "director_id": a.director_id,
        "director_name": director.display_name if director else None,
        "actor_id": a.actor_id, "actor_code": actor.code if actor else None,
        "actor_name": actor.name if actor else None,
        "piece_id": a.piece_id, "piece_code": piece.code if piece else None,
        "slot_id": a.slot_id, "scope": a.scope, "result": a.result,
        "appearance_photo": photo_out(photo, db) if photo else None,
        "note": a.note, "created_at": a.created_at.isoformat(),
    }


def basis_out(db: Session, b: CostumeBasis) -> dict:
    actor = db.get(WardrobeActor, b.actor_id)
    piece = db.get(CostumePiece, b.piece_id)
    return {
        "id": b.id, "actor_id": b.actor_id, "actor_code": actor.code if actor else None,
        "actor_name": actor.name if actor else None,
        "piece_id": b.piece_id, "piece_code": piece.code if piece else None,
        "status": b.status, "approval_id": b.approval_id, "fitting_id": b.fitting_id,
        "order_id": b.order_id, "recipe_snapshot": b.recipe_snapshot or {},
        "valid_from": b.valid_from.isoformat(),
        "withdrawn_at": b.withdrawn_at.isoformat() if b.withdrawn_at else None,
        "withdraw_reason": b.withdraw_reason, "created_at": b.created_at.isoformat(),
    }


def notice_out(n: WardrobeNotice) -> dict:
    return {
        "id": n.id, "code": n.code, "kind": n.kind, "title": n.title, "content": n.content,
        "audience": n.audience, "actor_id": n.actor_id, "piece_id": n.piece_id,
        "slot_ids": n.slot_ids or [], "is_read": n.is_read, "created_at": n.created_at.isoformat(),
    }


def replacement_out(db: Session, r: ActorReplacement) -> dict:
    old = db.get(WardrobeActor, r.old_actor_id)
    new = db.get(WardrobeActor, r.new_actor_id)
    return {
        "id": r.id, "code": r.code, "old_actor_id": r.old_actor_id,
        "old_code": old.code if old else None, "old_name": old.name if old else None,
        "new_actor_id": r.new_actor_id, "new_code": new.code if new else None,
        "new_name": new.name if new else None, "reason": r.reason,
        "created_by": r.created_by, "created_by_name": _user_name(db, r.created_by),
        "active": r.active, "created_at": r.created_at.isoformat(),
    }


def damage_out(db: Session, d: DamageReport) -> dict:
    piece = db.get(CostumePiece, d.piece_id)
    return {
        "id": d.id, "code": d.code, "piece_id": d.piece_id,
        "piece_code": piece.code if piece else None, "slot_id": d.slot_id,
        "reported_by": d.reported_by, "reported_by_name": _user_name(db, d.reported_by),
        "description": d.description, "photo_ids": d.photo_ids or [],
        "photos": [photo_out(p, db) for pid in (d.photo_ids or [])
                   if (p := db.get(WardrobePhoto, pid)) is not None],
        "severity": d.severity, "status": d.status,
        "created_at": d.created_at.isoformat(),
        "resolved_at": d.resolved_at.isoformat() if d.resolved_at else None,
    }


def shoot_out(db: Session, s: WardrobeShoot) -> dict:
    op = db.get(User, s.operator_id) if s.operator_id else None
    slot = db.get(WardrobeSlot, s.slot_id)
    return {
        "id": s.id, "slot_id": s.slot_id, "slot_code": slot.code if slot else None,
        "operator_id": s.operator_id, "operator_name": op.display_name if op else None,
        "started_at": s.started_at.isoformat(),
        "ended_at": s.ended_at.isoformat() if s.ended_at else None,
        "note": s.note, "state_snapshot": s.state_snapshot or {},
        "created_at": s.created_at.isoformat(),
    }


# ============================ 业务操作 ============================

def register_photo(db: Session, *, url: str, kind: str, caption: str = "",
                   actor_id: int | None = None, piece_id: int | None = None,
                   order_id: int | None = None, fitting_id: int | None = None,
                   slot_id: int | None = None, user_id: int | None = None) -> WardrobePhoto:
    if kind not in ("before", "onbody", "after", "frame", "damage", "detail", "reference"):
        raise WardrobeError(422, f"照片类型非法：{kind}")
    p = WardrobePhoto(
        url=url, kind=kind, caption=caption or "", actor_id=actor_id, piece_id=piece_id,
        order_id=order_id, fitting_id=fitting_id, slot_id=slot_id, registered_by=user_id,
    )
    db.add(p)
    db.flush()
    return p


def add_notice(db: Session, *, kind: str, title: str, content: str, audience: str = "ad",
               actor_id: int | None = None, piece_id: int | None = None,
               slot_ids: list[int] | None = None) -> WardrobeNotice:
    total = len(list(db.scalars(select(WardrobeNotice.id)).all()))
    n = WardrobeNotice(
        code=f"WN-{total + 1:03d}", kind=kind, title=title, content=content, audience=audience,
        actor_id=actor_id, piece_id=piece_id, slot_ids=slot_ids or [],
    )
    db.add(n)
    db.flush()
    return n


def approve_shared(db: Session, piece: CostumePiece, actor_codes: list[str],
                   user: User, note: str = "") -> CostumePiece:
    codes = [c.strip().upper() for c in actor_codes if c.strip()]
    if not codes:
        raise WardrobeError(422, "必须明确批准适用的演员编号（如 A、B）")
    actors = list(db.scalars(select(WardrobeActor).where(WardrobeActor.code.in_(codes))).all())
    if len(actors) != len(set(codes)):
        raise WardrobeError(404, f"存在未登记的演员编号：{sorted(set(codes) - {a.code for a in actors})}")
    # 批准前对每名演员做可逆区间核对，尺寸超出结构区间不得批准共用
    range_results = {a.code: dimension_range_check(db, a, piece) for a in actors}
    out_of_range = [c for c, r in range_results.items() if not r["in_range"]]
    if out_of_range:
        raise WardrobeError(
            422,
            f"演员 {out_of_range} 的本题虚构尺寸不在衣件 {piece.code} 已登记可逆结构的获准区间内，"
            "服装师不能批准共用；需补制更大衣件或改用固定到人机制。",
            payload={"range_checks": range_results},
        )
    piece.shared_approval = {
        "approved": True, "actor_codes": codes, "by": user.id, "by_name": user.display_name,
        "at": now(db).isoformat(), "note": note or "服装师确认：该衣件全部可逆调节结构在两名演员尺寸区间内均适用，"
                                                  "可共用衣件并按演员保存调整配方；换人须实际调节并重核画面。",
        "range_checks": {c: {"in_range": r["in_range"]} for c, r in range_results.items()},
    }
    log_event(db, "wardrobe_shared_approve",
              f"{user.display_name} 批准衣件 {piece.code} 的可逆结构供 {','.join(codes)} 共用",
              actor_id=user.id, payload={"piece_id": piece.id, "actor_codes": codes})
    add_notice(db, kind="info", audience="ad", piece_id=piece.id,
               title=f"衣件 {piece.code} 共用批准（{','.join(codes)}）",
               content=piece.shared_approval["note"])
    db.flush()
    return piece


def create_appointment(db: Session, actor: WardrobeActor, piece: CostumePiece, user: User,
                       scheduled_at: datetime | None = None, note: str = "") -> FittingAppointment:
    total = len(list(db.scalars(select(FittingAppointment.id)).all()))
    appt = FittingAppointment(
        code=f"FIT-{actor.code}-{piece.code}-{total + 1:02d}",
        actor_id=actor.id, piece_id=piece.id, scheduled_at=scheduled_at,
        status="booked", created_by=user.id, note=note,
    )
    db.add(appt)
    db.flush()
    log_event(db, "wardrobe_appointment",
              f"{user.display_name} 登记试装预约 {appt.code}：{actor.name} → {piece.code}",
              actor_id=user.id, payload={"appointment_id": appt.id})
    return appt


def submit_actor_opinion(db: Session, appt: FittingAppointment, user: User, opinion: str) -> FittingAppointment:
    opinion = (opinion or "").strip()
    if not opinion:
        raise WardrobeError(422, "演员意见不能为空")
    appt.actor_opinion = opinion
    appt.opinion_at = now(db)
    log_event(db, "wardrobe_actor_opinion",
              f"演员对预约 {appt.code} 提交试装意见", actor_id=user.id,
              payload={"appointment_id": appt.id})
    db.flush()
    return appt


def record_fitting(db: Session, appt: FittingAppointment, user: User, payload: dict) -> FittingRecord:
    if appt.fitting is not None:
        raise WardrobeError(409, f"预约 {appt.code} 已登记试装记录；试装事实保留，如需复验请新建改制/复验流程。")
    actor = db.get(WardrobeActor, appt.actor_id)
    piece = db.get(CostumePiece, appt.piece_id)
    fit_level = payload.get("fit_level", "adjust")
    if fit_level not in ("good", "adjust", "poor"):
        raise WardrobeError(422, "贴合结论必须是 good / adjust / poor")
    photo_ids: list[int] = []
    for ph in payload.get("photos", []) or []:
        p = register_photo(
            db, url=ph.get("url", ""), kind=ph.get("kind", "onbody"),
            caption=ph.get("caption", "试装照片"), actor_id=actor.id, piece_id=piece.id,
            fitting_id=None, user_id=user.id,
        )
        photo_ids.append(p.id)
    rec = FittingRecord(
        appointment_id=appt.id, actor_id=actor.id, piece_id=piece.id, fit_level=fit_level,
        fit_points=payload.get("fit_points", []) or [],
        range_of_motion=payload.get("range_of_motion", []) or [],
        needed_changes=payload.get("needed_changes", []) or [],
        conclusion=payload.get("conclusion", ""), photo_ids=photo_ids,
        recorded_by=user.id, recorded_at=now(db),
    )
    db.add(rec)
    appt.status = "fitted"
    db.flush()
    # 回填照片 fitting_id
    for pid in photo_ids:
        db.get(WardrobePhoto, pid).fitting_id = rec.id
    log_event(db, "wardrobe_fitting",
              f"{user.display_name} 登记 {actor.code} 在 {piece.code} 的试装：贴合={fit_level}，"
              f"活动项 {len(rec.range_of_motion)}，需改部位 {len(rec.needed_changes)}，照片 {len(photo_ids)}",
              actor_id=user.id, payload={"fitting_id": rec.id, "appointment_id": appt.id})
    return rec


def create_order(db: Session, *, piece: CostumePiece, actor: WardrobeActor, order_type: str,
                 title: str, reason: str, items: list[dict], before_measurements: dict,
                 before_photos: list[dict], planned_minutes: int, user: User,
                 slot_id: int | None = None, damage_report_id: int | None = None) -> AlterationOrder:
    if order_type not in ("initial", "switch", "alter", "cut", "repair", "produce"):
        raise WardrobeError(422, f"工单类型非法：{order_type}")
    if not title.strip():
        raise WardrobeError(422, "工单标题不能为空")
    if not items:
        raise WardrobeError(422, "改制工单必须至少包含一个改制项（区分可逆/不可逆）")
    order = AlterationOrder(
        code=f"WO-TMP-{datetime.now().strftime('%H%M%S%f')}",
        piece_id=piece.id, actor_id=actor.id, slot_id=slot_id, damage_report_id=damage_report_id,
        order_type=order_type, title=title, reason=reason or "", status="draft",
        before_measurements=before_measurements or {},
        work_minutes_planned=int(planned_minutes or 0),
        created_by=user.id,
    )
    db.add(order)
    db.flush()
    order.code = f"WO-{order_type.upper()}-{order.id:03d}"

    before_ids: list[int] = []
    for ph in before_photos or []:
        p = register_photo(
            db, url=ph.get("url", ""), kind="before",
            caption=ph.get("caption", "改前实测照片"), actor_id=actor.id, piece_id=piece.id,
            order_id=order.id, user_id=user.id,
        )
        before_ids.append(p.id)
    order.before_photo_ids = before_ids

    struct_by_id = {s.id: s for s in piece.structures}
    for seq, it in enumerate(items, start=1):
        kind = it.get("change_kind", "reversible")
        if kind not in ("reversible", "irreversible"):
            raise WardrobeError(422, f"改制项 {it.get('code')} 的 change_kind 必须是 reversible/irreversible")
        sid = it.get("structure_id")
        if sid and sid not in struct_by_id:
            raise WardrobeError(422, f"结构 #{sid} 不属于衣件 {piece.code}")
        db.add(AlterationItem(
            order_id=order.id, seq=seq, code=it.get("code", f"ITEM-{seq}"),
            part=it.get("part", ""), change_kind=kind, structure_id=sid,
            dimension=it.get("dimension", ""), description=it.get("description", ""),
            target_delta=it.get("target_delta"), minutes=int(it.get("minutes", 0) or 0),
        ))
    db.flush()
    log_event(db, "wardrobe_order_create",
              f"{user.display_name} 提交改制工单 {order.code}（{order.title}，{len(items)} 项，"
              f"计划 {order.work_minutes_planned} 分钟）——工单已建但实物未改",
              actor_id=user.id, payload={"order_id": order.id, "status": "draft"})
    return order


def start_order(db: Session, order: AlterationOrder, user: User, at: datetime | None = None) -> AlterationOrder:
    if order.status not in ("draft", "rework"):
        raise WardrobeError(409, f"工单 {order.code} 当前状态为 {order.status}，不能开工（仅 draft/rework 可开始实施）")
    piece = db.get(CostumePiece, order.piece_id)
    if order.order_type != "repair" and piece.status == "repair":
        open_repair = db.scalar(
            select(DamageReport).where(DamageReport.piece_id == piece.id, DamageReport.status != "resolved")
        )
        if open_repair is not None:
            raise WardrobeError(409, f"衣件 {piece.code} 正在损坏返修（{open_repair.code}），"
                                     "返修闭环前不能并行开展其他改制；返修中衣件也不得用于开拍。")
    order.status = "in_progress"
    order.started_by = user.id
    order.started_at = at or now(db)
    if order.order_type == "repair":
        piece.status = "repair"
        if order.damage_report_id:
            dr = db.get(DamageReport, order.damage_report_id)
            if dr:
                dr.status = "repairing"
    else:
        piece.status = "altering"
    log_event(db, "wardrobe_order_start", f"{user.display_name} 开工 {order.code}（实际改制开始计时）",
              actor_id=user.id, payload={"order_id": order.id})
    db.flush()
    return order


def execute_item(db: Session, item: AlterationItem, user: User, *,
                 actual_delta: float | None = None, note: str = "",
                 photo_url: str | None = None) -> AlterationItem:
    order = db.get(AlterationOrder, item.order_id)
    if order.status != "in_progress":
        raise WardrobeError(409, f"工单 {order.code} 未在实施中（status={order.status}），不能登记实施项")
    item.executed = True
    item.executed_by = user.id
    item.executed_at = now(db)
    if actual_delta is not None:
        item.actual_delta = float(actual_delta)
    item.execution_note = note or item.execution_note
    if photo_url:
        p = register_photo(db, url=photo_url, kind="detail", caption=f"{item.code} 实施记录",
                           piece_id=order.piece_id, order_id=order.id, user_id=user.id)
        item.execution_photo_id = p.id
    log_event(db, "wardrobe_item_execute",
              f"{user.display_name} 完成 {order.code} / {item.code}（{item.part}，{item.change_kind}）",
              actor_id=user.id, payload={"item_id": item.id, "order_id": order.id})
    db.flush()
    return item


def verify_order(db: Session, order: AlterationOrder, user: User, *,
                 after_measurements: dict | None = None, after_photos: list[dict] | None = None,
                 after_photo_ids: list[int] | None = None, note: str = "",
                 passed: bool = True) -> dict:
    """改后复验。passed=True 时强制执行全部防错闸门；任何一项不满足都返回 422/409。"""
    if order.status != "in_progress":
        raise WardrobeError(
            409, f"工单 {order.code} 尚未实际开工（status={order.status}）；"
                 "仅提交工单不能表示衣服已改好，必须先开工、登记实施，再做改后复验。",
        )
    if not passed:
        order.status = "rework"
        order.verify_note = (note or "复验不通过，退回返工")
        log_event(db, "wardrobe_verify_reject", f"{order.code} 复验不通过，退回返工：{note}",
                  actor_id=user.id, payload={"order_id": order.id})
        db.flush()
        return {"order": order, "withdrawal": None}

    after_measurements = after_measurements or {}
    if not after_measurements:
        raise WardrobeError(422, "改后复验必须保存改后实测尺寸（after_measurements），不能只填结论")

    missing = [i.code for i in order.items if not i.executed]
    if missing:
        raise WardrobeError(
            422,
            f"可逆配方/改制项缺实施记录：{missing}。配方每一项（夹扣/调节带等）都必须实际调节并登记，"
            "缺一项不得复验通过，更不能据此确认换人。",
            payload={"missing_items": missing},
        )

    # 收集改后照片：已登记 photo id + 本次内联新照片（强制 kind=after）
    after_ids: list[int] = list(after_photo_ids or [])
    for ph in after_photos or []:
        p = register_photo(
            db, url=ph.get("url", ""), kind="after",
            caption=ph.get("caption", "改后复验照片"), actor_id=order.actor_id,
            piece_id=order.piece_id, order_id=order.id, user_id=user.id,
        )
        after_ids.append(p.id)
    if not after_ids:
        raise WardrobeError(422, "改后复验必须至少提供一张改后照片（kind=after）")
    for pid in after_ids:
        p = db.get(WardrobePhoto, pid)
        if p is None:
            raise WardrobeError(404, f"照片 #{pid} 不存在")
        if p.kind == "before":
            raise WardrobeError(
                422,
                f"改前照片「{p.caption or p.url}」(id={p.id}, kind=before) 不能当作改后复验照片："
                "改前照只证明改前实测；必须上传/指定改后拍摄的 after 照片。",
                payload={"bad_photo_id": p.id, "bad_kind": "before"},
            )
    order.after_photo_ids = after_ids

    order.after_measurements = after_measurements
    order.verified_by = user.id
    order.verified_at = now(db)
    order.verify_note = note or "改后实测与配方目标一致，复验通过"
    order.verification_passed = True
    order.status = "done"
    if order.started_at:
        order.work_minutes_actual = max(0, int((order.verified_at - order.started_at).total_seconds() // 60))
    if not order.work_minutes_actual:
        order.work_minutes_actual = order.work_minutes_planned
    order.implementation_note = _build_implementation_note(order)

    piece = db.get(CostumePiece, order.piece_id)
    # 衣件当前实测指向最近一次复验结果（当前衣件状态的唯一权威）
    merged = dict(piece.current_measurements or {})
    merged.update({k: float(v) for k, v in after_measurements.items() if v is not None})
    piece.current_measurements = merged

    withdrawal = None
    if order.order_type == "repair":
        if order.damage_report_id:
            dr = db.get(DamageReport, order.damage_report_id)
            if dr:
                dr.status = "resolved"
                dr.resolved_at = order.verified_at
        has_cut = db.scalar(
            select(AlterationOrder).where(
                AlterationOrder.piece_id == piece.id,
                AlterationOrder.order_type == "cut",
                AlterationOrder.status == "done",
            )
        )
        piece.status = "cut" if has_cut else "ready"
    elif order.order_type == "cut":
        effect = order.irreversible_effect or {}
        keep_codes = effect.get("result_fits_actor_codes") or [
            db.get(WardrobeActor, order.actor_id).code
        ]
        piece.status = "cut"
        piece.fit_scope = {
            "actor_codes": list(keep_codes),
            "certified_by_order": order.id,
            "at": order.verified_at.isoformat(),
            "irreversible": True,
            "effect": effect,
        }
        withdrawal = withdraw_bases(
            db, piece=piece, keep_codes=list(keep_codes),
            reason=effect.get("withdraw_reason")
            or f"衣件 {piece.code} 已做不可逆剪裁（{effect.get('dimension', '?')} 剪短 "
               f"{effect.get('cut_cm', '?')}cm），复验确认只合演员 {','.join(keep_codes)}；"
               "其他演员的旧试装依据不再适用。",
            user=user,
        )
    else:
        piece.status = "ready"
        scope = list((piece.fit_scope or {}).get("actor_codes", []))
        acode = db.get(WardrobeActor, order.actor_id).code
        if acode not in scope:
            scope.append(acode)
        piece.fit_scope = {
            "actor_codes": scope, "certified_by_order": order.id,
            "at": order.verified_at.isoformat(), "irreversible": False,
        }

    log_event(db, "wardrobe_verify_pass",
              f"{user.display_name} 复验通过 {order.code}；衣件 {piece.code} 状态={piece.status}，"
              f"适用演员={piece.fit_scope.get('actor_codes')}"
              + (f"；撤回依据 {len(withdrawal['withdrawn_basis_ids'])} 条、通知槽位 {withdrawal['notified_slot_ids']}"
                 if withdrawal else ""),
              actor_id=user.id,
              payload={"order_id": order.id, "piece_id": piece.id,
                       "withdrawal": withdrawal or {}})
    db.flush()
    return {"order": order, "withdrawal": withdrawal}


def _build_implementation_note(order: AlterationOrder) -> str:
    lines = [f"工单 {order.code} 实施记录（{order.title}）："]
    for it in sorted(order.items, key=lambda x: x.seq):
        tag = "可逆调节" if it.change_kind == "reversible" else "不可逆剪裁"
        lines.append(
            f"  - [{tag}] {it.code} {it.part}："
            + (f"实际调节 {it.actual_delta:+.1f}cm；" if it.actual_delta is not None else "已实施；")
            + (it.execution_note or it.description or "")
        )
    lines.append(f"实际做工 {order.work_minutes_actual or order.work_minutes_planned} 分钟（推进时钟计时）。")
    return "\n".join(lines)


def withdraw_bases(db: Session, *, piece: CostumePiece, keep_codes: list[str],
                   reason: str, user: User | None = None) -> dict:
    """剪裁等不可逆变化后：撤回该衣件上不再适用演员的 active 依据，
    把仍未拍且指派该演员×该衣件的槽位置 blocked 并通知；已拍槽位与历史事实不动。"""
    keep_ids = {a.id for a in db.scalars(
        select(WardrobeActor).where(WardrobeActor.code.in_(keep_codes))
    ).all()}
    bases = list(db.scalars(select(CostumeBasis).where(
        CostumeBasis.piece_id == piece.id, CostumeBasis.status == "active"
    )).all())
    withdrawn_ids: list[int] = []
    affected_actor_ids: list[int] = []
    for b in bases:
        if b.actor_id in keep_ids:
            continue
        b.status = "withdrawn"
        b.withdrawn_at = now(db)
        b.withdraw_reason = reason
        withdrawn_ids.append(b.id)
        affected_actor_ids.append(b.actor_id)

    notified_slots: list[int] = []
    for actor_id in affected_actor_ids:
        slots = list(db.scalars(select(WardrobeSlot).where(
            WardrobeSlot.piece_id == piece.id,
            WardrobeSlot.actor_id == actor_id,
            WardrobeSlot.status.in_(["planned", "ready", "blocked"]),
        )).all())
        slot_ids = [s.id for s in slots]
        for s in slots:
            if s.status != "blocked":
                s.status = "blocked"
            s.prep_note = f"服装依据已撤回：{reason}"
        if slot_ids:
            notified_slots.extend(slot_ids)
            actor = db.get(WardrobeActor, actor_id)
            n = add_notice(
                db, kind="basis_withdrawn", audience="ad",
                actor_id=actor_id, piece_id=piece.id, slot_ids=slot_ids,
                title=f"⚠️ {piece.code} 已剪裁只合 {','.join(keep_codes)}：撤回演员 {actor.code} 的可用依据",
                content=(
                    f"{reason}\n受影响未拍槽位：{', '.join(s.code for s in slots)}。"
                    "演员旧试装与旧配方不能让已变形的衣件继续显示适用；请改派备用衣件（如补制 G-FY-02/G-FY-03）"
                    "或申请改排，并为替补/原演员重新试装、改制、复验与导演签定。"
                    "已拍照片与过去合身事实作为历史记录保留，不改动。"
                ),
            )
            log_event(db, "wardrobe_basis_withdrawn",
                      f"撤回 {actor.code} 在 {piece.code} 的依据 {withdrawn_ids}，通知未拍槽位 {slot_ids}",
                      actor_id=user.id if user else None,
                      payload={"basis_ids": withdrawn_ids, "slot_ids": slot_ids, "notice_id": n.id})
    # 一条总通知给服装师/导演
    add_notice(
        db, kind="basis_withdrawn", audience="wardrobe", piece_id=piece.id,
        actor_id=None, slot_ids=notified_slots,
        title=f"衣件 {piece.code} 不可逆变化后的依据撤回与续制要求",
        content=reason + f"（撤回依据 {len(withdrawn_ids)} 条；涉及未拍槽位 {notified_slots}）",
    )
    db.flush()
    return {"withdrawn_basis_ids": withdrawn_ids, "notified_slot_ids": notified_slots}


def create_approval(db: Session, director: User, *, actor: WardrobeActor, piece: CostumePiece,
                   result: str, note: str = "", photo: dict | None = None,
                   photo_id: int | None = None, slot_id: int | None = None) -> dict:
    if result not in ("approved", "rejected"):
        raise WardrobeError(422, "签定结果必须是 approved / rejected")
    photo_row = None
    if photo_id:
        photo_row = db.get(WardrobePhoto, photo_id)
        if photo_row is None:
            raise WardrobeError(404, f"外观照片 #{photo_id} 不存在")
    elif photo and photo.get("url"):
        photo_row = register_photo(
            db, url=photo["url"], kind="frame", caption=photo.get("caption", "导演镜头外观签定照"),
            actor_id=actor.id, piece_id=piece.id, slot_id=slot_id, user_id=director.id,
        )

    total = len(list(db.scalars(select(CostumeApproval.id)).all()))
    ap = CostumeApproval(
        code=f"APR-{actor.code}-{piece.code}-{total + 1:02d}",
        director_id=director.id, actor_id=actor.id, piece_id=piece.id, slot_id=slot_id,
        scope="slot" if slot_id else "actor_piece", result=result,
        appearance_photo_id=photo_row.id if photo_row else None, note=note or "",
    )
    db.add(ap)
    db.flush()

    basis = None
    if result == "approved":
        fitting = db.scalar(
            select(FittingRecord).where(FittingRecord.actor_id == actor.id,
                                        FittingRecord.piece_id == piece.id)
            .order_by(FittingRecord.id.desc())
        )
        if fitting is None:
            raise WardrobeError(409, f"导演不能签定：演员 {actor.code} 在衣件 {piece.code} 还没有试装记录")
        order = db.scalar(
            select(AlterationOrder).where(
                AlterationOrder.actor_id == actor.id,
                AlterationOrder.piece_id == piece.id,
                AlterationOrder.status == "done",
            ).order_by(AlterationOrder.id.desc())
        )
        if order is None or not all(i.executed for i in order.items):
            raise WardrobeError(
                409,
                f"导演不能签定：演员 {actor.code} × 衣件 {piece.code} 尚无复验通过且配方项齐全的改制工单"
                "（提交工单不等于改好；换人还须实际调节并重核画面）。",
            )
        recipe = {
            "order_id": order.id, "order_code": order.code,
            "items": [
                {"code": i.code, "part": i.part, "change_kind": i.change_kind,
                 "structure_code": db.get(CostumeStructure, i.structure_id).code if i.structure_id else None,
                 "target_delta": i.target_delta, "actual_delta": i.actual_delta,
                 "executed": i.executed}
                for i in sorted(order.items, key=lambda x: x.seq)
            ],
            "complete": all(i.executed for i in order.items),
            "verified_at": order.verified_at.isoformat() if order.verified_at else None,
        }
        basis = db.scalar(
            select(CostumeBasis).where(
                CostumeBasis.actor_id == actor.id, CostumeBasis.piece_id == piece.id,
                CostumeBasis.status == "active",
            ).order_by(CostumeBasis.id.desc())
        )
        if basis is None:
            basis = CostumeBasis(actor_id=actor.id, piece_id=piece.id, status="active",
                                 valid_from=now(db))
            db.add(basis)
            db.flush()
        basis.approval_id = ap.id
        basis.fitting_id = fitting.id
        basis.order_id = order.id
        basis.recipe_snapshot = recipe
        basis.status = "active"
        basis.withdrawn_at = None
        basis.withdraw_reason = ""
        basis.valid_from = now(db)
        log_event(db, "wardrobe_approval",
                  f"导演 {director.display_name} 批准外观签定 {ap.code}：{actor.code} × {piece.code}"
                  + (f"（槽位 {slot_id}）" if slot_id else ""),
                  actor_id=director.id, payload={"approval_id": ap.id, "basis_id": basis.id})
        add_notice(db, kind="approval", audience="ad", actor_id=actor.id, piece_id=piece.id,
                   slot_ids=[slot_id] if slot_id else None,
                   title=f"导演外观签定通过：{actor.code} × {piece.code}",
                   content=f"{note or '镜头外观符合要求，可作为当前场次服装准备依据。'} 依据 {basis.id} 已指向"
                           f"试装 #{fitting.id}、改制工单 {order.code}（配方完整）与签定 {ap.code}。")
    else:
        log_event(db, "wardrobe_approval_reject",
                  f"导演 {director.display_name} 驳回外观签定 {ap.code}：{note}",
                  actor_id=director.id, payload={"approval_id": ap.id})
    db.flush()
    return {"approval": ap, "basis": basis}


def record_damage(db: Session, user: User, *, piece: CostumePiece, description: str,
                  photos: list[dict] | None = None, severity: str = "minor",
                  slot_id: int | None = None) -> dict:
    if not description.strip():
        raise WardrobeError(422, "损坏说明不能为空")
    total = len(list(db.scalars(select(DamageReport.id)).all()))
    dr = DamageReport(
        code=f"DMG-{total + 1:02d}", piece_id=piece.id, slot_id=slot_id, reported_by=user.id,
        description=description, severity=severity if severity in ("minor", "major") else "minor",
        status="open",
    )
    db.add(dr)
    db.flush()
    photo_ids = []
    for ph in photos or []:
        p = register_photo(db, url=ph.get("url", ""), kind="damage",
                           caption=ph.get("caption", "损坏照片"), piece_id=piece.id,
                           slot_id=slot_id, user_id=user.id)
        photo_ids.append(p.id)
    dr.photo_ids = photo_ids

    slot = db.get(WardrobeSlot, slot_id) if slot_id else None
    actor_id = slot.actor_id if slot else None
    if actor_id is None:
        basis = db.scalar(select(CostumeBasis).where(CostumeBasis.piece_id == piece.id,
                                                     CostumeBasis.status == "active").order_by(CostumeBasis.id.desc()))
        actor_id = basis.actor_id if basis else db.scalar(select(WardrobeActor.id).where(WardrobeActor.code == "A"))
    actor = db.get(WardrobeActor, actor_id)
    order = AlterationOrder(
        code=f"WO-TMP-{datetime.now().strftime('%H%M%S%f')}",
        piece_id=piece.id, actor_id=actor.id, slot_id=slot_id, damage_report_id=dr.id,
        order_type="repair", title=f"损坏返修：{piece.code} · {description[:28]}",
        reason=description, status="draft", work_minutes_planned=15, created_by=user.id,
    )
    db.add(order)
    db.flush()
    order.code = f"WO-REPAIR-{order.id:03d}"
    db.add(AlterationItem(
        order_id=order.id, seq=1, code="ITEM-REPAIR", part="损坏结构",
        change_kind="reversible", dimension="", description="修复/更换损坏的可逆调节结构并复核",
        target_delta=None, minutes=15,
    ))
    piece.status = "repair"
    add_notice(db, kind="repair", audience="ad", piece_id=piece.id, slot_ids=[slot_id] if slot_id else None,
               title=f"🛠 衣件 {piece.code} 报损并进入返修（{dr.code}）",
               content=f"{description}。返修工单 {order.code} 已建立；返修复验通过前，"
                       "任何指派该衣件的槽位都会被准备闸门拦截（返修中误开拍将被拒绝）。")
    log_event(db, "wardrobe_damage",
              f"{user.display_name} 登记损坏 {dr.code}（{piece.code}）并自动建立返修工单 {order.code}",
              actor_id=user.id, payload={"damage_id": dr.id, "order_id": order.id})
    db.flush()
    return {"damage": dr, "order": order}


def create_replacement(db: Session, *, old_actor: WardrobeActor, new_actor: WardrobeActor,
                       reason: str, user: User) -> ActorReplacement:
    if old_actor.id == new_actor.id:
        raise WardrobeError(422, "临时更换的新旧演员不能是同一人")
    if not reason.strip():
        raise WardrobeError(422, "必须写明临时更换原因")
    total = len(list(db.scalars(select(ActorReplacement.id)).all()))
    rep = ActorReplacement(
        code=f"REP-{old_actor.code}-{new_actor.code}-{total + 1:02d}",
        old_actor_id=old_actor.id, new_actor_id=new_actor.id, reason=reason,
        created_by=user.id, active=True,
    )
    db.add(rep)
    old_actor.status = "unavailable"
    db.flush()
    slots = list(db.scalars(select(WardrobeSlot).where(
        WardrobeSlot.actor_id == old_actor.id, WardrobeSlot.status.in_(["planned", "ready", "blocked"])
    )).all())
    add_notice(
        db, kind="replacement", audience="ad", actor_id=new_actor.id,
        slot_ids=[s.id for s in slots],
        title=f"演员临时更换：{old_actor.code}（{old_actor.name}）→ {new_actor.code}（{new_actor.name}）",
        content=f"原因：{reason}。未拍槽位 {[s.code for s in slots]} 的生效演员改为 {new_actor.code}；"
                "必须为替补演员完成指定衣件试装、（必要时）改制与改后复验、导演外观签定后才能准备开拍；"
                f"{old_actor.code} 的旧试装与历史已拍事实保留。",
    )
    log_event(db, "wardrobe_replacement",
              f"临时换角 {old_actor.code} → {new_actor.code}：{reason}；影响未拍槽位 {[s.code for s in slots]}",
              actor_id=user.id, payload={"replacement_id": rep.id, "slot_ids": [s.id for s in slots]})
    db.flush()
    return rep


def active_replacement_for(db: Session, actor_id: int) -> ActorReplacement | None:
    return db.scalar(
        select(ActorReplacement).where(ActorReplacement.old_actor_id == actor_id,
                                       ActorReplacement.active.is_(True))
        .order_by(ActorReplacement.id.desc())
    )


def effective_actor(db: Session, slot: WardrobeSlot) -> tuple[WardrobeActor, ActorReplacement | None]:
    rep = active_replacement_for(db, slot.actor_id)
    if rep is not None:
        return db.get(WardrobeActor, rep.new_actor_id), rep
    return db.get(WardrobeActor, slot.actor_id), None


# ============================ 区间核对 / 槽位求值 ============================

def dimension_range_check(db: Session, actor: WardrobeActor, piece: CostumePiece) -> dict:
    style = db.get(CostumeStyle, piece.style_id)
    base = piece.current_measurements or (style.baseline_measurements if style else {}) or {}
    structs = {s.dimension: s for s in piece.structures if s.kind == "reversible"}
    labels = (style.dimension_labels if style else {}) or {}
    items = []
    in_range = True
    for dim, val in (actor.measurements or {}).items():
        if dim not in base:
            continue
        try:
            delta = round(float(val) - float(base[dim]), 2)
        except (TypeError, ValueError):
            continue
        st = structs.get(dim)
        if st is not None:
            ok = st.min_delta - 1e-9 <= delta <= st.max_delta + 1e-9
            range_text = f"可逆结构 {st.code} 区间 [{st.min_delta:+.1f}, {st.max_delta:+.1f}]cm"
        else:
            ok = abs(delta) <= 0.5
            range_text = "无对应可逆结构，按同码容差 ±0.5cm"
        in_range = in_range and ok
        items.append({
            "dimension": dim, "label": labels.get(dim, dim),
            "actor_value": val, "garment_base": base[dim], "delta": delta,
            "structure_code": st.code if st else None,
            "range_text": range_text, "ok": ok,
        })
    return {"actor_code": actor.code, "piece_code": piece.code, "in_range": in_range, "items": items}


def overlapping_slots(db: Session, slot: WardrobeSlot) -> list[WardrobeSlot]:
    """同一衣件、时间区间重叠且未取消的其他槽位（两人争同件的直接证据）。"""
    others = list(db.scalars(select(WardrobeSlot).where(
        WardrobeSlot.piece_id == slot.piece_id,
        WardrobeSlot.id != slot.id,
        WardrobeSlot.status != "cancelled",
    )).all())
    return [o for o in others if o.start_at < slot.end_at and o.end_at > slot.start_at]


def evaluate_slot(db: Session, slot: WardrobeSlot) -> dict:
    """助理拍摄准备闸门：当前衣件、实际改制/返修、演员依据、配方、冲突必须指向同一状态。

    已拍槽位的求值只用于回看：以开拍快照记录的生效演员/衣件为准，
    不把拍摄之后才发生的临时换角、剪裁撤回追溯改写历史镜次。
    """
    piece = db.get(CostumePiece, slot.piece_id)
    scheduled_actor = db.get(WardrobeActor, slot.actor_id)
    historical = slot.status == "shot" and bool((slot.snapshot or {}).get("effective_actor_id"))
    if historical:
        actor = db.get(WardrobeActor, slot.snapshot["effective_actor_id"])
        replacement = None
    else:
        actor, replacement = effective_actor(db, slot)
    blockers: list[dict] = []
    checks: list[dict] = []

    def add(code: str, message: str, ok: bool, **extra):
        checks.append({"code": code, "ok": ok, "message": message, **extra})
        if not ok:
            blockers.append({"code": code, "message": message, **extra})

    # 1) 同件时间冲突（A/B 同时不同机位 → 同件冲突）
    overlaps = overlapping_slots(db, slot)
    add(
        "same_piece_conflict",
        f"衣件 {piece.code} 在该时段与槽位 {[o.code for o in overlaps]} 重叠"
        if overlaps else f"衣件 {piece.code} 本时段无重叠占用",
        not overlaps,
        overlap_slot_ids=[o.id for o in overlaps], overlap_codes=[o.code for o in overlaps],
    )

    # 2) 返修中不得开拍
    open_repair = db.scalar(
        select(DamageReport).where(DamageReport.piece_id == piece.id,
                                   DamageReport.status != "resolved")
    )
    repair_order_open = db.scalar(
        select(AlterationOrder).where(
            AlterationOrder.piece_id == piece.id, AlterationOrder.order_type == "repair",
            AlterationOrder.status.in_(["draft", "in_progress", "rework"]),
        )
    )
    repair_active = piece.status == "repair" or open_repair is not None or repair_order_open is not None
    add("piece_repair",
        f"衣件 {piece.code} 正在损坏返修（{open_repair.code if open_repair else '返修工单未闭环'}），禁止开拍"
        if repair_active else f"衣件 {piece.code} 无未闭环返修",
        not repair_active,
        damage_id=open_repair.id if open_repair else None,
    )

    # 3) 衣件状态
    add("piece_status", f"衣件状态={piece.status}", piece.status in ("ready", "cut"),
        piece_status=piece.status)

    # 4) 剪裁适用范围
    scope_codes = (piece.fit_scope or {}).get("actor_codes", [])
    scope_ok = (not scope_codes) or (actor.code in scope_codes)
    add("fit_scope",
        f"衣件 {piece.code} 当前适用演员范围 {scope_codes}；生效演员 {actor.code} {'在' if scope_ok else '不在'}范围内",
        scope_ok, scope_actor_codes=scope_codes, effective_actor_code=actor.code)

    # 5) 尺寸区间（针对生效演员的本题虚构尺寸）
    rc = dimension_range_check(db, actor, piece)
    add("measurement_range",
        f"演员 {actor.code} 尺寸在衣件 {piece.code} 可逆结构区间内" if rc["in_range"]
        else f"演员 {actor.code} 有尺寸超出衣件 {piece.code} 获准可逆区间："
             + "、".join(i["label"] for i in rc["items"] if not i["ok"]),
        rc["in_range"], range_check=rc)

    # 6) 当前有效导演签定依据（旧试装/旧依据不能替代当前状态）
    basis = db.scalar(
        select(CostumeBasis).where(
            CostumeBasis.actor_id == actor.id, CostumeBasis.piece_id == piece.id,
            CostumeBasis.status == "active",
        ).order_by(CostumeBasis.id.desc())
    )
    add("active_basis",
        f"演员 {actor.code} × {piece.code} 有当前有效导演外观签定依据（basis #{basis.id}）"
        if basis else f"演员 {actor.code} × {piece.code} 无有效服装准备依据：需试装→改制复验→导演签定",
        basis is not None, basis_id=basis.id if basis else None)

    # 7) 依据指向的工单必须复验通过且配方完整
    recipe_ok = True
    recipe_detail = None
    if basis is not None:
        order = db.get(AlterationOrder, basis.order_id) if basis.order_id else None
        recipe_detail = basis.recipe_snapshot or {}
        recipe_ok = (
            order is not None and order.status == "done"
            and all(i.executed for i in order.items)
            and recipe_detail.get("complete", False)
        )
        add("basis_recipe_complete",
            f"依据 #{basis.id} 指向工单 {order.code if order else '?'}（{order.status if order else '缺失'}），"
            f"配方项 {len(recipe_detail.get('items', []))} 全部实施并复验"
            if recipe_ok else "依据指向的改制工单未完成或可逆配方缺项",
            recipe_ok, order_id=basis.order_id)
    else:
        add("basis_recipe_complete", "无依据，配方核对跳过", False)

    # 8) 槽位关联的本轮换人调节工单（R2..R6/并行换人）必须完成
    if slot.linked_order_id:
        lo = db.get(AlterationOrder, slot.linked_order_id)
        linked_ok = lo is not None and lo.status == "done" and all(i.executed for i in lo.items)
        add("linked_switch_order",
            f"本轮换人工单 {lo.code if lo else slot.linked_order_id} 已复验通过、配方齐全"
            if linked_ok else f"本轮换人工单未完成（{lo.status if lo else '不存在'}）；"
                              "换人必须实际调节并复验重核，不能只提交工单",
            linked_ok, linked_order_id=slot.linked_order_id)
    else:
        add("linked_switch_order", "本槽位无关联换人工单（首轮/补制流程以依据工单为准）", True)

    return {
        "slot_id": slot.id, "slot_code": slot.code,
        "scheduled_actor_code": scheduled_actor.code,
        "effective_actor_code": actor.code,
        "replacement": replacement_out(db, replacement) if replacement else None,
        "historical": historical,
        "piece_code": piece.code, "piece_status": piece.status,
        "can_prepare": len(blockers) == 0,
        "can_shoot": len(blockers) == 0 and slot.status == "ready",
        "blockers": blockers, "checks": checks,
    }


def prepare_slot(db: Session, slot: WardrobeSlot, user: User) -> dict:
    ev = evaluate_slot(db, slot)
    if not ev["can_prepare"]:
        raise WardrobeError(409, {
            "message": f"槽位 {slot.code} 服装准备未通过，存在 {len(ev['blockers'])} 项阻断",
            "evaluation": ev,
        }, payload={"evaluation": ev})
    slot.status = "ready"
    slot.prepared_at = now(db)
    slot.prep_note = "助理准备核对通过：当前衣件、实际改制/复验、导演签定依据与配方指向同一状态"
    log_event(db, "wardrobe_prepare", f"{user.display_name} 确认槽位 {slot.code} 服装准备就绪",
              actor_id=user.id, payload={"slot_id": slot.id})
    db.flush()
    return ev


def shoot_slot(db: Session, slot: WardrobeSlot, user: User, note: str = "") -> dict:
    ev = evaluate_slot(db, slot)
    if slot.status != "ready" or not ev["can_prepare"]:
        raise WardrobeError(409, {
            "message": f"槽位 {slot.code} 尚未通过助理准备核对（请先完成准备页检查），不能开拍",
            "evaluation": ev,
        }, payload={"evaluation": ev})
    actor, replacement = effective_actor(db, slot)
    piece = db.get(CostumePiece, slot.piece_id)
    basis = db.scalar(
        select(CostumeBasis).where(CostumeBasis.actor_id == actor.id,
                                   CostumeBasis.piece_id == piece.id,
                                   CostumeBasis.status == "active").order_by(CostumeBasis.id.desc())
    )
    snapshot = {
        "slot_code": slot.code,
        "shot_at": now(db).isoformat(),
        "scheduled_actor_id": slot.actor_id,
        "effective_actor_id": actor.id,
        "effective_actor_code": actor.code,
        "replacement_id": replacement.id if replacement else None,
        "piece_id": piece.id, "piece_code": piece.code, "piece_status": piece.status,
        "piece_current_measurements": piece.current_measurements,
        "fit_scope": piece.fit_scope,
        "basis_id": basis.id if basis else None,
        "basis_status": basis.status if basis else None,
        "approval_id": basis.approval_id if basis else None,
        "fitting_id": basis.fitting_id if basis else None,
        "order_id": basis.order_id if basis else None,
        "recipe_complete": bool((basis.recipe_snapshot or {}).get("complete")) if basis else False,
        "linked_order_id": slot.linked_order_id,
        "evaluation_blockers": [b["code"] for b in ev["blockers"]],
    }
    shoot = WardrobeShoot(
        slot_id=slot.id, operator_id=user.id, started_at=now(db),
        ended_at=now(db), note=note or f"助理拍摄准备页登记开拍：{slot.label}",
        state_snapshot=snapshot,
    )
    db.add(shoot)
    db.flush()
    slot.shoot_record_id = shoot.id
    slot.status = "shot"
    slot.shot_at = now(db)
    slot.snapshot = snapshot
    log_event(db, "wardrobe_shoot",
              f"{user.display_name} 登记 {slot.code} 实际拍摄（生效演员 {actor.code}，衣件 {piece.code}）",
              actor_id=user.id, payload={"slot_id": slot.id, "shoot_id": shoot.id, "snapshot": snapshot})
    db.flush()
    return {"shoot": shoot, "evaluation": ev}


def reschedule_slot(db: Session, slot: WardrobeSlot, start_at: datetime, end_at: datetime,
                    user: User, reason: str = "") -> WardrobeSlot:
    if end_at <= start_at:
        raise WardrobeError(422, "改排结束时间必须晚于开始时间")
    old = (slot.start_at.isoformat(), slot.end_at.isoformat())
    slot.start_at = start_at
    slot.end_at = end_at
    if slot.status == "blocked":
        slot.status = "planned"
    log_event(db, "wardrobe_reschedule",
              f"{user.display_name} 改排槽位 {slot.code}：{old[0]}~{old[1]} → {start_at:%H:%M}~{end_at:%H:%M}"
              + (f"；原因：{reason}" if reason else ""),
              actor_id=user.id, payload={"slot_id": slot.id})
    add_notice(db, kind="conflict", audience="ad", piece_id=slot.piece_id, slot_ids=[slot.id],
               title=f"槽位 {slot.code} 已申请改排以避开同件冲突",
               content=f"新时段 {start_at:%Y-%m-%d %H:%M}–{end_at:%H:%M}；原因：{reason or '导演要求同时机位拍摄，共用同件冲突，改为错峰'}。")
    db.flush()
    return slot


def assign_slot_piece(db: Session, slot: WardrobeSlot, piece_id: int, user: User,
                     actor_id: int | None = None) -> WardrobeSlot:
    piece = db.get(CostumePiece, piece_id)
    if piece is None:
        raise WardrobeError(404, "衣件不存在")
    slot.piece_id = piece_id
    if actor_id is not None:
        if db.get(WardrobeActor, actor_id) is None:
            raise WardrobeError(404, "演员不存在")
        slot.actor_id = actor_id
    if slot.status == "blocked":
        slot.status = "planned"
    log_event(db, "wardrobe_assign",
              f"{user.display_name} 调整槽位 {slot.code} 分配 → 衣件 {piece.code}"
              + (f"，演员 #{actor_id}" if actor_id else ""),
              actor_id=user.id, payload={"slot_id": slot.id, "piece_id": piece_id})
    db.flush()
    return slot


# ============================ 聚合状态 / 一致性检查 ============================

def list_conflicts(db: Session) -> list[dict]:
    slots = list(db.scalars(select(WardrobeSlot).order_by(WardrobeSlot.start_at, WardrobeSlot.id)).all())
    groups: list[dict] = []
    seen: set[int] = set()
    for s in slots:
        if s.id in seen or s.status == "cancelled":
            continue
        overlaps = overlapping_slots(db, s)
        if not overlaps:
            continue
        members = [s] + overlaps
        for m in members:
            seen.add(m.id)
        piece = db.get(CostumePiece, s.piece_id)
        groups.append({
            "piece_id": s.piece_id, "piece_code": piece.code if piece else None,
            "kind": "same_piece_overlap",
            "slots": [{"id": m.id, "code": m.code, "label": m.label, "status": m.status,
                       "actor_code": db.get(WardrobeActor, m.actor_id).code,
                       "start_at": m.start_at.isoformat(), "end_at": m.end_at.isoformat(),
                       "camera": m.camera} for m in members],
            "message": f"衣件 {piece.code} 存在时间重叠的槽位：{[m.code for m in members]}；"
                       "共用机制下不能对同件同时承诺两场，须补制衣件或申请改排。",
        })
    return groups


def consistency_check(db: Session) -> dict:
    """核对“当前衣件 / 实际改制 / 连续性检查”是否指向同一状态。"""
    issues: list[str] = []
    pieces = list(db.scalars(select(CostumePiece)).all())
    for p in pieces:
        open_repair = db.scalar(select(DamageReport).where(
            DamageReport.piece_id == p.id, DamageReport.status != "resolved"))
        if p.status == "repair" and open_repair is None:
            issues.append(f"衣件 {p.code} 状态为返修中但无未闭环损坏报告")
        if p.status != "repair" and open_repair is not None:
            issues.append(f"衣件 {p.code} 有未闭环损坏报告但状态为 {p.status}")
        done_cut = db.scalar(select(AlterationOrder).where(
            AlterationOrder.piece_id == p.id, AlterationOrder.order_type == "cut",
            AlterationOrder.status == "done"))
        if done_cut and p.status != "cut":
            issues.append(f"衣件 {p.code} 已有完成的剪裁工单但状态不是 cut")
    for b in db.scalars(select(CostumeBasis).where(CostumeBasis.status == "active")).all():
        o = db.get(AlterationOrder, b.order_id) if b.order_id else None
        if o is None or o.status != "done":
            issues.append(f"依据 #{b.id}（演员#{b.actor_id}×衣件#{b.piece_id}）指向未完成工单")
        if b.approval_id and db.get(CostumeApproval, b.approval_id) is None:
            issues.append(f"依据 #{b.id} 指向缺失的导演签定 #{b.approval_id}")
    slot_evals = []
    for s in db.scalars(select(WardrobeSlot).order_by(WardrobeSlot.seq, WardrobeSlot.id)).all():
        ev = evaluate_slot(db, s)
        slot_evals.append({"slot_code": s.code, "status": s.status, "can_prepare": ev["can_prepare"],
                           "blockers": [b["code"] for b in ev["blockers"]]})
        if s.status == "shot":
            snap = s.snapshot or {}
            if snap.get("piece_code") != db.get(CostumePiece, s.piece_id).code:
                issues.append(f"已拍槽位 {s.code} 快照衣件与当前分配不一致（历史快照应保留当时状态）")
    return {"ok": len(issues) == 0, "issues": issues, "slot_evaluations": slot_evals}


def work_summary(db: Session) -> dict:
    orders = list(db.scalars(select(AlterationOrder).where(AlterationOrder.status == "done")).all())
    by_type: dict[str, int] = {}
    actual_total = 0
    for o in orders:
        mins = o.work_minutes_actual or o.work_minutes_planned
        by_type[o.order_type] = by_type.get(o.order_type, 0) + mins
        actual_total += mins
    return {
        "done_order_count": len(orders),
        "actual_work_minutes_total": actual_total,
        "minutes_by_type": by_type,
        "rotation_switch_count": by_type.get("switch", 0) and sum(
            1 for o in orders if o.order_type == "switch"),
    }


def wardrobe_state(db: Session, rounds: int = EXTENDED_ROUNDS) -> dict:
    clock = get_clock(db)
    styles = list(db.scalars(select(CostumeStyle).order_by(CostumeStyle.id)).all())
    actors = list(db.scalars(select(WardrobeActor).order_by(WardrobeActor.code)).all())
    pieces = list(db.scalars(select(CostumePiece).order_by(CostumePiece.id)).all())
    appts = list(db.scalars(select(FittingAppointment).order_by(FittingAppointment.id)).all())
    orders = list(db.scalars(select(AlterationOrder).order_by(AlterationOrder.id)).all())
    approvals = list(db.scalars(select(CostumeApproval).order_by(CostumeApproval.id)).all())
    bases = list(db.scalars(select(CostumeBasis).order_by(CostumeBasis.id)).all())
    slots = list(db.scalars(select(WardrobeSlot).order_by(WardrobeSlot.start_at, WardrobeSlot.id)).all())
    shoots = list(db.scalars(select(WardrobeShoot).order_by(WardrobeShoot.id)).all())
    notices = list(db.scalars(select(WardrobeNotice).order_by(WardrobeNotice.id.desc())).all())
    reps = list(db.scalars(select(ActorReplacement).order_by(ActorReplacement.id.desc())).all())
    damages = list(db.scalars(select(DamageReport).order_by(DamageReport.id.desc())).all())
    photos = list(db.scalars(select(WardrobePhoto).order_by(WardrobePhoto.id.desc())).all())

    return {
        "clock": {"current_at": clock.current_at.isoformat(),
                  "label": clock.current_at.strftime("%Y-%m-%d %H:%M:%S")},
        "adopted_mechanism": "shared_reversible",
        "mechanism_title": "共用可逆衣件机制（系统唯一落地的制作与分配机制）",
        "mechanism_rules": [
            "服装师登记演员本题虚构尺寸、款式允许区间、实际衣件号与可逆调节结构，并明确批准两人均适用。",
            "演员按指定衣件完成试装，形成贴合、活动范围、外观照片与需改部位；导演确认镜头外观后才成为当前场次依据。",
            "改制逐项区分夹扣等可逆调整与剪裁等不可逆改变；保存改前实测、实施记录与改后复验；提交工单≠已改好。",
            "共用衣件按演员保存调整配方；每次换人实际调节全部配方项并改后复验、导演重核画面，才允许下一槽位准备。",
            "同一衣件时间重叠不得承诺两场；A/B 同时不同机位必须补制第二套或申请改排。",
            "剪裁等不可逆变化后撤回不适用演员的当前依据并通知未拍镜头；已拍照片与过去合身事实作为历史保留。",
        ],
        "styles": [
            {"id": s.id, "code": s.code, "name": s.name, "description": s.description,
             "dimension_labels": s.dimension_labels or {},
             "baseline_measurements": s.baseline_measurements or {}, "note": s.note}
            for s in styles
        ],
        "actors": [actor_out(db, a) for a in actors],
        "pieces": [piece_out(db, p) for p in pieces],
        "photos": [photo_out(p, db) for p in photos[:120]],
        "appointments": [appointment_out(db, a) for a in appts],
        "orders": [order_out(db, o) for o in orders],
        "approvals": [approval_out(db, a) for a in approvals],
        "bases": [basis_out(db, b) for b in bases],
        "slots": [
            {**_slot_base(db, s), "evaluation": evaluate_slot(db, s)}
            for s in slots
        ],
        "shoots": [shoot_out(db, s) for s in shoots],
        "notices": [notice_out(n) for n in notices],
        "replacements": [replacement_out(db, r) for r in reps],
        "damage_reports": [damage_out(db, d) for d in damages],
        "conflicts": list_conflicts(db),
        "calculator": rotation_comparison(rounds),
        "work_summary": work_summary(db),
        "consistency": consistency_check(db),
    }


def _slot_base(db: Session, s: WardrobeSlot) -> dict:
    actor = db.get(WardrobeActor, s.actor_id)
    piece = db.get(CostumePiece, s.piece_id)
    shoot = db.get(WardrobeShoot, s.shoot_record_id) if s.shoot_record_id else None
    return {
        "id": s.id, "code": s.code, "group": s.group, "seq": s.seq, "label": s.label,
        "actor_id": s.actor_id, "actor_code": actor.code if actor else None,
        "actor_name": actor.name if actor else None,
        "piece_id": s.piece_id, "piece_code": piece.code if piece else None,
        "camera": s.camera,
        "start_at": s.start_at.isoformat(), "end_at": s.end_at.isoformat(),
        "status": s.status, "prep_note": s.prep_note,
        "prepared_at": s.prepared_at.isoformat() if s.prepared_at else None,
        "shot_at": s.shot_at.isoformat() if s.shot_at else None,
        "shoot_record_id": s.shoot_record_id, "linked_order_id": s.linked_order_id,
        "snapshot": s.snapshot or {},
        "shoot": shoot_out(db, shoot) if shoot else None,
    }
