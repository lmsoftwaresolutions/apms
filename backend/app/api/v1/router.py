from fastapi import APIRouter

from app.modules.attendance.router import router as attendance_router
from app.modules.ess.router import router as ess_router
from app.modules.regularizations.router import router as regularizations_router
from app.modules.auth.router import router as auth_router
from app.modules.branches.router import router as branches_router
from app.modules.departments.router import router as departments_router
from app.modules.devices.router import router as devices_router
from app.modules.designations.router import router as designations_router
from app.modules.employees.router import router as employees_router
from app.modules.iam.router import router as iam_router
from app.modules.privacy.router import router as privacy_router
from app.modules.leave.router import router as leave_router
from app.modules.muster.router import router as muster_router
from app.modules.policies.router import router as policies_router
from app.modules.punches.router import router as punches_router
from app.modules.roster.router import router as roster_router
from app.modules.shifts.router import router as shifts_router
from app.modules.work_modes.router import router as work_modes_router
from app.modules.overtime.router import router as overtime_router
from app.modules.pending_actions.router import router as pending_actions_router
from app.modules.platform.router import router as platform_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(iam_router)
api_router.include_router(branches_router)
api_router.include_router(departments_router)
api_router.include_router(devices_router)
api_router.include_router(designations_router)
api_router.include_router(employees_router)
api_router.include_router(privacy_router)
api_router.include_router(shifts_router)
api_router.include_router(roster_router)
api_router.include_router(punches_router)
api_router.include_router(regularizations_router)
api_router.include_router(ess_router)
api_router.include_router(leave_router)
api_router.include_router(muster_router)
api_router.include_router(policies_router)
api_router.include_router(work_modes_router)
api_router.include_router(overtime_router)
api_router.include_router(attendance_router)
api_router.include_router(pending_actions_router)
api_router.include_router(platform_router)
