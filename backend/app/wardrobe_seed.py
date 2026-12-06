"""服装试装/改制专项的基线种子（虚构制作案例《双影同袍》）。

与《灯下碎杯》主线共用同一个系统与账号体系，但服装专项是独立的 A/B 同外观
轮换案例：A=主演顾云舟、B=动作替身韩策，两人穿同款深灰双排扣风衣；题目给定
两人尺寸都在服装师获准的可逆调节区间内。另备 C=临时替补陶禾（尺寸超出 A/B
原坯的可逆区间，用于“演员临时更换”分支）。

只播种“计划与实物基线”，不预演任何改制/试装/签定结果——所有实际改制与
换人确认都由推进时钟 + 工单/接口/一键演示真实产生。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    CostumePiece,
    CostumeStructure,
    CostumeStyle,
    User,
    WardrobeActor,
    WardrobeClock,
    WardrobeSlot,
)
from .security import hash_password
from .wardrobe import CLOCK_START

ACTOR_PASSWORD = "123456"

STYLE_CODE = "COAT-SHADOW"
STYLE_NAME = "《双影同袍》深灰双排扣同款风衣"

DIMENSION_LABELS = {
    "shoulder": "肩宽",
    "chest": "胸围",
    "waist": "腰围",
    "sleeve": "袖长",
    "length": "衣长",
    "collar": "领围",
}

# G-FY-01 / G-FY-02：同款标准原坯（两件原坯均可使用）
BASELINE_STD = {
    "shoulder": 45.0, "chest": 102.0, "waist": 90.0,
    "sleeve": 64.0, "length": 114.0, "collar": 41.0,
}
# G-FY-03：大码原坯（临时替补 C 的补制/领取资源）
BASELINE_LARGE = {
    "shoulder": 48.0, "chest": 110.0, "waist": 96.0,
    "sleeve": 67.0, "length": 118.0, "collar": 43.0,
}

# 可逆调节结构：区间为“相对该衣件成衣基准的可调增量(cm)”，负值=收短/收窄。
STRUCTURE_SPECS = [
    ("STR-SHOULDER-CLIP", "肩缝夹扣调节结构", "shoulder", -2.5, 0.0,
     "肩缝内藏夹扣+调节袢，可逆收肩，不剪面料。"),
    ("STR-CHEST-CLIP", "胸位调节夹", "chest", -6.0, 1.0,
     "胸腰侧缝夹扣，可收放胸围余量，夹扣拆除即复原。"),
    ("STR-WAIST-CORD", "腰侧夹扣+抽绳", "waist", -8.0, 2.0,
     "腰侧夹扣与内置抽绳双重可逆收腰。"),
    ("STR-SLEEVE-CLIP", "袖长夹扣+调节带", "sleeve", -6.0, 0.0,
     "袖管内侧夹扣与调节带把多余袖长固定在袖内，放开支扣即恢复原长；"
     "注意：一旦剪裁锁边即为不可逆，数据库不能恢复剪短的袖子。"),
    ("STR-HEM-STRAP", "下摆调节袢", "length", -4.0, 0.0,
     "下摆内侧调节袢，可逆缩短衣长视觉量。"),
    ("STR-COLLAR-HOOK", "领口钩扣", "collar", -1.5, 0.5,
     "领口备用钩扣，可逆微调领围。"),
]

ACTOR_SPECS = [
    {
        "code": "A", "name": "顾云舟", "role_label": "主演",
        "character_label": "林舟（正脸主演）", "username": "actor_a",
        "measurements": {"shoulder": 43.2, "chest": 96.0, "waist": 82.0,
                         "sleeve": 58.5, "length": 110.0, "collar": 39.8},
        "note": "本题虚构尺寸：A 各维度均在标准原坯可逆结构区间内（胸/腰/衣长恰好到调节下限）。",
    },
    {
        "code": "B", "name": "韩策", "role_label": "动作替身",
        "character_label": "林舟（背影/动作替身，与 A 同外观）", "username": "actor_b",
        "measurements": {"shoulder": 44.0, "chest": 99.0, "waist": 85.0,
                         "sleeve": 60.5, "length": 111.5, "collar": 40.3},
        "note": "本题虚构尺寸：B 各维度均在标准原坯可逆结构区间内；与 A 外观同款，差异由可逆配方吸收。",
    },
    {
        "code": "C", "name": "陶禾", "role_label": "临时替补",
        "character_label": "林舟（B 临时更换后的替补）", "username": "actor_c",
        "measurements": {"shoulder": 47.0, "chest": 108.0, "waist": 94.0,
                         "sleeve": 66.0, "length": 117.0, "collar": 42.5},
        "note": "本题虚构尺寸：C 明显大于标准原坯可逆区间（肩/袖等需放长），只能使用大码原坯 G-FY-03 重新试装改制。",
    },
]

PIECE_SPECS = [
    {"code": "G-FY-01", "name": "深灰双排扣风衣 · 主共用衣件 01", "origin": "raw_blank",
     "baseline": BASELINE_STD, "image": "/images/wardrobe-coat.svg",
     "note": "A/B 同款主衣件：带全套可逆调节结构；系统选定的共用机制围绕本件运转。"},
    {"code": "G-FY-02", "name": "深灰双排扣风衣 · 备用原坯 02", "origin": "raw_blank",
     "baseline": BASELINE_STD, "image": "/images/wardrobe-coat.svg",
     "note": "第二件原坯，题目明确两件原坯均可使用；用于 A/B 同时机位冲突时补制，或固定到人方案的 B 件对照。"},
    {"code": "G-FY-03", "name": "深灰双排扣风衣 · 大码原坯 03", "origin": "raw_blank",
     "baseline": BASELINE_LARGE, "image": "/images/wardrobe-coat.svg",
     "note": "大码原坯，供临时替补 C 在其尺寸区间内试装改制。"},
]

# 六轮 A,B,A,B,A,B 顺序轮换槽位（互不重叠）；外加 A/B 同时不同机位的并行请求。
# 时间为服装专项推进时钟对应的计划钟点（2026-12-07）。
SLOT_SPECS = [
    # code, group, seq, label, actor, piece, camera, start, end
    ("WAB-R1", "rotation", 1, "第1轮 · A 主演（正脸）", "A", "G-FY-01", "CAM-1",
     (9, 40), (10, 0)),
    ("WAB-R2", "rotation", 2, "第2轮 · B 替身（背影）", "B", "G-FY-01", "CAM-1",
     (10, 20), (10, 40)),
    ("WAB-R3", "rotation", 3, "第3轮 · A 主演", "A", "G-FY-01", "CAM-1",
     (11, 0), (11, 20)),
    ("WAB-R4", "rotation", 4, "第4轮 · B 替身", "B", "G-FY-01", "CAM-1",
     (11, 40), (12, 0)),
    ("WAB-R5", "rotation", 5, "第5轮 · A 主演（增加轮换①）", "A", "G-FY-01", "CAM-1",
     (12, 40), (13, 0)),
    ("WAB-R6", "rotation", 6, "第6轮 · B 替身（增加轮换②）", "B", "G-FY-01", "CAM-1",
     (13, 20), (13, 40)),
    ("WAB-R7", "extra", 7, "追加轮次 · B 替身（剪裁影响对象，初始未拍）", "B", "G-FY-01", "CAM-1",
     (14, 10), (14, 30)),
    ("WAB-R8", "extra", 8, "补拍轮次 · A 主演（损坏返修闸门演示）", "A", "G-FY-01", "CAM-1",
     (16, 0), (16, 20)),
    ("WAB-PA", "parallel", 101, "并行机位请求 · A（机位2）", "A", "G-FY-01", "CAM-2",
     (15, 0), (15, 20)),
    ("WAB-PB", "parallel", 102, "并行机位请求 · B（机位3）", "B", "G-FY-01", "CAM-3",
     (15, 0), (15, 20)),
]


def _dt(h: int, m: int) -> datetime:
    return datetime(2026, 12, 7, h, m)


def seed_wardrobe(db: Session) -> dict:
    # 推进时钟单行
    if db.get(WardrobeClock, 1) is None:
        db.add(WardrobeClock(id=1, current_at=CLOCK_START))

    style = CostumeStyle(
        code=STYLE_CODE, name=STYLE_NAME,
        description="同外观两演员（主演与动作替身）轮换穿着的深灰双排扣风衣；外观一致不代表衣件可不经试装直接轮换。",
        dimension_labels=DIMENSION_LABELS, baseline_measurements=BASELINE_STD,
        note="所有尺寸均为本题目虚构的制作尺寸（cm），仅用于款式允许区间与调节配方核对，"
             "不对应真实人体、不推断健康标准。",
    )
    db.add(style)
    db.flush()

    from .models import User

    actors: dict[str, WardrobeActor] = {}
    for spec in ACTOR_SPECS:
        user = db.scalar(select(User).where(User.username == spec["username"]))
        if user is None:
            # 兼容在服装特性加入前已存在的数据库：补齐演员登录账号（密码与演示账号一致）
            salt, pw_hash = hash_password(ACTOR_PASSWORD)
            user = User(
                username=spec["username"], display_name=f"{spec['name']}（{spec['code']}·演员）",
                role="actor", dept=None, password_salt=salt, password_hash=pw_hash,
            )
            db.add(user)
            db.flush()
        a = WardrobeActor(
            code=spec["code"], name=spec["name"], role_label=spec["role_label"],
            character_label=spec["character_label"], user_id=user.id if user else None,
            measurements=spec["measurements"], measurement_note=(
                "本题虚构尺寸（cm），仅用于服装调节区间核对；不对应真实人体，不推断健康标准。"),
            status="available", measured_at=datetime(2026, 12, 7, 8, 15),
        )
        db.add(a)
        actors[spec["code"]] = a
    db.flush()

    pieces: dict[str, CostumePiece] = {}
    for pspec in PIECE_SPECS:
        p = CostumePiece(
            code=pspec["code"], name=pspec["name"], style_id=style.id,
            origin=pspec["origin"], status="raw",
            current_measurements=dict(pspec["baseline"]),
            fit_scope={"actor_codes": [], "note": "原坯尚未试装改制，暂无适用演员认证"},
            shared_approval=None, note=pspec["note"], reference_image=pspec["image"],
        )
        db.add(p)
        db.flush()
        for seq, (code, name, dim, lo, hi, desc) in enumerate(STRUCTURE_SPECS, start=1):
            # 大码件沿用同结构语义，区间按大码基准保持相同调节能力
            db.add(CostumeStructure(
                piece_id=p.id, code=f"{code}-{pspec['code']}" if pspec["code"] != "G-FY-01" else code,
                name=name, kind="reversible", dimension=dim,
                min_delta=lo, max_delta=hi, seq=seq, description=desc,
            ))
        pieces[pspec["code"]] = p
    db.flush()

    slots: dict[str, WardrobeSlot] = {}
    for code, group, seq, label, acode, pcode, camera, (sh, sm), (eh, em) in SLOT_SPECS:
        s = WardrobeSlot(
            code=code, group=group, seq=seq, label=label,
            actor_id=actors[acode].id, piece_id=pieces[pcode].id, camera=camera,
            start_at=_dt(sh, sm), end_at=_dt(eh, em), status="planned",
            prep_note="基线排程：尚未试装/改制/签定，准备闸门应阻断。",
        )
        db.add(s)
        slots[code] = s
    db.flush()

    return {"style": style, "actors": actors, "pieces": pieces, "slots": slots}
