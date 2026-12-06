// 统一 API 客户端：token 存 localStorage，401 时清理并通知应用回到登录页。
import type {
  Board, Change, DemoAccount, DemoReport, ExceptionInfo, Requirement, ScriptBundle,
  SimulationResult, Take, Todos, UserInfo, ReviewBundle, Day,
  WardrobeState, RotationCalculator, WardrobeDemoReport, WardrobeSlot,
} from './types'

const TOKEN_KEY = 'continuity_token'
const USER_KEY = 'continuity_user'
export const DAY_KEY = 'continuity_day_id'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}
export function saveSession(token: string, user: UserInfo) {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}
export function getSavedUser(): UserInfo | null {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? (JSON.parse(raw) as UserInfo) : null
  } catch {
    return null
  }
}
export function clearSession() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

export class ApiError extends Error {
  status: number
  data: unknown
  constructor(message: string, status: number, data: unknown) {
    super(message)
    this.status = status
    this.data = data
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  const text = await res.text()
  const data = text ? JSON.parse(text) : null
  if (!res.ok) {
    const detail = data?.detail
    let message: string
    if (typeof detail === 'string') message = detail
    else if (detail && typeof detail === 'object') message = detail.message || '请求被拒绝'
    else message = `请求失败（HTTP ${res.status}）`
    if (res.status === 401) {
      clearSession()
      window.dispatchEvent(new Event('continuity:unauthorized'))
    }
    throw new ApiError(message, res.status, data)
  }
  return data as T
}

const qs = (params: Record<string, string | number | undefined | null>) => {
  const sp = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') sp.set(k, String(v))
  })
  const s = sp.toString()
  return s ? `?${s}` : ''
}

export const api = {
  demoAccounts: () => request<{ accounts: DemoAccount[] }>('GET', '/api/auth/demo-accounts'),
  login: (username: string, password: string) =>
    request<{ ok: boolean; token: string; user: UserInfo }>('POST', '/api/auth/login', { username, password }),
  me: () => request<UserInfo>('GET', '/api/auth/me'),

  script: () => request<ScriptBundle>('GET', '/api/meta/script'),
  days: () => request<Day[]>('GET', '/api/meta/days'),
  createScene: (b: unknown) => request('POST', '/api/meta/scenes', b),
  patchScene: (id: number, b: unknown) => request('PATCH', `/api/meta/scenes/${id}`, b),
  createState: (sceneId: number, b: unknown) => request('POST', `/api/meta/scenes/${sceneId}/states`, b),
  patchState: (id: number, b: unknown) => request('PATCH', `/api/meta/states/${id}`, b),
  createRequirement: (b: unknown) => request<Requirement>('POST', '/api/meta/requirements', b),
  patchRequirement: (id: number, b: unknown) => request<Requirement>('PATCH', `/api/meta/requirements/${id}`, b),
  createShot: (b: unknown) => request('POST', '/api/meta/shots', b),
  patchShot: (id: number, b: unknown) => request('PATCH', `/api/meta/shots/${id}`, b),
  createDay: (b: unknown) => request<Day>('POST', '/api/meta/days', b),
  activateDay: (id: number) => request<Day>('POST', `/api/meta/days/${id}/activate`),
  closeDay: (id: number) => request<Day>('POST', `/api/meta/days/${id}/close`, {}),

  board: (dayId?: number | null, shotId?: number | null) =>
    request<Board>('GET', `/api/board${qs({ day_id: dayId, shot_id: shotId })}`),
  todos: (dayId?: number | null) => request<Todos>('GET', `/api/todos${qs({ day_id: dayId })}`),
  review: (dayId?: number | null) => request<ReviewBundle>('GET', `/api/review${qs({ day_id: dayId })}`),

  confirm: (b: { day_id: number; requirement_id: number; result: 'confirmed' | 'mismatch'; note?: string }) =>
    request<{ confirmation: unknown; requirement_state: Requirement['state'] }>('POST', '/api/confirmations', b),
  changes: (dayId: number) => request<Change[]>('GET', `/api/changes${qs({ day_id: dayId })}`),
  createChange: (b: unknown) =>
    request<{ change: Change; affected_requirement_ids: number[]; affected_shot_ids: number[]; flagged_take_ids: number[] }>(
      'POST', '/api/changes', b,
    ),

  exceptions: () => request<ExceptionInfo[]>('GET', '/api/exceptions'),
  createException: (b: { shot_id: number; requirement_id: number; reason: string; scope_note?: string }) =>
    request<ExceptionInfo>('POST', '/api/exceptions', b),
  revokeException: (id: number, reason: string) =>
    request<ExceptionInfo>('POST', `/api/exceptions/${id}/revoke`, { reason }),

  takes: (params: { day_id?: number; shot_id?: number; review_status?: string } = {}) =>
    request<Take[]>('GET', `/api/takes${qs(params)}`),
  startTake: (shotId: number, dayId: number) =>
    request<Take>('POST', `/api/takes/shots/${shotId}/start`, { day_id: dayId }),
  stopTake: (takeId: number, b: unknown) => request<Take>('POST', `/api/takes/${takeId}/stop`, b),
  addNote: (takeId: number, content: string, kind = 'on_site') =>
    request<Take>('POST', `/api/takes/${takeId}/notes`, { content, kind }),
  reviewTake: (takeId: number, action: 'clear' | 'reshoot', note: string) =>
    request<Take>('POST', `/api/takes/${takeId}/review`, { action, note }),

  runDemo: () => request<DemoReport>('POST', '/api/demo/run'),
  reset: () => request<{ ok: boolean; message: string }>('POST', '/api/admin/reset'),
  simulation: () => request<SimulationResult>('GET', '/api/simulation/run'),

  // ---------- 服装试装与改制专项 ----------
  wardrobe: {
    state: (rounds = 6) => request<WardrobeState>('GET', `/api/wardrobe/state${qs({ rounds })}`),
    calculator: (rounds = 6) => request<RotationCalculator>('GET', `/api/wardrobe/calculator${qs({ rounds })}`),
    runDemo: () => request<WardrobeDemoReport>('POST', '/api/wardrobe/demo/run'),
    advanceClock: (minutes: number) =>
      request<{ current_at: string; label: string }>('POST', '/api/wardrobe/clock/advance', { minutes }),
    createActor: (b: unknown) => request('POST', '/api/wardrobe/actors', b),
    patchActor: (id: number, b: unknown) => request('PATCH', `/api/wardrobe/actors/${id}`, b),
    createPiece: (b: unknown) => request('POST', '/api/wardrobe/pieces', b),
    addStructure: (pieceId: number, b: unknown) =>
      request('POST', `/api/wardrobe/pieces/${pieceId}/structures`, b),
    approveShared: (pieceId: number, actorCodes: string[], note = '') =>
      request('POST', `/api/wardrobe/pieces/${pieceId}/shared-approval`, { actor_codes: actorCodes, note }),
    registerPhoto: (b: unknown) => request('POST', '/api/wardrobe/photos', b),
    createAppointment: (b: unknown) => request('POST', '/api/wardrobe/appointments', b),
    actorOpinion: (apptId: number, opinion: string) =>
      request('POST', `/api/wardrobe/appointments/${apptId}/opinion`, { opinion }),
    recordFitting: (apptId: number, b: unknown) =>
      request('POST', `/api/wardrobe/appointments/${apptId}/fitting`, b),
    createOrder: (b: unknown) => request('POST', '/api/wardrobe/orders', b),
    startOrder: (orderId: number) => request('POST', `/api/wardrobe/orders/${orderId}/start`, {}),
    executeItem: (orderId: number, itemId: number, b: unknown) =>
      request('POST', `/api/wardrobe/orders/${orderId}/items/${itemId}/execute`, b),
    verifyOrder: (orderId: number, b: unknown) =>
      request<{ order: WardrobeState['orders'][number]; withdrawal: unknown }>(
        'POST', `/api/wardrobe/orders/${orderId}/verify`, b,
      ),
    createDamage: (b: unknown) => request('POST', '/api/wardrobe/damage-reports', b),
    createApproval: (b: unknown) => request('POST', '/api/wardrobe/approvals', b),
    createSlot: (b: unknown) => request<WardrobeSlot>('POST', '/api/wardrobe/slots', b),
    assignSlot: (slotId: number, b: unknown) =>
      request<WardrobeSlot>('PATCH', `/api/wardrobe/slots/${slotId}/assign`, b),
    slotEvaluation: (slotId: number) =>
      request<WardrobeSlot['evaluation']>('GET', `/api/wardrobe/slots/${slotId}/evaluation`),
    prepareSlot: (slotId: number) =>
      request<{ slot: WardrobeSlot; evaluation: WardrobeSlot['evaluation'] }>(
        'POST', `/api/wardrobe/slots/${slotId}/prepare`, {},
      ),
    shootSlot: (slotId: number, note = '') =>
      request('POST', `/api/wardrobe/slots/${slotId}/shoot`, { note }),
    rescheduleSlot: (slotId: number, b: { start_at: string; end_at: string; reason?: string }) =>
      request<WardrobeSlot>('POST', `/api/wardrobe/slots/${slotId}/reschedule`, b),
    resolveProduce: (slotId: number, pieceId: number) =>
      request<WardrobeSlot>('POST', `/api/wardrobe/slots/${slotId}/resolve-produce`, { piece_id: pieceId }),
    createReplacement: (b: unknown) => request('POST', '/api/wardrobe/replacements', b),
    notices: () => request<WardrobeState['notices']>('GET', '/api/wardrobe/notices'),
    readNotice: (id: number) => request('POST', `/api/wardrobe/notices/${id}/read`, {}),
  },
}

export function selectedDayId(): number | null {
  const v = localStorage.getItem(DAY_KEY)
  return v ? Number(v) : null
}
export function setSelectedDayId(id: number) {
  localStorage.setItem(DAY_KEY, String(id))
  window.dispatchEvent(new Event('continuity:day'))
}
