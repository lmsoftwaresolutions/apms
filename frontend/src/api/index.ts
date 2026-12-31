export type Tenant = {
  id: string;
  display_name: string;
  logo_url: string | null;
  android_face_terminal_enabled: boolean;
};

export type Me = {
  id: string;
  email: string;
  full_name: string;
  tenant: Tenant;
  permissions: string[];
  roles?: string[];
  employee_id?: string | null;
  employee_code?: string | null;
  must_change_password?: boolean;
};

export type Branch = {
  id: string;
  name: string;
  code: string;
  registration_number?: string | null;
  geofence_latitude?: number | null;
  geofence_longitude?: number | null;
  geofence_radius_m?: number | null;
  geofence_department_ids?: string[] | null;
  geofence_employee_ids?: string[] | null;
  allowed_bssids?: string[] | null;
  weekly_off_days?: number[];
  weekly_off_paid?: boolean;
  is_active: boolean;
};

export type PolicySummary = {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
  deleted_at?: string | null;
  late_arrival_allow_minutes: number;
  early_departure_allow_minutes: number;
};

export type ExtraHoursUnit = "MINUTE" | "HOUR" | "DAY";

export type OtApprovalMode =
  | "ALWAYS_REQUIRE_APPROVAL"
  | "AUTO_APPROVE_ALL"
  | "AUTO_APPROVE_BELOW_THRESHOLD"
  | "WFH_ONLY"
  | "THRESHOLD_BASED"
  | "DISABLED";

export type LatePenaltyAction = "WARNING" | "DEDUCT_LEAVE_HALF_DAY" | "LOSS_OF_PAY";

export type WfhWeekStartDay =
  | "MONDAY"
  | "TUESDAY"
  | "WEDNESDAY"
  | "THURSDAY"
  | "FRIDAY"
  | "SATURDAY"
  | "SUNDAY";

export type WfhQuotaSummary = {
  allow_wfh: boolean;
  auto_approval_enabled: boolean;
  require_location: boolean;
  week_start_day: WfhWeekStartDay | string;
  week_start: string;
  week_end: string;
  weekly_used: number;
  weekly_quota: number | null;
  monthly_used: number;
  monthly_quota: number | null;
  today_approved_mode: string | null;
  today_approved_target: string | null;
  can_auto_wfh_check_in: boolean;
};

export type AttendancePolicy = PolicySummary & {
  tenant_id: string;
  description: string | null;
  early_arrival_ignore_minutes: number;
  late_departure_ignore_minutes: number;
  half_day_late_cutoff_minutes: number | null;
  absent_late_cutoff_minutes: number | null;
  ot_minimum_minutes: number;
  ot_multiplier: string | number | null;
  extra_hours_amount: string | number | null;
  extra_hours_amount_unit: ExtraHoursUnit | null;
  max_ot_minutes_per_day: number | null;
  in_out_rule: "FIRST_IN_LAST_OUT" | "ALL_IN_OUT";
  allow_wfh: boolean;
  wfh_auto_approval_enabled: boolean;
  wfh_weekly_auto_quota: number | null;
  wfh_monthly_auto_quota: number | null;
  wfh_week_start_day: WfhWeekStartDay;
  wfh_require_location: boolean;
  allow_overtime: boolean;
  overtime_auto_approval_enabled: boolean;
  allow_wfh_overtime: boolean;
  wfh_ot_requires_approval: boolean;
  ot_approval_mode: OtApprovalMode;
  ot_auto_approve_threshold_minutes: number | null;
  quarterly_ot_cap_minutes: number | null;
  comp_off_minutes_per_day: number | null;
  max_free_lates_per_month: number;
  late_penalty_action: LatePenaltyAction;
  late_penalty_leave_type_id: string | null;
  has_assignment_history?: boolean;
  deleted_at: string | null;
  created_at: string;
  updated_at: string;
};

export type PolicyWriteInput = {
  code?: string;
  name: string;
  description?: string | null;
  is_active: boolean;
  late_arrival_allow_minutes: number;
  early_departure_allow_minutes: number;
  early_arrival_ignore_minutes: number;
  late_departure_ignore_minutes: number;
  half_day_late_cutoff_minutes?: number | null;
  absent_late_cutoff_minutes?: number | null;
  ot_minimum_minutes: number;
  ot_multiplier?: string | number | null;
  extra_hours_amount?: string | number | null;
  extra_hours_amount_unit?: ExtraHoursUnit | null;
  max_ot_minutes_per_day?: number | null;
  in_out_rule: "FIRST_IN_LAST_OUT" | "ALL_IN_OUT";
  allow_wfh: boolean;
  wfh_auto_approval_enabled: boolean;
  wfh_weekly_auto_quota?: number | null;
  wfh_monthly_auto_quota?: number | null;
  wfh_week_start_day?: WfhWeekStartDay;
  wfh_require_location?: boolean;
  allow_overtime: boolean;
  overtime_auto_approval_enabled: boolean;
  allow_wfh_overtime: boolean;
  wfh_ot_requires_approval: boolean;
  ot_approval_mode: OtApprovalMode;
  ot_auto_approve_threshold_minutes?: number | null;
  quarterly_ot_cap_minutes?: number | null;
  comp_off_minutes_per_day?: number | null;
  max_free_lates_per_month: number;
  late_penalty_action: LatePenaltyAction;
  late_penalty_leave_type_id?: string | null;
};

export type PolicyScopeType = "EMPLOYEE" | "DEPARTMENT" | "DESIGNATION";

export type PolicyOverride = {
  id: string;
  tenant_id: string;
  policy_id: string | null;
  scope_type: PolicyScopeType;
  scope_id: string;
  allow_wfh: boolean | null;
  wfh_auto_approval_enabled: boolean | null;
  wfh_weekly_quota: number | null;
  wfh_weekly_quota_mode: "ABSOLUTE" | "ADDITIVE";
  wfh_monthly_quota: number | null;
  wfh_quota_mode: "ABSOLUTE" | "ADDITIVE";
  wfh_require_location: boolean | null;
  allow_overtime: boolean | null;
  ot_approval_mode: OtApprovalMode | null;
  allow_wfh_overtime: boolean | null;
  wfh_ot_requires_approval: boolean | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type EffectivePolicy = {
  employee_id: string;
  effective_allow_wfh: boolean;
  effective_wfh_auto_approval_enabled: boolean;
  effective_wfh_weekly_quota: number | null;
  effective_wfh_quota: number | null;
  effective_wfh_week_start_day: string;
  effective_wfh_require_location: boolean;
  effective_allow_overtime: boolean;
  effective_overtime_auto_approval_enabled: boolean;
  effective_ot_approval_mode: string;
  effective_allow_wfh_overtime: boolean;
  effective_wfh_ot_requires_approval: boolean;
  policy_version_number?: number | null;
  policy_effective_from?: string | null;
  sources: Record<string, string>;
};

export type PolicyVersion = {
  id: string;
  policy_id: string;
  version_number: number;
  effective_from: string;
  effective_to: string | null;
  ot_minimum_minutes: number;
  ot_multiplier: string | null;
  extra_hours_amount: string | null;
  extra_hours_amount_unit: string | null;
  late_arrival_allow_minutes: number;
  early_departure_allow_minutes: number;
  allow_wfh: boolean;
  allow_overtime: boolean;
  change_reason: string | null;
  created_at: string;
};

export type EmployeePolicyAssignment = {
  id: string;
  employee_id: string;
  policy_id: string;
  policy_code: string | null;
  policy_name: string | null;
  effective_from: string;
  effective_to: string | null;
  reason: string | null;
  created_at: string;
};

export type PolicyOverrideWriteInput = {
  policy_id?: string | null;
  scope_type?: PolicyScopeType;
  scope_id?: string;
  allow_wfh?: boolean | null;
  wfh_auto_approval_enabled?: boolean | null;
  wfh_weekly_quota?: number | null;
  wfh_weekly_quota_mode?: "ABSOLUTE" | "ADDITIVE";
  wfh_monthly_quota?: number | null;
  wfh_quota_mode?: "ABSOLUTE" | "ADDITIVE";
  wfh_require_location?: boolean | null;
  allow_overtime?: boolean | null;
  ot_approval_mode?: OtApprovalMode | null;
  allow_wfh_overtime?: boolean | null;
  wfh_ot_requires_approval?: boolean | null;
  is_active?: boolean;
};

export type ShiftSessionInput = {
  session_order: number;
  name: string;
  start_time: string;
  end_time: string;
  pre_window_minutes?: number;
  post_window_minutes?: number;
  min_presence_ratio?: number | string;
  break_duration_minutes?: number;
};

export type ShiftSession = {
  id: string;
  session_order: number;
  name: string;
  start_time: string;
  end_time: string;
  pre_window_minutes: number;
  post_window_minutes: number;
  min_presence_ratio: string;
  break_duration_minutes: number;
  is_overnight: boolean;
};

export type ShiftTemplate = {
  id: string;
  tenant_id: string;
  code: string;
  name: string;
  shift_type: "FIXED" | "FLEXI" | "OVERNIGHT" | "SPLIT" | "CONTINUOUS" | string;
  color_code: string | null;
  is_overnight: boolean;
  continuous_duty_hours: number | null;
  half_day_minutes: number | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  sessions: ShiftSession[];
};

export type ShiftTemplateCreateInput = {
  code: string;
  name: string;
  shift_type: string;
  color_code?: string | null;
  continuous_duty_hours?: number | null;
  half_day_minutes?: number | null;
  sessions: ShiftSessionInput[];
};

export type ShiftTemplateUpdateInput = {
  name?: string | null;
  shift_type?: string | null;
  is_active?: boolean | null;
  color_code?: string | null;
  continuous_duty_hours?: number | null;
  half_day_minutes?: number | null;
  sessions?: ShiftSessionInput[] | null;
};

export type RosterDayMapping = {
  day_index: number;
  shift_template_id?: string | null;
  is_rest_day: boolean;
};

export type RosterPattern = {
  id: string;
  tenant_id: string;
  code: string;
  name: string;
  cycle_length_days: number;
  cycle_anchor_date: string;
  day_shift_mapping: RosterDayMapping[];
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type RosterPatternCreateInput = {
  code: string;
  name: string;
  cycle_length_days: number;
  cycle_anchor_date: string;
  day_shift_mapping: RosterDayMapping[];
};

export type MaterializeRosterInput = {
  employee_ids: string[];
  start_date: string;
  days: number;
  shift_template_id?: string | null;
  roster_pattern_id?: string | null;
  rest_weekdays?: number[] | null;
};

export type MaterializeRosterResponse = {
  total_materialized: number;
  employees_count: number;
  start_date: string;
  end_date: string;
};

export type PublishRosterRequest = {
  start_date: string;
  end_date: string;
  employee_ids?: string[] | null;
  department_id?: string | null;
};

export type PublishRosterResponse = {
  updated_count: number;
  start_date: string;
  end_date: string;
  is_published: boolean;
  published_at: string | null;
  published_by_user_id: string | null;
  published_by_name: string | null;
};

export type DatedShiftInstance = {
  id: string;
  tenant_id: string;
  employee_id: string;
  calendar_date: string;
  shift_template_id: string | null;
  roster_pattern_id: string | null;
  status: string;
  resolution_mode: string;
  sessions: Array<{
    session_order: number;
    name: string;
    start_time: string;
    end_time: string;
    break_duration_minutes?: number;
    is_overnight?: boolean;
  }>;
  is_rest_day: boolean;
  is_adhoc_modified: boolean;
  is_published: boolean;
  published_at: string | null;
  published_by_user_id: string | null;
  published_by_name: string | null;
  modified_by_user_id: string | null;
  modification_reason: string | null;
  modified_at: string | null;
  modified_by_name: string | null;
  created_at: string;
  updated_at: string;
};

export type AdHocOverrideInput = {
  shift_template_id?: string | null;
  is_rest_day: boolean;
  reason: string;
};

export type CancelShiftInput = {
  reason: string;
};

export type PunchEvent = {
  id: string;
  tenant_id: string;
  raw_envelope_id: string;
  employee_id: string;
  punch_time: string;
  punch_direction: "IN" | "OUT" | "UNKNOWN" | string;
  source: string;
  status: "ACTIVE" | "DUPLICATE_IGNORED" | "CONSENT_WITHDRAWN" | string;
  location_meta: Record<string, unknown> | null;
  created_at: string;
};

export type PunchIngestInput = {
  source: string;
  device_identifier?: string | null;
  raw_payload: Record<string, unknown> | string;
};

export type DeviceUserMap = {
  id: string;
  employee_id: string;
  vendor_user_id: string;
  device_identifier: string | null;
};

export type PunchIngestResult = {
  raw_envelope_id: string;
  source: string;
  total_received: number;
  active_punches: number;
  duplicates_ignored: number;
  unmatched_employees: string[];
  is_duplicate: boolean;
};

export type LiveBoardCard = {
  employee_id: string;
  employee_code: string;
  full_name: string;
  branch_name: string;
  department_name: string;
  bucket: string;
  detail: string;
};

export type LiveBoard = {
  as_of: string;
  in_count: number;
  late_count: number;
  missing_count: number;
  absent_3_day_count: number;
  cards: LiveBoardCard[];
};

export type UnassignedPunch = {
  punch_id: string;
  employee_id: string;
  employee_code: string;
  full_name: string;
  branch_name: string;
  department_name: string;
  calendar_date: string;
  punch_time: string;
  source: string;
  punch_direction: string | null;
  reason: string;
  reason_detail: string;
};

export type PaginatedAnomalies = {
  items: DailyAttendanceRecord[];
  total: number;
  all_count: number;
  needs_review_count: number;
  single_punch_count: number;
  late_penalty_count: number;
  page: number;
  page_size: number;
};

export type PaginatedUnassignedPunches = {
  items: UnassignedPunch[];
  total: number;
  all_count: number;
  no_shift_count: number;
  outside_window_count: number;
  rest_or_holiday_count: number;
  page: number;
  page_size: number;
};

export type EmployeeSummaryItem = {
  employee_id: string;
  employee_code: string;
  full_name: string;
  is_active: boolean;
  branch_id: string;
  department_name: string | null;
  designation_name: string | null;
  days: number;
  present: number;
  half_day: number;
  absent: number;
  anomalies: number;
  worked_minutes: number;
  overtime_minutes: number;
};

export type PaginatedEmployeeSummary = {
  items: EmployeeSummaryItem[];
  total: number;
  page: number;
  page_size: number;
  last_calculated_at?: string | null;
};

export type DailyRollupCounts = {
  present: number;
  half_day: number;
  absent: number;
  anomaly: number;
  total: number;
};

export type PaginatedDailyAttendance = {
  items: DailyAttendanceRecord[];
  total: number;
  counts: DailyRollupCounts;
  page: number;
  page_size: number;
  last_calculated_at?: string | null;
};

export type RecalculateRangeJobStatus = {
  job_id: string;
  status: string;
  evaluated?: number | null;
  errors?: number | null;
  error?: string | null;
};

export type DeviceFleetRow = {
  device_identifier: string;
  display_name?: string | null;
  source: string;
  last_seen_at: string | null;
  last_punch_at: string | null;
  clock_drift: boolean;
  drift_seconds: number | null;
  status: string;
  last_sync_at?: string | null;
  last_sync_status?: string | null;
  can_sync?: boolean;
};

export type DeviceSyncResult = {
  device_identifier: string;
  status: string;
  accepted: number;
  duplicates: number;
  unmapped: number;
};

export type DailyAttendanceRecord = {
  id: string;
  tenant_id: string;
  employee_id: string;
  calendar_date: string;
  dated_shift_instance_id: string | null;
  shift_template_id?: string | null;
  shift_code?: string | null;
  shift_name?: string | null;
  status: string;
  worked_duration_minutes: number;
  scheduled_duration_minutes: number;
  worked_ratio: number;
  late_minutes: number;
  early_departure_minutes: number;
  overtime_minutes: number;
  is_single_punch: boolean;
  anomaly_code: string | null;
  created_at: string;
  updated_at: string;
  sessions?: { check_in: string | null; check_out: string | null }[];
};

export type AttendanceTrace = {
  id: string;
  tenant_id: string;
  attendance_record_id: string;
  employee_id: string;
  calendar_date: string;
  trace_payload: Record<string, unknown>;
  evaluated_at: string;
};

export type RollupFailure = {
  id: string;
  employee_id: string;
  calendar_date: string;
  error_title: string;
  error_detail: string;
  created_at: string;
};

export type RecalculateRangeResult = {
  job_id: string;
  status: "queued";
  start_date: string;
  end_date: string;
};

export type MusterRegisterEmployee = {
  employee_id: string;
  employee_code: string;
  employee_name: string;
  department: string;
  designation: string;
  branch: string;
  daily_status: Record<string, string>;
  summary: {
    total_days: number;
    total_present: number;
    total_absent: number;
    total_leave: number;
    worked_hours: number;
    ot_hours: number;
  };
};

export type MusterRegister = {
  meta: {
    registration_number?: string;
    factory_name?: string;
    month_name?: string;
    year?: number;
  };
  days: number[];
  employees: MusterRegisterEmployee[];
};

export type MusterLine = {
  employee_id: string;
  employee_code: string;
  calendar_date: string;
  attendance_status: string | null;
  worked_minutes: number;
  overtime_minutes: number;
  anomaly_code: string | null;
  leave_type_code: string | null;
  leave_days: string | null;
  leave_portion: string | null;
};

export type MusterExportFormat = "xlsx" | "csv" | "pdf";
export type MusterExportTemplate = "standard" | "form_25" | "form_ii" | "form_t";

export type EssTodaySummary = {
  employee_id: string;
  employee_code?: string;
  branch_id?: string;
  calendar_date: string;
  punches: string[];
  status: string | null;
  worked_duration_minutes: number | null;
  overtime_minutes?: number;
  anomaly_code: string | null;
  shift?: {
    status: string;
    is_rest_day: boolean;
    sessions: Array<{
      session_order: number;
      name: string;
      start_time: string;
      end_time: string;
    }>;
  } | null;
  trace_summary?: Record<string, unknown> | null;
};

export type EssProfile = {
  employee: Employee;
  branch_name: string | null;
  department_name: string | null;
  designation_name: string | null;
  consent_events: Array<{
    id: string;
    action: string;
    purpose: string;
    retention: string;
    recorded_at: string;
  }>;
};

export type EssHoliday = {
  id: string;
  calendar_date: string;
  name: string;
};

export type EssAttendanceTrace = {
  calendar_date: string;
  status: string;
  worked_duration_minutes: number;
  overtime_minutes: number;
  anomaly_code: string | null;
  trace: Record<string, unknown> | null;
};

export type EssOvertimeRecord = {
  id: string;
  employee_id: string;
  calendar_date: string;
  raw_extra_minutes: number;
  approved_ot_minutes: number;
  ot_multiplier: string;
  comp_off_days_credited: string;
  status: string;
  reason?: string | null;
};

export type PortalAccess = {
  employee_id: string;
  has_login: boolean;
  user_id?: string | null;
  email?: string | null;
  is_active?: boolean | null;
  must_change_password?: boolean | null;
  roles: string[];
};

export type PortalAccessInput = {
  action: "CREATE" | "LINK" | "DISABLE" | "ENABLE" | "RESET_PASSWORD";
  email?: string;
  password?: string;
  user_id?: string;
  must_change_password?: boolean;
};

export type BulkAssignPolicyRequest = {
  policy_id: string;
  effective_from?: string;
  reason?: string;
  employee_ids?: string[] | null;
  branch_ids?: string[] | null;
  department_ids?: string[] | null;
  designation_ids?: string[] | null;
};

export type EmployeeCredential = {
  employee_code: string;
  full_name: string;
  email: string;
  password: string;
  must_change_password: boolean;
};

export type BulkUploadError = {
  row: number;
  employee_code: string | null;
  message: string;
};

export type BulkUploadRowPreview = {
  row: number;
  employee_code: string;
  full_name: string;
  branch_name: string | null;
  department_name: string | null;
  designation_name: string | null;
  create_login: boolean;
  status: "VALID" | "ERROR";
  errors: string[];
};

export type EmployeeBulkUploadResult = {
  dry_run: boolean;
  mode: "atomic" | "partial";
  total_rows: number;
  created_count: number;
  valid_count: number;
  error_count: number;
  preview_rows: BulkUploadRowPreview[];
  errors: BulkUploadError[];
  created_credentials: EmployeeCredential[];
};



export type EssCalendarDay = {
  calendar_date: string;
  status: string;
  worked_duration_minutes: number;
  overtime_minutes: number;
  anomaly_code: string | null;
};

export type EssShiftDay = {
  calendar_date: string;
  status: string;
  is_rest_day: boolean;
  sessions: Array<{
    session_order: number;
    name: string;
    start_time: string;
    end_time: string;
  }>;
};

export type WorkModeRequest = {
  id: string;
  employee_code?: string | null;
  employee_name?: string | null;
  employee_id: string;
  work_mode: "WFH" | "ON_DUTY" | string;
  calendar_date: string;
  session_target: "FULL" | "FIRST_HALF" | "SECOND_HALF" | string;
  reason: string;
  status: string;
  is_auto_approved: boolean;
  decision_reason: string | null;
  created_at: string;
};

export type LeaveType = {
  id: string;
  code: string;
  name: string;
  allow_negative_balance: boolean;
  sandwich_enabled: boolean;
  is_paid?: boolean;
};

export type HolidayItem = {
  id: string;
  branch_id?: string;
  calendar_date: string;
  name: string;
  is_paid?: boolean;
};

export type LeaveBalance = {
  leave_type_id: string;
  balance_days?: string;
  code?: string;
  name?: string;
  balance?: string;
};

export type LeaveRequestItem = {
  id: string;
  employee_id: string;
  start_date: string;
  end_date: string;
  portion: string;
  days: string;
  status: string;
  reason?: string;
  leave_type_id?: string;
  employee_code?: string;
  employee_name?: string;
  approver_comment?: string | null;
};

export type RegularizationItem = {
  id: string;
  employee_id: string;
  calendar_date: string;
  request_type: string;
  status: string;
  reason: string;
  requested_in?: string | null;
  requested_out?: string | null;
  approver_comment?: string | null;
  employee_code?: string;
  employee_name?: string;
};

export type OvertimeRecord = {
  id: string;
  employee_id: string;
  employee_code: string;
  employee_name: string;
  overtime_date: string;
  raw_overtime_minutes: number;
  approved_overtime_minutes: number;
  rate_multiplier: string | number | null;
  extra_hours_amount: string | number | null;
  extra_hours_amount_unit: string | null;
  status: string;
  decision_reason: string | null;
  worked_minutes: number | null;
  scheduled_minutes: number | null;
  quarterly_ot_minutes_used: number | null;
  quarterly_ot_cap_minutes: number | null;
  max_ot_minutes_per_day: number | null;
  comp_off_minutes_per_day: number | null;
};

export type Department = {
  id: string;
  branch_id: string;
  name: string;
  code: string;
  parent_dept_id?: string | null;
  weekly_off_days?: number[] | null;
  weekly_off_paid?: boolean | null;
  is_active: boolean;
};

export type EmployeeRow = {
  id: string;
  employee_code: string;
  full_name: string;
  department_id: string | null;
  designation_id: string | null;
  designation: string | null;
};

export type Employee = {
  id: string;
  tenant_id: string;
  user_id: string | null;
  branch_id: string;
  department_id: string | null;
  designation_id: string | null;
  policy_id: string | null;
  designation: string | null;
  employee_code: string;
  full_name: string;
  date_of_joining: string;
  date_of_birth: string | null;
  employment_type: string;
  probation_end_date: string | null;
  confirmation_date: string | null;
  pan_masked: string | null;
  aadhaar_masked: string | null;
  bank_account_masked: string | null;
  bank_ifsc_masked: string | null;
  epf_uan_masked: string | null;
  esic_number_masked: string | null;
  is_active: boolean;
  biometric_consent_at: string | null;
  created_at: string;
  updated_at: string;
};

export type EmployeeCreateInput = {
  employee_code: string;
  full_name: string;
  branch_id: string;
  department_id?: string | null;
  designation_id?: string | null;
  user_id?: string | null;
  policy_id?: string | null;
  designation?: string | null;
  date_of_joining: string;
  date_of_birth?: string | null;
  employment_type?: string;
  probation_end_date?: string | null;
  confirmation_date?: string | null;
  pan?: string | null;
  aadhaar?: string | null;
  bank_account?: string | null;
  bank_ifsc?: string | null;
  epf_uan?: string | null;
  esic_number?: string | null;
  biometric_consent?: boolean;
  is_active?: boolean;
};

export type EmployeeUpdateInput = {
  full_name?: string | null;
  branch_id?: string | null;
  department_id?: string | null;
  designation_id?: string | null;
  user_id?: string | null;
  policy_id?: string | null;
  designation?: string | null;
  date_of_joining?: string | null;
  date_of_birth?: string | null;
  employment_type?: string | null;
  probation_end_date?: string | null;
  confirmation_date?: string | null;
  pan?: string | null;
  aadhaar?: string | null;
  bank_account?: string | null;
  bank_ifsc?: string | null;
  epf_uan?: string | null;
  esic_number?: string | null;
  biometric_consent?: boolean | null;
  is_active?: boolean | null;
};

export type UnmaskPiiResult = Record<string, string | null>;

export type Designation = {
  id: string;
  department_id: string;
  name: string;
  code: string;
  description?: string | null;
  is_active: boolean;
};

export type Role = { id: string; code: string; name: string; is_system: boolean; permissions: string[] };

export type Permission = { code: string; module: string; resource: string; action: string; description: string };

export type DirectoryUser = { id: string; email: string; full_name: string; is_active: boolean; roles: string[] };

export type PendingAction = {
  id: string;
  tenant_id: string;
  action_type: string;
  subject_type: string;
  subject_id: string;
  due_date: string;
  status: "PENDING" | "RESOLVED" | "DISMISSED";
  priority: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  title: string;
  description: string | null;
  metadata: {
    employee_id?: string;
    employee_code?: string;
    full_name?: string;
    date_of_joining?: string;
    probation_end_date?: string;
    branch_id?: string;
    department_id?: string;
    designation_id?: string;
    [key: string]: any;
  };
  resolution: {
    action: "CONFIRM" | "EXTEND" | "DISMISS";
    note?: string;
    target_employment_type?: string;
    target_department_id?: string;
    target_designation_id?: string;
    new_end_date?: string;
    [key: string]: any;
  } | null;
  resolved_by: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
  days_remaining: number | null;
};

export type PendingActionCount = {
  pending: number;
  overdue: number;
  due_soon: number;
};

export type ResolvePendingActionInput = {
  action: "CONFIRM" | "EXTEND" | "DISMISS";
  note?: string;
  target_employment_type?: string;
  target_department_id?: string;
  target_designation_id?: string;
  new_end_date?: string;
};

const TOKEN_KEY = "apms.token";

export function loadToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function saveToken(token: string | null) {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* private mode */
  }
}

async function readError(response: Response): Promise<never> {
  let detail = response.statusText;
  try {
    const body = await response.json();
    detail = body.detail || body.title || detail;
  } catch {
    /* empty */
  }
  throw new Error(detail);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = loadToken();
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) await readError(response);
  if (response.status === 204 || response.status === 205) {
    return undefined as unknown as T;
  }
  const text = await response.text();
  if (!text || text.trim() === "") {
    return undefined as unknown as T;
  }
  return JSON.parse(text) as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; must_change_password?: boolean }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  loginEmployee: (subdomain: string, employee_code: string, password: string) =>
    request<{ access_token: string; must_change_password?: boolean }>("/api/v1/auth/login/employee", {
      method: "POST",
      body: JSON.stringify({ subdomain, employee_code, password }),
    }),
  changePassword: (current_password: string, new_password: string) =>
    request<void>("/api/v1/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
  me: () => request<Me>("/api/v1/auth/me"),
  updateTenant: (payload: {
    display_name?: string | null;
    logo_url?: string | null;
    android_face_terminal_enabled?: boolean;
  }) =>
    request<Tenant>("/api/v1/auth/tenant", { method: "PATCH", body: JSON.stringify(payload) }),
  branches: () => request<Branch[]>("/api/v1/branches"),
  createBranch: (name: string, code: string) =>
    request<Branch>("/api/v1/branches", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ name, code }),
    }),
  updateBranch: (
    id: string,
    body: Partial<
      Pick<
        Branch,
        | "name"
        | "code"
        | "registration_number"
        | "geofence_latitude"
        | "geofence_longitude"
        | "geofence_radius_m"
        | "geofence_department_ids"
        | "geofence_employee_ids"
        | "allowed_bssids"
        | "weekly_off_days"
        | "weekly_off_paid"
        | "is_active"
      >
    >,
  ) => request<Branch>(`/api/v1/branches/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteBranch: (id: string) => request(`/api/v1/branches/${id}`, { method: "DELETE" }),
  departments: (branchId?: string) =>
    request<Department[]>(branchId ? `/api/v1/departments?branch_id=${encodeURIComponent(branchId)}` : "/api/v1/departments"),
  createDepartment: (branch_id: string, name: string, code: string, parent_dept_id?: string | null) =>
    request<Department>("/api/v1/departments", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ branch_id, name, code, parent_dept_id: parent_dept_id || null }),
    }),
  updateDepartment: (
    id: string,
    body: Partial<Pick<Department, "name" | "code" | "branch_id" | "parent_dept_id" | "weekly_off_days" | "weekly_off_paid" | "is_active">>,
  ) => request<Department>(`/api/v1/departments/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteDepartment: (id: string) => request(`/api/v1/departments/${id}`, { method: "DELETE" }),
  designations: (departmentId?: string) =>
    request<Designation[]>(
      departmentId ? `/api/v1/designations?department_id=${encodeURIComponent(departmentId)}` : "/api/v1/designations",
    ),
  createDesignation: (department_id: string, name: string, code: string, description?: string | null) =>
    request<Designation>("/api/v1/designations", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ department_id, name, code, description: description || null }),
    }),
  updateDesignation: (
    id: string,
    body: Partial<Pick<Designation, "name" | "code" | "description" | "is_active">>,
  ) => request<Designation>(`/api/v1/designations/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteDesignation: (id: string) => request(`/api/v1/designations/${id}`, { method: "DELETE" }),
  employees: (departmentId: string, isActive?: boolean) => {
    const query = new URLSearchParams({ department_id: departmentId });
    if (isActive !== undefined) query.set("is_active", String(isActive));
    return request<EmployeeRow[]>(`/api/v1/employees?${query.toString()}`);
  },
  employeesList: (params?: { branch_id?: string; department_id?: string; is_active?: boolean }) => {
    const query = new URLSearchParams();
    if (params?.branch_id) query.set("branch_id", params.branch_id);
    if (params?.department_id) query.set("department_id", params.department_id);
    if (params?.is_active !== undefined) query.set("is_active", String(params.is_active));
    const qs = query.toString();
    return request<Employee[]>(`/api/v1/employees${qs ? `?${qs}` : ""}`);
  },
  employee: (id: string) => request<Employee>(`/api/v1/employees/${id}`),
  createEmployee: (payload: EmployeeCreateInput) =>
    request<Employee>("/api/v1/employees", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }),
  updateEmployee: (id: string, payload: EmployeeUpdateInput) =>
    request<Employee>(`/api/v1/employees/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  // deleteEmployee: (id: string) =>
  //   request<{ id: string }>(`/api/v1/employees/${id}`, { method: "DELETE" }),
  unmaskPii: (id: string, fields: string[]) =>
    request<UnmaskPiiResult>(`/api/v1/employees/${id}/unmask`, {
      method: "POST",
      body: JSON.stringify({ fields }),
    }),
  getEmployeePortalAccess: (id: string) =>
    request<PortalAccess>(`/api/v1/employees/${id}/portal-access`),
  configureEmployeePortalAccess: (id: string, payload: PortalAccessInput) =>
    request<PortalAccess>(`/api/v1/employees/${id}/portal-access`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  assignDesignation: (id: string, designation_id: string | null) =>
    request<EmployeeRow>(`/api/v1/employees/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ designation_id }),
    }),
  assignEmployeesPolicy: (payload: BulkAssignPolicyRequest) =>
    request<{ updated: number; policy_id: string }>("/api/v1/employees/assign-policy", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  downloadEmployeeTemplate: async (): Promise<string> => {
    const token = loadToken();
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const response = await fetch("/api/v1/employees/bulk-template", { headers });
    if (!response.ok) await readError(response);
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const filename = match?.[1] || "employee_bulk_upload_template.xlsx";
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    return filename;
  },
  bulkUploadEmployees: async (
    file: File,
    dryRun: boolean,
    mode: "atomic" | "partial"
  ): Promise<EmployeeBulkUploadResult> => {
    const form = new FormData();
    form.append("file", file);
    const query = new URLSearchParams({ dry_run: String(dryRun), mode });
    const token = loadToken();
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    // Note: do not set Content-Type for FormData; the browser sets the multipart boundary.
    const response = await fetch(`/api/v1/employees/bulk-upload?${query.toString()}`, {
      method: "POST",
      headers,
      body: form,
    });
    if (!response.ok) await readError(response);
    const text = await response.text();
    return JSON.parse(text) as EmployeeBulkUploadResult;
  },
  roles: () => request<Role[]>("/api/v1/roles"),
  permissions: () => request<Permission[]>("/api/v1/permissions"),
  createRole: (code: string, name: string, permissions: string[]) =>
    request<Role>("/api/v1/roles", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ code, name, permissions }),
    }),
  updateRole: (id: string, permissions: string[]) =>
    request<Role>(`/api/v1/roles/${id}`, { method: "PATCH", body: JSON.stringify({ permissions }) }),
  users: () => request<DirectoryUser[]>("/api/v1/users"),
  createUser: (payload: { email: string; full_name: string; password?: string; role_id?: string }) =>
    request<DirectoryUser>("/api/v1/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  assignRole: (userId: string, roleId: string) =>
    request<DirectoryUser>(`/api/v1/users/${userId}/roles`, {
      method: "POST",
      body: JSON.stringify({ role_id: roleId }),
    }),
  unassignRole: (userId: string, roleId: string) =>
    request<void>(`/api/v1/users/${userId}/roles/${roleId}`, {
      method: "DELETE",
    }),
  pendingActions: (params?: { status?: string; action_type?: string }) => {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (params?.action_type) search.set("action_type", params.action_type);
    const qs = search.toString();
    return request<PendingAction[]>(`/api/v1/pending-actions${qs ? `?${qs}` : ""}`);
  },
  pendingActionsCount: () => request<PendingActionCount>("/api/v1/pending-actions/count"),
  scanPendingActions: () =>
    request<{ status: string; new_actions_created: number }>("/api/v1/pending-actions/scan", {
      method: "POST",
    }),
  resolvePendingAction: (id: string, payload: ResolvePendingActionInput) =>
    request<PendingAction>(`/api/v1/pending-actions/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  policyDuplicates: () =>
    request<{ policy_ids: string[]; codes: string[]; names: string[] }[]>("/api/v1/policies/duplicates"),
  policies: (isActive?: boolean) =>
    request<AttendancePolicy[]>(
      isActive !== undefined ? `/api/v1/policies?is_active=${String(isActive)}` : "/api/v1/policies",
    ),
  createPolicy: (payload: PolicyWriteInput) =>
    request<AttendancePolicy>("/api/v1/policies", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }),
  updatePolicy: (id: string, payload: Partial<PolicyWriteInput> & { effective_from?: string; change_reason?: string }) =>
    request<AttendancePolicy>(`/api/v1/policies/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  policyVersions: (id: string) =>
    request<PolicyVersion[]>(`/api/v1/policies/${id}/versions`),
  employeePolicyHistory: (employeeId: string) =>
    request<EmployeePolicyAssignment[]>(`/api/v1/employees/${employeeId}/policy-history`),
  deletePolicy: (id: string) => request<void>(`/api/v1/policies/${id}`, { method: "DELETE" }),
  policyOverrides: () => request<PolicyOverride[]>("/api/v1/policies/overrides"),
  createPolicyOverride: (payload: PolicyOverrideWriteInput) =>
    request<PolicyOverride>("/api/v1/policies/overrides", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePolicyOverride: (id: string, payload: PolicyOverrideWriteInput) =>
    request<PolicyOverride>(`/api/v1/policies/overrides/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deletePolicyOverride: (id: string) =>
    request<void>(`/api/v1/policies/overrides/${id}`, { method: "DELETE" }),
  effectivePolicy: (employeeId: string, asOfDate?: string) => {
    const params = new URLSearchParams({ employee_id: employeeId });
    if (asOfDate) params.set("as_of_date", asOfDate);
    return request<EffectivePolicy>(`/api/v1/policies/effective-config?${params.toString()}`);
  },
  shiftTemplates: (activeOnly = false) =>
    request<ShiftTemplate[]>(`/api/v1/shifts/templates?active_only=${String(activeOnly)}`),
  shiftTemplate: (id: string) => request<ShiftTemplate>(`/api/v1/shifts/templates/${id}`),
  createShiftTemplate: (payload: ShiftTemplateCreateInput) =>
    request<ShiftTemplate>("/api/v1/shifts/templates", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }),
  updateShiftTemplate: (id: string, payload: ShiftTemplateUpdateInput) =>
    request<ShiftTemplate>(`/api/v1/shifts/templates/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteShiftTemplate: (id: string) =>
    request<void>(`/api/v1/shifts/templates/${id}`, { method: "DELETE" }),
  rosterPatterns: () => request<RosterPattern[]>("/api/v1/roster/patterns"),
  createRosterPattern: (payload: RosterPatternCreateInput) =>
    request<RosterPattern>("/api/v1/roster/patterns", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  materializeRoster: (payload: MaterializeRosterInput) =>
    request<MaterializeRosterResponse>("/api/v1/roster/materialize", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  rosterInstances: (params?: { employee_id?: string; start_date?: string; end_date?: string }) => {
    const query = new URLSearchParams();
    if (params?.employee_id) query.set("employee_id", params.employee_id);
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    const qs = query.toString();
    return request<DatedShiftInstance[]>(`/api/v1/roster/instances${qs ? `?${qs}` : ""}`);
  },
  overrideShiftInstance: (id: string, payload: AdHocOverrideInput) =>
    request<DatedShiftInstance>(`/api/v1/roster/instances/${id}/override`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  cancelShiftInstance: (id: string, payload: CancelShiftInput) =>
    request<DatedShiftInstance>(`/api/v1/roster/instances/${id}/cancel`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  publishRoster: (payload: PublishRosterRequest) =>
    request<PublishRosterResponse>("/api/v1/roster/publish", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  unpublishRoster: (payload: PublishRosterRequest) =>
    request<PublishRosterResponse>("/api/v1/roster/unpublish", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  punches: (params?: {
    employee_id?: string;
    start_time?: string;
    end_time?: string;
    status?: string;
    limit?: number;
    offset?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.employee_id) query.set("employee_id", params.employee_id);
    if (params?.start_time) query.set("start_time", params.start_time);
    if (params?.end_time) query.set("end_time", params.end_time);
    if (params?.status) query.set("status", params.status);
    if (params?.limit !== undefined) query.set("limit", String(params.limit));
    if (params?.offset !== undefined) query.set("offset", String(params.offset));
    const qs = query.toString();
    return request<PunchEvent[]>(`/api/v1/punches${qs ? `?${qs}` : ""}`);
  },
  ingestPunches: (payload: PunchIngestInput) =>
    request<PunchIngestResult>("/api/v1/punches/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deviceUserMaps: () => request<DeviceUserMap[]>("/api/v1/punches/device-users"),
  createDeviceUserMap: (payload: {
    employee_id: string;
    vendor_user_id: string;
    device_identifier?: string | null;
  }) =>
    request<DeviceUserMap>("/api/v1/punches/device-users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteDeviceUserMap: (id: string) =>
    request<void>(`/api/v1/punches/device-users/${id}`, { method: "DELETE" }),
  liveBoard: () => request<LiveBoard>("/api/v1/attendance/live-board"),
  unassignedPunches: (params?: { start_date?: string; end_date?: string }) => {
    const query = new URLSearchParams();
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    const qs = query.toString();
    return request<UnassignedPunch[]>(`/api/v1/attendance/unassigned-punches${qs ? `?${qs}` : ""}`);
  },
  unassignedPunchesPaged: (params?: {
    start_date?: string;
    end_date?: string;
    search?: string;
    branch_name?: string;
    department_name?: string;
    category?: string;
    actionable_only?: boolean;
    page?: number;
    page_size?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    if (params?.search) query.set("search", params.search);
    if (params?.branch_name) query.set("branch_name", params.branch_name);
    if (params?.department_name) query.set("department_name", params.department_name);
    if (params?.category) query.set("category", params.category);
    if (params?.actionable_only) query.set("actionable_only", "true");
    if (params?.page) query.set("page", String(params.page));
    if (params?.page_size) query.set("page_size", String(params.page_size));
    const qs = query.toString();
    return request<PaginatedUnassignedPunches>(
      `/api/v1/attendance/unassigned-punches/paged${qs ? `?${qs}` : ""}`,
    );
  },
  attendanceAnomalies: (params?: {
    start_date?: string;
    end_date?: string;
    search?: string;
    branch_name?: string;
    department_name?: string;
    category?: string;
    page?: number;
    page_size?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    if (params?.search) query.set("search", params.search);
    if (params?.branch_name) query.set("branch_name", params.branch_name);
    if (params?.department_name) query.set("department_name", params.department_name);
    if (params?.category) query.set("category", params.category);
    if (params?.page) query.set("page", String(params.page));
    if (params?.page_size) query.set("page_size", String(params.page_size));
    const qs = query.toString();
    return request<PaginatedAnomalies>(`/api/v1/attendance/anomalies${qs ? `?${qs}` : ""}`);
  },
  employeeSummary: (params: {
    start_date: string;
    end_date: string;
    branch_id?: string;
    department_id?: string;
    search?: string;
    employee_status?: "active" | "all" | "inactive";
    page?: number;
    page_size?: number;
  }) => {
    const query = new URLSearchParams();
    query.set("start_date", params.start_date);
    query.set("end_date", params.end_date);
    if (params.branch_id) query.set("branch_id", params.branch_id);
    if (params.department_id) query.set("department_id", params.department_id);
    if (params.search) query.set("search", params.search);
    if (params.employee_status) query.set("employee_status", params.employee_status);
    if (params.page) query.set("page", String(params.page));
    if (params.page_size) query.set("page_size", String(params.page_size));
    return request<PaginatedEmployeeSummary>(`/api/v1/attendance/summary?${query.toString()}`);
  },
  deviceFleet: () => request<DeviceFleetRow[]>("/api/v1/devices/fleet"),
  syncDevice: (deviceIdentifier: string) =>
    request<DeviceSyncResult>(`/api/v1/devices/${encodeURIComponent(deviceIdentifier)}/sync`, {
      method: "POST",
    }),
  dailyAttendance: (params?: {
    employee_id?: string;
    start_date?: string;
    end_date?: string;
    anomalies_only?: boolean;
  }) => {
    const query = new URLSearchParams();
    if (params?.employee_id) query.set("employee_id", params.employee_id);
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    if (params?.anomalies_only) query.set("anomalies_only", "true");
    const qs = query.toString();
    return request<DailyAttendanceRecord[]>(`/api/v1/attendance/daily${qs ? `?${qs}` : ""}`);
  },
  dailyAttendancePaged: (params?: {
    start_date?: string;
    end_date?: string;
    branch_id?: string;
    department_id?: string;
    designation_id?: string;
    shift_template_id?: string;
    search?: string;
    status?: string;
    exception_only?: boolean;
    page?: number;
    page_size?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    if (params?.branch_id) query.set("branch_id", params.branch_id);
    if (params?.department_id) query.set("department_id", params.department_id);
    if (params?.designation_id) query.set("designation_id", params.designation_id);
    if (params?.shift_template_id) query.set("shift_template_id", params.shift_template_id);
    if (params?.search) query.set("search", params.search);
    if (params?.status) query.set("status", params.status);
    if (params?.exception_only) query.set("exception_only", "true");
    if (params?.page) query.set("page", String(params.page));
    if (params?.page_size) query.set("page_size", String(params.page_size));
    const qs = query.toString();
    return request<PaginatedDailyAttendance>(
      `/api/v1/attendance/daily/paged${qs ? `?${qs}` : ""}`,
    );
  },
  attendanceTrace: (recordId: string) =>
    request<AttendanceTrace>(`/api/v1/attendance/${recordId}/trace`),
  runAttendanceCutoff: () =>
    request<{ evaluated: number }>("/api/v1/attendance/rollup/cutoff", { method: "POST" }),
  recalculateAttendance: (employee_id: string, calendar_date: string) =>
    request<DailyAttendanceRecord>("/api/v1/attendance/recalculate", {
      method: "POST",
      body: JSON.stringify({ employee_id, calendar_date }),
    }),
  recalculateAttendanceRange: (payload: {
    start_date: string;
    end_date: string;
    employee_ids?: string[] | null;
    branch_ids?: string[] | null;
    department_ids?: string[] | null;
    designation_ids?: string[] | null;
  }) =>
    request<RecalculateRangeResult>("/api/v1/attendance/recalculate-range", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  recalculateAttendanceRangeStatus: (jobId: string) =>
    request<RecalculateRangeJobStatus>(`/api/v1/attendance/recalculate-range/${jobId}`),
  attendanceRollupFailures: () =>
    request<RollupFailure[]>("/api/v1/attendance/rollup/failures"),
  musterRegister: (params: {
    year: number;
    month: number;
    branch_id?: string;
    department_id?: string;
  }) => {
    const query = new URLSearchParams({
      year: String(params.year),
      month: String(params.month),
    });
    if (params.branch_id) query.set("branch_id", params.branch_id);
    if (params.department_id) query.set("department_id", params.department_id);
    return request<MusterRegister>(`/api/v1/muster/register?${query.toString()}`);
  },
  musterLines: (params: {
    year: number;
    month: number;
    branch_id?: string;
    department_id?: string;
  }) => {
    const query = new URLSearchParams({
      year: String(params.year),
      month: String(params.month),
    });
    if (params.branch_id) query.set("branch_id", params.branch_id);
    if (params.department_id) query.set("department_id", params.department_id);
    return request<MusterLine[]>(`/api/v1/muster/lines?${query.toString()}`);
  },
  downloadMusterExport: async (params: {
    year: number;
    month: number;
    format: MusterExportFormat;
    template?: MusterExportTemplate;
    department_id?: string;
    branch_id?: string;
  }): Promise<string> => {
    const query = new URLSearchParams({
      year: String(params.year),
      month: String(params.month),
      format: params.format,
      template: params.template || "standard",
    });
    if (params.department_id) query.set("department_id", params.department_id);
    if (params.branch_id) query.set("branch_id", params.branch_id);
    query.set("refresh", "true");

    const token = loadToken();
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);

    type ExportJob = { job_id: string; status: string; filename: string; error_detail?: string | null };
    const queued = await request<ExportJob>(`/api/v1/muster/export?${query.toString()}`);
    let status = queued.status;
    let failure = queued.error_detail;
    for (let attempt = 0; attempt < 180 && status === "queued"; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      const current = await request<ExportJob>(`/api/v1/muster/export/jobs/${queued.job_id}`);
      status = current.status;
      failure = current.error_detail;
    }
    if (status === "failed") {
      throw new Error(failure || "The muster file could not be built.");
    }
    if (status !== "ready") {
      throw new Error("The muster export is still queued. Try the download again in a moment.");
    }

    const response = await fetch(`/api/v1/muster/export/jobs/${queued.job_id}/file`, { headers });
    if (!response.ok) {
      await readError(response);
    }

    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const filename =
      match?.[1] ||
      `muster_${params.year}_${String(params.month).padStart(2, "0")}.${params.format}`;

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    return filename;
  },
  essToday: () => request<EssTodaySummary>("/api/v1/ess/today"),
  essProfile: () => request<EssProfile>("/api/v1/ess/profile"),
  essHolidays: (start_date: string, end_date: string) =>
    request<EssHoliday[]>(
      `/api/v1/ess/holidays?start_date=${encodeURIComponent(start_date)}&end_date=${encodeURIComponent(end_date)}`,
    ),
  essAttendanceTrace: (calendar_date: string) =>
    request<EssAttendanceTrace>(`/api/v1/ess/attendance/${encodeURIComponent(calendar_date)}/trace`),
  essMyOvertimeRecords: () =>
    request<EssOvertimeRecord[]>("/api/v1/ess/overtime/my-records"),
  essCalendar: (start_date: string, end_date: string) =>
    request<EssCalendarDay[]>(
      `/api/v1/ess/calendar?start_date=${encodeURIComponent(start_date)}&end_date=${encodeURIComponent(end_date)}`,
    ),
  essShifts: (start_date: string, end_date: string) =>
    request<EssShiftDay[]>(
      `/api/v1/ess/shifts?start_date=${encodeURIComponent(start_date)}&end_date=${encodeURIComponent(end_date)}`,
    ),
  essMyWorkModeRequests: () =>
    request<WorkModeRequest[]>("/api/v1/ess/work-modes/my-requests"),
  essWorkModeQuota: (calendar_date?: string) =>
    request<WfhQuotaSummary>(
      `/api/v1/ess/work-modes/quota${calendar_date ? `?calendar_date=${encodeURIComponent(calendar_date)}` : ""}`,
    ),
  workModeRequests: (params?: { status?: string; start_date?: string; end_date?: string }) => {
    const query = new URLSearchParams();
    if (params?.status && params.status !== "ALL") query.set("status", params.status);
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    const qs = query.toString();
    return request<WorkModeRequest[]>(`/api/v1/work-modes/requests${qs ? `?${qs}` : ""}`);
  },
  approveWorkModeRequest: (id: string, decision_reason?: string) =>
    request<WorkModeRequest>(`/api/v1/work-modes/requests/${encodeURIComponent(id)}/approve`, {
      method: "POST",
      body: JSON.stringify({ decision_reason: decision_reason || null }),
    }),
  rejectWorkModeRequest: (id: string, decision_reason: string) =>
    request<WorkModeRequest>(`/api/v1/work-modes/requests/${encodeURIComponent(id)}/reject`, {
      method: "POST",
      body: JSON.stringify({ decision_reason }),
    }),
  essCancelWorkMode: (id: string) =>
    request<void>(`/api/v1/ess/work-modes/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  essApplyWorkMode: (payload: {
    work_mode: "WFH" | "ON_DUTY";
    calendar_date: string;
    session_target: "FULL" | "FIRST_HALF" | "SECOND_HALF";
    reason: string;
  }) =>
    request<WorkModeRequest>("/api/v1/ess/work-modes/apply", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  leaveTypes: () => request<LeaveType[]>("/api/v1/leave/types"),
  createLeaveType: (payload: {
    code: string;
    name: string;
    allow_negative_balance: boolean;
    sandwich_enabled: boolean;
    is_paid: boolean;
  }) =>
    request<{ id: string; code: string }>("/api/v1/leave/types", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateLeaveType: (
    id: string,
    payload: {
      code?: string;
      name?: string;
      allow_negative_balance?: boolean;
      sandwich_enabled?: boolean;
      is_paid?: boolean;
    },
  ) =>
    request<LeaveType>(`/api/v1/leave/types/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteLeaveType: (id: string) =>
    request<void>(`/api/v1/leave/types/${id}`, {
      method: "DELETE",
    }),
  holidays: (branchId: string, startDate: string, endDate: string) =>
    request<HolidayItem[]>(
      `/api/v1/leave/holidays?branch_id=${encodeURIComponent(branchId)}&start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}`,
    ),
  createHoliday: (payload: { branch_id: string; calendar_date: string; name: string; is_paid: boolean }) =>
    request<{ id: string; name: string }>("/api/v1/leave/holidays", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateHoliday: (
    id: string,
    payload: { branch_id?: string; calendar_date?: string; name?: string; is_paid?: boolean },
  ) =>
    request<HolidayItem>(`/api/v1/leave/holidays/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteHoliday: (id: string) =>
    request<void>(`/api/v1/leave/holidays/${id}`, {
      method: "DELETE",
    }),
  creditLeave: (payload: {
    employee_id: string;
    leave_type_id: string;
    days: number;
    calendar_date: string;
    entry_type: "ACCRUAL" | "CREDIT";
  }) =>
    request<{ id: string; entry_type: string; days: string }>("/api/v1/leave/credits", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  bulkCreditLeave: (payload: {
    employee_ids: string[];
    leave_type_id: string;
    days: number;
    calendar_date: string;
    entry_type: "ACCRUAL" | "CREDIT";
  }) =>
    request<{ credited_count: number; days: string; entry_type: string }>("/api/v1/leave/credits/bulk", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  leaveBalances: (employeeId?: string) =>
    request<LeaveBalance[]>(
      employeeId
        ? `/api/v1/leave/balances?employee_id=${encodeURIComponent(employeeId)}`
        : "/api/v1/leave/balances",
    ),
  leaveRequests: () => request<LeaveRequestItem[]>("/api/v1/leave/requests"),
  reviewLeaveRequest: (id: string, approve: boolean, comment?: string) =>
    request<{ id: string; status: string; skipped_dates: string[] }>(`/api/v1/leave/requests/${id}/review`, {
      method: "POST",
      body: JSON.stringify({ approve, comment: comment ?? null }),
    }),
  createLeaveRequest: (payload: {
    employee_id?: string | null;
    leave_type_id: string;
    start_date: string;
    end_date: string;
    portion?: string;
    reason: string;
  }) =>
    request<{ id: string; status: string; days: string }>("/api/v1/leave/requests", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  overtimeRecords: (params?: { status?: string; start_date?: string; end_date?: string }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set("status", params.status);
    if (params?.start_date) query.set("start_date", params.start_date);
    if (params?.end_date) query.set("end_date", params.end_date);
    const qs = query.toString();
    return request<OvertimeRecord[]>(`/api/v1/attendance/overtime${qs ? `?${qs}` : ""}`);
  },
  overtimeRecord: (id: string) => request<OvertimeRecord>(`/api/v1/attendance/overtime/${id}`),
  approveOvertime: (id: string, approved_minutes: number, decision_reason?: string) =>
    request<OvertimeRecord>(`/api/v1/attendance/overtime/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ approved_minutes, decision_reason: decision_reason ?? null }),
    }),
  convertOvertimeCompOff: (id: string, decision_reason?: string) =>
    request<OvertimeRecord>(`/api/v1/attendance/overtime/${id}/convert-compoff`, {
      method: "POST",
      body: JSON.stringify({ decision_reason: decision_reason ?? null }),
    }),
  rejectOvertime: (id: string, decision_reason: string) =>
    request<OvertimeRecord>(`/api/v1/attendance/overtime/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ decision_reason }),
    }),
  regularizations: () => request<RegularizationItem[]>("/api/v1/attendance/regularizations"),
  reviewRegularization: (id: string, approve: boolean, comment?: string) =>
    request<RegularizationItem>(`/api/v1/attendance/regularizations/${id}/review`, {
      method: "POST",
      body: JSON.stringify({ approve, comment: comment ?? null }),
    }),
  createRegularization: (payload: {
    employee_id?: string | null;
    calendar_date: string;
    request_type: string;
    requested_in?: string | null;
    requested_out?: string | null;
    reason: string;
  }) =>
    request<RegularizationItem>("/api/v1/attendance/regularizations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  essMobilePunchContext: () =>
    request<{
      employee_id: string;
      employee_code: string;
      full_name: string;
      android_face_terminal_enabled: boolean;
      wfh?: WfhQuotaSummary;
      branch: {
        id: string;
        name: string;
        code: string;
        geofence_latitude: number | null;
        geofence_longitude: number | null;
        geofence_radius_m: number | null;
      } | null;
      today_punches: Array<{
        id: string;
        punch_time: string;
        punch_direction: string;
        source: string;
        status: string;
        location_meta?: Record<string, unknown> | null;
      }>;
    }>("/api/v1/ess/mobile-punch/context"),
  essWfhPunch: (payload: {
    punch_direction: "IN" | "OUT";
    latitude?: number | null;
    longitude?: number | null;
    accuracy_m?: number | null;
  }) =>
    request<{
      punch_time: string;
      punch_direction: string;
      work_mode: string;
      geofence_bypass_reason: string;
      distance_m: number | null;
    }>("/api/v1/ess/wfh-punch", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  essMobilePunch: (payload: {
    punch_direction: "IN" | "OUT";
    latitude: number;
    longitude: number;
    accuracy_m?: number | null;
  }) =>
    request<{
      punch_time: string;
      punch_direction: string;
      distance_m: number | null;
      branch_radius_m: number | null;
      geofence_verified: boolean;
      ingest: {
        raw_envelope_id: string;
        source: string;
        total_received: number;
        active_punches: number;
        duplicates_ignored: number;
        is_duplicate: boolean;
      };
    }>("/api/v1/ess/mobile-punch", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  essFacePunch: (payload: {
    punch_direction: "IN" | "OUT";
    latitude: number;
    longitude: number;
    accuracy_m?: number | null;
    match_outcome: "MATCHED" | "UNMATCHED";
  }) =>
    request<{
      punch_time: string;
      punch_direction: string;
      match_outcome: string;
      distance_m: number | null;
      branch_radius_m: number | null;
      geofence_verified: boolean;
      ingest: { source: string; active_punches: number };
    }>("/api/v1/ess/face-punch", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
