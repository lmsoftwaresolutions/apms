"""Employee portal auth: must_change_password and employee code login lookup

Revision ID: 019_employee_portal_auth
Revises: 018_continuous_duty_hours
Create Date: 2026-12-01
"""

from alembic import op

revision = "019_employee_portal_auth"
down_revision = "018_continuous_duty_hours"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password boolean NOT NULL DEFAULT false")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION iam_lookup_employee_login(p_subdomain text, p_employee_code text)
        RETURNS TABLE (id uuid, tenant_id uuid, hashed_password text, is_active boolean)
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public
        AS $$
          SELECT users.id, users.tenant_id, users.hashed_password, (users.is_active AND employees.is_active) AS is_active
          FROM tenants
          JOIN employees ON employees.tenant_id = tenants.id
          JOIN users ON users.id = employees.user_id AND users.tenant_id = tenants.id
          WHERE lower(tenants.subdomain) = lower(p_subdomain)
            AND upper(employees.employee_code) = upper(p_employee_code)
            AND tenants.is_active = true
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION iam_lookup_employee_login(text, text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION iam_lookup_employee_login(text, text) TO apms_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS iam_lookup_employee_login(text, text)")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS must_change_password")

