"""ORM → 前端字典序列化。"""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import continuity as cy
from .models import (
    Asset,
    Confirmation,
    ContinuityException,
    ContinuityRequirement,
    FieldNote,
    Scene,
    SetupChange,
    ShootDay,
    Shot,
    StoryState,
    Take,
    User,
    Character,
)


def user_out(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "role": u.role,
        "dept": u.dept,
    }


def character_out(c: Character) -> dict:
    return {"id": c.id, "code": c.code, "name": c.name, "profile": c.profile}


def asset_out(a: Asset) -> dict:
    return {
        "id": a.id,
        "code": a.code,
        "name": a.name,
        "kind": a.kind,
        "owner_dept": a.owner_dept,
        "shared": a.shared,
        "description": a.description,
        "reference_image": a.reference_image,
    }


def state_out(s: StoryState) -> dict:
    return {
        "id": s.id,
        "scene_id": s.scene_id,
        "code": s.code,
        "label": s.label,
        "story_order": s.story_order,
        "description": s.description,
    }


def requirement_out(r: ContinuityRequirement, db: Session | None = None, day_id: int | None = None) -> dict:
    data = {
        "id": r.id,
        "scene_id": r.scene_id,
        "state_id": r.state_id,
        "code": r.code,
        "category": r.category,
        "title": r.title,
        "detail": r.detail,
        "owner_dept": r.owner_dept,
        "sort_order": r.sort_order,
        "active": r.active,
        "reference_image": r.reference_image,
        "character_id": r.character_id,
        "asset_id": r.asset_id,
        "asset": asset_out(r.asset) if r.asset else None,
        "character": character_out(r.character) if r.character else None,
    }
    if db is not None and day_id is not None:
        data["state"] = cy.requirement_state(db, day_id, r)
    return data


def scene_out(s: Scene, db: Session | None = None, day_id: int | None = None) -> dict:
    return {
        "id": s.id,
        "code": s.code,
        "title": s.title,
        "story_order": s.story_order,
        "location": s.location,
        "time_label": s.time_label,
        "synopsis": s.synopsis,
        "script_text": s.script_text,
        "reference_image": s.reference_image,
        "states": [state_out(x) for x in sorted(s.states, key=lambda x: x.story_order)],
        "requirements": [
            requirement_out(r, db, day_id)
            for r in sorted(s.requirements, key=lambda x: (x.sort_order, x.id))
        ],
    }


def day_out(d: ShootDay) -> dict:
    return {
        "id": d.id,
        "date": d.date,
        "label": d.label,
        "status": d.status,
        "note": d.note,
        "created_at": d.created_at.isoformat(),
    }


def shot_out(s: Shot, db: Session | None = None, day_id: int | None = None) -> dict:
    data = {
        "id": s.id,
        "scene_id": s.scene_id,
        "state_id": s.state_id,
        "code": s.code,
        "seq": s.seq,
        "shot_size": s.shot_size,
        "description": s.description,
        "planned_order": s.planned_order,
        "status": s.status,
        "created_at": s.created_at.isoformat(),
        "scene_code": s.scene.code if s.scene else None,
        "scene_title": s.scene.title if s.scene else None,
        "scene_story_order": s.scene.story_order if s.scene else None,
        "state_label": s.state.label if s.state else None,
        "state_code": s.state.code if s.state else None,
    }
    if db is not None and day_id is not None:
        ev = cy.evaluate_shot(db, day_id, s)
        # 把评估结果中的 ORM 对象转为纯字典，保证 HTTP JSON 输出稳定
        ev["items"] = [
            {
                "requirement": requirement_out(it["requirement"]),
                "state": it["state"],
                "exception": exception_out(it["exception"], db) if it["exception"] else None,
                "covered": it["covered"],
                "covered_by_exception": it["covered_by_exception"],
            }
            for it in ev["items"]
        ]
        data["evaluation"] = ev
    return data


def confirmation_out(c: Confirmation, db: Session) -> dict:
    u = db.get(User, c.user_id)
    return {
        "id": c.id,
        "day_id": c.day_id,
        "requirement_id": c.requirement_id,
        "user_id": c.user_id,
        "user_name": u.display_name if u else f"用户{c.user_id}",
        "role": u.role if u else "",
        "dept": u.dept if u else None,
        "result": c.result,
        "note": c.note,
        "image_url": c.image_url,
        "evidence_kind": c.evidence_kind,
        "created_at": c.created_at.isoformat(),
    }


def change_out(c: SetupChange, db: Session) -> dict:
    u = db.get(User, c.registered_by)
    asset = db.get(Asset, c.asset_id) if c.asset_id else None
    req = db.get(ContinuityRequirement, c.requirement_id) if c.requirement_id else None
    return {
        "id": c.id,
        "day_id": c.day_id,
        "asset_id": c.asset_id,
        "asset_name": asset.name if asset else None,
        "requirement_id": c.requirement_id,
        "requirement_title": req.title if req else None,
        "registered_by": c.registered_by,
        "registered_by_name": u.display_name if u else f"用户{c.registered_by}",
        "kind": c.kind,
        "title": c.title,
        "description": c.description,
        "before_desc": c.before_desc,
        "after_desc": c.after_desc,
        "occurred_at": c.occurred_at.isoformat(),
        "registered_at": c.registered_at.isoformat(),
        "reported_late": c.reported_late,
        "found_note": c.found_note,
        "affected_requirement_ids": cy.affected_requirement_ids(db, c),
    }


def exception_out(e: ContinuityException, db: Session) -> dict:
    director = db.get(User, e.director_id)
    shot = db.get(Shot, e.shot_id)
    req = db.get(ContinuityRequirement, e.requirement_id)
    applies = False
    if shot and req:
        applies = cy.applicable_exception(db, shot, req) is not None
    return {
        "id": e.id,
        "shot_id": e.shot_id,
        "shot_code": shot.code if shot else None,
        "shot_description": shot.description if shot else None,
        "requirement_id": e.requirement_id,
        "requirement_code": req.code if req else None,
        "requirement_title": req.title if req else None,
        "scene_code": (db.get(Scene, req.scene_id).code if req and db.get(Scene, req.scene_id) else None),
        "director_id": e.director_id,
        "director_name": director.display_name if director else None,
        "reason": e.reason,
        "scope_note": e.scope_note,
        "status": e.status,
        "applies_now": applies and e.status == "active",
        "created_at": e.created_at.isoformat(),
        "revoked_at": e.revoked_at.isoformat() if e.revoked_at else None,
        "revoke_reason": e.revoke_reason,
    }


def note_out(n: FieldNote, db: Session) -> dict:
    u = db.get(User, n.author_id)
    return {
        "id": n.id,
        "day_id": n.day_id,
        "take_id": n.take_id,
        "author_id": n.author_id,
        "author_name": u.display_name if u else f"用户{n.author_id}",
        "kind": n.kind,
        "content": n.content,
        "created_at": n.created_at.isoformat(),
    }


def take_out(t: Take, db: Session) -> dict:
    shot = db.get(Shot, t.shot_id) if t.shot_id else None
    day = db.get(ShootDay, t.day_id)
    op = db.get(User, t.operator_id) if t.operator_id else None
    return {
        "id": t.id,
        "shot_id": t.shot_id,
        "day_id": t.day_id,
        "take_no": t.take_no,
        "code": t.code,
        "operator_id": t.operator_id,
        "operator_name": op.display_name if op else None,
        "started_at": t.started_at.isoformat(),
        "stopped_at": t.stopped_at.isoformat() if t.stopped_at else None,
        "status": t.status,
        "actual_performance": t.actual_performance,
        "usable_range": t.usable_range,
        "deviation": t.deviation,
        "verdict": t.verdict,
        "review_status": t.review_status,
        "review_note": t.review_note,
        "exception_snapshot": t.exception_snapshot or [],
        "created_at": t.created_at.isoformat(),
        "shot_code": shot.code if shot else None,
        "shot_description": shot.description if shot else None,
        "shot_size": shot.shot_size if shot else None,
        "scene_id": shot.scene_id if shot else None,
        "scene_code": (db.get(Scene, shot.scene_id).code if shot else None),
        "scene_title": (db.get(Scene, shot.scene_id).title if shot else None),
        "story_order": (db.get(Scene, shot.scene_id).story_order if shot else None),
        "state_id": shot.state_id if shot else None,
        "state_label": (db.get(StoryState, shot.state_id).label if shot else None),
        "day_date": day.date if day else None,
        "notes": [note_out(n, db) for n in sorted(t.notes, key=lambda x: x.created_at)],
    }
