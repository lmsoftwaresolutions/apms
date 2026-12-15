"""Add tenant edition, plan, and lifecycle, plus plan bundles.

Existing tenants become FACTORY on the Workforce plan and stay ACTIVE.
Suspended and closed tenants cannot sign in; this migration does not
reject their punches.

Revision ID: 034_tenant_plans
Revises: 033_muster_export_jobs
Create Date: 2026-12-15
"""

from alembic import op

revision = "034_tenant_plans"
down_revision = "033_muster_export_jobs"
branch_labels = None
depends_on = None

_PLAN_FEATURES = {
    "CAPTURE": ("attendance", "capture", "employee", "muster", "org", "roster", "shift"),
    "WORKFORCE": (
        "attendance",
        "capture",
        "employee",
        "ess",
        "leave",
        "muster",
        "org",
        "overtime",
        "policy",
        "roster",
        "shift",
        "work_mode",
    ),
    "COMMAND": (
        "attendance",
        "capture",
        "cctv",
        "employee",
        "ess",
        "field",
        "leave",
        "muster",
        "org",
        "overtime",
        "policy",
        "roster",
        "shift",
        "work_mode",
    ),
    "EDUCATION": (
        "attendance",
        "capture",
        "employee",
        "ess",
        "leave",
        "muster",
        "org",
        "overtime",
        "policy",
        "roster",
        "shift",
        "student",
        "work_mode",
    ),
}


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE plans (
          code varchar(32) PRIMARY KEY,
          name varchar(80) NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE plan_features (
          plan_code varchar(32) NOT NULL REFERENCES plans(code),
          feature_key varchar(64) NOT NULL,
          PRIMARY KEY (plan_code, feature_key)
        )
        """
    )
    op.execute(
        """
        INSERT INTO plans (code, name) VALUES
          ('CAPTURE', 'Capture'),
          ('WORKFORCE', 'Workforce'),
          ('COMMAND', 'Command'),
          ('EDUCATION', 'Education')
        """
    )
    feature_rows = ",\n".join(
        f"('{plan}', '{feature}')" for plan, features in _PLAN_FEATURES.items() for feature in features
    )
    op.execute(f"INSERT INTO plan_features (plan_code, feature_key) VALUES {feature_rows}")
    op.execute(
        """
        ALTER TABLE tenants
          ADD COLUMN edition varchar(32) NOT NULL DEFAULT 'FACTORY',
          ADD COLUMN plan_code varchar(32) NOT NULL DEFAULT 'WORKFORCE',
          ADD COLUMN status varchar(16) NOT NULL DEFAULT 'ACTIVE',
          ADD COLUMN trial_ends_at timestamptz
        """
    )
    op.execute(
        "ALTER TABLE tenants ADD CONSTRAINT ck_tenant_edition "
        "CHECK (edition IN ('FACTORY', 'HOSPITAL', 'EDUCATION', 'OFFICE'))"
    )
    op.execute(
        "ALTER TABLE tenants ADD CONSTRAINT ck_tenant_status "
        "CHECK (status IN ('TRIAL', 'ACTIVE', 'SUSPENDED', 'CLOSED'))"
    )
    op.execute(
        "ALTER TABLE tenants ADD CONSTRAINT fk_tenants_plan FOREIGN KEY (plan_code) REFERENCES plans(code)"
    )
    op.execute(
        """
        CREATE TABLE tenant_feature_overrides (
          id uuid PRIMARY KEY,
          tenant_id uuid NOT NULL REFERENCES tenants(id),
          feature_key varchar(64) NOT NULL,
          enabled boolean NOT NULL,
          reason varchar(200) NOT NULL,
          expires_at timestamptz,
          CONSTRAINT uq_tenant_feature_override UNIQUE (tenant_id, feature_key)
        )
        """
    )
    op.execute("ALTER TABLE tenant_feature_overrides ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_feature_overrides FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation_tenant_feature_overrides ON tenant_feature_overrides
        FOR ALL
        USING (
          tenant_id = CASE
            WHEN current_setting('app.current_tenant_id', true) ~ '^[0-9a-fA-F-]{36}$'
            THEN current_setting('app.current_tenant_id', true)::uuid
            ELSE NULL
          END
        )
        WITH CHECK (
          tenant_id = CASE
            WHEN current_setting('app.current_tenant_id', true) ~ '^[0-9a-fA-F-]{36}$'
            THEN current_setting('app.current_tenant_id', true)::uuid
            ELSE NULL
          END
        )
        """
    )
    op.execute("GRANT SELECT ON plans, plan_features TO apms_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON tenant_feature_overrides TO apms_app"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS tenant_feature_overrides")
    op.execute("ALTER TABLE tenants DROP CONSTRAINT IF EXISTS fk_tenants_plan")
    op.execute("ALTER TABLE tenants DROP CONSTRAINT IF EXISTS ck_tenant_status")
    op.execute("ALTER TABLE tenants DROP CONSTRAINT IF EXISTS ck_tenant_edition")
    op.execute(
        "ALTER TABLE tenants DROP COLUMN IF EXISTS trial_ends_at, "
        "DROP COLUMN IF EXISTS status, DROP COLUMN IF EXISTS plan_code, DROP COLUMN IF EXISTS edition"
    )
    op.execute("DROP TABLE IF EXISTS plan_features")
    op.execute("DROP TABLE IF EXISTS plans")
