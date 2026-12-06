# 灯下碎杯 · 片场连续性工作系统（含服装试装与改制专项）

> 为导演助理、场记、服装/道具人员与演员打造的片场连续性协作系统。
> 浏览器端 **React 18 + TypeScript + Vite**，后端 **FastAPI + SQLAlchemy + SQLite**，
> 附原创虚构剧本《灯下碎杯》与 12 张自制 SVG 示意图片，支持本地多账号操作，**不接摄影机**。
>
> 本迭代在原有“场次×状态×资产”连续性协议之上，新增**服装试装与改制专项**（独立页面 `/wardrobe`）：
> 服装师登记演员本题虚构尺寸、款式允许区间、实际衣件号与可逆调节结构；演员按指定衣件试装并留下
> 贴合/活动范围/外观照片/需改部位意见；改制逐项区分**夹扣等可逆调整**与**剪裁等不可逆改变**，
> 保存改前实测、实施记录与改后复验；导演确认镜头外观后才形成当前场次服装准备依据；
> 助理准备页对“两人争同件、改前照误当改后、可逆配方缺项、返修中误开拍、演员临时更换”逐闸门拦截。
> 专项只落地**一种制作与分配机制：服装师明确批准两人均适用可逆结构后共用衣件、按演员保存配方、
> 换人实际调节并重核画面**；“固定到人各做一套”仅作为工时/资源对照计算器中的口径。

核心命题：一场戏的反打明天才拍——杯子换了只手、外套少了一颗扣子，**不能因为镜头编号相同就认定接得上**。
系统把“剧情故事顺序”与“拍摄日期/实际开拍顺序”彻底分开，按 **场次 × 剧情状态 × 实物资产** 管理连续性要求，
用“部门确认绑定 + 变化传播失效 + 开拍许可求值 + 独立条次留痕 + 有限例外精确授权”保证：**每次开拍前，所有必需项都有当前确认**。

---

## 一、快速启动（推荐：Docker 一键）

环境要求：Docker / Docker Compose（无需本机 Python/Node）。

```bash
# 在本仓库根目录（含 Dockerfile 与 docker-compose.yml）
docker compose up --build
# 首次构建约 2–5 分钟（拉取 node:22-alpine、python:3.12-slim 并安装依赖）
```

启动后：

- 系统首页：<http://localhost:8000/>
- 后端 OpenAPI / Swagger UI：<http://localhost:8000/docs>（ReDoc：`/redoc`，OpenAPI JSON：`/openapi.json`）
- 健康检查：<http://localhost:8000/api/health>

SQLite 数据保存在 Compose 卷 `continuity-data`（容器内 `/app/data/continuity.db`），
首次启动自动建表并播种虚构剧本、1 个拍摄日、服装专项基线与 **9 个演示账号**（6 个剧组账号 + 3 个服装演员账号）。停止/重启容器数据不丢；
想回到初始剧本，用页面右上角/总览页的「↺ 重置为初始剧本」，或调用 `POST /api/admin/reset`（保留账号与登录态）。

> 若本机没有 Docker，可使用下面的本地开发方式（本任务交付环境已用预装运行时完整验证）。

---

## 二、本地开发启动

### 1. 后端（Python 3.12）

```bash
cd backend
/opt/python-3.12/bin/python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
# （运行端到端验证脚本还需要 httpx）
.venv/bin/pip install httpx -i https://pypi.tuna.tsinghua.edu.cn/simple

# 启动 API（默认 SQLite：backend/data/continuity.db；自动播种）
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 2. 前端（Node 22）

```bash
cd frontend
/opt/node-22/bin/npm install --registry=https://registry.npmmirror.com
/opt/node-22/bin/npm run dev      # http://localhost:5173 ，/api 已代理到 127.0.0.1:8000
```

### 3. 生产模式（单端口托管，与 Docker 一致）

```bash
cd frontend && /opt/node-22/bin/npm run build     # 产出 frontend/dist
cd ../backend && .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
# 后端自动检测 ../frontend/dist 并托管页面、/images 示意图与 /assets 构建产物
```

> npm 若因 `~/.npm` 权限报错，可加 `--cache /tmp/npm-cache`。

---

## 三、测试账号（密码均为 `123456`）

登录页可点击账号卡片自动填充。所有账号为本地 SQLite 账号，多账号可在不同浏览器/无痕窗口同时登录操作。

| 账号 | 姓名 | 角色 | 主要权限与职责 |
| --- | --- | --- | --- |
| `ad` | 林溪 | 导演助理 | 编场/编剧情状态/编镜头/维护连续性要求；可代各部门提交确认；重置与一键演示 |
| `director` | 陈默 | 导演 | 批准**限定 镜头×要求**、带具体理由的连续性例外；撤销例外；复核条次 |
| `script` | 夏小场 | 场记 | 开机/停机、记录实际表演/可用范围/偏差、补现场说明、条次复核 |
| `wardrobe` | 阿绣 | 服装造型 | 衣装与角色造型状态（伤妆/纱布/纽扣）逐项确认、登记变化 |
| `props1` | 老周 | 道具组长 | 道具逐项确认、登记变化（演示中与 props2 给出相反确认） |
| `props2` | 小吴 | 道具员 | 道具确认（演示漏报信封移动、与组长相反确认） |
| `actor_a` | 顾云舟（A·主演） | 演员 `actor` | 服装专项 A：查看本人尺寸/预约、提交试装意见 |
| `actor_b` | 韩策（B·替身） | 演员 `actor` | 服装专项 B：同外观轮换、提交试装意见（剪裁后依据被撤回） |
| `actor_c` | 陶禾（C·临时替补） | 演员 `actor` | 服装专项临时更换：尺寸超出标准件，使用大码 G-FY-03 |

权限在后端强制：例如道具账号不能编场（403）、不能批准例外（403）；
服装改制/复验/共用批准仅 `wardrobe`/`ad`，导演外观签定仅 `director`，
服装工单不能由演员/导演创建（403）；演员账号只能为本人关联的服装演员档案预约与提交意见。
确认接口只接受 `ad` 或该要求 `owner_dept` 对应角色；开机/停机仅 `script`/`ad`。
服装专项的所有写操作同样经过角色依赖与领域闸门（见第八节）。

---

## 四、功能与题目要求对照

| 题目要求 | 实现位置 |
| --- | --- |
| React + TypeScript 组织交互 | `frontend/src/**`（8 个页面 + 组件 + 统一 API 层，`tsc --noEmit` 严格通过） |
| FastAPI + SQLite 保存剧本场次、现场确认与拍摄事实 | `backend/app/**`（SQLAlchemy 2 模型，33 个 API 路径） |
| 虚构剧本 + 示意图片 | 剧本《灯下碎杯》5 场/6 状态/36 项要求；`frontend/public/images/*.svg` 共 8 张自制示意图 |
| 本地多账号操作 | 6 个账号 + PBKDF2 口令哈希 + 随机 token 存库 |
| 剧情场次有故事先后与角色状态；场次与拍摄日期分开 | `Scene.story_order`；`ShootDay.date` 独立；`StoryState`（伤前 PRE/伤后 POST 等） |
| 镜头计划属于明确场次 | `Shot.scene_id + state_id`（外键），镜头编号如 `S03-PRE-02` |
| 实际开拍可不按故事顺序 | 一键演示时间线先拍 S03-POST 再拍 S03-PRE；回看页同时展示故事链与实际开机顺序 |
| 每次开停机产生独立条次；重拍不覆盖失败条次 | `Take` 只追加；`take_no/code` 递增；停机后再改记录返回 409；补拍新建 T2 |
| 场记记录实际表演、可用范围、偏差 | 停机表单三字段 + 追加式 `FieldNote` 时间线 |
| 按场次列角色/衣装/道具/动作关系；伤前右手完整杯、伤后左手破杯，两状态都能建立拍摄 | S03 下 PRE 6 项 / POST 6 项（共 12 项），含 `cup-intact`/`cup-broken` 资产与动作关系要求、对照 SVG |
| 不沿用“昨天最后一次布置” | 确认属于 `ShootDay`；新拍摄日零确认；重置/演示只保留账号，业务数据重来 |
| 各部门确认本次实际布置及示意图；开拍须全部必需项有效 | `/api/board` 实时求值；确认带部门/人/备注/时间；许可横幅与阻断项 |
| 导演可批准带理由的有限例外，只限指定镜头与要求，不能永久全场免检 | `ContinuityException` 精确绑定 `shot_id×requirement_id`；理由 ≥10 字；镜头改场后 `applicable=false` 自动失效；可撤销；条次保存例外快照 |
| 选择一种可执行复核协议（范围复用） | 采用**状态绑定 + 变化传播复用**协议，见第五节 |
| 模拟 12 项/20 次开拍、4 次各改 2 项且预先登记：240 vs 20 项次 | `backend/app/simulation.py`（含硬断言 240/20/220）+ `/simulation` 页面逐行台账 |
| 显示场记等待与实际核项；复用旧照片不算新观察 | 模拟页区分 `new_observations=20` 与 `reused_bindings=220`，给出模型等待/维护耗时与口径说明 |
| 漏报道具变化 → 受影响镜次待复核 + 补现场说明；不能据绿灯反证实物没动；已拍内容保原记录，补拍另建条次 | 漏报补登 `reported_late` 逻辑：标记登记前已拍受影响条次 `pending_review` + `late_report` 说明；演示中 `S01-MAIN-01-T1` 保留待复核、新建 `T2` |
| 页面：助理编场和镜头、部门逐项确认、场记开始结束及记偏差、导演批准有限例外 | 对应 `/script`、`/board`、`/takes`、`/exceptions` 四个页面 + 角色权限 |
| 按故事顺序回看哪些条次能衔接 | `/review` 故事状态时间线（connected/review/missing）+ 实际拍摄顺序 |
| 演示六个指定场景并核对当前布置、开拍许可、待复核条次、部门待办 | 总览页「🎯 一键运行规定演示」→ 18 个核对点报告 + 最终许可表/待复核/待办/衔接汇总 |
| 保存后重新进入能继续本拍摄日；未停机条次不自动算成功 | SQLite 持久化 + 顶部拍摄日切换；看板 `recording_take` 常驻警示；未停机不能开第二条/不能关闭拍摄日 |
| **服装试装预约与演员意见** | `/wardrobe`「演员试装预约」标签；`FittingAppointment`+`FittingRecord`（贴合点/活动范围 ROM/需改部位/onbody 照片）；`actor_a/b/c` 可登录提交本人意见 |
| **服装师登记虚构尺寸/允许区间/衣件号/可逆结构** | `WardrobeActor.measurements`（明确标注虚构、不推断健康标准）、`CostumeStyle` 基准、`CostumePiece`（G-FY-01/02/03 实际衣件号）、`CostumeStructure` 六组夹扣/调节带区间；共用批准前逐人区间核对 |
| **改制区分可逆/不可逆，保存改前实测、实施记录、改后复验** | `AlterationOrder`+`AlterationItem`：draft（工单≠已改）→start（时钟计时）→逐项 execute（实际Δ/记录/照片）→verify（改后实测+after 照片+配方全执行闸门）；cut 类型声明不可逆效果 |
| **导演确认镜头外观才作为当前场次依据** | `CostumeApproval`（仅 director，前置要求已有试装+完成工单）→`CostumeBasis` 三指针（fitting/order/approval+配方快照）；助理准备页逐槽位求值 |
| **仅一种制作分配机制 + 4/6 轮换工时与资源对比** | 落地**共用可逆衣件**机制（`app/wardrobe.py`）；`rotation_comparison()` 计算器：四轮 固定 2×30=60 vs 共用 30+3×10=60；六轮 共用 80（+20）vs 固定 60、少 1 套；crossover 明示 n≥5 共用更费工 |
| **A/B 同时不同机位 → 同件冲突必须补制或改排** | `overlapping_slots`/`evaluate_slot` 的 `same_piece_conflict` 闸门；PA/PB 种子即重叠；`/slots/{id}/reschedule` 与 `/slots/{id}/resolve-produce`（补制 G-FY-02 全流程在演示中跑通）；不修改拍摄实绩 |
| **剪裁只合 A → 撤回 B 依据并通知未拍镜头；历史保留** | cut 复验通过 → `withdraw_bases()` 撤回 B×G-FY-01 active basis、R7 置 blocked、生成 `basis_withdrawn` 通知；R2/R4/R6 已拍快照与 B 旧试装/照片不动；已拍槽位求值以快照生效演员为准 |
| **返修中误开拍 / 演员临时更换** | `DamageReport` 自动建 repair 工单并置衣件 repair，槽位 `piece_repair` 阻断，闭环后恢复；`ActorReplacement` B→C 后槽位生效演员改 C，区间/依据闸门拦截，C 走 G-FY-03 试装-制备-签定后完成 R2/R7 拍摄，快照含 replacement |
| **五个指定核查的自动化验证** | `backend/scripts/verify_wardrobe.py`（HTTP TestClient，**96 项断言全通过**）：争同件、改前照冒充改后 422、配方缺项 422、返修拦截、换角全流程；另含 30 核对点演示报告 |
| **四个角色交付页面** | 单一 `/wardrobe` 路由内五个标签：助理拍摄准备（默认 ad）、演员试装预约（默认 actor）、服装师实测改制（默认 wardrobe）、导演外观签定（默认 director）、工时机制对比；按钮按角色显隐，后端强制 403 |

---

## 五、采用的连续性复核协议（系统内唯一协议）

**协议二：绑定复用 + 变化失效传播**（题目给的两个方向中选可执行的一种，不交付第二个复核器）。

1. **绑定**：每条要求绑定 `拍摄日 × 场次 × 剧情状态 × 实物资产(Asset)`。部门对“今天的实际布置”提交确认；
   同一要求取每位部门成员**最新一条有效确认**作为当前表态。
2. **变化先登记**：部门在 `SetupChange` 登记变化（类型/前后描述/实际发生时间）。系统按资产把变化
   **传播到所有绑定该资产的要求**——同一道具跨场共用（如信封 `letter-yellow` 绑定 S01/S02/S04/S05、
   大衣 `coat-zhou` 绑定 S02/S03-PRE/S03-POST/S05）会一起失效。
3. **截止线**：变化登记时间之后的确认才有效；更早的确认标记为被取代（不计当前状态，但记录保留）。
4. **状态机**：`pending`（无确认）/ `confirmed`（最新表态一致符合）/ `mismatch`（一致报不符）/
   `disputed`（多人相反）/ `stale`（有旧确认但被变化失效）。
5. **开拍求值**：镜头适用的全部要求（按其 scene+state）必须 `confirmed`，**或**存在精确匹配且当前仍适用的
   导演例外；否则 409 并返回完整阻断评估。
6. **复用边界**：未变化要求的有效绑定可继续用于同状态的其他镜头（演示中 S03-POST-01 的 6 项确认直接供
   S03-POST-02 使用，零新增确认）。复用的是绑定关系，**不是旧照片/旧观察**；模拟中逐槽位区分新核与复用。
7. **漏报与在拍变化**：漏报补登会把登记前已开拍的受影响条次转 `pending_review` 并追加现场说明；
   拍摄区间与变化时间重叠的在拍条次立即转待复核。绿灯只代表“当前确认齐备”，**不反推实物从未改变**。

### 量化模拟结果（确定性，后端 `simulation.py` 运行时硬断言）

同一场 12 项要求、20 次开拍；第 3/7/12/17 次开拍前各有 2 项被部门预先登记变化：

| 口径 | 每次全检（协议一） | 绑定复用（本系统） |
| --- | --- | --- |
| 项次确认总数 | **240**（20×12） | **20**（首次绑定 12 + 4 轮补核 8） |
| 其中真正新观察 | 240 | 20 |
| 复用有效绑定（非新观察） | 0 | 220 |
| 核项模型等待（15s/项） | 60 分钟 | 5 分钟 |
| 改动登记 + 传播维护 | — | 4 次登记（45s/次）+ 8 项传播（10s/项）≈ 4.3 分钟 |

前端 `/simulation` 页展示 20 行逐次台账、4 条变化传播记录与全部边界规则。

---

## 六、一键演示脚本（页面操作路径）

登录 `ad / 123456` → 总览页点击 **「🎯 一键运行规定演示」**（会重置业务数据并在真实服务层编排，约 1–2 秒）。
报告包含 18 个核对点，覆盖题目全部指定场景：

1. **倒序拍伤后**：wardrobe/props1/script 确认 S03-POST 六项 → `S03-POST-01-T1`、`S03-POST-02-T1` 开机停机为可用；第二镜头复用绑定。
2. **状态切换拍伤前**：登记 3 次状态切换变化（大衣恢复纽扣、换完整杯、卸伤妆）→ 确认 S03-PRE 六项 → `S03-PRE-01-T1`。
3. **开拍中换道具**：`S03-PRE-02-T1` 拍摄中 props1 登记“更换杯内热茶”（绑定 cup-intact，传播到 R04/R05）→ 在拍条自动待复核、后续开拍被拦；重新确认后新建 `S03-PRE-02-T2`；场记把 T1 复核为 cleared 并限定前 75 秒可用。
4. **跨场共用 + 相反确认**：拍 `S01-MAIN-01-T1`（信封资产）；S04 准备时 props1 确认信封符合、props2 报“翻面未登记”→ `disputed` 阻断。
5. **漏报补说明**：AD 以 `late_report` 补登信封移动并写现场说明 → `S01-MAIN-01-T1` 转待复核（含 late_report 说明）；恢复朝向、两人重新确认后拍 `S04-MAIN-01-T1`，并为 S01 **新建 `S01-MAIN-01-T2` 补拍**，T1 原记录不动。
6. **有限例外 + 改场**：导演为 `S02-MAIN-01 × S02-R02`（大衣纽扣）批准 81 字理由例外 → `S02-MAIN-01-T1` 带例外快照开拍；AD 把镜头改到 S05 → 旧例外失效、S05 六项无确认导致拒拍；改回 S02 后例外恢复适用。

演示终态可在各页面核对：

- **当前布置/开拍许可**：`/board`（12 镜头实时评估；注意 S03-POST 因状态切换后的变化截止线显示 stale——那是“今天当前布置已切到伤前/后续场次”的真实反映，已拍条次记录不受影响）。
- **待复核条次**：`/takes` 与总览（演示终态保留 `S01-MAIN-01-T1` 待复核）。
- **部门待办**：总览/`/board`（S05 六项未拍 + `S02-R02` 仅被 S02-MAIN-01 例外覆盖、S02-MAIN-02 近景仍需确认——体现例外不蔓延）。
- **故事衔接**：`/review`（4 节点可衔接、S01 节点因旧条待复核显示 review、S05 缺失；右侧为倒序实际开机顺序）。

也可以不用一键演示：用六个账号分别登录，在 `/board` 手工逐项确认、登记变化、在 `/takes` 开停机，完整走一遍协议。

---

## 七、API 概览（FastAPI 自动 OpenAPI）

服务启动后访问 <http://localhost:8000/docs> 查看可交互 Swagger UI。主要端点：

- 认证：`POST /api/auth/login`、`GET /api/auth/me`、`GET /api/auth/demo-accounts`
- 剧本结构：`GET /api/meta/script`；场次/状态/要求/镜头/拍摄日的 `POST|PATCH`（写操作仅 `ad`）
- 协作：`GET /api/board`、`GET /api/todos`、`GET /api/review`
- 确认/变化/例外：`POST /api/confirmations`、`GET/POST /api/changes`、`GET/POST /api/exceptions`、`POST /api/exceptions/{id}/revoke`
- 条次：`GET /api/takes`、`POST /api/takes/shots/{shot_id}/start`、`POST /api/takes/{id}/stop|notes|review`
- 演示与模拟：`POST /api/demo/run`、`POST /api/admin/reset`、`GET /api/simulation/run`
- **服装专项（`/api/wardrobe`，全部需登录）**：
  - 聚合与计算：`GET /state?rounds=6`（衣件/演员/预约/工单/签定/依据/槽位求值/通知/冲突/一致性）、`GET /calculator`、`GET/POST /notices`
  - 时钟：`POST /clock/advance`（ad/wardrobe；实际改制与换人计时来源）
  - 基础档案：`POST /actors`、`PATCH /actors/{id}`、`POST /styles`、`POST /pieces`、`POST /pieces/{id}/structures`、`POST /pieces/{id}/shared-approval`、`POST /photos`
  - 试装：`POST /appointments`（演员可约本人）、`POST /appointments/{id}/opinion`、`POST /appointments/{id}/fitting`
  - 改制：`POST /orders`、`POST /orders/{id}/start`、`POST /orders/{id}/items/{item_id}/execute`、`POST /orders/{id}/verify`、`POST /damage-reports`
  - 签定与槽位：`POST /approvals`（director）、`POST /slots`、`PATCH /slots/{id}/assign`、`GET /slots/{id}/evaluation`、`POST /slots/{id}/prepare|shoot|reschedule|resolve-produce`
  - 换角与演示：`POST /replacements`、`POST /demo/run`（服装专项 30 核对点编排，内部先重置）

除登录与健康检查外，所有 `/api/*` 均需 `Authorization: Bearer <token>`；FastAPI 自动生成的 Swagger UI 在 `/docs` 可查看上述全部端点与请求体。

---

## 八、服装试装与改制专项（本题交付重点）

### 8.1 业务闭环与状态主线

```
服装师登记虚构尺寸/款式允许区间/实际衣件号/可逆结构
  → 服装师明确批准 A、B 均适用可逆结构（逐人区间核对留痕）
  → 演员按指定衣件预约试装、提交本人意见
  → 服装师登记试装记录：贴合度 / 活动范围 ROM / 外观照片(kind=onbody) / 需改部位
  → 创建改制工单（draft 仅建档，≠已改好）：
       每项区分 reversible（夹扣/调节带/抽绳/钩扣）与 irreversible（剪裁锁边）
       保存改前实测 + 改前照片(kind=before)
  → 开工（推进时钟计时）→ 逐项登记实施（实际Δ/说明/照片）
  → 改后复验：改后实测 + kind=after 照片 + 全部配方项已执行，否则 422
  → 导演查看镜头外观照片并签定（approved）→ 生成/刷新 CostumeBasis
       （同一依据指向 fitting_id + order_id(含完整配方快照) + approval_id）
  → 助理准备页对槽位八项检查求值 → prepare → shoot（保存当时状态快照，只追加）
```

### 8.2 机制选择与题目数字（系统内唯一落地机制：共用可逆衣件）

题目允许“按演员固定改制绑定各自衣件”或“服装师批准后共用衣件、按演员存配方”二选一；
本系统选择并**只实现共用机制**作为运行分配逻辑（固定机制仅在 `/wardrobe`「工时与机制对比」页与
`app/wardrobe.py: rotation_comparison()` 中作为对照口径，不提供第二套分配操作）。

虚构案例《双影同袍》：A=主演顾云舟、B=动作替身韩策，同外观同款深灰双排扣风衣；
A/B 六维虚构尺寸均在 G-FY-01 六组可逆结构区间内；C=临时替补陶禾尺寸超出标准件，
需使用大码 G-FY-03。两件标准原坯 G-FY-01/G-FY-02 均可使用，另有大码 G-FY-03。

| 排法 | 固定机制（两套各 30′） | 共用机制（一套 + 换人调节） |
| --- | --- | --- |
| 四轮 A,B,A,B（3 次换人） | 2×30 = **60 分钟**，2 套，轮换无重调 | 30 + 3×10 = **60 分钟**，**1 套**，每次回场等 10′ |
| 六轮 A,B,A,B,A,B（5 次换人，再加两次轮换） | 仍 **60 分钟**，2 套 | 30 + 5×10 = **80 分钟**（**增量 +20**），**1 套（少制作一套）** |
| 轮次 crossover | — | n≤4 工时≤固定（n=4 持平）；n≥5 共用换人调节工时反超固定——**不宣称共用在所有排法都更省工**；资源收益（少一套）恒定 |

实际改制与换人确认**不是预置数据**：一键演示与验证脚本都通过“开工 → `POST /clock/advance` 推进
→ 逐项 execute → verify”产生真实工时（演示终态工单工时：initial 30、switch 60（5 次轮换+并行切回 1 次）、
produce 60（G-FY-02/G-FY-03 各 30）、cut 20、repair 15）。

### 8.3 五个指定核查的系统行为

1. **两人争同件**：PA/PB 两个槽位同为 2026-12-07 15:00–15:20、同派 G-FY-01（不同机位 CAM-2/CAM-3）。
   `evaluate_slot` 的 `same_piece_conflict` 检出时间重叠，`prepare` 返回 409 并附完整 evaluation；
   冲突未解决时两槽位无任何拍摄记录。处置只有两条合法路径：`reschedule` 改排错峰，或
   `resolve-produce`/改派到补制好的第二件（演示中 G-FY-02 为 B 做 30′ 补制 + 签定后 PA/PB 并行拍摄成功）。
2. **改前照误当改后**：照片以 `kind` 登记（before/onbody/after/frame/damage/detail）。
   复验时若 `after_photo_ids` 引用了 `kind=before` 的照片，后端 422
   （“改前照片…不能当作改后复验照片”）；验证脚本用真实 HTTP 断言该拒绝与随后合法 after 复验通过。
3. **可逆配方缺一项**：工单每个配方项必须 `executed`；6 项配方只执行 5 项时 `verify` 422 并列出缺失编码
   （`REC-COLLAR`）；补齐后复验通过、实际工时按推进时钟计为 10 分钟。
4. **返修中误开拍**：`POST /damage-reports` 自动生成 repair 工单并把衣件置 `repair`；
   关联槽位准备被 `piece_repair` 阻断（409）。返修工单开工/推进/实施/复验闭环、损坏报告 resolved、
   衣件恢复后闸门才放行（演示 R8 与验证脚本 R3 均覆盖）。
5. **演员临时更换**：`POST /replacements` 登记 B→C 并生成通知；槽位求值按 `ActorReplacement`
   解析生效演员（已拍槽位则以开拍快照为准，不追溯）。C 的尺寸超出 G-FY-01/02 区间，
   准备被 `measurement_range/active_basis/fit_scope` 阻断；为 C 在 G-FY-03 完成试装→共用批准
   （区间核对通过）→30′ 制备→复验→导演签定→改派 R2 后拍摄，快照记录 `replacement_id`；
   B 的档案置 unavailable 但其工单/试装/已拍快照与 withdrawn 依据全部保留。

### 8.4 剪裁撤回与历史不可变

演示后段 G-FY-01 做**不可逆剪裁**（双袖剪去 5.5cm 锁边，64.0→58.5cm，只合 A）：
cut 工单复验通过后衣件 `status=cut`、`fit_scope.actor_codes=['A']`；引擎自动把 B×G-FY-01 的
active `CostumeBasis` 置 `withdrawn`（保留行与撤回原因）、把仍未拍的 R7(B) 置 `blocked` 并写
`basis_withdrawn` 通知；R7 准备被拒。R2/R4/R6（及并行 PB 改派前的历史）已拍条目的槽位快照仍指向
当时的 B 依据/工单/衣件状态，B 的旧试装记录与照片不被改写——**已拍照片及过去合身事实保留，
旧试装不能让已变形衣服继续显示适用**；剪短的袖子也不能靠改数据库恢复原长（当前实测只由复验写入，
剪裁是物理不可逆事件）。

### 8.5 页面与账号路径

- 导航新增 **🧥 服装试装改制**（`/wardrobe`），页内五个标签按角色给默认页：
  助理「📋 助理拍摄准备」、演员「🎭 演员试装预约」、服装师「🧵 服装师实测改制」、
  导演「🎬 导演外观签定」、全员「⏱️ 工时与机制对比」。
- 最快体验：`ad/123456` 登录 → `/wardrobe` → 右上「🎯 运行服装专项演示」，约 2 秒生成
  **30 个核对点报告**（覆盖上述全部情节），随后可在各标签查看终态并手工操作；
  也可用 `wardrobe`（阿绣）、`director`（陈默）、`actor_a/b/c`（顾云舟/韩策/陶禾）分别体验角色视图。

---

## 九、实际执行过的验证（本环境）

以下验证均在交付前于当前容器实际运行通过（运行时为预装 Python 3.12.10 / Node 22.14.0）：

1. **服装专项端到端脚本** `backend/scripts/verify_wardrobe.py`（FastAPI TestClient + 临时 SQLite `data/verify_wardrobe.db`，自动播种 9 账号与服装基线）：
   - 基线（A/B/C、G-FY-01/02/03、10 槽位、6 组结构、区间核对）与计算器数字（四轮 60/60/2 套 vs 1 套；六轮 80 vs 60、+20、省 1 套；crossover）；
   - 9 账号登录、权限 403/401（演员/导演不能建工单、服装师不能签定、无 token 401）；
   - `POST /api/wardrobe/demo/run` 的 **30/30 核对点全部通过**（含剪裁撤回+通知、历史保留、返修闸门、B→C 换角全流程、冲突补制）；
   - 重置后 HTTP 全链路复现题目五个指定核查（争同件 409→改排解除；改前照冒充改后 422；配方缺项 422→补齐 200；返修中 prepare 409→闭环恢复；B→C 拦截→G-FY-03 全流程→R2 拍摄快照含 replacement）；
   - 持久化：新 TestClient 重开同一库，R2 快照仍为 C×G-FY-03。
   - 结果：**PASS=96 FAIL=0**。复跑：`cd backend && .venv/bin/python scripts/verify_wardrobe.py`。
2. **原连续性系统端到端脚本** `backend/scripts/verify_system.py`（同步更新账号清单断言为 9 个）：
   - 6 剧组 + 3 演员账号登录、错误密码/无 token 拒绝；`POST /api/demo/run` 18 个核对点全通过；
   - 模拟引擎 `full=240 / reuse=20 / reused=220`；角色权限、短理由/跨场次例外 422；持久化；
   - 重置后未停机语义与开机许可闸门。结果：**PASS=70 FAIL=0**（服装域新增表与重置逻辑未造成回归）。
   - 复跑：`cd backend && .venv/bin/python scripts/verify_system.py`。
3. **前端构建**：`cd frontend && npm run build`（`tsc --noEmit` 严格模式 + Vite）成功，49 个模块，
   产物 `dist/index.html`、`dist/assets/index-*.css`（26.93 kB）、`index-*.js`（322.33 kB），
   `dist/images/` 含原有 8 张与新增 4 张服装 SVG（wardrobe-coat/fitting/frame/damage）。
4. **真实 HTTP 单端口联调**：用 `.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000` 启动（托管刚构建的 dist）后 curl 实测：
   `/api/health` 200 `{"ok":true}`；`/` 200 `text/html`；`/images/wardrobe-coat.svg` 200 `image/svg+xml`；`/docs` 200；
   `wardrobe` 登录后 `GET /api/wardrobe/state` 返回 A/B/C、三件衣件、10 槽位、`calc6.shared=80`；
   真实 HTTP 调用 `POST /api/wardrobe/demo/run`（2.25 s）返回 **all_checkpoints_passed=true、30/30**、
   `consistency.ok=true`、10/10 槽位 shot、工时 `{initial:30, switch:60, produce:60, cut:20, repair:15}`。

> 说明：当前交付环境未提供 Docker CLI 与浏览器，因此 Docker 镜像未在本环境实际构建、未做浏览器自动化点击；
> Dockerfile/Compose 按标准多阶段与官方基础镜像编写（前端在镜像内重新 `npm run build`，后端 `COPY backend/app`
> 已包含 wardrobe 全部新模块，无需新增依赖），前端已通过严格类型检查与生产构建、后端已通过 166 项 TestClient/HTTP 断言与真实 uvicorn 联调。

---

## 十、目录结构

```
/workspace/160-feature-4
├── Dockerfile                # 多阶段：node 构建前端 + python 运行后端并托管静态文件
├── docker-compose.yml        # 一键启动 + SQLite 持久化卷 + 健康检查
├── .dockerignore / .gitignore
├── README.md
├── backend/
│   ├── requirements.txt / requirements-dev.txt
│   ├── data/                 # 运行时 SQLite（自动创建；verify*.db 为验证脚本临时库）
│   ├── scripts/
│   │   ├── verify_system.py      # 原连续性系统端到端验证（PASS=70）
│   │   └── verify_wardrobe.py    # 服装专项端到端验证（PASS=96）
│   └── app/
│       ├── main.py           # FastAPI 入口、CORS、启动播种（含服装基线幂等补齐）、静态托管、/docs
│       ├── config.py / db.py / security.py / deps.py
│       ├── models.py         # 全部 ORM 模型（连续性 12 表 + 服装域 14 表）
│       ├── serializers.py    # 主线 ORM → 前端字典
│       ├── continuity.py     # 协议引擎：状态求值/变化传播/许可/回看原语
│       ├── services.py       # 主线业务操作（确认/变化/开停机/复核/例外/改场）
│       ├── views.py         # board/todos/review 聚合
│       ├── simulation.py     # 12×20 协议量化模拟（含断言）
│       ├── seed.py           # 《灯下碎杯》剧本、9 账号、资产、36 要求、12 镜头、拍摄日；重置逻辑
│       ├── wardrobe.py       # 服装域引擎：时钟/工时计算器/区间核对/工单状态机/闸门/撤回/一致性/聚合
│       ├── wardrobe_seed.py  # 服装专项基线：A/B/C、款式区间、G-FY-01/02/03 与结构、10 槽位
│       ├── wardrobe_demo.py  # 服装专项一键演示编排（30 核对点，走真实服务层+时钟）
│       ├── demo.py           # 主线一键规定演示编排（18 核对点报告）
│       └── routers/
│           ├── auth.py / meta.py / board.py / takes.py / demo.py
│           └── wardrobe.py   # 服装专项全部 /api/wardrobe 端点与角色鉴权
└── frontend/
    ├── package.json / vite.config.ts / tsconfig.json / index.html
    ├── public/images/*.svg   # 12 张自制示意图（原 8 张 + wardrobe-coat/fitting/frame/damage 4 张）
    └── src/
        ├── main.tsx / App.tsx / api.ts / types.ts / auth.tsx / useDay.ts / styles.css
        ├── components/       # Layout、common(Modal/Pill/Lightbox…)、DemoReport
        └── pages/           # Login / Dashboard / Script / Board / Takes / Exceptions / Review /
                             # Simulation / Wardrobe（服装五标签角色工作台）
```

---

## 十一、设计边界

- 本系统是**片场连续性管理与核对工具**，不连接任何摄影机/采集设备；“开拍/停机/准备”是系统中的登记动作。
- 数据库为开发/演示用 SQLite（本地文件），账号体系为本地 token，不应用于生产多租户部署；
  `ccdev` PostgreSQL/Redis 为题目环境预装服务，本任务按需求选用 SQLite，未使用它们。
- 所有演示数据（含服装专项 A/B/C 的尺寸与衣件）均为**虚构**；尺寸仅用于款式允许区间与可逆配方核对，
  **不推断任何真实人体健康标准**；SVG 示意图为程序生成的占位美术，用于连续性/证据对照，不替代现场照片。
- 服装专项只实现**共用可逆衣件**一种制作分配机制；固定到人机制仅存在于工时对比计算器，不是可操作的第二套分配。
  系统不会用修改拍摄实绩/快照的方式掩盖同件冲突；已拍条次与历史合身事实只追加、不改写。
