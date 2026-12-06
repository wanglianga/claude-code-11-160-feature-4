// 与后端 app/serializers.py 对应的前端类型（按实际使用字段定义）

export type Role = 'ad' | 'director' | 'script' | 'wardrobe' | 'props' | 'actor'

export interface UserInfo {
  id: number
  username: string
  display_name: string
  role: Role
  dept: string | null
}

export interface DemoAccount {
  username: string
  password: string
  display_name: string
  role: Role
  title: string
  duty: string
}

export interface Day {
  id: number
  date: string
  label: string
  status: 'active' | 'closed' | string
  note: string
  created_at: string
}

export interface Character {
  id: number
  code: string
  name: string
  profile: string
}

export interface Asset {
  id: number
  code: string
  name: string
  kind: 'prop' | 'costume' | 'character' | string
  owner_dept: string
  shared: boolean
  description: string
  reference_image: string | null
}

export interface StoryState {
  id: number
  scene_id: number
  code: string
  label: string
  story_order: number
  description: string
}

export interface ConfirmationPerson {
  user_id: number
  user_name: string
  username: string
  role: string
  dept: string | null
  result: 'confirmed' | 'mismatch'
  note: string
  image_url: string | null
  evidence_kind: string
  created_at: string
  id: number
}

export interface ReqState {
  requirement_id: number
  status: 'pending' | 'confirmed' | 'mismatch' | 'disputed' | 'stale' | string
  status_label: string
  cutoff: string | null
  valid_count: number
  superseded_count: number
  people: ConfirmationPerson[]
  change_count: number
}

export interface Requirement {
  id: number
  scene_id: number
  state_id: number
  code: string
  category: 'character' | 'costume' | 'prop' | 'action' | string
  title: string
  detail: string
  owner_dept: string
  sort_order: number
  active: boolean
  reference_image: string | null
  character_id: number | null
  asset_id: number | null
  asset: Asset | null
  character: Character | null
  state?: ReqState
}

export interface Scene {
  id: number
  code: string
  title: string
  story_order: number
  location: string
  time_label: string
  synopsis: string
  script_text: string
  reference_image: string | null
  states: StoryState[]
  requirements: Requirement[]
}

export interface ScriptBundle {
  scenes: Scene[]
  characters: Character[]
  assets: Asset[]
  days: Day[]
}

export interface ExceptionInfo {
  id: number
  shot_id: number
  shot_code: string | null
  shot_description: string | null
  requirement_id: number
  requirement_code: string | null
  requirement_title: string | null
  scene_code: string | null
  director_id: number
  director_name: string | null
  reason: string
  scope_note: string
  status: 'active' | 'revoked' | string
  applies_now: boolean
  created_at: string
  revoked_at: string | null
  revoke_reason: string
}

export interface EvalItem {
  requirement: Requirement
  state: ReqState
  exception: ExceptionInfo | null
  covered: boolean
  covered_by_exception: boolean
}

export interface Evaluation {
  shot_id: number
  can_start: boolean
  required_count: number
  confirmed_count: number
  exception_count: number
  blockers: {
    requirement_id: number
    code: string
    title: string
    category: string
    owner_dept: string
    status: string
    status_label: string
  }[]
  items: EvalItem[]
}

export interface Shot {
  id: number
  scene_id: number
  state_id: number
  code: string
  seq: number
  shot_size: string
  description: string
  planned_order: number
  status: string
  created_at: string
  scene_code: string | null
  scene_title: string | null
  scene_story_order: number | null
  state_label: string | null
  state_code: string | null
  evaluation?: Evaluation
}

export interface FieldNote {
  id: number
  day_id: number
  take_id: number | null
  author_id: number
  author_name: string
  kind: string
  content: string
  created_at: string
}

export interface Take {
  id: number
  shot_id: number
  day_id: number
  take_no: number
  code: string
  operator_id: number | null
  operator_name: string | null
  started_at: string
  stopped_at: string | null
  status: 'recording' | 'stopped' | string
  actual_performance: string
  usable_range: string
  deviation: string
  verdict: 'recorded' | 'usable' | 'retake' | 'failed' | string
  review_status: 'normal' | 'pending_review' | 'cleared' | 'reshoot' | string
  review_note: string
  exception_snapshot: {
    requirement_id: number
    requirement_code: string
    requirement_title: string
    exception_id: number
    exception_reason: string
  }[]
  created_at: string
  shot_code: string | null
  shot_description: string | null
  shot_size: string | null
  scene_id: number
  scene_code: string | null
  scene_title: string | null
  story_order: number | null
  state_id: number
  state_label: string | null
  day_date: string | null
  notes: FieldNote[]
}

export interface Change {
  id: number
  day_id: number
  asset_id: number | null
  asset_name: string | null
  requirement_id: number | null
  requirement_title: string | null
  registered_by: number
  registered_by_name: string
  kind: string
  title: string
  description: string
  before_desc: string
  after_desc: string
  occurred_at: string
  registered_at: string
  reported_late: boolean
  found_note: string
  affected_requirement_ids: number[]
}

export interface ReqTodo {
  requirement_id: number
  code: string
  title: string
  category: string
  owner_dept: string
  scene_code: string
  state_label: string
  status: string
  status_label: string
}

export interface BoardStats {
  shot_count: number
  take_count: number
  recording_count: number
  pending_review_count: number
  disputed_count: number
  todo_count: number
}

export interface Board {
  day: Day
  shots: Shot[]
  disputed: { requirement: Requirement; shot_ids: number[] }[]
  pending_takes: Take[]
  recording_take: Take | null
  requirement_todos: ReqTodo[]
  stats: BoardStats
}

export interface Todos {
  user: UserInfo
  requirement_todos: ReqTodo[]
  review_todos: Take[]
  recording_take: Take | null
  counts: { requirement: number; review: number }
}

export interface ReviewNodeShot {
  shot: Shot
  takes: Take[]
  usable_count: number
  has_pending: boolean
  has_failed: boolean
  has_exception: boolean
}

export interface StoryNode {
  scene_id: number
  scene_code: string
  scene_title: string
  story_order: number
  location: string
  time_label: string
  reference_image: string | null
  state_id: number
  state_code: string
  state_label: string
  state_description: string
  chain_status: 'connected' | 'review' | 'missing' | string
  shots: ReviewNodeShot[]
}

export interface ReviewBundle {
  day_id: number
  story_nodes: StoryNode[]
  shoot_order: Take[]
  summary: {
    node_count: number
    connected: number
    review: number
    missing: number
    take_count: number
    pending_count: number
    failed_count: number
  }
}

export interface Checkpoint {
  beat: string
  title: string
  passed: boolean
  expectation: string
  actual: string
  extra: Record<string, unknown>
}

export interface DemoReport {
  title: string
  day: Day
  all_checkpoints_passed: boolean
  checkpoints: Checkpoint[]
  final: {
    permissions: {
      shot_code: string
      scene: string
      state: string
      can_start: boolean
      required: number
      confirmed: number
      exceptions: number
      blockers: string[]
    }[]
    pending_review_takes: { code: string; shot: string; review_status: string; review_note: string }[]
    department_todos: ReqTodo[]
    review_todos_count: number
    stats: BoardStats
    story_chain: ReviewBundle['summary']
    shoot_order_codes: string[]
  }
}

export interface SimRow {
  start_no: number
  changed_codes: string[]
  fresh_checks: number
  reused_bindings: number
  evaluations: number
  wait_seconds: number
  note: string
}

export interface SimulationResult {
  title: string
  assumptions: Record<string, number | string>
  adopted_protocol: string
  full_check: {
    name: string
    confirm_events: number
    new_observations: number
    reused_bindings: number
    model_wait_seconds: number
    model_wait_minutes: number
    rows: { start_no: number; checked_items: number; confirm_events: number; wait_seconds: number }[]
    drawback: string
  }
  reuse: {
    name: string
    confirm_events: number
    first_binding: number
    supplementary_after_changes: number
    new_observations: number
    reused_bindings: number
    item_start_evaluations: number
    check_wait_seconds: number
    check_wait_minutes: number
    maintenance_seconds: number
    maintenance_minutes: number
    total_overhead_seconds: number
    total_overhead_minutes: number
    rows: SimRow[]
    change_log: {
      before_start: number
      changed_items: string[]
      registered_by_dept: string
      propagated_requirements: string[]
      registration_seconds: number
      propagation_seconds: number
      timing: string
    }[]
    boundary_rules: string[]
  }
  comparison: {
    confirm_event_reduction: number
    confirm_event_ratio: number
    wait_reduction_minutes: number
    headline: string
  }
}

// ==================== 服装试装与改制专项 ====================

export interface WardrobeClock {
  current_at: string
  label: string
}

export interface CostumeStyle {
  id: number
  code: string
  name: string
  description: string
  dimension_labels: Record<string, string>
  baseline_measurements: Record<string, number>
  note: string
}

export interface WardrobeActor {
  id: number
  code: string
  name: string
  role_label: string
  character_label: string
  user_id: number | null
  username: string | null
  measurements: Record<string, number>
  measurement_note: string
  status: 'available' | 'unavailable' | string
  measured_at: string | null
  registered_by: number | null
}

export interface CostumeStructure {
  id: number
  piece_id: number
  code: string
  name: string
  kind: 'reversible' | 'fixed' | string
  dimension: string
  min_delta: number
  max_delta: number
  seq: number
  description: string
}

export interface SharedApproval {
  approved: boolean
  actor_codes: string[]
  by: number
  by_name: string
  at: string
  note: string
  range_checks?: Record<string, { in_range: boolean }>
}

export interface CostumePiece {
  id: number
  code: string
  name: string
  style_id: number
  style_code: string | null
  style_name: string | null
  origin: 'raw_blank' | 'produced' | string
  status: 'raw' | 'ready' | 'altering' | 'repair' | 'cut' | string
  current_measurements: Record<string, number>
  baseline_measurements: Record<string, number>
  fit_scope: { actor_codes?: string[]; note?: string; certified_by_order?: number; at?: string; irreversible?: boolean; effect?: Record<string, unknown> }
  shared_approval: SharedApproval | null
  note: string
  reference_image: string | null
  structures: CostumeStructure[]
}

export interface WardrobePhoto {
  id: number
  url: string
  kind: 'before' | 'onbody' | 'after' | 'frame' | 'damage' | 'detail' | 'reference' | string
  caption: string
  actor_id: number | null
  piece_id: number | null
  order_id: number | null
  fitting_id: number | null
  slot_id: number | null
  registered_by: number | null
  registered_by_name: string
  created_at: string
}

export interface FitPoint { dimension?: string; label?: string; result?: string; note?: string }
export interface RomItem { action?: string; result?: string; note?: string }
export interface NeededChange { part?: string; issue?: string; change_kind?: 'reversible' | 'irreversible' | string; structure_code?: string; detail?: string }

export interface FittingRecord {
  id: number
  appointment_id: number
  actor_id: number
  piece_id: number
  fit_level: 'good' | 'adjust' | 'poor' | string
  fit_points: FitPoint[]
  range_of_motion: RomItem[]
  needed_changes: NeededChange[]
  conclusion: string
  photo_ids: number[]
  photos: WardrobePhoto[]
  recorded_by: number | null
  recorded_by_name: string
  recorded_at: string
}

export interface FittingAppointment {
  id: number
  code: string
  actor_id: number
  actor_code: string | null
  actor_name: string | null
  piece_id: number
  piece_code: string | null
  piece_name: string | null
  scheduled_at: string | null
  status: 'booked' | 'fitted' | 'cancelled' | string
  created_by: number | null
  created_by_name: string
  actor_opinion: string
  opinion_at: string | null
  note: string
  created_at: string
  fitting: FittingRecord | null
}

export interface AlterationItem {
  id: number
  order_id: number
  seq: number
  code: string
  part: string
  change_kind: 'reversible' | 'irreversible' | string
  structure_id: number | null
  dimension: string
  description: string
  target_delta: number | null
  minutes: number
  executed: boolean
  executed_by: number | null
  executed_by_name: string
  executed_at: string | null
  actual_delta: number | null
  execution_note: string
  execution_photo_id: number | null
}

export interface AlterationOrder {
  id: number
  code: string
  piece_id: number
  piece_code: string | null
  piece_name: string | null
  actor_id: number
  actor_code: string | null
  actor_name: string | null
  slot_id: number | null
  damage_report_id: number | null
  order_type: 'initial' | 'switch' | 'alter' | 'cut' | 'repair' | 'produce' | string
  title: string
  reason: string
  status: 'draft' | 'in_progress' | 'done' | 'rework' | string
  before_measurements: Record<string, number>
  before_photo_ids: number[]
  before_photos: WardrobePhoto[]
  created_by: number | null
  created_by_name: string
  started_by: number | null
  started_by_name: string
  started_at: string | null
  verified_at: string | null
  work_minutes_planned: number
  work_minutes_actual: number
  implementation_note: string
  after_measurements: Record<string, number>
  after_photo_ids: number[]
  after_photos: WardrobePhoto[]
  verified_by: number | null
  verified_by_name: string
  verify_note: string
  verification_passed: boolean
  irreversible_effect: Record<string, unknown>
  created_at: string
  items: AlterationItem[]
  recipe_complete: boolean
}

export interface CostumeApproval {
  id: number
  code: string
  director_id: number
  director_name: string | null
  actor_id: number
  actor_code: string | null
  actor_name: string | null
  piece_id: number
  piece_code: string | null
  slot_id: number | null
  scope: 'actor_piece' | 'slot' | string
  result: 'approved' | 'rejected' | string
  appearance_photo: WardrobePhoto | null
  note: string
  created_at: string
}

export interface CostumeBasis {
  id: number
  actor_id: number
  actor_code: string | null
  actor_name: string | null
  piece_id: number
  piece_code: string | null
  status: 'active' | 'withdrawn' | string
  approval_id: number | null
  fitting_id: number | null
  order_id: number | null
  recipe_snapshot: { complete?: boolean; items?: unknown[]; order_code?: string }
  valid_from: string
  withdrawn_at: string | null
  withdraw_reason: string
  created_at: string
}

export interface SlotCheck {
  code: string
  ok: boolean
  message: string
  [key: string]: unknown
}

export interface SlotEvaluation {
  slot_id: number
  slot_code: string
  scheduled_actor_code: string
  effective_actor_code: string
  replacement: ActorReplacement | null
  historical: boolean
  piece_code: string
  piece_status: string
  can_prepare: boolean
  can_shoot: boolean
  blockers: { code: string; message: string; [key: string]: unknown }[]
  checks: SlotCheck[]
}

export interface WardrobeShoot {
  id: number
  slot_id: number
  slot_code: string | null
  operator_id: number | null
  operator_name: string | null
  started_at: string
  ended_at: string | null
  note: string
  state_snapshot: Record<string, unknown>
  created_at: string
}

export interface WardrobeSlot {
  id: number
  code: string
  group: 'rotation' | 'parallel' | 'extra' | string
  seq: number
  label: string
  actor_id: number
  actor_code: string | null
  actor_name: string | null
  piece_id: number
  piece_code: string | null
  camera: string
  start_at: string
  end_at: string
  status: 'planned' | 'ready' | 'shot' | 'blocked' | 'cancelled' | string
  prep_note: string
  prepared_at: string | null
  shot_at: string | null
  shoot_record_id: number | null
  linked_order_id: number | null
  snapshot: Record<string, unknown>
  shoot: WardrobeShoot | null
  evaluation: SlotEvaluation
}

export interface WardrobeNotice {
  id: number
  code: string
  kind: 'basis_withdrawn' | 'conflict' | 'replacement' | 'repair' | 'info' | 'approval' | string
  title: string
  content: string
  audience: string
  actor_id: number | null
  piece_id: number | null
  slot_ids: number[]
  is_read: boolean
  created_at: string
}

export interface ActorReplacement {
  id: number
  code: string
  old_actor_id: number
  old_code: string | null
  old_name: string | null
  new_actor_id: number
  new_code: string | null
  new_name: string | null
  reason: string
  created_by: number | null
  created_by_name: string
  active: boolean
  created_at: string
}

export interface DamageReport {
  id: number
  code: string
  piece_id: number
  piece_code: string | null
  slot_id: number | null
  reported_by: number | null
  reported_by_name: string
  description: string
  photo_ids: number[]
  photos: WardrobePhoto[]
  severity: 'minor' | 'major' | string
  status: 'open' | 'repairing' | 'resolved' | string
  created_at: string
  resolved_at: string | null
}

export interface ConflictGroup {
  piece_id: number
  piece_code: string | null
  kind: string
  slots: { id: number; code: string; label: string; status: string; actor_code: string; start_at: string; end_at: string; camera: string }[]
  message: string
}

export interface CalculatorRow {
  rounds: number
  switches: number
  fixed: { piece_count: number; production_minutes: number; switch_minutes: number; total_work_minutes: number; switch_wait_minutes: number }
  shared: { piece_count: number; initial_minutes: number; switch_count: number; switch_minutes: number; total_work_minutes: number; switch_wait_minutes: number }
  work_delta_shared_minus_fixed: number
}

export interface RotationCalculator {
  title: string
  assumptions: Record<string, number | string>
  mechanism_adopted: string
  base_case_4: { rounds: number; fixed_total_minutes: number; fixed_piece_count: number; shared_total_minutes: number; shared_piece_count: number; shared_switch_count: number; tie: boolean; headline: string }
  extended_case_6: { rounds: number; fixed_total_minutes: number; fixed_piece_count: number; shared_total_minutes: number; shared_piece_count: number; shared_switch_count: number; work_increment_vs_4_minutes: number; fixed_increment_vs_4_minutes: number; pieces_saved: number; headline: string }
  crossover: { break_even_rounds: number; shared_cheaper_or_tie_rounds: number[]; shared_more_work_rounds: number[]; resource_benefit_always: string; conclusion: string }
  rows: CalculatorRow[]
}

export interface WardrobeConsistency {
  ok: boolean
  issues: string[]
  slot_evaluations: { slot_code: string; status: string; can_prepare: boolean; blockers: string[] }[]
}

export interface WardrobeState {
  clock: WardrobeClock
  adopted_mechanism: string
  mechanism_title: string
  mechanism_rules: string[]
  styles: CostumeStyle[]
  actors: WardrobeActor[]
  pieces: CostumePiece[]
  photos: WardrobePhoto[]
  appointments: FittingAppointment[]
  orders: AlterationOrder[]
  approvals: CostumeApproval[]
  bases: CostumeBasis[]
  slots: WardrobeSlot[]
  shoots: WardrobeShoot[]
  notices: WardrobeNotice[]
  replacements: ActorReplacement[]
  damage_reports: DamageReport[]
  conflicts: ConflictGroup[]
  calculator: RotationCalculator
  work_summary: { done_order_count: number; actual_work_minutes_total: number; minutes_by_type: Record<string, number>; rotation_switch_count: number }
  consistency: WardrobeConsistency
}

export interface WardrobeCheckpoint {
  beat: string
  title: string
  passed: boolean
  expectation: string
  actual: string
  extra: Record<string, unknown>
}

export interface WardrobeDemoReport {
  title: string
  all_checkpoints_passed: boolean
  checkpoints: WardrobeCheckpoint[]
  summary: {
    clock: WardrobeClock
    adopted_mechanism: string
    actors: { code: string; name: string; status: string }[]
    pieces: { code: string; status: string; fit_scope: string[] | undefined; shared: boolean }[]
    slots: { code: string; status: string; actor: string; effective_actor: string; piece: string; can_prepare: boolean }[]
    orders_done: number
    actual_work_minutes_total: number
    minutes_by_type: Record<string, number>
    notices: { code: string; kind: string; title: string }[]
    conflicts: ConflictGroup[]
    consistency: WardrobeConsistency
    calculator_headline_4: string
    calculator_headline_6: string
  }
}
