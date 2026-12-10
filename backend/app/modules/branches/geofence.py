"""Who a branch geofence constrains.

An empty target list means every employee of the branch. A department or
employee selection limits the fence to those people. Everyone else at the
branch can punch without that circle.
"""


def _field(source: object, name: str) -> object:
    return getattr(source, name, None)


def _id_set(values: object) -> set[str]:
    if isinstance(values, list | tuple | set):
        return {str(value) for value in values}
    return set()


def geofence_applies(branch: object, employee: object) -> bool:
    departments = _id_set(_field(branch, "geofence_department_ids"))
    employees = _id_set(_field(branch, "geofence_employee_ids"))
    if not departments and not employees:
        return True
    if str(_field(employee, "id")) in employees:
        return True
    department_id = _field(employee, "department_id")
    return department_id is not None and str(department_id) in departments
