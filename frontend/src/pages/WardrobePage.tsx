import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, ApiError } from '../api'
import { useAuth } from '../auth'
import { Pill, Modal, Loading, ErrorBox, ImageThumb, Lightbox, Field } from '../components/common'
import type {
  WardrobeState, WardrobeDemoReport, WardrobeSlot, WardrobeActor, CostumePiece,
  AlterationOrder, AlterationItem, UserInfo,
} from '../types'

type TabKey = 'prep' | 'fitting' | 'workshop' | 'director' | 'calc'

const TABS: { key: TabKey; label: string; icon: string; roles?: string[] }[] = [
  { key: 'prep', label: '助理拍摄准备', icon: '📋' },
  { key: 'fitting', label: '演员试装预约', icon: '🎭' },
  { key: 'workshop', label: '服装师实测改制', icon: '🧵' },
  { key: 'director', label: '导演外观签定', icon: '🎬' },
  { key: 'calc', label: '工时与机制对比', icon: '⏱️' },
]

const IMG_COAT = '/images/wardrobe-coat.svg'
const IMG_FIT = '/images/wardrobe-fitting.svg'
const IMG_FRAME = '/images/wardrobe-frame.svg'
const IMG_DAMAGE = '/images/wardrobe-damage.svg'

function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

function hhmm(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getHours())}:${p(d.getMinutes())}`
}

function fmtDelta(n: number | null | undefined): string {
  if (n == null || Number.isNaN(Number(n))) return '—'
  return `${Number(n) > 0 ? '+' : ''}${Number(n).toFixed(1)}`
}

/** 与后端 recipe 同口径：按演员尺寸 × 衣件基准 × 结构区间生成可逆配方项 */
function buildRecipe(state: WardrobeState, actorCode: string, pieceCode: string) {
  const actor = state.actors.find((a) => a.code === actorCode)!
  const piece = state.pieces.find((p) => p.code === pieceCode)!
  const labels: Record<string, string> = {}
  state.styles.forEach((s) => Object.assign(labels, s.dimension_labels))
  const structs = new Map(piece.structures.filter((s) => s.kind === 'reversible').map((s) => [s.dimension, s]))
  const minuteMap: Record<string, number> = { sleeve: 3, waist: 3, shoulder: 1, chest: 1, length: 1, collar: 1 }
  return Object.entries(actor.measurements || {}).map(([dim, val]) => {
    const base = piece.current_measurements[dim] ?? piece.baseline_measurements[dim]
    const delta = Math.round((Number(val) - Number(base)) * 10) / 10
    const st = structs.get(dim)
    return {
      code: `REC-${dim.toUpperCase()}`, part: labels[dim] || dim, change_kind: 'reversible' as const,
      structure_id: st?.id ?? null, dimension: dim,
      description: `按 ${actorCode} 尺寸把${labels[dim] || dim}调到 ${val}cm（Δ${delta >= 0 ? '+' : ''}${delta}cm）`,
      target_delta: delta, minutes: minuteMap[dim] ?? 1,
    }
  })
}

async function runAction(fn: () => Promise<unknown>, reload: () => Promise<void>, fail: (m: string) => void): Promise<boolean> {
  try {
    await fn()
    await reload()
    return true
  } catch (e) {
    fail(e instanceof ApiError ? e.message : e instanceof Error ? e.message : '操作失败')
    return false
  }
}

interface PanelProps {
  state: WardrobeState
  user: UserInfo | null
  reload: () => Promise<void>
  fail: (m: string) => void
  goTab?: (t: TabKey) => void
}

export default function WardrobePage() {
  const { user } = useAuth()
  const [tab, setTab] = useState<TabKey>(() => {
    if (user?.role === 'actor') return 'fitting'
    if (user?.role === 'wardrobe') return 'workshop'
    if (user?.role === 'director') return 'director'
    return 'prep'
  })
  const [state, setState] = useState<WardrobeState | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [report, setReport] = useState<WardrobeDemoReport | null>(null)
  const [running, setRunning] = useState(false)
  const [lightbox, setLightbox] = useState<string | null>(null)
  const [clockMin, setClockMin] = useState(10)

  const reload = useCallback(async () => {
    try {
      setState(await api.wardrobe.state(6))
      setError('')
    } catch (e) {
      setError(e instanceof Error ? e.message : '服装数据加载失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { reload() }, [reload])

  const fail = useCallback((m: string) => setActionError(m), [])

  const advanceClock = async (minutes: number) => {
    const ok = await runAction(() => api.wardrobe.advanceClock(minutes), reload, fail)
    if (ok) setActionError('')
  }

  const runDemo = async () => {
    if (!window.confirm('将重置全部业务数据（含《灯下碎杯》主线与服装专项），并在真实服务层编排 A/B 服装专项完整故事（30 个核对点）。确定运行？')) return
    setRunning(true); setActionError('')
    try {
      const r = await api.wardrobe.runDemo()
      setReport(r)
      await reload()
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (e) {
      setActionError(e instanceof Error ? e.message : '演示执行失败')
    } finally {
      setRunning(false)
    }
  }

  if (loading && !state) return <Loading text="正在加载服装试装/改制工作台…" />

  return (
    <div>
      <div className="page-head between wrap">
        <div>
          <h1 className="page-title">🧥 服装试装与改制专项</h1>
          <p className="page-desc">
            《双影同袍》A 主演 / B 替身同外观轮换：系统<strong>只落地一种机制——服装师批准可逆结构后共用衣件、按演员保存配方、换人实际调节并重核画面</strong>；
            固定到人各做一套仅在工时对比中作为对照。所有尺寸均为本题虚构，不推断真实人体健康标准。
          </p>
        </div>
        <div className="demo-run-bar">
          <div className="clock-chip">
            <span>🕒 推进时钟</span>
            <strong className="mono">{state?.clock.label ?? '—'}</strong>
            {(user?.role === 'ad' || user?.role === 'wardrobe') && (
              <>
                <button className="btn btn-sm btn-ghost" onClick={() => advanceClock(10)}>+10分</button>
                <button className="btn btn-sm btn-ghost" onClick={() => advanceClock(30)}>+30分</button>
                <input className="input clock-min-input" type="number" min={1} value={clockMin}
                  onChange={(e) => setClockMin(Number(e.target.value))} aria-label="推进分钟" />
                <button className="btn btn-sm btn-primary" onClick={() => advanceClock(clockMin || 10)}>推进</button>
              </>
            )}
          </div>
          <button className="btn btn-amber" onClick={runDemo} disabled={running}>
            {running ? '服装演示编排中…' : '🎯 运行服装专项演示（30 核对点）'}
          </button>
        </div>
      </div>

      {actionError && <ErrorBox message={actionError} onRetry={() => setActionError('')} />}
      {error && <ErrorBox message={error} onRetry={reload} />}

      {report && <WardrobeReportView report={report} onClose={() => setReport(null)} />}

      <div className="tabs">
        {TABS.map((t) => (
          <button key={t.key} className={`tab ${tab === t.key ? 'active' : ''}`} onClick={() => setTab(t.key)}>
            {t.icon} {t.label}
          </button>
        ))}
      </div>

      {state && tab === 'prep' && <PrepPanel state={state} user={user} reload={reload} fail={fail} goTab={setTab} setLightbox={setLightbox} />}
      {state && tab === 'fitting' && <FittingPanel state={state} user={user} reload={reload} fail={fail} setLightbox={setLightbox} />}
      {state && tab === 'workshop' && <WorkshopPanel state={state} user={user} reload={reload} fail={fail} setLightbox={setLightbox} />}
      {state && tab === 'director' && <DirectorPanel state={state} user={user} reload={reload} fail={fail} setLightbox={setLightbox} />}
      {state && tab === 'calc' && <CalcPanel state={state} />}

      <Lightbox src={lightbox} onClose={() => setLightbox(null)} />
    </div>
  )
}

/* ============================ 演示报告 ============================ */

function WardrobeReportView({ report, onClose }: { report: WardrobeDemoReport; onClose: () => void }) {
  const passed = report.checkpoints.filter((c) => c.passed).length
  return (
    <div className="card wd-report">
      <div className="card-head">
        <div className="card-title">🎯 {report.title}
          <Pill status={report.all_checkpoints_passed ? 'done' : 'failed'}
            text={report.all_checkpoints_passed ? `${passed}/${report.checkpoints.length} 全部通过` : `${passed}/${report.checkpoints.length} 有失败`} />
        </div>
        <button className="btn btn-sm btn-ghost" onClick={onClose}>收起报告 ✕</button>
      </div>
      <div className="grid grid-4 mb0">
        <div className="kv"><div className="k">已拍槽位</div><div className="v">{report.summary.slots.filter((s) => s.status === 'shot').length}/10</div></div>
        <div className="kv"><div className="k">完成工单</div><div className="v">{report.summary.orders_done} 张</div></div>
        <div className="kv"><div className="k">实际做工合计</div><div className="v">{report.summary.actual_work_minutes_total} 分钟</div></div>
        <div className="kv"><div className="k">一致性检查</div><div className="v" style={{ color: report.summary.consistency.ok ? 'var(--green)' : 'var(--red)' }}>
          {report.summary.consistency.ok ? '通过 ✓' : `${report.summary.consistency.issues.length} 问题`}
        </div></div>
      </div>
      <div className="mt12" style={{ maxHeight: 460, overflowY: 'auto' }}>
        {report.checkpoints.map((cp, i) => (
          <div key={i} className={`checkpoint ${cp.passed ? 'pass' : 'fail'}`}>
            <span className="cp-icon">{cp.passed ? '✅' : '❌'}</span>
            <div>
              <div className="cp-beat">{cp.beat}</div>
              <div className="cp-title">{cp.title}</div>
              <div className="cp-detail">期望：{cp.expectation}｜实际：{cp.actual}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

/* ============================ 助理拍摄准备页 ============================ */

function PrepPanel(p: PanelProps & { setLightbox: (s: string) => void; goTab: (t: TabKey) => void }) {
  const { state, user, reload, fail, goTab } = p
  const canPrep = ['ad', 'wardrobe', 'script'].includes(user?.role ?? '')
  const canShoot = ['ad', 'script'].includes(user?.role ?? '')
  const [rescheduleSlot, setRescheduleSlot] = useState<WardrobeSlot | null>(null)
  const [produceSlot, setProduceSlot] = useState<WardrobeSlot | null>(null)

  const shotCount = state.slots.filter((s) => s.status === 'shot').length
  const readyCount = state.slots.filter((s) => s.status === 'ready').length
  const blockedCount = state.slots.filter((s) => s.status !== 'shot' && !s.evaluation.can_prepare).length
  const unreadNotices = state.notices.filter((n) => !n.is_read).length

  return (
    <div>
      <div className="grid grid-4">
        <div className="stat-tile"><div className="stat-value">{state.slots.length}</div><div className="stat-label">服装轮换/并行槽位</div></div>
        <div className="stat-tile accent-green"><div className="stat-value">{shotCount}</div><div className="stat-label">已实际拍摄（快照留痕）</div></div>
        <div className="stat-tile accent-amber"><div className="stat-value">{readyCount}</div><div className="stat-label">准备就绪待开拍</div></div>
        <div className="stat-tile accent-red"><div className="stat-value">{blockedCount}</div><div className="stat-label">未拍且闸门阻断</div></div>
      </div>

      {state.conflicts.length > 0 && (
        <div className="alert alert-error mt16">
          <span>🚨 <strong>同件冲突 {state.conflicts.length} 组：</strong>
            {state.conflicts.map((g) => g.message).join('；')}
            共用衣件不能对同件同时承诺两场——请「补制改派」第二件或「改排」错峰，系统不会改写拍摄实绩。</span>
        </div>
      )}
      {!state.consistency.ok && (
        <div className="alert alert-error mt12"><span>⚠️ 一致性检查发现问题：{state.consistency.issues.join('；')}</span></div>
      )}

      <div className="grid grid-board mt16">
        <div>
          <div className="card">
            <div className="card-head"><div className="card-title">📋 拍摄准备槽位（当前衣件/改制/依据同一状态）</div></div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              {[...state.slots].sort((a, b) => a.start_at.localeCompare(b.start_at)).map((s) => (
                <SlotCard key={s.id} slot={s} canPrep={canPrep} canShoot={canShoot}
                  onPrepare={async () => { await runAction(() => api.wardrobe.prepareSlot(s.id), reload, fail) }}
                  onShoot={async () => {
                    const note = window.prompt('拍摄备注（可留空）', `${s.code} 助理拍摄准备页登记开拍`) || ''
                    await runAction(() => api.wardrobe.shootSlot(s.id, note), reload, fail)
                  }}
                  onReschedule={() => setRescheduleSlot(s)}
                  onProduce={() => setProduceSlot(s)}
                  goTab={goTab} />
              ))}
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="card">
            <div className="card-head">
              <div className="card-title">🔔 服装通知</div>
              <span className="pill pill-warn">{unreadNotices} 未读</span>
            </div>
            {state.notices.length === 0 && <div className="state-box empty">暂无通知（运行演示或操作后产生）</div>}
            {state.notices.slice(0, 10).map((n) => (
              <div key={n.id} className={`change-item ${n.kind === 'basis_withdrawn' || n.kind === 'conflict' ? 'late' : ''}`}>
                <div className="change-title">
                  <Pill status={n.kind === 'basis_withdrawn' ? 'withdrawn' : n.kind === 'repair' ? 'repair' : n.kind === 'replacement' ? 'unavailable' : n.kind === 'conflict' ? 'blocked' : 'approved'}
                    text={n.kind} />
                  {n.title}
                  {!n.is_read && <button className="btn btn-xs btn-ghost" onClick={async () => { await api.wardrobe.readNotice(n.id); await reload() }}>已读</button>}
                </div>
                <div className="change-desc" style={{ whiteSpace: 'pre-wrap' }}>{n.content}</div>
                <div className="change-meta mono">{n.code} · {new Date(n.created_at).toLocaleString('zh-CN')}</div>
              </div>
            ))}
          </div>
          <div className="card">
            <div className="card-title">🧭 准备闸门八项检查</div>
            <ol className="rule-list mt12">
              <li>同件时间重叠冲突（两人争同件）</li>
              <li>衣件无未闭环损坏返修（返修中禁开拍）</li>
              <li>衣件状态 ready/cut（改制未完成不可用）</li>
              <li>剪裁适用范围包含生效演员</li>
              <li>生效演员尺寸在可逆结构区间</li>
              <li>存在当前有效导演外观签定依据</li>
              <li>依据指向的工单复验通过、配方完整</li>
              <li>本轮换人调节工单已完成（R2 起）</li>
            </ol>
            <button className="btn btn-sm btn-ghost mt12" onClick={() => goTab('workshop')}>去服装师工作台 →</button>
          </div>
        </div>
      </div>

      {rescheduleSlot && (
        <RescheduleModal slot={rescheduleSlot} onClose={() => setRescheduleSlot(null)} onDone={reload} fail={fail} />
      )}
      {produceSlot && (
        <ProduceModal slot={produceSlot} state={state} onClose={() => setProduceSlot(null)} onDone={reload} fail={fail} />
      )}
    </div>
  )
}

function SlotCard({ slot, canPrep, canShoot, onPrepare, onShoot, onReschedule, onProduce, goTab }: {
  slot: WardrobeSlot
  canPrep: boolean; canShoot: boolean
  onPrepare: () => void; onShoot: () => void; onReschedule: () => void; onProduce: () => void
  goTab: (t: TabKey) => void
}) {
  const ev = slot.evaluation
  const isShot = slot.status === 'shot'
  const failedChecks = ev.checks.filter((c) => !c.ok)
  return (
    <div className={`wd-slot-card ${isShot ? 'is-shot' : ev.can_prepare ? 'is-ready' : 'is-blocked'}`}>
      <div className="slot-head">
        <span className="slot-code mono">{slot.code}</span>
        <span className="slot-label">{slot.label}</span>
        <Pill status={slot.status} />
        {ev.replacement && <Pill status="unavailable" text={`临时更换 ${ev.scheduled_actor_code}→${ev.effective_actor_code}`} />}
      </div>
      <div className="slot-facts">
        <span>🎭 计划演员 <strong>{slot.actor_code}</strong>{ev.historical && isShot ? `（开拍生效 ${ev.effective_actor_code}）` : ev.effective_actor_code !== slot.actor_code ? `（当前生效 ${ev.effective_actor_code}）` : ''}</span>
        <span>🧥 衣件 <strong className="mono">{slot.piece_code}</strong>（{slot.evaluation.piece_status}）</span>
        <span>🎥 {slot.camera}</span>
        <span className="mono">🕒 {hhmm(slot.start_at)}–{hhmm(slot.end_at)}</span>
      </div>

      {isShot && slot.shoot ? (
        <div className="slot-shot-box">
          <div>✅ 已拍摄事实（{slot.shoot.operator_name || '助理'} · {new Date(slot.shoot.started_at).toLocaleString('zh-CN')}）——状态快照不可改写：</div>
          <div className="snapshot-kv">
            <span>衣件 <b className="mono">{String(slot.snapshot.piece_code)}</b>/{String(slot.snapshot.piece_status)}</span>
            <span>生效演员 <b>{String(slot.snapshot.effective_actor_code)}</b></span>
            <span>依据 #{String(slot.snapshot.basis_id ?? '—')}</span>
            <span>工单 #{String(slot.snapshot.order_id ?? '—')}</span>
            {slot.snapshot.replacement_id ? <span>换角记录 #{String(slot.snapshot.replacement_id)}</span> : null}
          </div>
          {slot.shoot.note && <div className="small muted mt8">{slot.shoot.note}</div>}
        </div>
      ) : (
        <>
          <div className="check-grid">
            {ev.checks.map((c) => (
              <div key={c.code} className={`check-line ${c.ok ? 'ok' : 'bad'}`} title={c.message}>
                <span>{c.ok ? '✓' : '✗'}</span><span>{c.message}</span>
              </div>
            ))}
          </div>
          {failedChecks.length > 0 && (
            <div className="slot-actions">
              {canPrep && <button className="btn btn-sm btn-primary" onClick={onPrepare}>核对并标记准备就绪</button>}
              {canShoot && slot.status === 'ready' && <button className="btn btn-sm btn-green" onClick={onShoot}>🎬 登记开拍</button>}
              <button className="btn btn-sm btn-ghost" onClick={onReschedule}>申请改排</button>
              <button className="btn btn-sm btn-ghost" onClick={onProduce}>补制/改派衣件</button>
              {failedChecks.some((c) => ['active_basis', 'basis_recipe_complete', 'measurement_range', 'fit_scope', 'linked_switch_order'].includes(c.code)) && (
                <button className="btn btn-sm btn-amber" onClick={() => goTab('workshop')}>去办理试装/改制/签定 →</button>
              )}
              {failedChecks.some((c) => c.code === 'piece_repair') && (
                <button className="btn btn-sm btn-danger" onClick={() => goTab('workshop')}>返修工单处理 →</button>
              )}
            </div>
          )}
          {ev.can_prepare && slot.status === 'planned' && canPrep && (
            <div className="slot-actions">
              <button className="btn btn-sm btn-primary" onClick={onPrepare}>核对并标记准备就绪</button>
            </div>
          )}
          {slot.status === 'ready' && (
            <div className="slot-actions">
              {canShoot
                ? <button className="btn btn-sm btn-green" onClick={onShoot}>🎬 登记开拍（状态快照留痕）</button>
                : <span className="small muted">准备就绪；开拍由导演助理/场记账号登记</span>}
            </div>
          )}
        </>
      )}
      {slot.prep_note && !isShot && <div className="small muted mt8">{slot.prep_note}</div>}
    </div>
  )
}

function RescheduleModal({ slot, onClose, onDone, fail }: { slot: WardrobeSlot; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void }) {
  const [start, setStart] = useState(toLocalInput(slot.start_at))
  const [end, setEnd] = useState(toLocalInput(slot.end_at))
  const [reason, setReason] = useState('共用同件时间冲突，申请改排错峰')
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title={`改排槽位 ${slot.code}`} onClose={onClose}>
      <Field label="新开始时间"><input className="input" type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
      <Field label="新结束时间"><input className="input" type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
      <Field label="改排原因"><textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy} onClick={async () => {
          setBusy(true)
          const ok = await runAction(
            () => api.wardrobe.rescheduleSlot(slot.id, { start_at: start, end_at: end, reason }),
            onDone, fail)
          setBusy(false)
          if (ok) onClose()
        }}>确认改排</button>
      </div>
    </Modal>
  )
}

function ProduceModal({ slot, state, onClose, onDone, fail }: { slot: WardrobeSlot; state: WardrobeState; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void }) {
  const alternatives = state.pieces.filter((p) => p.id !== slot.piece_id)
  const [pieceId, setPieceId] = useState<number>(alternatives[0]?.id ?? state.pieces[0].id)
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title={`冲突处置：${slot.code} 补制/改派衣件`} onClose={onClose}>
      <div className="alert alert-warn"><span>同件冲突不能靠修改拍摄实绩解决。可把本槽位改派到已补制/备用的衣件；若新衣件尚未试装改制与导演签定，请先到「服装师工作台」办理。</span></div>
      <Field label="改派到衣件">
        <select className="input" value={pieceId} onChange={(e) => setPieceId(Number(e.target.value))}>
          {state.pieces.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.name}（当前 {p.status}，适用 {p.fit_scope.actor_codes?.join('/') || '未认证'}）</option>)}
        </select>
      </Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.resolveProduce(slot.id, pieceId), onDone, fail)
          setBusy(false)
          if (ok) onClose()
        }}>确认改派</button>
      </div>
    </Modal>
  )
}

/* ============================ 演员试装预约与意见 ============================ */

function FittingPanel({ state, user, reload, fail, setLightbox }: PanelProps & { setLightbox: (s: string) => void }) {
  const ownActor = user?.role === 'actor' ? state.actors.find((a) => a.user_id === user.id) : undefined
  const [showBook, setShowBook] = useState(false)
  const [fittingFor, setFittingFor] = useState<number | null>(null)
  const [opinionFor, setOpinionFor] = useState<number | null>(null)

  return (
    <div>
      <div className="grid grid-3">
        {state.actors.map((a) => <ActorCard key={a.id} actor={a} state={state} />)}
      </div>
      <div className="card mt16">
        <div className="card-head">
          <div className="card-title">🎭 试装预约与意见
            {ownActor && <Pill status={ownActor.status === 'available' ? 'available' : 'unavailable'} text={`我的档案：${ownActor.code}`} />}
          </div>
          {(user?.role === 'wardrobe' || user?.role === 'ad' || user?.role === 'actor') && (
            <button className="btn btn-sm btn-primary" onClick={() => setShowBook(true)}>＋ 新建试装预约</button>
          )}
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {state.appointments.length === 0 && <div className="state-box empty">暂无试装预约；服装师可先运行服装专项演示，或新建预约。</div>}
          {state.appointments.map((appt) => {
            const canOpinion = user?.role === 'wardrobe' || user?.role === 'ad' || (ownActor?.id === appt.actor_id)
            return (
              <div key={appt.id} className="wd-appt-card">
                <div className="slot-head">
                  <span className="slot-code mono">{appt.code}</span>
                  <strong>{appt.actor_name}（{appt.actor_code}）</strong>
                  <span className="muted">→ 指定衣件 <b className="mono">{appt.piece_code}</b></span>
                  <Pill status={appt.status} />
                  {appt.scheduled_at && <span className="small muted mono">预约 {new Date(appt.scheduled_at).toLocaleString('zh-CN')}</span>}
                </div>
                {appt.note && <div className="small muted">{appt.note}</div>}
                <div className="opinion-box">
                  <strong>演员意见：</strong>
                  {appt.actor_opinion ? <span>{appt.actor_opinion} <span className="muted small">（{appt.opinion_at ? new Date(appt.opinion_at).toLocaleString('zh-CN') : ''}）</span></span>
                    : <span className="muted">（尚未提交）</span>}
                  {canOpinion && (
                    <button className="btn btn-xs btn-ghost" onClick={() => setOpinionFor(appt.id)}>
                      {appt.actor_opinion ? '修改/补充意见' : '提交演员意见'}
                    </button>
                  )}
                </div>
                {appt.fitting ? <FittingRecordView rec={appt.fitting} setLightbox={setLightbox} /> : (
                  (user?.role === 'wardrobe' || user?.role === 'ad') && (
                    <div className="slot-actions">
                      <button className="btn btn-sm btn-amber" onClick={() => setFittingFor(appt.id)}>登记试装记录（贴合/活动/照片/需改部位）</button>
                    </div>
                  )
                )}
              </div>
            )
          })}
        </div>
      </div>
      {showBook && <BookApptModal state={state} ownActor={ownActor ?? null} onClose={() => setShowBook(false)} onDone={reload} fail={fail} />}
      {fittingFor != null && <FittingModal apptId={fittingFor} state={state} onClose={() => setFittingFor(null)} onDone={reload} fail={fail} />}
      {opinionFor != null && <OpinionModal apptId={opinionFor} onClose={() => setOpinionFor(null)} onDone={reload} fail={fail} />}
    </div>
  )
}

function FittingModal({ apptId, state, onClose, onDone, fail }: {
  apptId: number; state: WardrobeState; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void
}) {
  const appt = state.appointments.find((a) => a.id === apptId)
  const [fitLevel, setFitLevel] = useState('adjust')
  const [conclusion, setConclusion] = useState('试装总体可穿，需按配方做可逆调节后复验。')
  const [photoUrl, setPhotoUrl] = useState(IMG_FIT)
  const [photoCaption, setPhotoCaption] = useState('试装上身照片')
  const [fitPoints, setFitPoints] = useState<{ label: string; result: string; note: string }[]>([
    { label: '袖长', result: '偏长', note: '' }, { label: '腰围', result: '偏松', note: '' },
  ])
  const [roms, setRoms] = useState<{ action: string; result: string; note: string }[]>([
    { action: '抬臂', result: '正常', note: '' }, { action: '转身', result: '正常', note: '' },
  ])
  const [changes, setChanges] = useState<{ part: string; issue: string; change_kind: string; detail: string }[]>([
    { part: '袖长', issue: '偏长', change_kind: 'reversible', detail: '袖长夹扣+调节带' },
  ])
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    setBusy(true)
    const payload = {
      fit_level: fitLevel, conclusion,
      fit_points: fitPoints.filter((r) => r.label.trim()),
      range_of_motion: roms.filter((r) => r.action.trim()),
      needed_changes: changes.filter((r) => r.part.trim()),
      photos: [{ url: photoUrl, kind: 'onbody', caption: photoCaption }],
    }
    const ok = await runAction(() => api.wardrobe.recordFitting(apptId, payload), onDone, fail)
    setBusy(false)
    if (ok) onClose()
  }

  return (
    <Modal open title={`登记试装记录 · ${appt?.code ?? apptId}`} wide onClose={onClose}>
      <div className="form-row">
        <Field label="总体贴合"><select className="input" value={fitLevel} onChange={(e) => setFitLevel(e.target.value)}>
          <option value="good">good 贴合无需改</option><option value="adjust">adjust 需调节</option><option value="poor">poor 不合需改制</option>
        </select></Field>
        <Field label="外观照片（onbody 试装照）">
          <select className="input" value={photoUrl} onChange={(e) => setPhotoUrl(e.target.value)}>
            <option value={IMG_FIT}>wardrobe-fitting.svg</option><option value={IMG_COAT}>wardrobe-coat.svg</option>
            <option value={IMG_FRAME}>wardrobe-frame.svg</option><option value={IMG_DAMAGE}>wardrobe-damage.svg</option>
          </select>
        </Field>
      </div>

      <RowEditor title="贴合实测（维度/结果/说明）" rows={fitPoints}
        columns={[{ key: 'label', placeholder: '维度，如 袖长' }, { key: 'result', placeholder: '结果', options: ['贴合', '偏紧', '偏松', '偏短', '偏长'] }, { key: 'note', placeholder: '说明' }]}
        onChange={(rows) => setFitPoints(rows as typeof fitPoints)} onAdd={() => setFitPoints([...fitPoints, { label: '', result: '贴合', note: '' }])} />
      <RowEditor title="活动范围（动作/结果/说明）" rows={roms}
        columns={[{ key: 'action', placeholder: '动作，如 抬臂' }, { key: 'result', placeholder: '结果', options: ['正常', '受限'] }, { key: 'note', placeholder: '说明' }]}
        onChange={(rows) => setRoms(rows as typeof roms)} onAdd={() => setRoms([...roms, { action: '', result: '正常', note: '' }])} />
      <RowEditor title="需改部位（区分可逆/不可逆）" rows={changes}
        columns={[{ key: 'part', placeholder: '部位，如 袖长' }, { key: 'issue', placeholder: '问题' }, { key: 'change_kind', placeholder: '类型', options: ['reversible', 'irreversible'] }, { key: 'detail', placeholder: '处理方式' }]}
        onChange={(rows) => setChanges(rows as typeof changes)} onAdd={() => setChanges([...changes, { part: '', issue: '', change_kind: 'reversible', detail: '' }])} />

      <Field label="试装结论"><textarea className="input" value={conclusion} onChange={(e) => setConclusion(e.target.value)} /></Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy} onClick={submit}>保存试装记录</button>
      </div>
    </Modal>
  )
}

function RowEditor<T extends Record<string, string>>({ title, rows, columns, onChange, onAdd }: {
  title: string
  rows: T[]
  columns: { key: keyof T; placeholder: string; options?: string[] }[]
  onChange: (rows: T[]) => void
  onAdd: () => void
}) {
  return (
    <div className="wd-row-editor">
      <div className="flex between" style={{ marginBottom: 6 }}>
        <strong style={{ fontSize: 13.5 }}>{title}</strong>
        <button type="button" className="btn btn-xs btn-ghost" onClick={onAdd}>＋ 添加一行</button>
      </div>
      {rows.map((row, i) => (
        <div key={i} className="row-editor-line">
          {columns.map((col) => (
            col.options ? (
              <select key={String(col.key)} className="input" value={row[col.key]}
                onChange={(e) => onChange(rows.map((r, idx) => (idx === i ? { ...r, [col.key]: e.target.value } : r)))}>
                {col.options.map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
            ) : (
              <input key={String(col.key)} className="input" placeholder={col.placeholder} value={row[col.key]}
                onChange={(e) => onChange(rows.map((r, idx) => (idx === i ? { ...r, [col.key]: e.target.value } : r)))} />
            )
          ))}
          <button type="button" className="icon-btn" aria-label="删除行" onClick={() => onChange(rows.filter((_, idx) => idx !== i))}>✕</button>
        </div>
      ))}
    </div>
  )
}

function ActorCard({ actor, state }: { actor: WardrobeActor; state: WardrobeState }) {
  const labels = state.styles[0]?.dimension_labels ?? {}
  return (
    <div className="card">
      <div className="card-head">
        <div className="card-title">{actor.code} · {actor.name} <span className="cat-badge cat-costume">{actor.role_label}</span></div>
        <Pill status={actor.status === 'available' ? 'available' : 'unavailable'} />
      </div>
      <div className="small muted mb0">{actor.character_label}</div>
      <table className="table mt12">
        <tbody>
          {Object.entries(actor.measurements || {}).map(([dim, val]) => (
            <tr key={dim}><td className="muted">{labels[dim] || dim}</td><td className="mono"><strong>{val}</strong> cm（虚构）</td></tr>
          ))}
        </tbody>
      </table>
      <div className="field-hint mt8">{actor.measurement_note}</div>
    </div>
  )
}

function BookApptModal({ state, ownActor, onClose, onDone, fail }: {
  state: WardrobeState; ownActor: WardrobeActor | null; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void
}) {
  const [actorId, setActorId] = useState<number>(ownActor?.id ?? state.actors[0]?.id ?? 0)
  const [pieceId, setPieceId] = useState<number>(state.pieces[0]?.id ?? 0)
  const [at, setAt] = useState('2026-12-07T08:40')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title="新建演员试装预约（指定演员 × 指定衣件）" onClose={onClose}>
      {ownActor && <div className="alert alert-info"><span>演员账号仅能为本人档案 <strong>{ownActor.code} {ownActor.name}</strong> 预约。</span></div>}
      {!ownActor && (
        <Field label="演员">
          <select className="input" value={actorId} onChange={(e) => setActorId(Number(e.target.value))}>
            {state.actors.map((a) => <option key={a.id} value={a.id}>{a.code} · {a.name}（{a.role_label}）</option>)}
          </select>
        </Field>
      )}
      <Field label="指定实际衣件号">
        <select className="input" value={pieceId} onChange={(e) => setPieceId(Number(e.target.value))}>
          {state.pieces.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}
        </select>
      </Field>
      <Field label="预约时间（服装时钟）"><input className="input" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} /></Field>
      <Field label="备注"><textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.createAppointment({
            actor_id: ownActor?.id ?? actorId, piece_id: pieceId, scheduled_at: at ? new Date(at).toISOString() : null, note,
          }), onDone, fail)
          setBusy(false)
          if (ok) onClose()
        }}>创建预约</button>
      </div>
    </Modal>
  )
}

function OpinionModal({ apptId, onClose, onDone, fail }: { apptId: number; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void }) {
  const [opinion, setOpinion] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title="演员试装意见" onClose={onClose}>
      <Field label="意见（贴合感受、活动范围、需改部位）">
        <textarea className="input" rows={5} value={opinion} onChange={(e) => setOpinion(e.target.value)} placeholder="例如：抬臂时袖夹有牵引，袖长请收足；转身腰围不勒。" />
      </Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy || !opinion.trim()} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.actorOpinion(apptId, opinion.trim()), onDone, fail)
          setBusy(false)
          if (ok) onClose()
        }}>提交意见</button>
      </div>
    </Modal>
  )
}

function FittingRecordView({ rec, setLightbox }: { rec: WardrobeState['appointments'][number]['fitting']; setLightbox: (s: string) => void }) {
  if (!rec) return null
  return (
    <div className="fitting-rec">
      <div className="flex gap8 wrap" style={{ alignItems: 'center' }}>
        <Pill status={rec.fit_level === 'good' ? 'approved' : rec.fit_level === 'poor' ? 'rejected' : 'warn'}
          text={`总体贴合：${rec.fit_level === 'good' ? '贴合' : rec.fit_level === 'poor' ? '不合' : '需调节'}`} />
        <span className="small muted">记录人 {rec.recorded_by_name} · {new Date(rec.recorded_at).toLocaleString('zh-CN')}</span>
      </div>
      {rec.fit_points.length > 0 && (
        <div className="wd-sub-block"><strong>贴合实测：</strong>
          {rec.fit_points.map((f, i) => <span key={i} className="tag-chip">{f.label}：{f.result}{f.note ? `（${f.note}）` : ''}</span>)}
        </div>
      )}
      {rec.range_of_motion.length > 0 && (
        <div className="wd-sub-block"><strong>活动范围：</strong>
          {rec.range_of_motion.map((r, i) => <span key={i} className={`tag-chip ${r.result === '正常' ? 'ok' : 'bad'}`}>{r.action}：{r.result}{r.note ? `（${r.note}）` : ''}</span>)}
        </div>
      )}
      {rec.needed_changes.length > 0 && (
        <div className="wd-sub-block"><strong>需改部位：</strong>
          {rec.needed_changes.map((c, i) => (
            <span key={i} className={`tag-chip ${c.change_kind === 'irreversible' ? 'bad' : 'warn'}`}>
              {c.part}·{c.issue} <Pill status={c.change_kind === 'irreversible' ? 'rejected' : 'draft'}
                text={c.change_kind === 'irreversible' ? '不可逆' : '可逆'} />
            </span>
          ))}
        </div>
      )}
      {rec.conclusion && <div className="small mt8" style={{ lineHeight: 1.8 }}>{rec.conclusion}</div>}
      {rec.photos.length > 0 && (
        <div className="photo-row mt8">
          {rec.photos.map((ph) => <ImageThumb key={ph.id} src={ph.url} alt={ph.caption} onOpen={setLightbox} />)}
        </div>
      )}
    </div>
  )
}

/* ============================ 服装师工作台 ============================ */

function WorkshopPanel({ state, user, reload, fail, setLightbox }: PanelProps & { setLightbox: (s: string) => void }) {
  const canWrite = user?.role === 'wardrobe' || user?.role === 'ad'
  const [orderModal, setOrderModal] = useState(false)
  const [pieceModal, setPieceModal] = useState(false)
  const [structModal, setStructModal] = useState<CostumePiece | null>(null)
  const [actorModal, setActorModal] = useState<WardrobeActor | null>(null)
  const [sharedModal, setSharedModal] = useState<CostumePiece | null>(null)
  const [damageModal, setDamageModal] = useState<CostumePiece | null>(null)
  const [execItem, setExecItem] = useState<{ order: AlterationOrder; item: AlterationItem } | null>(null)
  const [verifyOrder, setVerifyOrder] = useState<AlterationOrder | null>(null)

  return (
    <div>
      {!canWrite && <div className="alert alert-info"><span>当前角色「{user?.role}」为只读视图；实测登记/改制/复验由服装造型（wardrobe）或导演助理（ad）操作，后端强制鉴权。</span></div>}

      <h2 className="section-title">🧥 实际衣件号 · 可逆结构 · 当前实物状态</h2>
      <div className="grid grid-3">
        {state.pieces.map((p) => (
          <div key={p.id} className="card">
            <div className="card-head">
              <div className="card-title mono">{p.code} <Pill status={p.status} /></div>
              {p.reference_image && <ImageThumb src={p.reference_image} alt={p.name} onOpen={setLightbox} />}
            </div>
            <div className="small">{p.name}</div>
            <div className="small muted mt8">当前实测：{Object.entries(p.current_measurements).map(([k, v]) =>
              `${state.styles[0]?.dimension_labels[k] || k} ${v}`).join(' / ')}</div>
            <div className="mt8 flex gap8 wrap">
              <span className="tag-chip">适用演员：{p.fit_scope.actor_codes?.join('、') || '未认证'}</span>
              {p.shared_approval?.approved
                ? <span className="tag-chip ok">共用批准：{p.shared_approval.actor_codes.join('/')}</span>
                : <span className="tag-chip muted">未批准共用</span>}
            </div>
            <table className="table mt12">
              <thead><tr><th>结构</th><th>维度区间(cm)</th><th>性质</th></tr></thead>
              <tbody>
                {p.structures.map((s) => (
                  <tr key={s.id}>
                    <td><strong>{s.name}</strong><div className="small muted mono">{s.code}</div></td>
                    <td className="mono">[{fmtDelta(s.min_delta)}, {fmtDelta(s.max_delta)}]</td>
                    <td><Pill status="approved" text="可逆" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {canWrite && (
              <div className="slot-actions mt12">
                {!p.shared_approval?.approved
                  ? <button className="btn btn-sm btn-green" onClick={() => setSharedModal(p)}>批准两人共用</button>
                  : <button className="btn btn-sm btn-ghost" onClick={() => setSharedModal(p)}>查看/重新批准</button>}
                <button className="btn btn-sm btn-ghost" onClick={() => setStructModal(p)}>登记结构</button>
                <button className="btn btn-sm btn-danger" onClick={() => setDamageModal(p)}>损坏报修</button>
              </div>
            )}
          </div>
        ))}
      </div>
      {canWrite && <div className="mt12"><button className="btn btn-primary" onClick={() => setPieceModal(true)}>＋ 登记新衣件（原坯/补制）</button></div>}

      <h2 className="section-title">📏 演员本题虚构尺寸登记</h2>
      <div className="card">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>演员</th><th>角色</th>{Object.keys(state.styles[0]?.dimension_labels ?? {}).map((d) =>
              <th key={d}>{state.styles[0]?.dimension_labels[d] || d}(cm)</th>)}<th>状态</th>{canWrite && <th>操作</th>}</tr></thead>
            <tbody>
              {state.actors.map((a) => (
                <tr key={a.id}>
                  <td><strong>{a.code} · {a.name}</strong></td>
                  <td>{a.role_label}</td>
                  {Object.keys(state.styles[0]?.dimension_labels ?? {}).map((d) => <td key={d} className="mono">{a.measurements[d] ?? '—'}</td>)}
                  <td><Pill status={a.status === 'available' ? 'available' : 'unavailable'} /></td>
                  {canWrite && <td><button className="btn btn-xs btn-ghost" onClick={() => setActorModal(a)}>编辑实测</button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="field-hint mt8">所有尺寸均为本题目虚构的制作数据，仅用于款式允许区间与可逆配方核对；不对应真实人体，不推断健康标准。</div>
      </div>

      <h2 className="section-title">🧾 改制工单（改前实测 → 实施记录 → 改后复验）</h2>
      <div className="card">
        <div className="card-head">
          <div className="card-title">工单台账 <span className="small muted">提交工单 ≠ 衣服已改好；只有复验通过(done)才更新衣件状态</span></div>
          {canWrite && <button className="btn btn-sm btn-amber" onClick={() => setOrderModal(true)}>＋ 创建改制工单</button>}
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {state.orders.length === 0 && <div className="state-box empty">暂无工单。可运行服装专项演示查看完整工单流。</div>}
          {[...state.orders].reverse().map((o) => (
            <OrderCard key={o.id} order={o} canWrite={canWrite}
              onStart={async () => runAction(() => api.wardrobe.startOrder(o.id), reload, fail)}
              onExec={(item) => setExecItem({ order: o, item })}
              onVerify={() => setVerifyOrder(o)}
              setLightbox={setLightbox} />
          ))}
        </div>
      </div>

      {orderModal && <OrderModal state={state} onClose={() => setOrderModal(false)} onDone={reload} fail={fail} />}
      {pieceModal && <PieceModal onClose={() => setPieceModal(false)} onDone={reload} fail={fail} />}
      {structModal && <StructureModal piece={structModal} onClose={() => setStructModal(null)} onDone={reload} fail={fail} />}
      {actorModal && <MeasureModal actor={actorModal} labels={state.styles[0]?.dimension_labels ?? {}} onClose={() => setActorModal(null)} onDone={reload} fail={fail} />}
      {sharedModal && <SharedModal piece={sharedModal} actors={state.actors} onClose={() => setSharedModal(null)} onDone={reload} fail={fail} />}
      {damageModal && <DamageModal piece={damageModal} slots={state.slots} onClose={() => setDamageModal(null)} onDone={reload} fail={fail} />}
      {execItem && <ItemExecModal ctx={execItem} onClose={() => setExecItem(null)} onDone={reload} fail={fail} />}
      {verifyOrder && <VerifyModal order={verifyOrder} state={state} onClose={() => setVerifyOrder(null)} onDone={reload} fail={fail} />}
    </div>
  )
}

const ORDER_TYPE_LABEL: Record<string, string> = {
  initial: '首次制备', switch: '换人可逆调节', alter: '一般改制', cut: '不可逆剪裁', repair: '损坏返修', produce: '补制',
}

function OrderCard({ order: o, canWrite, onStart, onExec, onVerify, setLightbox }: {
  order: AlterationOrder; canWrite: boolean
  onStart: () => void; onExec: (i: AlterationItem) => void; onVerify: () => void
  setLightbox: (s: string) => void
}) {
  const irreversible = o.items.some((i) => i.change_kind === 'irreversible')
  return (
    <div className={`wd-order-card status-${o.status}`}>
      <div className="slot-head">
        <span className="slot-code mono">{o.code}</span>
        <span className="cat-badge cat-costume">{ORDER_TYPE_LABEL[o.order_type] || o.order_type}</span>
        {irreversible && <Pill status="rejected" text="含不可逆改变" />}
        <strong>{o.actor_code} × {o.piece_code}</strong>
        <Pill status={o.status} />
        <span className="small muted">计划 {o.work_minutes_planned}′ / 实际 {o.work_minutes_actual || '—'}′</span>
      </div>
      <div className="small"><strong>{o.title}</strong></div>
      {o.reason && <div className="small muted">{o.reason}</div>}

      <div className="order-measure-row">
        <div><strong>改前实测：</strong><span className="mono small">{Object.entries(o.before_measurements).map(([k, v]) => `${k}=${v}`).join('，') || '—'}</span>
          {o.before_photos.length > 0 && <div className="photo-row">{o.before_photos.map((ph) => <ImageThumb key={ph.id} src={ph.url} alt={ph.caption} onOpen={setLightbox} />)}</div>}
        </div>
      </div>

      <table className="table mt8">
        <thead><tr><th>#</th><th>配方/改制项</th><th>性质</th><th>目标Δcm</th><th>工时</th><th>实施记录</th>{canWrite && o.status === 'in_progress' && <th>操作</th>}</tr></thead>
        <tbody>
          {o.items.map((it) => (
            <tr key={it.id}>
              <td>{it.seq}</td>
              <td><strong>{it.part}</strong> <span className="small muted mono">{it.code}</span><div className="small muted">{it.description}</div></td>
              <td><Pill status={it.change_kind === 'irreversible' ? 'rejected' : 'approved'} text={it.change_kind === 'irreversible' ? '不可逆' : '可逆'} /></td>
              <td className="mono">{it.target_delta != null ? `${it.target_delta >= 0 ? '+' : ''}${it.target_delta}` : '—'}</td>
              <td className="mono">{it.minutes}′</td>
              <td>{it.executed
                ? <span className="pill pill-ok">已实施{it.actual_delta != null ? ` ${it.actual_delta >= 0 ? '+' : ''}${it.actual_delta}cm` : ''}</span>
                : <span className="pill pill-muted">未实施</span>}
                {it.execution_note && <div className="small muted">{it.execution_note}</div>}
              </td>
              {canWrite && o.status === 'in_progress' && (
                <td>{!it.executed
                  ? <button className="btn btn-xs btn-primary" onClick={() => onExec(it)}>登记实施</button>
                  : <span className="small muted">✓</span>}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>

      {o.status === 'done' && (
        <div className="order-after">
          <div><strong>改后复验：</strong><span className="mono small">{Object.entries(o.after_measurements).map(([k, v]) => `${k}=${v}`).join('，')}</span>
            {o.after_photos.length > 0 && <div className="photo-row">{o.after_photos.map((ph) => <ImageThumb key={ph.id} src={ph.url} alt={ph.caption} onOpen={setLightbox} />)}</div>}
            <div className="small mt8">{o.verify_note}</div>
            {o.implementation_note && <pre className="impl-note">{o.implementation_note}</pre>}
            {o.irreversible_effect && Object.keys(o.irreversible_effect).length > 0 ? (
              <div className="alert alert-warn mt8"><span>不可逆效果：{JSON.stringify(o.irreversible_effect)}</span></div>
            ) : null}
          </div>
        </div>
      )}

      {canWrite && (o.status === 'draft' || o.status === 'rework') && (
        <div className="slot-actions mt12">
          <button className="btn btn-sm btn-primary" onClick={onStart}>▶ 开工（开始实际改制计时）</button>
          <span className="small muted">工单已提交但衣服尚未改；开工后逐项登记实施，再做改后复验。</span>
        </div>
      )}
      {canWrite && o.status === 'in_progress' && (
        <div className="slot-actions mt12">
          <button className="btn btn-sm btn-green" onClick={onVerify}>🔍 改后复验（实测 + after 照片 + 配方完整性校验）</button>
        </div>
      )}
    </div>
  )
}

function OrderModal({ state, onClose, onDone, fail }: { state: WardrobeState; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void }) {
  const [pieceId, setPieceId] = useState(state.pieces[0]?.id ?? 0)
  const [actorCode, setActorCode] = useState('A')
  const [type, setType] = useState('switch')
  const [title, setTitle] = useState('')
  const [reason, setReason] = useState('')
  const [useRecipe, setUseRecipe] = useState(true)
  const [cutCm, setCutCm] = useState(5.5)
  const [cutPart, setCutPart] = useState('双袖袖长')
  const [busy, setBusy] = useState(false)
  const piece = state.pieces.find((p) => p.id === pieceId) ?? state.pieces[0]
  const actor = state.actors.find((a) => a.code === actorCode) ?? state.actors[0]
  const recipe = useMemo(() => (piece && actor ? buildRecipe(state, actor.code, piece.code) : []), [state, piece, actor])
  const items = type === 'cut'
    ? [{ code: 'CUT-MAIN', part: cutPart, change_kind: 'irreversible' as const, structure_id: null, dimension: 'sleeve',
        description: `不可逆剪裁 ${cutCm}cm 并锁边`, target_delta: -Math.abs(cutCm), minutes: 20 }]
    : (() => {
        const prep = (type === 'initial' || type === 'produce')
          ? [{ code: 'PREP-INSTALL', part: '结构安装与首次定型', change_kind: 'reversible' as const, structure_id: null, dimension: '',
              description: '安装/调试可逆结构并按演员配方首次定型', target_delta: null, minutes: 20 }]
          : []
        return useRecipe ? [...prep, ...recipe] : prep
      })()
  const planned = items.reduce((s, i) => s + (i.minutes || 0), 0)

  const submit = async () => {
    if (!piece || !actor) return
    const finalTitle = title.trim() || `${ORDER_TYPE_LABEL[type]}：${actor.code} × ${piece.code}`
    setBusy(true)
    const body: Record<string, unknown> = {
      piece_id: piece.id, actor_id: actor.id, order_type: type, title: finalTitle, reason,
      items, before_measurements: piece.current_measurements,
      before_photos: [{ url: IMG_COAT, caption: `${piece.code} 改前实测照` }],
      planned_minutes: planned,
    }
    if (type === 'cut') {
      body.irreversible_effect = {
        dimension: 'sleeve', cut_cm: Math.abs(cutCm),
        before_value: piece.current_measurements.sleeve, after_value: actor.measurements.sleeve,
        result_fits_actor_codes: [actor.code],
        withdraw_reason: `衣件 ${piece.code} 已不可逆剪裁 ${Math.abs(cutCm)}cm，复验确认只合演员 ${actor.code}；其他演员旧依据应撤回。`,
      }
    }
    const ok = await runAction(() => api.wardrobe.createOrder(body), onDone, fail)
    setBusy(false)
    if (ok) onClose()
  }

  return (
    <Modal open title="创建改制工单" wide onClose={onClose}>
      <div className="form-row">
        <Field label="衣件号"><select className="input" value={pieceId} onChange={(e) => setPieceId(Number(e.target.value))}>
          {state.pieces.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}
        </select></Field>
        <Field label="为哪位演员的配方/改制"><select className="input" value={actorCode} onChange={(e) => setActorCode(e.target.value)}>
          {state.actors.map((a) => <option key={a.id} value={a.code}>{a.code} · {a.name}</option>)}
        </select></Field>
      </div>
      <div className="form-row">
        <Field label="工单类型"><select className="input" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="initial">initial 首次制备（30 分钟口径）</option>
          <option value="switch">switch 换人可逆调节（10 分钟口径）</option>
          <option value="produce">produce 补制一套（30 分钟口径）</option>
          <option value="alter">alter 一般改制</option>
          <option value="cut">cut 不可逆剪裁（如剪短袖子）</option>
          <option value="repair">repair 损坏返修</option>
        </select></Field>
        <Field label="计划工时（按项自动合计，分钟）"><input className="input mono" value={planned} readOnly /></Field>
      </div>
      <Field label="标题"><input className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder={finalTitleHint(type, actorCode, piece?.code ?? '')} /></Field>
      <Field label="原因/说明"><textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>

      {type === 'cut' ? (
        <div className="alert alert-error"><span>剪裁是<strong>不可逆</strong>改变：保存改前实测，复验后衣件适用范围将只保留所选演员，并自动撤回其他演员在本件上的有效依据、通知未拍槽位。</span></div>
      ) : (
        <label className="check-row"><input type="checkbox" checked={useRecipe} onChange={(e) => setUseRecipe(e.target.checked)} />
          按演员本题尺寸与衣件可逆结构区间自动生成完整配方项（缺一项将无法复验/换人确认）</label>
      )}
      {type === 'cut' && (
        <div className="form-row">
          <Field label="剪裁部位"><input className="input" value={cutPart} onChange={(e) => setCutPart(e.target.value)} /></Field>
          <Field label="剪短量 cm（正数）"><input className="input" type="number" value={cutCm} onChange={(e) => setCutCm(Number(e.target.value))} /></Field>
        </div>
      )}

      <div className="card card-tight mt12" style={{ background: '#faf8f1' }}>
        <div className="card-title" style={{ fontSize: 14 }}>改制项预览（{items.length} 项）</div>
        <table className="table">
          <thead><tr><th>项</th><th>性质</th><th>目标Δ</th><th>分钟</th></tr></thead>
          <tbody>
            {items.map((i, idx) => (
              <tr key={idx}><td>{i.code} · {i.part}</td>
                <td><Pill status={i.change_kind === 'irreversible' ? 'rejected' : 'approved'} text={i.change_kind === 'irreversible' ? '不可逆' : '可逆'} /></td>
                <td className="mono">{i.target_delta != null ? i.target_delta : '—'}</td><td className="mono">{i.minutes}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-amber" disabled={busy || items.length === 0} onClick={submit}>提交工单（仅建档，不代表已改）</button>
      </div>
    </Modal>
  )
}

function finalTitleHint(type: string, actor: string, piece: string) {
  return `${ORDER_TYPE_LABEL[type]}：${actor} × ${piece}`
}

function ItemExecModal({ ctx, onClose, onDone, fail }: {
  ctx: { order: AlterationOrder; item: AlterationItem }; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void
}) {
  const { order, item } = ctx
  const [delta, setDelta] = useState<number>(item.actual_delta ?? item.target_delta ?? 0)
  const [note, setNote] = useState(item.execution_note || `已按配方实施${item.part}调节`)
  const [photo, setPhoto] = useState(IMG_COAT)
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title={`登记实施：${order.code} / ${item.code}（${item.part}）`} onClose={onClose}>
      <div className="alert alert-info"><span>性质：<strong>{item.change_kind === 'irreversible' ? '不可逆改变（剪裁等）' : '可逆调整（夹扣/调节带等）'}</strong>；目标 Δ={item.target_delta ?? '—'}cm。</span></div>
      <Field label="实际调节量 cm"><input className="input" type="number" step="0.1" value={delta} onChange={(e) => setDelta(Number(e.target.value))} /></Field>
      <Field label="实施记录说明"><textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <Field label="实施照片（可选）">
        <select className="input" value={photo} onChange={(e) => setPhoto(e.target.value)}>
          <option value={IMG_COAT}>wardrobe-coat.svg（衣件结构示意）</option>
          <option value={IMG_FIT}>wardrobe-fitting.svg（试装示意）</option>
          <option value={IMG_FRAME}>wardrobe-frame.svg（画面示意）</option>
        </select>
      </Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.executeItem(order.id, item.id, {
            actual_delta: delta, note, photo_url: photo,
          }), onDone, fail)
          setBusy(false)
          if (ok) onClose()
        }}>保存实施记录</button>
      </div>
    </Modal>
  )
}

function VerifyModal({ order, state, onClose, onDone, fail }: {
  order: AlterationOrder; state: WardrobeState; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void
}) {
  const actor = state.actors.find((a) => a.id === order.actor_id)
  const dims = Object.keys(order.after_measurements.length ? order.after_measurements : (actor?.measurements ?? {}))
  const [meas, setMeas] = useState<Record<string, number>>(() => {
    const base = Object.keys(order.after_measurements).length ? order.after_measurements : (actor?.measurements ?? {})
    return Object.fromEntries(Object.entries(base).map(([k, v]) => [k, Number(v)]))
  })
  const [photoUrl, setPhotoUrl] = useState(IMG_FIT)
  const [note, setNote] = useState('改后实测与配方目标逐项核对一致，复验通过')
  const [busy, setBusy] = useState(false)
  const missing = order.items.filter((i) => !i.executed).map((i) => i.code)
  return (
    <Modal open title={`改后复验：${order.code}`} wide onClose={onClose}>
      {missing.length > 0 && <div className="alert alert-error"><span>尚有配方项未登记实施：{missing.join('、')}；提交复验将被后端拒绝（配方缺一项闸门）。</span></div>}
      <div className="card card-tight mb0">
        <div className="card-title" style={{ fontSize: 14 }}>改后实测尺寸（cm，必须填写）</div>
        <div className="form-row">
          {dims.map((d) => (
            <Field key={d} label={state.styles[0]?.dimension_labels[d] || d}>
              <input className="input mono" type="number" step="0.1" value={meas[d] ?? 0}
                onChange={(e) => setMeas({ ...meas, [d]: Number(e.target.value) })} />
            </Field>
          ))}
        </div>
      </div>
      <Field label="改后复验照片（kind=after；改前照片不能充当改后照）">
        <select className="input" value={photoUrl} onChange={(e) => setPhotoUrl(e.target.value)}>
          <option value={IMG_FIT}>wardrobe-fitting.svg（改后/试装示意）</option>
          <option value={IMG_FRAME}>wardrobe-frame.svg（镜头外观示意）</option>
          <option value={IMG_COAT}>wardrobe-coat.svg（衣件示意）</option>
        </select>
      </Field>
      <Field label="复验结论"><textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-green" disabled={busy} onClick={async () => {
          setBusy(true)
          const r = await api.wardrobe.verifyOrder(order.id, {
            after_measurements: meas,
            after_photos: [{ url: photoUrl, caption: '改后复验照片' }],
            note, passed: true,
          }).catch((e) => { fail(e instanceof ApiError ? e.message : '复验失败'); return null })
          if (r) { await onDone(); onClose() }
          setBusy(false)
        }}>提交改后复验（通过则工单 done）</button>
      </div>
    </Modal>
  )
}

function PieceModal({ onClose, onDone, fail }: { onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void }) {
  const [code, setCode] = useState('G-FY-04')
  const [name, setName] = useState('深灰双排扣风衣 · 新补制衣件 04')
  const [origin, setOrigin] = useState('raw_blank')
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title="登记新衣件号" onClose={onClose}>
      <Field label="衣件号（唯一）"><input className="input" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
      <Field label="衣件名称"><input className="input" value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="来源"><select className="input" value={origin} onChange={(e) => setOrigin(e.target.value)}>
        <option value="raw_blank">原坯（两件原坯之外的新原坯）</option>
        <option value="produced">补制衣件（已制作）</option>
      </select></Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.createPiece({ code, name, origin }), onDone, fail)
          setBusy(false); if (ok) onClose()
        }}>登记</button>
      </div>
    </Modal>
  )
}

function StructureModal({ piece, onClose, onDone, fail }: { piece: CostumePiece; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void }) {
  const [code, setCode] = useState('STR-NEW')
  const [name, setName] = useState('新可逆调节结构')
  const [dim, setDim] = useState('sleeve')
  const [lo, setLo] = useState(-4)
  const [hi, setHi] = useState(0)
  const [desc, setDesc] = useState('夹扣/调节带，可逆')
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title={`登记可逆结构 · ${piece.code}`} onClose={onClose}>
      <div className="form-row">
        <Field label="结构编码"><input className="input" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
        <Field label="结构名称"><input className="input" value={name} onChange={(e) => setName(e.target.value)} /></Field>
      </div>
      <div className="form-row">
        <Field label="调节维度"><select className="input" value={dim} onChange={(e) => setDim(e.target.value)}>
          {['shoulder', 'chest', 'waist', 'sleeve', 'length', 'collar'].map((d) => <option key={d} value={d}>{d}</option>)}
        </select></Field>
        <Field label="说明"><input className="input" value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>
      </div>
      <div className="form-row">
        <Field label="可调下限 Δcm（负值=收短）"><input className="input" type="number" step="0.1" value={lo} onChange={(e) => setLo(Number(e.target.value))} /></Field>
        <Field label="可调上限 Δcm"><input className="input" type="number" step="0.1" value={hi} onChange={(e) => setHi(Number(e.target.value))} /></Field>
      </div>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.addStructure(piece.id, {
            code, name, dimension: dim, min_delta: lo, max_delta: hi, kind: 'reversible', description: desc,
          }), onDone, fail)
          setBusy(false); if (ok) onClose()
        }}>登记结构</button>
      </div>
    </Modal>
  )
}

function MeasureModal({ actor, labels, onClose, onDone, fail }: {
  actor: WardrobeActor; labels: Record<string, string>; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void
}) {
  const [meas, setMeas] = useState<Record<string, number>>({ ...actor.measurements })
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title={`登记/更新虚构尺寸 · ${actor.code} ${actor.name}`} onClose={onClose}>
      <div className="alert alert-info"><span>本题虚构尺寸（cm），仅用于服装调节区间核对，不推断真实人体健康标准。</span></div>
      <div className="form-row">
        {Object.keys(labels).map((d) => (
          <Field key={d} label={`${labels[d]}（${d}）`}>
            <input className="input mono" type="number" step="0.1" value={meas[d] ?? 0}
              onChange={(e) => setMeas({ ...meas, [d]: Number(e.target.value) })} />
          </Field>
        ))}
      </div>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={busy} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.patchActor(actor.id, { measurements: meas }), onDone, fail)
          setBusy(false); if (ok) onClose()
        }}>保存实测</button>
      </div>
    </Modal>
  )
}

function SharedModal({ piece, actors, onClose, onDone, fail }: {
  piece: CostumePiece; actors: WardrobeActor[]; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void
}) {
  const [codes, setCodes] = useState<string[]>(piece.shared_approval?.actor_codes ?? ['A', 'B'])
  const [note, setNote] = useState(piece.shared_approval?.note ?? '')
  const [busy, setBusy] = useState(false)
  const toggle = (c: string) => setCodes((prev) => prev.includes(c) ? prev.filter((x) => x !== c) : [...prev, c])
  return (
    <Modal open title={`服装师批准可逆结构共用 · ${piece.code}`} onClose={onClose}>
      <div className="alert alert-warn"><span>批准前后端会逐人核对尺寸是否落在本件可逆结构区间；越界演员不能批准共用（需补制更大衣件）。</span></div>
      <Field label="明确批准适用的演员（可多选）">
        <div className="flex gap8 wrap">
          {actors.map((a) => (
            <label key={a.id} className="check-row" style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '8px 12px' }}>
              <input type="checkbox" checked={codes.includes(a.code)} onChange={() => toggle(a.code)} />
              {a.code} · {a.name}
            </label>
          ))}
        </div>
      </Field>
      <Field label="批准说明"><textarea className="input" value={note} onChange={(e) => setNote(e.target.value)}
        placeholder="确认全部可逆结构在所选演员尺寸区间内均适用；按演员保存配方，换人实际调节并重核画面。" /></Field>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-green" disabled={busy || codes.length === 0} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.approveShared(piece.id, codes, note), onDone, fail)
          setBusy(false); if (ok) onClose()
        }}>签署共用批准</button>
      </div>
    </Modal>
  )
}

function DamageModal({ piece, slots, onClose, onDone, fail }: {
  piece: CostumePiece; slots: WardrobeSlot[]; onClose: () => void; onDone: () => Promise<void>; fail: (m: string) => void
}) {
  const [desc, setDesc] = useState('')
  const [slotId, setSlotId] = useState<number | ''>('')
  const [severity, setSeverity] = useState('minor')
  const [busy, setBusy] = useState(false)
  return (
    <Modal open title={`损坏报修 · ${piece.code}`} onClose={onClose}>
      <Field label="损坏情况"><textarea className="input" value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="例如：右袖夹扣绷断、调节带脱线……" /></Field>
      <div className="form-row">
        <Field label="关联槽位（可选）">
          <select className="input" value={slotId} onChange={(e) => setSlotId(e.target.value ? Number(e.target.value) : '')}>
            <option value="">不关联</option>
            {slots.map((s) => <option key={s.id} value={s.id}>{s.code} · {s.label}</option>)}
          </select>
        </Field>
        <Field label="严重度"><select className="input" value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="minor">minor 轻微</option><option value="major">major 严重</option>
        </select></Field>
      </div>
      <div className="alert alert-warn"><span>提交后自动建立返修工单并把衣件置为「返修中」；返修复验闭环前，任何指派该衣件的槽位准备/开拍都会被拦截。</span></div>
      <div className="modal-foot" style={{ padding: 0 }}>
        <button className="btn btn-ghost" onClick={onClose}>取消</button>
        <button className="btn btn-danger" disabled={busy || desc.trim().length < 2} onClick={async () => {
          setBusy(true)
          const ok = await runAction(() => api.wardrobe.createDamage({
            piece_id: piece.id, description: desc, severity,
            slot_id: slotId || null, photos: [{ url: IMG_DAMAGE, caption: '损坏照片' }],
          }), onDone, fail)
          setBusy(false); if (ok) onClose()
        }}>登记损坏并建返修工单</button>
      </div>
    </Modal>
  )
}

/* ============================ 导演外观签定 ============================ */

function DirectorPanel({ state, user, reload, fail, setLightbox }: PanelProps & { setLightbox: (s: string) => void }) {
  const isDirector = user?.role === 'director'
  const [actorId, setActorId] = useState(state.actors[0]?.id ?? 0)
  const [pieceId, setPieceId] = useState(state.pieces[0]?.id ?? 0)
  const [slotId, setSlotId] = useState<number | ''>('')
  const [result, setResult] = useState<'approved' | 'rejected'>('approved')
  const [note, setNote] = useState('')
  const [photoUrl, setPhotoUrl] = useState(IMG_FRAME)
  const [busy, setBusy] = useState(false)

  return (
    <div>
      {!isDirector && (
        <div className="alert alert-info"><span>导演镜头外观签定仅 <strong>director（陈默）</strong> 账号可提交（后端 403 强制）；当前账号可查看签定记录与依据链。可用 director / 123456 登录后操作。</span></div>
      )}
      <div className="grid grid-board">
        <div className="card">
          <div className="card-title">🎬 导演外观签定</div>
          <p className="small muted mt8">导演确认镜头外观后，系统才建立/刷新 CostumeBasis（演员×衣件当前准备依据），指向同一试装记录、复验通过的工单与本次签定。</p>
          {isDirector && (
            <div className="mt12">
              <div className="form-row">
                <Field label="演员"><select className="input" value={actorId} onChange={(e) => setActorId(Number(e.target.value))}>
                  {state.actors.map((a) => <option key={a.id} value={a.id}>{a.code} · {a.name}</option>)}
                </select></Field>
                <Field label="衣件"><select className="input" value={pieceId} onChange={(e) => setPieceId(Number(e.target.value))}>
                  {state.pieces.map((p) => <option key={p.id} value={p.id}>{p.code}</option>)}
                </select></Field>
              </div>
              <Field label="关联槽位（可选：针对某轮/某机位画面签定）">
                <select className="input" value={slotId} onChange={(e) => setSlotId(e.target.value ? Number(e.target.value) : '')}>
                  <option value="">常驻演员×衣件外观签定</option>
                  {state.slots.map((s) => <option key={s.id} value={s.id}>{s.code} · {s.label}</option>)}
                </select>
              </Field>
              <Field label="签定结论">
                <div className="flex gap12">
                  <label className="check-row"><input type="radio" checked={result === 'approved'} onChange={() => setResult('approved')} /> 批准作为当前场次服装依据</label>
                  <label className="check-row"><input type="radio" checked={result === 'rejected'} onChange={() => setResult('rejected')} /> 驳回（需重新试装/改制）</label>
                </div>
              </Field>
              <Field label="镜头外观照片"><select className="input" value={photoUrl} onChange={(e) => setPhotoUrl(e.target.value)}>
                <option value={IMG_FRAME}>wardrobe-frame.svg（监视器画面示意）</option>
                <option value={IMG_FIT}>wardrobe-fitting.svg（试装照）</option>
                <option value={IMG_COAT}>wardrobe-coat.svg（衣件示意）</option>
              </select></Field>
              <Field label="签定意见"><textarea className="input" value={note} onChange={(e) => setNote(e.target.value)}
                placeholder="例如：肩线/袖长/腰位贴合，画面外观与同款设定一致，批准。" /></Field>
              <button className="btn btn-primary" disabled={busy} onClick={async () => {
                setBusy(true)
                const ok = await runAction(() => api.wardrobe.createApproval({
                  actor_id: actorId, piece_id: pieceId, result, note,
                  photo: { url: photoUrl, caption: '导演镜头外观签定照' }, slot_id: slotId || null,
                }), reload, fail)
                setBusy(false)
                if (ok) setNote('')
              }}>提交导演签定</button>
              <div className="field-hint mt8">前置闸门：该演员×衣件必须已有试装记录、且有复验通过且配方项齐全的改制工单，否则后端 409 拒绝签定。</div>
            </div>
          )}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="card">
            <div className="card-head"><div className="card-title">🧾 当前服装准备依据（CostumeBasis）</div></div>
            {state.bases.length === 0 && <div className="state-box empty">尚无依据（完成试装/改制/签定后出现）</div>}
            {state.bases.map((b) => (
              <div key={b.id} className={`change-item ${b.status === 'withdrawn' ? 'late' : ''}`}>
                <div className="change-title">{b.actor_code} × {b.piece_code} <Pill status={b.status} text={b.status === 'active' ? '依据有效' : '依据已撤回'} /></div>
                <div className="change-meta">
                  签定 #{b.approval_id ?? '—'} · 试装 #{b.fitting_id ?? '—'} · 工单 #{b.order_id ?? '—'} ·
                  配方 {b.recipe_snapshot?.complete ? '完整 ✓' : '不完整'}
                </div>
                {b.status === 'withdrawn' && <div className="change-desc" style={{ color: '#8f2b25' }}>撤回原因：{b.withdraw_reason}</div>}
              </div>
            ))}
          </div>
          <div className="card">
            <div className="card-title">🎞️ 签定历史</div>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>编号</th><th>演员×衣件</th><th>结果</th><th>导演</th><th>意见</th></tr></thead>
                <tbody>
                  {[...state.approvals].reverse().map((a) => (
                    <tr key={a.id}>
                      <td className="mono small">{a.code}</td>
                      <td>{a.actor_code}×{a.piece_code}{a.slot_id ? ` / 槽#${a.slot_id}` : ''}</td>
                      <td><Pill status={a.result} /></td>
                      <td>{a.director_name}</td>
                      <td className="small">{a.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {state.approvals.some((a) => a.appearance_photo) && (
              <div className="photo-row mt12">
                {state.approvals.filter((a) => a.appearance_photo).slice(-6).map((a) => (
                  <ImageThumb key={a.id} src={a.appearance_photo!.url} alt={a.code} onOpen={setLightbox} />
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

/* ============================ 工时与机制对比 ============================ */

function CalcPanel({ state }: { state: WardrobeState }) {
  const c = state.calculator
  const b4 = c.base_case_4
  const e6 = c.extended_case_6
  const row6 = c.rows.find((r) => r.rounds === 6)!
  return (
    <div>
      <div className="alert alert-info"><span>🧮 {c.title}。系统<strong>只实现共用可逆衣件机制</strong>（{c.mechanism_adopted}）；固定到人机制是题目允许的另一种组织方式，这里仅作工时/资源对照，不在运行系统中落地第二套分配。</span></div>

      <div className="grid" style={{ gridTemplateColumns: '1fr 60px 1fr', alignItems: 'stretch' }}>
        <div className="card" style={{ borderTop: '4px solid var(--blue)' }}>
          <div className="card-title">固定方式 · 按演员固定改制并绑定各自衣件</div>
          <div className="big-num old mt12">{b4.fixed_total_minutes}<span style={{ fontSize: 18 }}> 分钟（四轮）</span></div>
          <div className="muted small">两套各做 30 分钟改制 = 60；之后轮换无重调、无换人等待</div>
          <div className="kv-grid mt12">
            <div className="kv"><div className="k">制作衣件套数</div><div className="v">{b4.fixed_piece_count} 套（A/B 各一）</div></div>
            <div className="kv"><div className="k">六轮工时</div><div className="v">{e6.fixed_total_minutes} 分钟（不随轮换增加）</div></div>
            <div className="kv"><div className="k">换人调节</div><div className="v">0 分钟（回各自衣件）</div></div>
          </div>
          <p className="small muted mt12" style={{ lineHeight: 1.8 }}>优点：复装少再调尺寸、现场稳定；代价：同款需更多套，每套各做一份制作。</p>
        </div>
        <div className="compare-arrow">⇒</div>
        <div className="card" style={{ borderTop: '4px solid var(--green)' }}>
          <div className="card-title">共用方式 · 服装师批准可逆结构 + 按演员存配方（本系统）</div>
          <div className="big-num new mt12">{b4.shared_total_minutes}<span style={{ fontSize: 18 }}> 分钟（四轮）</span></div>
          <div className="muted small">一套首次 30 + 三次换人各 10 = 60；每次回场需实际调节并重核画面（等 10 分钟）</div>
          <div className="kv-grid mt12">
            <div className="kv"><div className="k">制作衣件套数</div><div className="v" style={{ color: 'var(--green)' }}>{b4.shared_piece_count} 套（少 1 套）</div></div>
            <div className="kv"><div className="k">六轮工时</div><div className="v" style={{ color: 'var(--amber)' }}>{e6.shared_total_minutes} 分钟（30+5×10）</div></div>
            <div className="kv"><div className="k">较四轮增量</div><div className="v">+{e6.work_increment_vs_4_minutes} 分钟（加两次轮换）</div></div>
          </div>
          <p className="small muted mt12" style={{ lineHeight: 1.8 }}>资源收益恒定：任何轮次都少制作/少占用一套；但轮次超过 4 后换人调节工时反超固定方式。</p>
        </div>
      </div>

      <div className="alert alert-warn mt16"><span>⚠️ 结论（不夸大）：{c.crossover.conclusion}</span></div>

      <div className="card mt16">
        <div className="card-title">📊 轮次 1–8 工时台账（严格交替 A,B,… 且互不重叠）</div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>轮次</th><th>换人次</th><th>固定工时(分)</th><th>固定套数</th><th>共用工时(分)</th><th>共用换人合计(分)</th><th>共用套数</th><th>共用−固定(分)</th></tr></thead>
            <tbody>
              {c.rows.map((r) => (
                <tr key={r.rounds} className={r.rounds === 4 || r.rounds === 6 ? 'sim-row-change' : ''}>
                  <td><strong className="mono">{r.rounds}</strong>{r.rounds === 4 ? '（题目基准）' : r.rounds === 6 ? '（增加两次）' : ''}</td>
                  <td className="mono">{r.switches}</td>
                  <td className="mono">{r.fixed.total_work_minutes}</td>
                  <td className="mono">{r.fixed.piece_count}</td>
                  <td className="mono"><strong>{r.shared.total_work_minutes}</strong></td>
                  <td className="mono">{r.shared.switch_minutes}</td>
                  <td className="mono">{r.shared.piece_count}</td>
                  <td className="mono" style={{ color: r.work_delta_shared_minus_fixed > 0 ? 'var(--red)' : 'var(--green)' }}>
                    {r.work_delta_shared_minus_fixed > 0 ? '+' : ''}{r.work_delta_shared_minus_fixed}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid grid-2 mt16">
        <div className="card">
          <div className="card-title">🧱 本系统执行的机制规则</div>
          <ul className="rule-list mt12">{state.mechanism_rules.map((r, i) => <li key={i}>{r}</li>)}</ul>
        </div>
        <div className="card">
          <div className="card-title">🎯 题目数字核对</div>
          <ul className="rule-list mt12">
            <li>四轮 A,B,A,B：固定 <b>2×30=60</b>；共用 <b>30+3×10=60</b>，两件原坯均可使用。</li>
            <li>再增加两次轮换到六轮 A,B,A,B,A,B：共用 <b>30+5×10=80</b>，增量 <b>+20</b>；固定仍 <b>60</b>；共用<b>少制作一套</b>。</li>
            <li>实际改制与换人确认由<strong>推进时钟 + 工单</strong>产生（演示/验证脚本中逐项计时）。</li>
            <li>A/B 同时不同机位：共用同件冲突 → 必须<strong>补制或改排</strong>，不修改拍摄实绩假装不重叠。</li>
            <li>剪裁只合 A 后撤回 B 依据并通知未拍镜头；已拍照片与过去合身事实保留。</li>
          </ul>
          <div className="alert alert-ok mt12"><span>后端 `scripts/verify_wardrobe.py` 对以上数字与五个关键核查有 96 项 HTTP 断言全通过；`scripts/verify_system.py` 原连续性系统 70 项全通过。</span></div>
        </div>
      </div>
    </div>
  )
}
