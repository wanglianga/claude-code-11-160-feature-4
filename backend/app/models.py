"""片场连续性系统的数据模型。

设计要点：
- 剧情场次(Scene)按 story_order 表达故事先后；拍摄日(ShootDay)的 date 与故事顺序无关。
- 场次下可有多个剧情状态(StoryState，如伤前/伤后)；连续性要求(Requirement)绑定具体状态。
- 镜头(Shot)明确属于某个场次 + 某个剧情状态；条次(Take)由每次开/停机独立产生，只追加不改写。
- 确认(Confirmation)属于某个拍摄日（今天的实际布置），不跨日沿用；变化登记(SetupChange)
  驱动确认失效与传播；例外(ContinuityException)精确到 镜头×要求。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now()


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64))
    # ad=导演助理 director=导演 script=场记 wardrobe=服装造型 props=道具
    role: Mapped[str] = mapped_column(String(32), index=True)
    dept: Mapped[str | None] = mapped_column(String(32), nullable=True)
    password_salt: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(128))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    tokens: Mapped[list["AuthToken"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class AuthToken(Base):
    __tablename__ = "auth_tokens"

    token: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)

    user: Mapped[User] = relationship(back_populates="tokens")


class Character(Base):
    __tablename__ = "characters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    profile: Mapped[str] = mapped_column(Text, default="")


class Scene(Base):
    """剧情场次：story_order 决定故事先后，与拍摄日期无关。"""

    __tablename__ = "scenes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)  # S01
    title: Mapped[str] = mapped_column(String(128))
    story_order: Mapped[int] = mapped_column(Integer, unique=True)
    location: Mapped[str] = mapped_column(String(128), default="")
    time_label: Mapped[str] = mapped_column(String(64), default="")  # 夜 / 次日清晨
    synopsis: Mapped[str] = mapped_column(Text, default="")
    script_text: Mapped[str] = mapped_column(Text, default="")  # 虚构剧本本场正文
    reference_image: Mapped[str | None] = mapped_column(String(255), nullable=True)

    states: Mapped[list["StoryState"]] = relationship(
        back_populates="scene", cascade="all, delete-orphan", order_by="StoryState.story_order"
    )
    requirements: Mapped[list["ContinuityRequirement"]] = relationship(
        back_populates="scene", cascade="all, delete-orphan"
    )
    shots: Mapped[list["Shot"]] = relationship(back_populates="scene")


class StoryState(Base):
    """场次内的剧情状态版本，例如 伤前 / 伤后；同一场次两种状态都要能建立和拍摄。"""

    __tablename__ = "story_states"
    __table_args__ = (UniqueConstraint("scene_id", "code", name="uq_state_scene_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scene_id: Mapped[int] = mapped_column(ForeignKey("scenes.id"), index=True)
    code: Mapped[str] = mapped_column(String(32))  # PRE / POST / MAIN
    label: Mapped[str] = mapped_column(String(64))  # 伤前 / 伤后 / 基准
    story_order: Mapped[int] = mapped_column(Integer, default=1)
    description: Mapped[str] = mapped_column(Text, default="")

    scene: Mapped[Scene] = relationship(back_populates="states")


class Asset(Base):
    """可被登记变化、可跨场共用的现场实物/造型载体（道具、服装、角色造型状态）。"""

    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(16))  # prop / costume / character
    owner_dept: Mapped[str] = mapped_column(String(32))  # props / wardrobe
    shared: Mapped[bool] = mapped_column(Boolean, default=False)  # 同一道具跨场共用
    description: Mapped[str] = mapped_column(Text, default="")
    reference_image: Mapped[str | None] = mapped_column(String(255), nullable=True)


class ContinuityRequirement(Base):
    """连续性要求：按 场次 × 剧情状态 列出角色/衣装/道具/动作关系。"""

    __tablename__ = "continuity_requirements"
    __table_args__ = (
        UniqueConstraint("scene_id", "state_id", "code", name="uq_req_scene_state_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scene_id: Mapped[int] = mapped_column(ForeignKey("scenes.id"), index=True)
    state_id: Mapped[int] = mapped_column(ForeignKey("story_states.id"), index=True)
    code: Mapped[str] = mapped_column(String(32))  # R01 ...
    category: Mapped[str] = mapped_column(String(16))  # character / costume / prop / action
    title: Mapped[str] = mapped_column(String(200))  # 短标题
    detail: Mapped[str] = mapped_column(Text, default="")  # 完整要求
    owner_dept: Mapped[str] = mapped_column(String(32))  # 负责确认的部门
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    reference_image: Mapped[str | None] = mapped_column(String(255), nullable=True)
    character_id: Mapped[int | None] = mapped_column(ForeignKey("characters.id"), nullable=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"), nullable=True)

    scene: Mapped[Scene] = relationship(back_populates="requirements")
    asset: Mapped[Asset | None] = relationship()
    character: Mapped[Character | None] = relationship()


class ShootDay(Base):
    """拍摄日：日期是现场工作日，独立于剧情故事顺序。"""

    __tablename__ = "shoot_days"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[str] = mapped_column(String(16), index=True)  # YYYY-MM-DD
    label: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default="active")  # active / closed
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Shot(Base):
    """镜头计划：明确属于某个场次与剧情状态；实际开拍顺序可不按故事顺序。"""

    __tablename__ = "shots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scene_id: Mapped[int] = mapped_column(ForeignKey("scenes.id"), index=True)
    state_id: Mapped[int] = mapped_column(ForeignKey("story_states.id"), index=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)  # S03-PRE-01
    seq: Mapped[int] = mapped_column(Integer, default=1)
    shot_size: Mapped[str] = mapped_column(String(32), default="中景")  # 景别
    description: Mapped[str] = mapped_column(Text, default="")
    planned_order: Mapped[int] = mapped_column(Integer, default=0)  # 拍摄日计划顺序（现场调度）
    status: Mapped[str] = mapped_column(String(16), default="planned")  # planned / shot
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    scene: Mapped[Scene] = relationship(back_populates="shots")
    state: Mapped[StoryState] = relationship()
    takes: Mapped[list["Take"]] = relationship(back_populates="shot", cascade="all, delete-orphan")


class Take(Base):
    """条次：每次开机→停机独立一条；重拍新增条次，绝不覆盖失败条次。"""

    __tablename__ = "takes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shot_id: Mapped[int] = mapped_column(ForeignKey("shots.id"), index=True)
    day_id: Mapped[int] = mapped_column(ForeignKey("shoot_days.id"), index=True)
    take_no: Mapped[int] = mapped_column(Integer, default=1)  # 该镜头内第几“条”
    code: Mapped[str] = mapped_column(String(96), unique=True)  # S03-PRE-01-T1
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    started_at: Mapped[datetime] = mapped_column(DateTime)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # recording=已开机未停机；stopped=已停机
    status: Mapped[str] = mapped_column(String(16), default="recording", index=True)

    actual_performance: Mapped[str] = mapped_column(Text, default="")  # 实际表演
    usable_range: Mapped[str] = mapped_column(Text, default="")  # 可用范围
    deviation: Mapped[str] = mapped_column(Text, default="")  # 偏差记录
    verdict: Mapped[str] = mapped_column(String(16), default="recorded")
    # recorded / usable / retake / failed
    review_status: Mapped[str] = mapped_column(String(16), default="normal", index=True)
    # normal / pending_review / cleared / reshoot
    review_note: Mapped[str] = mapped_column(Text, default="")
    exception_snapshot: Mapped[list] = mapped_column(JSON, default=list)  # 开拍时适用的例外快照

    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    shot: Mapped[Shot] = relationship(back_populates="takes")
    notes: Mapped[list["FieldNote"]] = relationship(back_populates="take", cascade="all, delete-orphan")


class Confirmation(Base):
    """部门对“本次拍摄日实际布置”的逐项确认（一条 = 某部门某人对某要求的一次当前表态）。"""

    __tablename__ = "confirmations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day_id: Mapped[int] = mapped_column(ForeignKey("shoot_days.id"), index=True)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("continuity_requirements.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    result: Mapped[str] = mapped_column(String(16))  # confirmed / mismatch
    note: Mapped[str] = mapped_column(Text, default="")
    image_url: Mapped[str | None] = mapped_column(String(255), nullable=True)  # 现场示意/照片URL（可选）
    evidence_kind: Mapped[str] = mapped_column(String(16), default="on_site")  # on_site=新观察
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class SetupChange(Base):
    """部门预先登记的现场变化（也用于补登漏报）。变化传播到绑定同一 Asset 的全部要求。"""

    __tablename__ = "setup_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day_id: Mapped[int] = mapped_column(ForeignKey("shoot_days.id"), index=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"), nullable=True, index=True)
    requirement_id: Mapped[int | None] = mapped_column(
        ForeignKey("continuity_requirements.id"), nullable=True, index=True
    )
    registered_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(32), default="adjust")
    # replace / move / adjust / damage / restore / late_report
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    before_desc: Mapped[str] = mapped_column(Text, default="")
    after_desc: Mapped[str] = mapped_column(Text, default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime)  # 实物实际变化时间
    registered_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    reported_late: Mapped[bool] = mapped_column(Boolean, default=False)  # 漏报后补登
    found_note: Mapped[str] = mapped_column(Text, default="")  # 发现漏报时的现场说明
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ContinuityException(Base):
    """导演批准的连续性例外：严格限定 镜头 × 要求，带具体理由；不做全场永久免检。"""

    __tablename__ = "continuity_exceptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shot_id: Mapped[int] = mapped_column(ForeignKey("shots.id"), index=True)
    requirement_id: Mapped[int] = mapped_column(
        ForeignKey("continuity_requirements.id"), index=True
    )
    director_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)  # 具体理由（≥10 字）
    scope_note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="active")  # active / revoked
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoke_reason: Mapped[str] = mapped_column(Text, default="")


class FieldNote(Base):
    """现场说明：场记偏差说明、漏报补说明、复核意见等，追加保留。"""

    __tablename__ = "field_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day_id: Mapped[int] = mapped_column(ForeignKey("shoot_days.id"), index=True)
    take_id: Mapped[int | None] = mapped_column(ForeignKey("takes.id"), nullable=True, index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(32), default="on_site")
    # on_site / late_report / review / system
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    take: Mapped[Take | None] = relationship(back_populates="notes")


class EventLog(Base):
    """操作审计/时间线，供演示报告与活动流使用。"""

    __tablename__ = "event_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day_id: Mapped[int | None] = mapped_column(ForeignKey("shoot_days.id"), nullable=True, index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


# =====================================================================
# 服装试装与改制专项（A/B 同外观两演员 · 共用可逆衣件机制）
#
# 本题在既有片场连续性系统上增加“服装试装 → 实测登记 → 改制工单 →
# 改后复验 → 导演外观签定 → 助理拍摄准备”的完整闭环，并只实现一种
# 制作与分配机制：服装师明确批准两人均适用可逆结构后，共用同一衣件、
# 按演员保存调整配方，换人时实际调节并重新核画面；固定各自衣件机制
# 仅作为工时/资源对比计算器中的对照口径，不在运行系统中落地第二套分配。
#
# 关键不变量：
# - 工单(draft/in_progress)不是“已改好”；只有复验通过(order.status=done)
#   才更新衣件当前实测与适用演员范围。
# - 照片按 kind 严格区分 before/onbody/after/frame/damage；改前照不能
#   充当改后复验证据。
# - 导演签定产生/更新 CostumeBasis（演员×衣件的当前准备依据）；剪裁等
#   不可逆变化会撤回相关演员的 active 依据并通知未拍槽位。
# - 槽位开拍快照(snapshot)保存当时衣件/依据/工单状态，历史镜次始终
#   引用当时实物状态，不随后续剪裁改写。
# =====================================================================


class WardrobeClock(Base):
    """服装专项推进时钟（单行 id=1）：改制做工与换人确认的时间均取自此时钟。"""

    __tablename__ = "wardrobe_clock"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    current_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class CostumeStyle(Base):
    """同款戏服款式：维度标签、原坯成衣基准尺寸与允许调节口径。"""

    __tablename__ = "costume_styles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)  # COAT-SHADOW
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    dimension_labels: Mapped[dict] = mapped_column(JSON, default=dict)  # {sleeve: "袖长", ...}
    baseline_measurements: Mapped[dict] = mapped_column(JSON, default=dict)  # 原坯实测 cm
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WardrobeActor(Base):
    """本题虚构演员档案（A 主演 / B 替身 / C 临时替补）；尺寸为题目虚构数据，
    仅用于服装调节区间核对，不推断任何真实人体健康标准。"""

    __tablename__ = "wardrobe_actors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)  # A / B / C
    name: Mapped[str] = mapped_column(String(64))
    role_label: Mapped[str] = mapped_column(String(64), default="演员")  # 主演/动作替身/临时替补
    character_label: Mapped[str] = mapped_column(String(64), default="同外观角色")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    measurements: Mapped[dict] = mapped_column(JSON, default=dict)  # 本题虚构尺寸 {dim: cm}
    measurement_note: Mapped[str] = mapped_column(Text, default="本题虚构尺寸，仅用于服装调节核对，不代表真实人体数据，不推断健康标准。")
    status: Mapped[str] = mapped_column(String(16), default="available")  # available / unavailable
    registered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    measured_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class CostumePiece(Base):
    """实际衣件号（原坯/补制衣件）。当前实物状态以 status + current_measurements +
    fit_scope 表达，是“当前衣件”的唯一权威指向。"""

    __tablename__ = "costume_pieces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)  # G-FY-01
    name: Mapped[str] = mapped_column(String(128))
    style_id: Mapped[int] = mapped_column(ForeignKey("costume_styles.id"), index=True)
    origin: Mapped[str] = mapped_column(String(16), default="raw_blank")  # raw_blank 原坯 / produced 补制
    # raw 原坯未制备 / ready 可用 / altering 改制中 / repair 返修中 / cut 已不可逆剪裁
    status: Mapped[str] = mapped_column(String(16), default="raw", index=True)
    current_measurements: Mapped[dict] = mapped_column(JSON, default=dict)  # 最近一次复验后的实物实测
    fit_scope: Mapped[dict] = mapped_column(JSON, default=dict)  # {"actor_codes": ["A","B"], "certified_by_order": id}
    # 服装师对“可逆结构两人均适用”的明确批准
    shared_approval: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    reference_image: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    structures: Mapped[list["CostumeStructure"]] = relationship(
        back_populates="piece", cascade="all, delete-orphan", order_by="CostumeStructure.seq"
    )


class CostumeStructure(Base):
    """衣件上的可逆调节结构（夹扣/调节带/抽绳/钩扣等），给出相对成衣基准的可调区间(cm)。"""

    __tablename__ = "costume_structures"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    piece_id: Mapped[int] = mapped_column(ForeignKey("costume_pieces.id"), index=True)
    code: Mapped[str] = mapped_column(String(48))  # STR-SLEEVE-CLIP
    name: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16), default="reversible")  # reversible / fixed
    dimension: Mapped[str] = mapped_column(String(32))  # sleeve / waist ...
    min_delta: Mapped[float] = mapped_column(Float, default=0.0)  # 相对基准可调节下限（负值=收短/收窄）
    max_delta: Mapped[float] = mapped_column(Float, default=0.0)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(Text, default="")

    piece: Mapped[CostumePiece] = relationship(back_populates="structures")


class WardrobePhoto(Base):
    """服装照片登记：kind 决定证据语义，复验只接受 kind=after 的改后照片。"""

    __tablename__ = "wardrobe_photos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16), index=True)
    # before 改前实测照 / onbody 试装上身照 / after 改后复验照 / frame 镜头外观照 / damage 损坏照
    caption: Mapped[str] = mapped_column(String(200), default="")
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_actors.id"), nullable=True, index=True)
    piece_id: Mapped[int | None] = mapped_column(ForeignKey("costume_pieces.id"), nullable=True, index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("alteration_orders.id"), nullable=True, index=True)
    fitting_id: Mapped[int | None] = mapped_column(ForeignKey("fitting_records.id"), nullable=True)
    slot_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_slots.id"), nullable=True)
    registered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class FittingAppointment(Base):
    """演员试装预约：指定演员 × 指定衣件；演员可提交本人意见。"""

    __tablename__ = "fitting_appointments"
    __table_args__ = (UniqueConstraint("code", name="uq_fitting_appt_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)  # FIT-A-G01
    actor_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_actors.id"), index=True)
    piece_id: Mapped[int] = mapped_column(ForeignKey("costume_pieces.id"), index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="booked")  # booked / fitted / cancelled
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_opinion: Mapped[str] = mapped_column(Text, default="")  # 演员试装意见
    opinion_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    fitting: Mapped["FittingRecord | None"] = relationship(back_populates="appointment", uselist=False,
                                                            cascade="all, delete-orphan")


class FittingRecord(Base):
    """试装记录：贴合度、活动范围、外观照片、需改部位——导演签定前的演员试装事实。"""

    __tablename__ = "fitting_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    appointment_id: Mapped[int] = mapped_column(ForeignKey("fitting_appointments.id"), unique=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_actors.id"), index=True)
    piece_id: Mapped[int] = mapped_column(ForeignKey("costume_pieces.id"), index=True)
    fit_level: Mapped[str] = mapped_column(String(16), default="adjust")  # good / adjust / poor
    fit_points: Mapped[list] = mapped_column(JSON, default=list)
    # [{dimension,label,result:贴合/偏紧/偏松/偏短/偏长,note}]
    range_of_motion: Mapped[list] = mapped_column(JSON, default=list)
    # [{action:抬臂/转身/坐下/跨步,result:正常/受限,note}]
    needed_changes: Mapped[list] = mapped_column(JSON, default=list)
    # [{part,issue,change_kind:reversible/irreversible,detail,structure_code?}]
    conclusion: Mapped[str] = mapped_column(Text, default="")
    photo_ids: Mapped[list] = mapped_column(JSON, default=list)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    appointment: Mapped[FittingAppointment] = relationship(back_populates="fitting")


class DamageReport(Base):
    """衣件损坏报告；登记即生成返修工单并把衣件置为返修中，返修复验通过前槽位不得开拍。"""

    __tablename__ = "damage_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)  # DMG-01
    piece_id: Mapped[int] = mapped_column(ForeignKey("costume_pieces.id"), index=True)
    slot_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_slots.id"), nullable=True)
    reported_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    photo_ids: Mapped[list] = mapped_column(JSON, default=list)
    severity: Mapped[str] = mapped_column(String(16), default="minor")  # minor / major
    status: Mapped[str] = mapped_column(String(16), default="open")  # open / repairing / resolved
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AlterationOrder(Base):
    """改制工单：区分首次制备/换人可逆调节/一般改制/不可逆剪裁/损坏返修/补制。
    仅创建工单(draft)绝不表示衣服已改好；start 记录实际开工，verify 通过才 done。"""

    __tablename__ = "alteration_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(48), unique=True)  # WO-INIT-G01
    piece_id: Mapped[int] = mapped_column(ForeignKey("costume_pieces.id"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_actors.id"), index=True)
    slot_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_slots.id"), nullable=True, index=True)
    damage_report_id: Mapped[int | None] = mapped_column(ForeignKey("damage_reports.id"), nullable=True)
    order_type: Mapped[str] = mapped_column(String(24))
    # initial 首次制备 / switch 换人可逆调节 / alter 一般改制 / cut 不可逆剪裁 / repair 损坏返修 / produce 补制
    title: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    # draft 已提交未开工 / in_progress 实施中 / done 复验通过 / rework 复验不通过返工
    before_measurements: Mapped[dict] = mapped_column(JSON, default=dict)  # 改前实测
    before_photo_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    started_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    work_minutes_planned: Mapped[int] = mapped_column(Integer, default=0)
    work_minutes_actual: Mapped[int] = mapped_column(Integer, default=0)
    implementation_note: Mapped[str] = mapped_column(Text, default="")  # 实施记录汇总
    after_measurements: Mapped[dict] = mapped_column(JSON, default=dict)  # 改后复验实测
    after_photo_ids: Mapped[list] = mapped_column(JSON, default=list)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verify_note: Mapped[str] = mapped_column(Text, default="")
    verification_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    # 不可逆效果声明：{"dimension":"sleeve","cut_cm":5.5,"result_fits_actor_codes":["A"]}
    irreversible_effect: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    items: Mapped[list["AlterationItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="AlterationItem.seq"
    )


class AlterationItem(Base):
    """工单内单项改制/配方项：每项明确 reversible（夹扣等可逆调整）或 irreversible（剪裁等）；
    可逆配方的每一项都必须有实际实施记录，缺项不得复验通过/不得换人确认。"""

    __tablename__ = "alteration_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("alteration_orders.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    code: Mapped[str] = mapped_column(String(48))  # ITEM-SLEEVE
    part: Mapped[str] = mapped_column(String(64))  # 袖长/腰围...
    change_kind: Mapped[str] = mapped_column(String(16))  # reversible / irreversible
    structure_id: Mapped[int | None] = mapped_column(ForeignKey("costume_structures.id"), nullable=True)
    dimension: Mapped[str] = mapped_column(String(32), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    target_delta: Mapped[float | None] = mapped_column(Float, nullable=True)  # 目标调节量 cm
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    executed: Mapped[bool] = mapped_column(Boolean, default=False)
    executed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    actual_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    execution_note: Mapped[str] = mapped_column(Text, default="")
    execution_photo_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_photos.id"), nullable=True)

    order: Mapped[AlterationOrder] = relationship(back_populates="items")


class CostumeApproval(Base):
    """导演对镜头外观的签定（可针对演员×衣件的常驻外观，或针对具体轮换槽位/轮次的画面）。
    只有 approved 才允许建立/刷新 CostumeBasis。"""

    __tablename__ = "costume_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(48), unique=True)  # APR-A-G01-R1
    director_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    actor_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_actors.id"), index=True)
    piece_id: Mapped[int] = mapped_column(ForeignKey("costume_pieces.id"), index=True)
    slot_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_slots.id"), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(16), default="actor_piece")  # actor_piece / slot
    result: Mapped[str] = mapped_column(String(16))  # approved / rejected
    appearance_photo_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_photos.id"), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class CostumeBasis(Base):
    """当前场次服装准备依据 = 演员 × 衣件 的当前有效状态指针，必须同时指向：
    最新试装记录、复验通过的实际改制工单（含完整配方）、导演外观签定。
    剪裁后不再适用的依据置 withdrawn 并保留行与历史。"""

    __tablename__ = "costume_bases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_actors.id"), index=True)
    piece_id: Mapped[int] = mapped_column(ForeignKey("costume_pieces.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)  # active / withdrawn
    approval_id: Mapped[int | None] = mapped_column(ForeignKey("costume_approvals.id"), nullable=True)
    fitting_id: Mapped[int | None] = mapped_column(ForeignKey("fitting_records.id"), nullable=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("alteration_orders.id"), nullable=True)
    recipe_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    valid_from: Mapped[datetime] = mapped_column(DateTime, default=now)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    withdraw_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WardrobeSlot(Base):
    """A/B 轮换拍摄槽位（含顺序轮次 R1..R6 与同时机位并行请求 PA/PB）。
    同一衣件时间重叠的两个槽位即为“两人争同件”冲突；冲突只能靠补制或改排解决，
    不允许修改拍摄实绩假装不重叠。"""

    __tablename__ = "wardrobe_slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(48), unique=True)  # WAB-R1 / WAB-PA
    group: Mapped[str] = mapped_column(String(16), default="rotation")  # rotation / parallel / extra
    seq: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(128), default="")
    actor_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_actors.id"), index=True)
    piece_id: Mapped[int] = mapped_column(ForeignKey("costume_pieces.id"), index=True)
    camera: Mapped[str] = mapped_column(String(32), default="CAM-1")
    start_at: Mapped[datetime] = mapped_column(DateTime)
    end_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="planned", index=True)
    # planned 计划 / ready 准备就绪 / shot 已拍 / blocked 依据撤回等阻断 / cancelled 改排取消
    prep_note: Mapped[str] = mapped_column(Text, default="")
    prepared_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    shot_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    shoot_record_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_shoots.id"), nullable=True)
    linked_order_id: Mapped[int | None] = mapped_column(ForeignKey("alteration_orders.id"), nullable=True)  # 本轮换人调节工单
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)  # 开拍时同一状态快照
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WardrobeShoot(Base):
    """服装专项槽位的实际拍摄事实（助理开拍登记），只追加；状态快照不可改写。"""

    __tablename__ = "wardrobe_shoots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_slots.id"), index=True)
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    state_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WardrobeNotice(Base):
    """服装域通知：依据撤回/同件冲突/临时换角/返修等，定向给助理、服装师或导演。"""

    __tablename__ = "wardrobe_notices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(48), unique=True)  # WN-001
    kind: Mapped[str] = mapped_column(String(24), index=True)
    # basis_withdrawn / conflict / replacement / repair / info / approval
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default="")
    audience: Mapped[str] = mapped_column(String(16), default="ad")  # ad / wardrobe / director / actor
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("wardrobe_actors.id"), nullable=True)
    piece_id: Mapped[int | None] = mapped_column(ForeignKey("costume_pieces.id"), nullable=True)
    slot_ids: Mapped[list] = mapped_column(JSON, default=list)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class ActorReplacement(Base):
    """演员临时更换记录：旧演员不可用 → 替补演员；槽位按生效演员重新走试装/依据核对。"""

    __tablename__ = "actor_replacements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(48), unique=True)  # REP-B-C
    old_actor_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_actors.id"), index=True)
    new_actor_id: Mapped[int] = mapped_column(ForeignKey("wardrobe_actors.id"), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
