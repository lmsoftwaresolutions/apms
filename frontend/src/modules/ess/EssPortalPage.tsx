import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Calendar,
  CalendarDays,
  Clock,
  Info,
  KeyRound,
  Laptop,
  MapPin,
  RefreshCw,
  ShieldCheck,
  Timer,
  UserCheck,
} from "lucide-react";
import {
  api,
  EssAttendanceTrace,
  EssCalendarDay,
  EssHoliday,
  EssOvertimeRecord,
  EssProfile,
  EssShiftDay,
  EssTodaySummary,
  LeaveBalance,
  LeaveRequestItem,
  LeaveType,
  RegularizationItem,
  WorkModeRequest,
  WfhQuotaSummary,
} from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";
import { Spinner } from "../../components/common/Spinner";
import { useAuth } from "../../context/AuthContext";
import { formatDuration, formatTimeShort } from "../shifts/shiftUtils";
import {
  ApplyLeaveModal,
  ApplyRegularizationModal,
  ApplyWorkModeModal,
} from "./EssActionModals";

type EssTab = "overview" | "calendar" | "shifts" | "overtime" | "profile";

export function EssPortalPage() {
  const { me } = useAuth();
  const [activeTab, setActiveTab] = useState<EssTab>("overview");
  const [loading, setLoading] = useState(true);
  const [profileMissing, setProfileMissing] = useState(false);
  const [error, setError] = useState("");

  const [today, setToday] = useState<EssTodaySummary | null>(null);
  const [profile, setProfile] = useState<EssProfile | null>(null);
  const [holidays, setHolidays] = useState<EssHoliday[]>([]);
  const [overtimeRecords, setOvertimeRecords] = useState<EssOvertimeRecord[]>([]);
  const [calendarDays, setCalendarDays] = useState<EssCalendarDay[]>([]);
  const [upcomingShifts, setUpcomingShifts] = useState<EssShiftDay[]>([]);
  const [leaveTypes, setLeaveTypes] = useState<LeaveType[]>([]);
  const [leaveBalances, setLeaveBalances] = useState<LeaveBalance[]>([]);
  const [leaveRequests, setLeaveRequests] = useState<LeaveRequestItem[]>([]);
  const [regRequests, setRegRequests] = useState<RegularizationItem[]>([]);
  const [workModeRequests, setWorkModeRequests] = useState<WorkModeRequest[]>([]);
  const [wfhQuota, setWfhQuota] = useState<WfhQuotaSummary | null>(null);
  const [cancellingWmId, setCancellingWmId] = useState<string | null>(null);

  // Modals
  const [leaveModalOpen, setLeaveModalOpen] = useState(false);
  const [regModalOpen, setRegModalOpen] = useState(false);
  const [workModeModalOpen, setWorkModeModalOpen] = useState(false);
  const [traceModalOpen, setTraceModalOpen] = useState(false);
  const [traceLoading, setTraceLoading] = useState(false);
  const [traceData, setTraceData] = useState<EssAttendanceTrace | null>(null);
  const [traceError, setTraceError] = useState("");
  const [passwordModalOpen, setPasswordModalOpen] = useState(false);
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [pwMsg, setPwMsg] = useState("");
  const [pwErr, setPwErr] = useState("");

  async function loadPortal() {
    setLoading(true);
    setProfileMissing(false);
    setError("");
    try {
      const todayRes = await api.essToday();
      setToday(todayRes);

      const now = new Date();
      const y = now.getFullYear();
      const m = now.getMonth();
      const mm = String(m + 1).padStart(2, "0");
      const monthStart = `${y}-${mm}-01`;
      const monthEnd = `${y}-${mm}-${String(new Date(y, m + 1, 0).getDate()).padStart(2, "0")}`;

      const [cal, shf, lt, lb, lr, reg, wm, wmQuota, prof, hols, ot] = await Promise.all([
        api.essCalendar(monthStart, monthEnd),
        api.essShifts(todayRes.calendar_date, monthEnd),
        api.leaveTypes().catch(() => [] as LeaveType[]),
        api.leaveBalances(todayRes.employee_id).catch(() => [] as LeaveBalance[]),
        api.leaveRequests().catch(() => [] as LeaveRequestItem[]),
        api.regularizations().catch(() => [] as RegularizationItem[]),
        api.essMyWorkModeRequests().catch(() => [] as WorkModeRequest[]),
        api.essWorkModeQuota().catch(() => null),
        api.essProfile().catch(() => null),
        api.essHolidays(monthStart, `${y}-12-31`).catch(() => [] as EssHoliday[]),
        api.essMyOvertimeRecords().catch(() => [] as EssOvertimeRecord[]),
      ]);

      setCalendarDays(cal);
      setUpcomingShifts(shf);
      setLeaveTypes(lt);
      setLeaveBalances(lb);
      setLeaveRequests(lr.filter((r) => r.employee_id === todayRes.employee_id));
      setRegRequests(reg.filter((r) => r.employee_id === todayRes.employee_id));
      setWorkModeRequests(wm);
      setWfhQuota(wmQuota);
      setProfile(prof);
      setHolidays(hols);
      setOvertimeRecords(ot);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load ESS portal";
      if (msg.toLowerCase().includes("employee profile") || msg.toLowerCase().includes("not linked")) {
        setProfileMissing(true);
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadPortal();
  }, []);

  async function openTraceModal(calendarDate: string) {
    setTraceModalOpen(true);
    setTraceLoading(true);
    setTraceError("");
    setTraceData(null);
    try {
      const res = await api.essAttendanceTrace(calendarDate);
      setTraceData(res);
    } catch (err) {
      setTraceError(err instanceof Error ? err.message : "No attendance trace found for this date");
    } finally {
      setTraceLoading(false);
    }
  }

  async function handleChangePassword(e: FormEvent) {
    e.preventDefault();
    setPwErr("");
    setPwMsg("");
    if (newPw.length < 8) {
      setPwErr("New password must be at least 8 characters.");
      return;
    }
    if (newPw !== confirmPw) {
      setPwErr("New passwords do not match.");
      return;
    }
    setPwBusy(true);
    try {
      await api.changePassword(curPw, newPw);
      setCurPw("");
      setNewPw("");
      setConfirmPw("");
      setPwMsg("Password updated successfully.");
    } catch (err) {
      setPwErr(err instanceof Error ? err.message : "Failed to update password");
    } finally {
      setPwBusy(false);
    }
  }

  if (loading) {
    return (
      <div style={{ padding: "4rem", textAlign: "center" }}>
        <Spinner size="lg" />
      </div>
    );
  }

  if (profileMissing) {
    return (
      <div style={{ maxWidth: "640px", margin: "2rem auto" }}>
        <div className="card-panel" style={{ padding: "2rem", textAlign: "center" }}>
          <EmptyState
            icon={<UserCheck size={40} />}
            title="No Employee Profile Linked"
            description={`Your account (${me?.email || "current user"}) is an administrative login and is not linked to an Employee record. Link a user_id to an employee in the Employees directory to preview the Worker Self-Service Portal.`}
          />
          <div style={{ marginTop: "1rem" }}>
            <Link to="/employees" className="btn btn-primary">
              Go to Employees Directory
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const todayShift = upcomingShifts.find((s) => s.calendar_date === today?.calendar_date);
  const firstPunch = today?.punches[0]
    ? new Date(today.punches[0]).toLocaleTimeString("en-IN", {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
  const lastPunch =
    today && today.punches.length > 1
      ? new Date(today.punches[today.punches.length - 1]).toLocaleTimeString("en-IN", {
          timeZone: "Asia/Kolkata",
          hour: "2-digit",
          minute: "2-digit",
        })
      : "—";

  const presentCount = calendarDays.filter((d) => d.status === "PRESENT").length;
  const halfDayCount = calendarDays.filter((d) => d.status === "HALF_DAY").length;
  const absentCount = calendarDays.filter((d) => d.status === "ABSENT").length;

  return (
    <div style={{ maxWidth: "920px", margin: "0 auto" }}>
      {/* Header */}
      <div
        className="card-header"
        style={{
          marginBottom: "1.25rem",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "0.75rem",
        }}
      >
        <div>
          <h2 className="card-title">Welcome back, {me?.full_name || "Employee"}</h2>
          <p style={{ margin: "0.2rem 0 0", fontSize: "0.85rem", color: "var(--text-muted)" }}>
            Employee Dashboard
            {today?.employee_code ? ` • ${today.employee_code}` : ""}
            {profile?.department_name ? ` • ${profile.department_name}` : ""}
            {today?.calendar_date ? ` • ${today.calendar_date}` : ""}
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem" }}>
          <Button
            variant="secondary"
            size="sm"
            icon={<KeyRound size={15} />}
            onClick={() => {
              setPwErr("");
              setPwMsg("");
              setPasswordModalOpen(true);
            }}
          >
            Password
          </Button>
          <Button variant="secondary" size="sm" icon={<RefreshCw size={15} />} onClick={() => void loadPortal()}>
            Refresh
          </Button>
        </div>
      </div>

      {error ? (
        <div className="alert alert-error" style={{ marginBottom: "1rem" }}>
          {error}
        </div>
      ) : null}

      {/* Today's Attendance Hero Card */}
      <div className="card-panel" style={{ padding: "1.25rem", marginBottom: "1rem" }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginBottom: "0.75rem",
          }}
        >
          <span style={{ fontSize: "0.78rem", fontWeight: 600, textTransform: "uppercase", color: "var(--text-muted)" }}>
            Today&apos;s Attendance
          </span>
          <Badge
            variant={
              today?.status === "PRESENT"
                ? "success"
                : today?.status === "HALF_DAY"
                  ? "warning"
                  : today?.status === "ABSENT" ||
                      today?.status === "UNPAID_HOLIDAY" ||
                      today?.status === "UNPAID_WEEKLY_OFF"
                    ? "danger"
                    : "info"
            }
          >
            {today?.status || "SCHEDULED / IN PROGRESS"}
          </Badge>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
            gap: "0.75rem",
          }}
        >
          <div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Scheduled Shift</div>
            <div style={{ fontWeight: 600, fontSize: "0.95rem", marginTop: "0.2rem" }}>
              {todayShift?.is_rest_day
                ? "Weekly Off (REST)"
                : todayShift?.sessions[0]
                  ? `${formatTimeShort(todayShift.sessions[0].start_time)} – ${formatTimeShort(todayShift.sessions[0].end_time)}`
                  : "Standard Schedule"}
            </div>
          </div>
          <div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>First In</div>
            <div style={{ fontWeight: 600, fontSize: "0.95rem", marginTop: "0.2rem" }}>{firstPunch}</div>
          </div>
          <div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Last Out</div>
            <div style={{ fontWeight: 600, fontSize: "0.95rem", marginTop: "0.2rem" }}>{lastPunch}</div>
          </div>
          <div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Worked Duration</div>
            <div style={{ fontWeight: 600, fontSize: "0.95rem", marginTop: "0.2rem" }}>
              {today?.worked_duration_minutes !== null && today?.worked_duration_minutes !== undefined
                ? formatDuration(today.worked_duration_minutes)
                : `${today?.punches.length || 0} punch(es)`}
            </div>
          </div>
        </div>
      </div>

      {/* Quick Actions */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
          gap: "0.75rem",
          marginBottom: "1rem",
        }}
      >
        <button
          type="button"
          className="card-panel"
          onClick={() => setLeaveModalOpen(true)}
          style={{
            padding: "1rem",
            marginBottom: 0,
            display: "flex",
            alignItems: "center",
            gap: "0.75rem",
            cursor: "pointer",
            textAlign: "left",
          }}
        >
          <Calendar size={20} color="var(--color-primary)" />
          <div>
            <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>Apply Leave</div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>CL / EL / Half-Day</div>
          </div>
        </button>

        <button
          type="button"
          className="card-panel"
          onClick={() => setRegModalOpen(true)}
          style={{
            padding: "1rem",
            marginBottom: 0,
            display: "flex",
            alignItems: "center",
            gap: "0.75rem",
            cursor: "pointer",
            textAlign: "left",
          }}
        >
          <Clock size={20} color="var(--color-warning)" />
          <div>
            <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>Regularize Punch</div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Missed In / Out</div>
          </div>
        </button>

        <button
          type="button"
          className="card-panel"
          onClick={() => setWorkModeModalOpen(true)}
          style={{
            padding: "1rem",
            marginBottom: 0,
            display: "flex",
            alignItems: "center",
            gap: "0.75rem",
            cursor: "pointer",
            textAlign: "left",
          }}
        >
          <Laptop size={20} color="var(--color-success)" />
          <div>
            <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>Apply WFH / OD</div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Remote / Client Site</div>
          </div>
        </button>

        <Link
          to="/ess/mobile-punch"
          className="card-panel"
          style={{
            padding: "1rem",
            marginBottom: 0,
            display: "flex",
            alignItems: "center",
            gap: "0.75rem",
            cursor: "pointer",
            textAlign: "left",
            textDecoration: "none",
            color: "inherit",
          }}
        >
          <MapPin size={20} color="var(--color-primary)" />
          <div>
            <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>Mobile Punch</div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>GPS Geofence (M19)</div>
          </div>
        </Link>
      </div>

      {/* Navigation Tabs */}
      <div style={{ display: "flex", gap: "0.5rem", marginBottom: "1rem", flexWrap: "wrap" }}>
        <Button
          size="sm"
          variant={activeTab === "overview" ? "primary" : "secondary"}
          onClick={() => setActiveTab("overview")}
        >
          Overview &amp; Requests
        </Button>
        <Button
          size="sm"
          variant={activeTab === "calendar" ? "primary" : "secondary"}
          icon={<CalendarDays size={15} />}
          onClick={() => setActiveTab("calendar")}
        >
          Monthly Attendance ({calendarDays.length})
        </Button>
        <Button
          size="sm"
          variant={activeTab === "shifts" ? "primary" : "secondary"}
          onClick={() => setActiveTab("shifts")}
        >
          Shifts &amp; Holidays ({upcomingShifts.length})
        </Button>
        <Button
          size="sm"
          variant={activeTab === "overtime" ? "primary" : "secondary"}
          icon={<Timer size={15} />}
          onClick={() => setActiveTab("overtime")}
        >
          Overtime ({overtimeRecords.length})
        </Button>
        <Button
          size="sm"
          variant={activeTab === "profile" ? "primary" : "secondary"}
          icon={<ShieldCheck size={15} />}
          onClick={() => setActiveTab("profile")}
        >
          My Profile
        </Button>
      </div>

      {activeTab === "overview" ? (
        <div style={{ display: "grid", gap: "1rem" }}>
          {/* Monthly Summary & Leave Balances */}
          <div className="card-panel" style={{ padding: "1.1rem", marginBottom: 0 }}>
            <div style={{ fontSize: "0.8rem", fontWeight: 600, textTransform: "uppercase", color: "var(--text-muted)", marginBottom: "0.65rem" }}>
              This Month Summary &amp; Leave Balances
            </div>
            <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", marginBottom: leaveBalances.length > 0 ? "0.75rem" : 0 }}>
              <Badge variant="success">{presentCount} Present</Badge>
              <Badge variant="warning">{halfDayCount} Half Day</Badge>
              <Badge variant="danger">{absentCount} Absent</Badge>
            </div>
            {leaveBalances.length > 0 ? (
              <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", fontSize: "0.85rem" }}>
                {leaveBalances.map((b) => (
                  <span key={b.leave_type_id}>
                    <strong>{b.code}:</strong> {b.balance} days
                  </span>
                ))}
              </div>
            ) : null}
          </div>

          {/* Recent Requests */}
          <div className="card-panel" style={{ padding: "1.1rem", marginBottom: 0 }}>
            <div style={{ fontSize: "0.8rem", fontWeight: 600, textTransform: "uppercase", color: "var(--text-muted)", marginBottom: "0.65rem" }}>
              Recent Requests
            </div>
            {wfhQuota?.allow_wfh ? (
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))",
                  gap: "0.5rem",
                  marginBottom: "0.75rem",
                  padding: "0.6rem 0.7rem",
                  background: "var(--bg-subtle)",
                  borderRadius: "6px",
                  fontSize: "0.78rem",
                }}
              >
                <div>
                  <div style={{ color: "var(--text-muted)", fontWeight: 600 }}>WFH Week</div>
                  <div style={{ fontWeight: 600 }}>
                    {wfhQuota.weekly_used} / {wfhQuota.weekly_quota ?? "∞"}d
                  </div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.7rem" }}>
                    {wfhQuota.week_start} – {wfhQuota.week_end}
                  </div>
                </div>
                <div>
                  <div style={{ color: "var(--text-muted)", fontWeight: 600 }}>WFH Month</div>
                  <div style={{ fontWeight: 600 }}>
                    {wfhQuota.monthly_used} / {wfhQuota.monthly_quota ?? "∞"}d
                  </div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.7rem" }}>
                    GPS: {wfhQuota.require_location ? "Required" : "Optional"}
                  </div>
                </div>
              </div>
            ) : null}
            {leaveRequests.length === 0 && regRequests.length === 0 && workModeRequests.length === 0 ? (
              <div style={{ fontSize: "0.85rem", color: "var(--text-muted)" }}>
                No leave, regularization, or WFH/OD requests submitted yet.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem", maxHeight: "340px", overflowY: "auto" }}>
                {workModeRequests.map((r) => (
                  <div
                    key={r.id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: "0.5rem",
                      fontSize: "0.85rem",
                      padding: "0.45rem 0",
                      borderBottom: "1px solid var(--border-subtle)",
                    }}
                  >
                    <span>
                      <strong>{r.work_mode}</strong> ({r.calendar_date} • {r.session_target})
                    </span>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                      <Badge variant={r.status === "APPROVED" ? "success" : r.status === "REJECTED" ? "danger" : "warning"}>
                        {r.status}
                      </Badge>
                      {r.status === "PENDING" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          loading={cancellingWmId === r.id}
                          onClick={() => {
                            setCancellingWmId(r.id);
                            void api
                              .essCancelWorkMode(r.id)
                              .then(() => loadPortal())
                              .catch((err) =>
                                setError(err instanceof Error ? err.message : "Could not cancel WFH request"),
                              )
                              .finally(() => setCancellingWmId(null));
                          }}
                        >
                          Cancel
                        </Button>
                      ) : null}
                    </div>
                  </div>
                ))}
                {leaveRequests.slice(0, 5).map((r) => (
                  <div
                    key={r.id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      fontSize: "0.85rem",
                      padding: "0.45rem 0",
                      borderBottom: "1px solid var(--border-subtle)",
                    }}
                  >
                    <span>
                      <strong>Leave</strong> ({r.start_date} to {r.end_date} • {r.days}d)
                    </span>
                    <Badge variant={r.status === "APPROVED" ? "success" : r.status === "REJECTED" ? "danger" : "warning"}>
                      {r.status}
                    </Badge>
                  </div>
                ))}
                {regRequests.slice(0, 5).map((r) => (
                  <div
                    key={r.id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      fontSize: "0.85rem",
                      padding: "0.45rem 0",
                      borderBottom: "1px solid var(--border-subtle)",
                    }}
                  >
                    <span>
                      <strong>Regularization</strong> ({r.calendar_date} • {r.request_type})
                    </span>
                    <Badge variant={r.status === "APPROVED" ? "success" : r.status === "REJECTED" ? "danger" : "warning"}>
                      {r.status}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : activeTab === "calendar" ? (
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Status</th>
                <th>Worked</th>
                <th>Overtime</th>
                <th>Explanation</th>
              </tr>
            </thead>
            <tbody>
              {calendarDays.map((d) => (
                <tr key={d.calendar_date}>
                  <td style={{ fontFamily: "var(--font-mono)" }}>{d.calendar_date}</td>
                  <td>
                    <Badge variant={d.status === "PRESENT" ? "success" : d.status === "HALF_DAY" ? "warning" : "danger"}>
                      {d.status}
                    </Badge>
                  </td>
                  <td>{formatDuration(d.worked_duration_minutes)}</td>
                  <td>{d.overtime_minutes > 0 ? formatDuration(d.overtime_minutes) : "—"}</td>
                  <td>
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={<Info size={14} />}
                      onClick={() => void openTraceModal(d.calendar_date)}
                    >
                      Why?
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : activeTab === "shifts" ? (
        <div style={{ display: "grid", gap: "1rem" }}>
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Schedule</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {upcomingShifts.map((s) => (
                  <tr key={s.calendar_date}>
                    <td style={{ fontFamily: "var(--font-mono)" }}>{s.calendar_date}</td>
                    <td>
                      {s.is_rest_day
                        ? "Weekly Off (Rest Day)"
                        : s.sessions.map((sess) => `${formatTimeShort(sess.start_time)}–${formatTimeShort(sess.end_time)}`).join(", ") || "Scheduled"}
                    </td>
                    <td>
                      <Badge variant={s.is_rest_day ? "neutral" : "info"}>{s.status}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card-panel" style={{ padding: "1.1rem", marginBottom: 0 }}>
            <div style={{ fontSize: "0.8rem", fontWeight: 600, textTransform: "uppercase", color: "var(--text-muted)", marginBottom: "0.65rem" }}>
              Branch Holidays ({holidays.length})
            </div>
            {holidays.length === 0 ? (
              <div style={{ fontSize: "0.85rem", color: "var(--text-muted)" }}>No upcoming holidays configured for your branch.</div>
            ) : (
              <div style={{ display: "grid", gap: "0.4rem" }}>
                {holidays.map((h) => (
                  <div key={h.id} style={{ display: "flex", justifyContent: "space-between", fontSize: "0.85rem" }}>
                    <span>{h.name}</span>
                    <span style={{ fontFamily: "var(--font-mono)", color: "var(--text-muted)" }}>{h.calendar_date}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : activeTab === "overtime" ? (
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Extra</th>
                <th>Approved OT</th>
                <th>Multiplier</th>
                <th>Comp-Off</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {overtimeRecords.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", color: "var(--text-muted)", padding: "1.5rem" }}>
                    No overtime records found.
                  </td>
                </tr>
              ) : (
                overtimeRecords.map((ot) => (
                  <tr key={ot.id}>
                    <td style={{ fontFamily: "var(--font-mono)" }}>{ot.calendar_date}</td>
                    <td>{formatDuration(ot.raw_extra_minutes)}</td>
                    <td>{formatDuration(ot.approved_ot_minutes)}</td>
                    <td>{ot.ot_multiplier}×</td>
                    <td>{ot.comp_off_days_credited}d</td>
                    <td>
                      <Badge variant={ot.status === "APPROVED" ? "success" : ot.status === "REJECTED" ? "danger" : "warning"}>
                        {ot.status}
                      </Badge>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ display: "grid", gap: "1rem" }}>
          <div className="card-panel" style={{ padding: "1.1rem", marginBottom: 0 }}>
            <div style={{ fontSize: "0.8rem", fontWeight: 600, textTransform: "uppercase", color: "var(--text-muted)", marginBottom: "0.75rem" }}>
              Employment &amp; Masked Statutory Details
            </div>
            {profile ? (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "0.85rem", fontSize: "0.85rem" }}>
                <div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>Employee Code</div>
                  <strong>{profile.employee.employee_code}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>Location / Branch</div>
                  <strong>{profile.branch_name || "—"}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>Department</div>
                  <strong>{profile.department_name || "—"}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>Designation</div>
                  <strong>{profile.designation_name || "—"}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>Joined On</div>
                  <strong>{profile.employee.date_of_joining}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>PAN (Masked)</div>
                  <strong>{profile.employee.pan_masked || "Not on file"}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>Aadhaar (Masked)</div>
                  <strong>{profile.employee.aadhaar_masked || "Not on file"}</strong>
                </div>
                <div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.75rem" }}>Bank Account (Masked)</div>
                  <strong>{profile.employee.bank_account_masked || "Not on file"}</strong>
                </div>
              </div>
            ) : (
              <div style={{ fontSize: "0.85rem", color: "var(--text-muted)" }}>Profile details unavailable.</div>
            )}
          </div>

          <div className="card-panel" style={{ padding: "1.1rem", marginBottom: 0 }}>
            <div style={{ fontSize: "0.8rem", fontWeight: 600, textTransform: "uppercase", color: "var(--text-muted)", marginBottom: "0.65rem" }}>
              DPDP Biometric Notice &amp; Consent Ledger
            </div>
            {profile && profile.consent_events.length > 0 ? (
              <div style={{ display: "grid", gap: "0.5rem", fontSize: "0.85rem" }}>
                {profile.consent_events.map((c) => (
                  <div key={c.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span>
                      <Badge variant={c.action === "GRANTED" ? "success" : "warning"}>{c.action}</Badge>{" "}
                      {c.purpose}
                    </span>
                    <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                      {new Date(c.recorded_at).toLocaleDateString("en-IN")}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <div style={{ fontSize: "0.85rem", color: "var(--text-muted)" }}>
                No biometric consent recorded. Non-biometric attendance paths remain available.
              </div>
            )}
          </div>
        </div>
      )}

      {/* Attendance Trace Modal */}
      <Modal
        isOpen={traceModalOpen}
        onClose={() => setTraceModalOpen(false)}
        title={`Attendance Explanation${traceData ? ` • ${traceData.calendar_date}` : ""}`}
        size="md"
      >
        {traceLoading ? (
          <div style={{ padding: "2rem", textAlign: "center" }}>
            <Spinner />
          </div>
        ) : traceError ? (
          <div className="alert alert-error">{traceError}</div>
        ) : traceData ? (
          <div style={{ display: "grid", gap: "0.75rem" }}>
            <div style={{ display: "flex", gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}>
              <Badge variant={traceData.status === "PRESENT" ? "success" : traceData.status === "HALF_DAY" ? "warning" : "danger"}>
                {traceData.status}
              </Badge>
              <span style={{ fontSize: "0.85rem" }}>
                Worked: <strong>{formatDuration(traceData.worked_duration_minutes)}</strong>
              </span>
              {traceData.anomaly_code ? <Badge variant="warning">{traceData.anomaly_code}</Badge> : null}
            </div>
            <pre
              style={{
                margin: 0,
                padding: "0.75rem",
                borderRadius: "0.5rem",
                backgroundColor: "var(--bg-subtle)",
                fontSize: "0.78rem",
                overflowX: "auto",
                maxHeight: "320px",
              }}
            >
              {JSON.stringify(traceData.trace ?? { info: "No detailed trace stored" }, null, 2)}
            </pre>
          </div>
        ) : null}
      </Modal>

      {/* Change Password Modal */}
      <Modal
        isOpen={passwordModalOpen}
        onClose={() => setPasswordModalOpen(false)}
        title="Change Password"
        size="sm"
      >
        <form onSubmit={handleChangePassword} style={{ display: "grid", gap: "0.85rem" }}>
          {pwErr ? <div className="alert alert-error">{pwErr}</div> : null}
          {pwMsg ? <div className="alert alert-success">{pwMsg}</div> : null}
          <Field label="Current Password" required>
            <input
              type="password"
              className="input"
              value={curPw}
              onChange={(e) => setCurPw(e.target.value)}
              required
            />
          </Field>
          <Field label="New Password" required help="Minimum 8 characters">
            <input
              type="password"
              className="input"
              value={newPw}
              onChange={(e) => setNewPw(e.target.value)}
              minLength={8}
              required
            />
          </Field>
          <Field label="Confirm New Password" required>
            <input
              type="password"
              className="input"
              value={confirmPw}
              onChange={(e) => setConfirmPw(e.target.value)}
              minLength={8}
              required
            />
          </Field>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
            <Button type="button" variant="ghost" onClick={() => setPasswordModalOpen(false)}>
              Close
            </Button>
            <Button type="submit" variant="primary" loading={pwBusy}>
              Save Password
            </Button>
          </div>
        </form>
      </Modal>

      {/* Action Modals */}
      {today ? (
        <>
          <ApplyLeaveModal
            isOpen={leaveModalOpen}
            onClose={() => setLeaveModalOpen(false)}
            employeeId={today.employee_id}
            leaveTypes={leaveTypes}
            onSubmitted={loadPortal}
          />
          <ApplyRegularizationModal
            isOpen={regModalOpen}
            onClose={() => setRegModalOpen(false)}
            employeeId={today.employee_id}
            onSubmitted={loadPortal}
          />
          <ApplyWorkModeModal
            isOpen={workModeModalOpen}
            onClose={() => setWorkModeModalOpen(false)}
            onSubmitted={loadPortal}
          />
        </>
      ) : null}
    </div>
  );
}
