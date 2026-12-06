"""服装试装与改制专项 API。

四个交付视图共用本路由：
- 演员（actor_a/b/c 或服装师/助理代录）：试装预约与意见；
- 服装师 wardrobe：尺寸/区间/衣件/结构登记、试装记录、改制工单生命周期与复验；
- 导演 director：镜头外观签定；
- 导演助理 ad：推进时钟、拍摄准备页求值/准备/开拍、冲突处置（补制/改排）、换角与通知。
所有写操作走 app.wardrobe 领域引擎，路由只做鉴权、参数解析与提交。
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import wardrobe as wd
from ..db import get_db
from ..deps import current_user, require_roles
from ..models import (
    CostumePiece,
    CostumeStyle,
    FittingAppointment,
    User,
    WardrobeActor,
    WardrobeNotice,
    WardrobeSlot,
)
from ..wardrobe_demo import run_wardrobe_demo

router = APIRouter(prefix="/api/wardrobe", tags=["wardrobe"])

WRITER_ROLES = ("wardrobe", "ad")
PREP_ROLES = ("ad", "wardrobe", "script")
SHOOT_ROLES = ("ad", "script")


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, f"时间格式非法：{value}（需 ISO 格式）")


def _raise(e: wd.WardrobeError) -> None:
    # WardrobeError 本身是 HTTPException 子类；路由统一回滚后原样抛出（detail 可为评估字典）
    raise e


# ============================ 聚合状态 / 计算器 ============================

@router.get("/state")
def wardrobe_state(rounds: int = 6, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return wd.wardrobe_state(db, rounds=rounds)


@router.get("/calculator")
def calculator(rounds: int = 6, _: User = Depends(current_user)):
    return wd.rotation_comparison(rounds)


@router.get("/notices")
def list_notices(db: Session = Depends(get_db), _: User = Depends(current_user)):
    rows = list(db.scalars(select(WardrobeNotice).order_by(WardrobeNotice.id.desc())).all())
    return [wd.notice_out(n) for n in rows]


@router.post("/notices/{notice_id}/read")
def read_notice(notice_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    n = db.get(WardrobeNotice, notice_id)
    if not n:
        raise HTTPException(404, "通知不存在")
    n.is_read = True
    db.commit()
    return wd.notice_out(n)


# ============================ 推进时钟 ============================

class ClockAdvanceIn(BaseModel):
    minutes: int = Field(ge=0, le=600)


@router.post("/clock/advance")
def advance_clock(body: ClockAdvanceIn, db: Session = Depends(get_db),
                  user: User = Depends(require_roles("ad", "wardrobe"))):
    try:
        at = wd.advance_clock(db, body.minutes, user)
        db.commit()
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {"current_at": at.isoformat(), "label": at.strftime("%Y-%m-%d %H:%M:%S")}


# ============================ 演员 / 款式 / 衣件 / 结构 ============================

class ActorIn(BaseModel):
    code: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=64)
    role_label: str = "演员"
    character_label: str = ""
    measurements: dict = Field(default_factory=dict)
    measurement_note: str = ""


class ActorPatch(BaseModel):
    name: str | None = None
    role_label: str | None = None
    character_label: str | None = None
    measurements: dict | None = None
    status: str | None = None
    measurement_note: str | None = None


@router.post("/actors")
def create_actor(body: ActorIn, db: Session = Depends(get_db),
                 user: User = Depends(require_roles(*WRITER_ROLES))):
    if db.scalar(select(WardrobeActor).where(WardrobeActor.code == body.code.upper())):
        raise HTTPException(409, f"演员编号 {body.code} 已存在")
    a = WardrobeActor(
        code=body.code.upper(), name=body.name, role_label=body.role_label,
        character_label=body.character_label, measurements=body.measurements,
        measurement_note=body.measurement_note or (
            "本题虚构尺寸，仅用于服装调节核对，不代表真实人体数据，不推断健康标准。"),
        registered_by=user.id, measured_at=wd.now(db),
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return wd.actor_out(db, a)


@router.patch("/actors/{actor_id}")
def patch_actor(actor_id: int, body: ActorPatch, db: Session = Depends(get_db),
                user: User = Depends(require_roles(*WRITER_ROLES))):
    a = db.get(WardrobeActor, actor_id)
    if not a:
        raise HTTPException(404, "演员不存在")
    data = body.model_dump(exclude_none=True)
    if "measurements" in data:
        a.measurements = data.pop("measurements")
        a.measured_at = wd.now(db)
    for k, v in data.items():
        setattr(a, k, v)
    db.commit()
    db.refresh(a)
    return wd.actor_out(db, a)


class StyleIn(BaseModel):
    code: str
    name: str
    description: str = ""
    dimension_labels: dict = Field(default_factory=dict)
    baseline_measurements: dict = Field(default_factory=dict)
    note: str = ""


@router.post("/styles")
def create_style(body: StyleIn, db: Session = Depends(get_db),
                 _: User = Depends(require_roles(*WRITER_ROLES))):
    if db.scalar(select(CostumeStyle).where(CostumeStyle.code == body.code)):
        raise HTTPException(409, f"款式编号 {body.code} 已存在")
    s = CostumeStyle(**body.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return {"id": s.id, "code": s.code, "name": s.name}


class PieceIn(BaseModel):
    code: str
    name: str
    style_id: int | None = None
    origin: str = "raw_blank"
    note: str = ""
    reference_image: str | None = None
    baseline_measurements: dict | None = None


@router.post("/pieces")
def create_piece(body: PieceIn, db: Session = Depends(get_db),
                 _: User = Depends(require_roles(*WRITER_ROLES))):
    if db.scalar(select(CostumePiece).where(CostumePiece.code == body.code)):
        raise HTTPException(409, f"衣件号 {body.code} 已存在")
    style = db.get(CostumeStyle, body.style_id) if body.style_id else db.scalar(
        select(CostumeStyle).order_by(CostumeStyle.id))
    if not style:
        raise HTTPException(404, "尚无款式，请先登记款式")
    baseline = body.baseline_measurements or style.baseline_measurements or {}
    p = CostumePiece(
        code=body.code, name=body.name, style_id=style.id, origin=body.origin,
        status="raw", current_measurements=dict(baseline),
        fit_scope={"actor_codes": [], "note": "新登记原坯，尚未试装改制"},
        note=body.note, reference_image=body.reference_image,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return wd.piece_out(db, p)


class StructureIn(BaseModel):
    code: str
    name: str
    dimension: str
    min_delta: float = 0.0
    max_delta: float = 0.0
    kind: str = "reversible"
    description: str = ""


@router.post("/pieces/{piece_id}/structures")
def add_structure(piece_id: int, body: StructureIn, db: Session = Depends(get_db),
                  _: User = Depends(require_roles(*WRITER_ROLES))):
    p = db.get(CostumePiece, piece_id)
    if not p:
        raise HTTPException(404, "衣件不存在")
    seq = len(p.structures) + 1
    s = CostumeStructure(piece_id=p.id, seq=seq, **body.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return wd.structure_out(s)


class SharedApprovalIn(BaseModel):
    actor_codes: list[str] = Field(min_length=1)
    note: str = ""


@router.post("/pieces/{piece_id}/shared-approval")
def shared_approval(piece_id: int, body: SharedApprovalIn, db: Session = Depends(get_db),
                    user: User = Depends(require_roles(*WRITER_ROLES))):
    p = db.get(CostumePiece, piece_id)
    if not p:
        raise HTTPException(404, "衣件不存在")
    try:
        wd.approve_shared(db, p, body.actor_codes, user, body.note)
        db.commit()
        db.refresh(p)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return wd.piece_out(db, p)


class PhotoIn(BaseModel):
    url: str
    kind: str  # before/onbody/after/frame/damage/detail/reference
    caption: str = ""
    actor_id: int | None = None
    piece_id: int | None = None
    order_id: int | None = None
    fitting_id: int | None = None
    slot_id: int | None = None


@router.post("/photos")
def register_photo(body: PhotoIn, db: Session = Depends(get_db),
                   user: User = Depends(require_roles(*WRITER_ROLES, "director", "actor"))):
    try:
        p = wd.register_photo(
            db, url=body.url, kind=body.kind, caption=body.caption,
            actor_id=body.actor_id, piece_id=body.piece_id, order_id=body.order_id,
            fitting_id=body.fitting_id, slot_id=body.slot_id, user_id=user.id,
        )
        db.commit()
        db.refresh(p)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return wd.photo_out(p, db)


# ============================ 试装预约与意见 ============================

class AppointmentIn(BaseModel):
    actor_id: int
    piece_id: int
    scheduled_at: str | None = None
    note: str = ""


@router.post("/appointments")
def create_appointment(body: AppointmentIn, db: Session = Depends(get_db),
                       user: User = Depends(current_user)):
    # 服装师/助理可代任意演员预约；演员账号只能为自己关联的虚构演员档案预约
    actor = db.get(WardrobeActor, body.actor_id)
    piece = db.get(CostumePiece, body.piece_id)
    if not piece:
        raise HTTPException(404, "衣件不存在")
    if user.role == "actor":
        own = db.scalar(select(WardrobeActor).where(WardrobeActor.user_id == user.id))
        if own is None:
            raise HTTPException(403, "当前演员账号未关联服装演员档案")
        actor = own
    elif user.role not in WRITER_ROLES:
        raise HTTPException(403, "只有服装师/导演助理或演员本人可以登记试装预约")
    if not actor:
        raise HTTPException(404, "演员不存在")
    appt = wd.create_appointment(db, actor, piece, user,
                                  scheduled_at=_dt(body.scheduled_at), note=body.note)
    db.commit()
    db.refresh(appt)
    return wd.appointment_out(db, appt)


class OpinionIn(BaseModel):
    opinion: str = Field(min_length=1)


@router.post("/appointments/{appt_id}/opinion")
def actor_opinion(appt_id: int, body: OpinionIn, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    appt = db.get(FittingAppointment, appt_id)
    if not appt:
        raise HTTPException(404, "试装预约不存在")
    actor = db.get(WardrobeActor, appt.actor_id)
    is_actor_self = user.role == "actor" and actor is not None and actor.user_id == user.id
    if user.role not in WRITER_ROLES and not is_actor_self:
        raise HTTPException(403, "只有预约演员本人或服装师/导演助理可以提交试装意见")
    try:
        wd.submit_actor_opinion(db, appt, user, body.opinion)
        db.commit()
        db.refresh(appt)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return wd.appointment_out(db, appt)


class FittingPhotoIn(BaseModel):
    url: str
    kind: str = "onbody"
    caption: str = ""


class FittingIn(BaseModel):
    fit_level: str = "adjust"  # good / adjust / poor
    fit_points: list[dict] = Field(default_factory=list)
    range_of_motion: list[dict] = Field(default_factory=list)
    needed_changes: list[dict] = Field(default_factory=list)
    conclusion: str = ""
    photos: list[FittingPhotoIn] = Field(default_factory=list)


@router.post("/appointments/{appt_id}/fitting")
def record_fitting(appt_id: int, body: FittingIn, db: Session = Depends(get_db),
                   user: User = Depends(require_roles(*WRITER_ROLES))):
    appt = db.get(FittingAppointment, appt_id)
    if not appt:
        raise HTTPException(404, "试装预约不存在")
    try:
        rec = wd.record_fitting(db, appt, user, body.model_dump())
        db.commit()
        db.refresh(rec)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return wd.fitting_out(db, rec)


# ============================ 改制工单 ============================

class OrderItemIn(BaseModel):
    code: str
    part: str = ""
    change_kind: str = "reversible"  # reversible / irreversible
    structure_id: int | None = None
    dimension: str = ""
    description: str = ""
    target_delta: float | None = None
    minutes: int = 0


class PhotoRefIn(BaseModel):
    url: str
    caption: str = ""


class OrderIn(BaseModel):
    piece_id: int
    actor_id: int
    order_type: str  # initial / switch / alter / cut / repair / produce
    title: str
    reason: str = ""
    items: list[OrderItemIn]
    before_measurements: dict = Field(default_factory=dict)
    before_photos: list[PhotoRefIn] = Field(default_factory=list)
    planned_minutes: int = 0
    slot_id: int | None = None
    damage_report_id: int | None = None
    irreversible_effect: dict = Field(default_factory=dict)


@router.post("/orders")
def create_order(body: OrderIn, db: Session = Depends(get_db),
                 user: User = Depends(require_roles(*WRITER_ROLES))):
    piece = db.get(CostumePiece, body.piece_id)
    actor = db.get(WardrobeActor, body.actor_id)
    if not piece or not actor:
        raise HTTPException(404, "衣件或演员不存在")
    try:
        order = wd.create_order(
            db, piece=piece, actor=actor, order_type=body.order_type, title=body.title,
            reason=body.reason, items=[i.model_dump() for i in body.items],
            before_measurements=body.before_measurements,
            before_photos=[p.model_dump() for p in body.before_photos],
            planned_minutes=body.planned_minutes, user=user,
            slot_id=body.slot_id, damage_report_id=body.damage_report_id,
        )
        if body.irreversible_effect:
            order.irreversible_effect = body.irreversible_effect
        db.commit()
        db.refresh(order)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return wd.order_out(db, order)


class StartIn(BaseModel):
    at: str | None = None


@router.post("/orders/{order_id}/start")
def start_order(order_id: int, body: StartIn, db: Session = Depends(get_db),
                user: User = Depends(require_roles(*WRITER_ROLES))):
    from ..models import AlterationOrder

    order = db.get(AlterationOrder, order_id)
    if not order:
        raise HTTPException(404, "改制工单不存在")
    try:
        wd.start_order(db, order, user, at=_dt(body.at))
        db.commit()
        db.refresh(order)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return wd.order_out(db, order)


class ItemExecuteIn(BaseModel):
    actual_delta: float | None = None
    note: str = ""
    photo_url: str | None = None


@router.post("/orders/{order_id}/items/{item_id}/execute")
def execute_item(order_id: int, item_id: int, body: ItemExecuteIn,
                 db: Session = Depends(get_db),
                 user: User = Depends(require_roles(*WRITER_ROLES))):
    from ..models import AlterationItem, AlterationOrder

    order = db.get(AlterationOrder, order_id)
    item = db.get(AlterationItem, item_id)
    if not order or not item or item.order_id != order_id:
        raise HTTPException(404, "工单或改制项不存在")
    try:
        wd.execute_item(db, item, user, actual_delta=body.actual_delta,
                        note=body.note, photo_url=body.photo_url)
        db.commit()
        db.refresh(item)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return wd.item_out(item)


class VerifyIn(BaseModel):
    after_measurements: dict = Field(default_factory=dict)
    after_photos: list[PhotoRefIn] = Field(default_factory=list)
    after_photo_ids: list[int] = Field(default_factory=list)
    note: str = ""
    passed: bool = True


@router.post("/orders/{order_id}/verify")
def verify_order(order_id: int, body: VerifyIn, db: Session = Depends(get_db),
                 user: User = Depends(require_roles(*WRITER_ROLES))):
    from ..models import AlterationOrder

    order = db.get(AlterationOrder, order_id)
    if not order:
        raise HTTPException(404, "改制工单不存在")
    try:
        result = wd.verify_order(
            db, order, user, after_measurements=body.after_measurements,
            after_photos=[p.model_dump() for p in body.after_photos],
            after_photo_ids=body.after_photo_ids, note=body.note, passed=body.passed)
        db.commit()
        db.refresh(order)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {"order": wd.order_out(db, order),
            "withdrawal": result.get("withdrawal")}


class DamageIn(BaseModel):
    piece_id: int
    description: str = Field(min_length=2)
    photos: list[PhotoRefIn] = Field(default_factory=list)
    severity: str = "minor"
    slot_id: int | None = None


@router.post("/damage-reports")
def create_damage(body: DamageIn, db: Session = Depends(get_db),
                  user: User = Depends(require_roles(*WRITER_ROLES, "script"))):
    piece = db.get(CostumePiece, body.piece_id)
    if not piece:
        raise HTTPException(404, "衣件不存在")
    try:
        result = wd.record_damage(
            db, user, piece=piece, description=body.description,
            photos=[p.model_dump() for p in body.photos],
            severity=body.severity, slot_id=body.slot_id)
        db.commit()
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {"damage": wd.damage_out(db, result["damage"]),
            "order": wd.order_out(db, result["order"])}


# ============================ 导演外观签定 ============================

class ApprovalIn(BaseModel):
    actor_id: int
    piece_id: int
    result: str = "approved"  # approved / rejected
    note: str = ""
    photo: PhotoRefIn | None = None
    photo_id: int | None = None
    slot_id: int | None = None


@router.post("/approvals")
def create_approval(body: ApprovalIn, db: Session = Depends(get_db),
                   director: User = Depends(require_roles("director"))):
    actor = db.get(WardrobeActor, body.actor_id)
    piece = db.get(CostumePiece, body.piece_id)
    if not actor or not piece:
        raise HTTPException(404, "演员或衣件不存在")
    try:
        result = wd.create_approval(
            db, director, actor=actor, piece=piece, result=body.result, note=body.note,
            photo=body.photo.model_dump() if body.photo else None,
            photo_id=body.photo_id, slot_id=body.slot_id)
        db.commit()
        ap = result["approval"]
        basis = result["basis"]
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {"approval": wd.approval_out(db, ap),
            "basis": wd.basis_out(db, basis) if basis else None}


# ============================ 拍摄槽位 / 助理准备页 ============================

class SlotIn(BaseModel):
    code: str
    group: str = "extra"
    seq: int = 0
    label: str = ""
    actor_id: int
    piece_id: int
    camera: str = "CAM-1"
    start_at: str
    end_at: str


@router.post("/slots")
def create_slot(body: SlotIn, db: Session = Depends(get_db),
                _: User = Depends(require_roles("ad"))):
    if db.scalar(select(WardrobeSlot).where(WardrobeSlot.code == body.code)):
        raise HTTPException(409, f"槽位编号 {body.code} 已存在")
    start, end = _dt(body.start_at), _dt(body.end_at)
    if not start or not end or end <= start:
        raise HTTPException(422, "槽位时间非法：需要 ISO 起止且结束晚于开始")
    if not db.get(WardrobeActor, body.actor_id) or not db.get(CostumePiece, body.piece_id):
        raise HTTPException(404, "演员或衣件不存在")
    slot = WardrobeSlot(**body.model_dump(exclude={"start_at", "end_at"}),
                        start_at=start, end_at=end, status="planned")
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return {**wd._slot_base(db, slot), "evaluation": wd.evaluate_slot(db, slot)}


class SlotAssignIn(BaseModel):
    piece_id: int | None = None
    actor_id: int | None = None


@router.patch("/slots/{slot_id}/assign")
def assign_slot(slot_id: int, body: SlotAssignIn, db: Session = Depends(get_db),
                user: User = Depends(require_roles("ad", "wardrobe"))):
    slot = db.get(WardrobeSlot, slot_id)
    if not slot:
        raise HTTPException(404, "槽位不存在")
    try:
        wd.assign_slot_piece(db, slot, body.piece_id or slot.piece_id, user,
                             actor_id=body.actor_id)
        db.commit()
        db.refresh(slot)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {**wd._slot_base(db, slot), "evaluation": wd.evaluate_slot(db, slot)}


@router.get("/slots/{slot_id}/evaluation")
def slot_evaluation(slot_id: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    slot = db.get(WardrobeSlot, slot_id)
    if not slot:
        raise HTTPException(404, "槽位不存在")
    return wd.evaluate_slot(db, slot)


@router.post("/slots/{slot_id}/prepare")
def prepare_slot(slot_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_roles(*PREP_ROLES))):
    slot = db.get(WardrobeSlot, slot_id)
    if not slot:
        raise HTTPException(404, "槽位不存在")
    try:
        ev = wd.prepare_slot(db, slot, user)
        db.commit()
        db.refresh(slot)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {"slot": wd._slot_base(db, slot), "evaluation": ev}


class ShootIn(BaseModel):
    note: str = ""


@router.post("/slots/{slot_id}/shoot")
def shoot_slot(slot_id: int, body: ShootIn, db: Session = Depends(get_db),
                user: User = Depends(require_roles(*SHOOT_ROLES))):
    slot = db.get(WardrobeSlot, slot_id)
    if not slot:
        raise HTTPException(404, "槽位不存在")
    try:
        result = wd.shoot_slot(db, slot, user, body.note)
        db.commit()
        db.refresh(slot)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {"slot": wd._slot_base(db, slot),
            "shoot": wd.shoot_out(db, result["shoot"]),
            "evaluation": result["evaluation"]}


class RescheduleIn(BaseModel):
    start_at: str
    end_at: str
    reason: str = ""


@router.post("/slots/{slot_id}/reschedule")
def reschedule_slot(slot_id: int, body: RescheduleIn, db: Session = Depends(get_db),
                    user: User = Depends(require_roles("ad"))):
    slot = db.get(WardrobeSlot, slot_id)
    if not slot:
        raise HTTPException(404, "槽位不存在")
    try:
        wd.reschedule_slot(db, slot, _dt(body.start_at), _dt(body.end_at), user, body.reason)
        db.commit()
        db.refresh(slot)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {**wd._slot_base(db, slot), "evaluation": wd.evaluate_slot(db, slot)}


class ProduceResolveIn(BaseModel):
    piece_id: int  # 补制/改派的衣件号（如 G-FY-02）


@router.post("/slots/{slot_id}/resolve-produce")
def resolve_produce(slot_id: int, body: ProduceResolveIn, db: Session = Depends(get_db),
                     user: User = Depends(require_roles("ad", "wardrobe"))):
    """冲突处置①：把槽位改派到补制好的第二件衣件（补制工单/试装/签定另行办理）。"""
    slot = db.get(WardrobeSlot, slot_id)
    if not slot:
        raise HTTPException(404, "槽位不存在")
    try:
        wd.assign_slot_piece(db, slot, body.piece_id, user)
        db.commit()
        db.refresh(slot)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return {**wd._slot_base(db, slot), "evaluation": wd.evaluate_slot(db, slot)}


# ============================ 演员临时更换 ============================

class ReplacementIn(BaseModel):
    old_actor_id: int
    new_actor_id: int
    reason: str = Field(min_length=2)


@router.post("/replacements")
def create_replacement(body: ReplacementIn, db: Session = Depends(get_db),
                       user: User = Depends(require_roles("ad"))):
    old = db.get(WardrobeActor, body.old_actor_id)
    new = db.get(WardrobeActor, body.new_actor_id)
    if not old or not new:
        raise HTTPException(404, "演员不存在")
    try:
        rep = wd.create_replacement(db, old_actor=old, new_actor=new,
                                     reason=body.reason, user=user)
        db.commit()
        db.refresh(rep)
    except wd.WardrobeError as e:
        db.rollback()
        raise e
    return wd.replacement_out(db, rep)


# ============================ 服装专项一键演示 ============================

@router.post("/demo/run")
def wardrobe_demo_run(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return run_wardrobe_demo(db)
