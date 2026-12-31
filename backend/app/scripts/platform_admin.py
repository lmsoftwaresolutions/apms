"""CLI to manage LM Software platform admin accounts.

Usage:
    python -m app.scripts.platform_admin list
    python -m app.scripts.platform_admin add admin@example.com --name "Full Name"
    python -m app.scripts.platform_admin new-password admin@example.com
    python -m app.scripts.platform_admin disable admin@example.com
    python -m app.scripts.platform_admin enable admin@example.com
"""

from __future__ import annotations

import argparse
import asyncio
import secrets
from uuid import uuid4

from sqlalchemy import text

from app.core.database import MigrateSession
from app.core.security import hash_password


def _generate_password() -> str:
    return secrets.token_urlsafe(18)


async def _list_admins() -> None:
    async with MigrateSession() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT email, full_name, is_active, created_at "
                    "FROM platform_admins ORDER BY created_at ASC"
                )
            )
        ).mappings().all()
    if not rows:
        print("No platform admin accounts found.")
        return
    for row in rows:
        status = "active" if row["is_active"] else "disabled"
        print(f"{row['email']} | {row['full_name']} | {status} | {row['created_at']}")


async def _add_admin(email: str, name: str) -> None:
    clean_email = email.strip().lower()
    clean_name = name.strip()
    if not clean_email or not clean_name:
        raise SystemExit("Email and --name are required.")
    password = _generate_password()
    pw_hash = hash_password(password)
    async with MigrateSession() as session:
        exists = await session.scalar(
            text("SELECT 1 FROM platform_admins WHERE lower(email) = :email"),
            {"email": clean_email},
        )
        if exists:
            raise SystemExit(f"Platform admin '{clean_email}' already exists.")
        await session.execute(
            text(
                "INSERT INTO platform_admins (id, email, full_name, password_hash, is_active, created_at, updated_at) "
                "VALUES (:id, :email, :name, :hash, true, now(), now())"
            ),
            {"id": uuid4(), "email": clean_email, "name": clean_name, "hash": pw_hash},
        )
        await session.commit()
    print(f"Created platform admin: {clean_email}")
    print(f"One-time password (shown once): {password}")


async def _new_password(email: str) -> None:
    clean_email = email.strip().lower()
    password = _generate_password()
    pw_hash = hash_password(password)
    async with MigrateSession() as session:
        row = (
            await session.execute(
                text(
                    "UPDATE platform_admins SET password_hash = :hash, updated_at = now() "
                    "WHERE lower(email) = :email RETURNING id"
                ),
                {"email": clean_email, "hash": pw_hash},
            )
        ).first()
        if row is None:
            raise SystemExit(f"Platform admin '{clean_email}' not found.")
        await session.execute(
            text("DELETE FROM platform_sessions WHERE admin_id = :admin_id"),
            {"admin_id": row[0]},
        )
        await session.commit()
    print(f"Password rotated and open sessions revoked for: {clean_email}")
    print(f"New one-time password (shown once): {password}")


async def _set_active(email: str, active: bool) -> None:
    clean_email = email.strip().lower()
    async with MigrateSession() as session:
        row = (
            await session.execute(
                text(
                    "UPDATE platform_admins SET is_active = :active, updated_at = now() "
                    "WHERE lower(email) = :email RETURNING id"
                ),
                {"email": clean_email, "active": active},
            )
        ).first()
        if row is None:
            raise SystemExit(f"Platform admin '{clean_email}' not found.")
        if not active:
            await session.execute(
                text("DELETE FROM platform_sessions WHERE admin_id = :admin_id"),
                {"admin_id": row[0]},
            )
        await session.commit()
    action = "Enabled" if active else "Disabled (and revoked open sessions for)"
    print(f"{action}: {clean_email}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage APMS platform admin accounts.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="List all platform admin accounts")

    add_p = sub.add_parser("add", help="Create a platform admin account")
    add_p.add_argument("email", help="Admin email address")
    add_p.add_argument("--name", required=True, help="Full name")

    pw_p = sub.add_parser("new-password", help="Rotate password and revoke open sessions")
    pw_p.add_argument("email", help="Admin email address")

    dis_p = sub.add_parser("disable", help="Disable account and revoke open sessions")
    dis_p.add_argument("email", help="Admin email address")

    en_p = sub.add_parser("enable", help="Enable account")
    en_p.add_argument("email", help="Admin email address")

    args = parser.parse_args()
    if args.command == "list":
        asyncio.run(_list_admins())
    elif args.command == "add":
        asyncio.run(_add_admin(args.email, args.name))
    elif args.command == "new-password":
        asyncio.run(_new_password(args.email))
    elif args.command == "disable":
        asyncio.run(_set_active(args.email, False))
    elif args.command == "enable":
        asyncio.run(_set_active(args.email, True))


if __name__ == "__main__":
    main()

