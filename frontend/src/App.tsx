import { ReactNode } from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import { ProtectedRoute, useAuth } from "./context/AuthContext";
import { AppShell } from "./components/layouts/AppShell";
import { SignInPage } from "./modules/auth/SignInPage";
import { BranchesPage } from "./modules/org/BranchesPage";
import { DepartmentsPage } from "./modules/org/DepartmentsPage";
import { DesignationsPage } from "./modules/org/DesignationsPage";
import { RolesPage } from "./modules/iam/RolesPage";
import { UsersPage } from "./modules/iam/UsersPage";
import { EmployeesPage } from "./modules/employees/EmployeesPage";
import { PendingActionsPage } from "./modules/actions/PendingActionsPage";
import { ShiftTemplatesPage } from "./modules/shifts/ShiftTemplatesPage";
import { RosterMatrixPage } from "./modules/roster/RosterMatrixPage";
import { PunchStreamPage } from "./modules/punches/PunchStreamPage";
import { DailyAttendancePage } from "./modules/attendance/DailyAttendancePage";
import { MusterRollPage } from "./modules/muster/MusterRollPage";
import { EssPortalPage } from "./modules/ess/EssPortalPage";
import { MobileGeoPunchPage } from "./modules/ess/MobileGeoPunchPage";
import { BranchGeofencePage } from "./modules/org/BranchGeofencePage";
import { PlaceholderPage } from "./modules/common/PlaceholderPage";
import { NotFoundPage } from "./modules/common/NotFoundPage";

function HomeRedirect() {
  const { me, canAny } = useAuth();
  if (!me) return null;
  const isOpsOrAdmin = canAny(
    "attendance.daily.read",
    "attendance.rollup.read",
    "org.department.update",
    "employee.employee.read",
    "iam.role.read",
  );
  if (isOpsOrAdmin) {
    return <Navigate to="/org/departments" replace />;
  }
  return <Navigate to="/ess" replace />;
}

function RequirePermission({
  permissions,
  children,
}: {
  permissions: string[];
  children: ReactNode;
}) {
  const { me, canAny } = useAuth();
  if (!me) return null;
  if (!canAny(...permissions)) {
    return <Navigate to="/ess" replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      {/* Public Route */}
      <Route path="/login" element={<SignInPage />} />

      {/* Protected Layout Routes */}
      <Route element={<ProtectedRoute />}>
        <Route element={<AppShell />}>
          <Route path="/" element={<HomeRedirect />} />

          {/* Operations */}
          <Route path="/ess" element={<EssPortalPage />} />
          <Route path="/ess/mobile-punch" element={<MobileGeoPunchPage />} />
          <Route
            path="/attendance"
            element={
              <RequirePermission permissions={["attendance.daily.read", "attendance.rollup.read"]}>
                <DailyAttendancePage />
              </RequirePermission>
            }
          />
          <Route path="/attendance/daily" element={<Navigate to="/attendance" replace />} />
          <Route
            path="/punches"
            element={
              <RequirePermission permissions={["capture.punch.read", "attendance.rollup.read"]}>
                <PunchStreamPage />
              </RequirePermission>
            }
          />
          <Route path="/attendance/punches" element={<Navigate to="/punches" replace />} />
          <Route
            path="/muster"
            element={
              <RequirePermission permissions={["muster.export.read"]}>
                <MusterRollPage />
              </RequirePermission>
            }
          />
          <Route path="/attendance/muster" element={<Navigate to="/muster" replace />} />
          <Route
            path="/anomalies"
            element={
              <RequirePermission permissions={["attendance.daily.read", "attendance.rollup.read"]}>
                <PlaceholderPage
                  title="Punch Anomalies & Continuous Absentees"
                  moduleName="Operations"
                  description="Unpaired punches, missing in/out timestamps, and continuous 3-day absence exception queues."
                />
              </RequirePermission>
            }
          />
          <Route
            path="/devices"
            element={
              <RequirePermission permissions={["capture.device.read", "iam.role.read"]}>
                <PlaceholderPage
                  title="Biometric Device Fleet"
                  moduleName="Operations"
                  description="Terminal connectivity heartbeats, push/pull communication telemetry, and template sync queues."
                />
              </RequirePermission>
            }
          />

          {/* Scheduling */}
          <Route
            path="/shifts"
            element={
              <RequirePermission permissions={["shift.template.read", "roster.instance.read"]}>
                <ShiftTemplatesPage />
              </RequirePermission>
            }
          />
          <Route path="/shifts/templates" element={<Navigate to="/shifts" replace />} />
          <Route
            path="/roster"
            element={
              <RequirePermission permissions={["roster.instance.read", "roster.pattern.read", "attendance.rollup.read"]}>
                <RosterMatrixPage />
              </RequirePermission>
            }
          />
          <Route path="/shifts/roster" element={<Navigate to="/roster" replace />} />
          <Route
            path="/policies"
            element={
              <RequirePermission permissions={["policy.master.read"]}>
                <PlaceholderPage
                  title="Attendance Policies"
                  moduleName="Scheduling"
                  description="Grace periods, late-coming penalty slabs, and half-day thresholds coming soon."
                />
              </RequirePermission>
            }
          />

          {/* Approvals */}
          <Route
            path="/overtime"
            element={
              <RequirePermission permissions={["overtime.record.update", "overtime_record:update"]}>
                <PlaceholderPage
                  title="Overtime Requests"
                  moduleName="Approvals"
                  description="Pre-shift & post-shift overtime approval workflows and compensatory off banking coming soon."
                />
              </RequirePermission>
            }
          />
          <Route
            path="/requests"
            element={
              <RequirePermission permissions={["leave.request.review", "attendance.regularization.review"]}>
                <PlaceholderPage
                  title="Leaves & Regularization"
                  moduleName="Approvals"
                  description="Double-entry leave ledger, sandwich rule validation, and punch regularization requests coming soon."
                />
              </RequirePermission>
            }
          />

          {/* People & Organization */}
          <Route
            path="/admin/pending-actions"
            element={
              <RequirePermission permissions={["pending_action:read", "pending.action.read"]}>
                <PendingActionsPage />
              </RequirePermission>
            }
          />
          <Route path="/pending-actions" element={<Navigate to="/admin/pending-actions" replace />} />
          <Route
            path="/employees"
            element={
              <RequirePermission permissions={["employee.employee.read"]}>
                <EmployeesPage />
              </RequirePermission>
            }
          />
          <Route path="/org/branches" element={<Navigate to="/admin/branches" replace />} />
          <Route
            path="/org/departments"
            element={
              <RequirePermission permissions={["org.department.update", "org.department.create", "iam.role.read"]}>
                <DepartmentsPage />
              </RequirePermission>
            }
          />
          <Route
            path="/org/designations"
            element={
              <RequirePermission permissions={["org.designation.update", "org.designation.create", "iam.role.read"]}>
                <DesignationsPage />
              </RequirePermission>
            }
          />

          {/* Administration & IAM */}
          <Route
            path="/admin/branches"
            element={
              <RequirePermission permissions={["org.branch.update", "org.branch.create", "iam.role.read"]}>
                <BranchesPage />
              </RequirePermission>
            }
          />
          <Route
            path="/admin/branches/geofence"
            element={
              <RequirePermission permissions={["org.branch.update", "org.branch.create", "iam.role.read"]}>
                <BranchGeofencePage />
              </RequirePermission>
            }
          />
          <Route
            path="/admin/roles"
            element={
              <RequirePermission permissions={["iam.role.read"]}>
                <RolesPage />
              </RequirePermission>
            }
          />
          <Route
            path="/admin/users"
            element={
              <RequirePermission permissions={["iam.assignment.read", "iam.role.read"]}>
                <UsersPage />
              </RequirePermission>
            }
          />

          {/* 404 Catch-all */}
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  );
}
