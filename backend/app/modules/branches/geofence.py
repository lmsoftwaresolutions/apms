"""Who a branch geofence constrains.

An empty target list means every employee of the branch. A department or
employee selection limits the fence to those people. Everyone else at the
branch can punch without that circle.
"""


def _id_set(values: object) -> set[str]:
    if not values:
        return set()
    return {str(value) for value in values}  # type: ignore[union-attr]


def geofence_applies(branch: object, employee: object) -> bool:
    departments = _id_set(getattr(branch, "geofence_department_ids", None))
    employees = _id_set(getattr(branch, "geofence_employee_ids", None))
    if not departments and not employees:
        return True
    if str(getattr(employee, "id")) in employees:
        return True
    department_id = getattr(employee, "department_id", None)
    return department_id is not None and str(department_id) in departments
