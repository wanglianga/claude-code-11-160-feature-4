"""一键规定演示、协议量化模拟、数据重置与演示账号清单。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import simulation
from ..db import get_db
from ..deps import current_user
from ..demo import run_demo
from ..models import User
from ..seed import reset_and_seed

router = APIRouter(prefix="/api", tags=["demo"])

DEMO_ACCOUNTS = [
    {"username": "ad", "password": "123456", "display_name": "林溪", "role": "ad",
     "title": "导演助理", "duty": "编场、编镜头、协调与重置演示"},
    {"username": "director", "password": "123456", "display_name": "陈默", "role": "director",
     "title": "导演", "duty": "批准限定镜头×要求的连续性例外"},
    {"username": "script", "password": "123456", "display_name": "夏小场", "role": "script",
     "title": "场记", "duty": "开停机、记表演/可用范围/偏差、复核条次"},
    {"username": "wardrobe", "password": "123456", "display_name": "阿绣", "role": "wardrobe",
     "title": "服装造型", "duty": "衣装与角色造型逐项确认、登记变化"},
    {"username": "props1", "password": "123456", "display_name": "老周", "role": "props",
     "title": "道具组长", "duty": "道具逐项确认与变化登记"},
    {"username": "props2", "password": "123456", "display_name": "小吴", "role": "props",
     "title": "道具员", "duty": "道具确认（演示与组长相反确认/漏报）"},
    {"username": "actor_a", "password": "123456", "display_name": "顾云舟(A·主演)", "role": "actor",
     "title": "演员 A", "duty": "服装专项：A 主演试装预约与本人意见（同外观轮换）"},
    {"username": "actor_b", "password": "123456", "display_name": "韩策(B·替身)", "role": "actor",
     "title": "演员 B", "duty": "服装专项：B 动作替身试装意见与轮换配方"},
    {"username": "actor_c", "password": "123456", "display_name": "陶禾(C·替补)", "role": "actor",
     "title": "演员 C", "duty": "服装专项：临时更换替补，大码衣件 G-FY-03 试装"},
]


@router.get("/auth/demo-accounts")
def demo_accounts():
    return {"accounts": DEMO_ACCOUNTS}


@router.post("/demo/run")
def demo_run(db: Session = Depends(get_db), _: User = Depends(current_user)):
    report = run_demo(db)
    return report


@router.post("/admin/reset")
def admin_reset(db: Session = Depends(get_db), _: User = Depends(current_user)):
    reset_and_seed(db)
    db.commit()
    return {"ok": True, "message": "已重置为初始虚构剧本与拍摄日（无任何条次/确认）"}


@router.get("/simulation/run")
def simulation_run(_: User = Depends(current_user)):
    return simulation.run_simulation()
