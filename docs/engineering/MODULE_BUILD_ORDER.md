# Module build order

Maps CONTEXT modules M01–M23 onto the releases in [`DEVELOPMENT_PLAN.md`](DEVELOPMENT_PLAN.md) and [`CONTEXT.md`](../../CONTEXT.md) §11. Permission modules follow [`IAM_RBAC.md`](IAM_RBAC.md); feature keys follow [`ADR-32`](../decisions/adr/ADR-32-platform-admin-console-and-feature-flags.md).

```mermaid
flowchart TD
  r1[R1_AttendanceCore]
  r2[R2_PlatformFoundation]
  r3[R3_Payroll]
  r4[R4_MobileApp]
  r5[R5_FieldTracking]
  r6[R6_CCTV]
  r7[R7_IndustryDepth]
  r8[R8_FullHRMS]
  r1 --> r2 --> r3 --> r4
  r4 -.-> r5 -.-> r6 -.-> r7 -.-> r8
```

## Supervisor day (unchanged)

```mermaid
flowchart LR
  openShift[OpenThisShift]
  see[SeeInLateMissing]
  fix[FixPunchOrRoster]
  recalc[RecalculateWithTrace]
  openShift --> see --> fix --> recalc
```

## Release map

| Release | CONTEXT modules | Build | Permission / feature module |
| :--- | :--- | :--- | :--- |
| R1 (built) | M03 IAM, M04 employee, M05 org, M06 policies (employee-linked day length, #87), M07 shifts, M08 roster, M09 capture, M10 attendance, M11 leave, M12 OT hours only, M15 ESS web, M17 muster only | Factory-first paid day and muster | `iam`, `org`, `employee`, `shift`, `roster`, `capture`, `attendance`, `leave`, `muster` |
| R2 | M01 platform console + tenants, M02 plans & flags, M22 editions; job queue; object storage; live board; M16 device heartbeat | Platform foundation | platform realm (not tenant permissions); feature keys per module |
| R3 | M12 OT pay, M13 allowances, M14 payroll, employee khata (`PAY-08`) | India statutory payroll on the web. APIs stay callable from the later phone app | `payroll` |
| R4 | M19 mobile app & selfie punch; M18 push notifications (basic) | React Native app, after payroll | `capture` (mobile source), `ess` |
| R5 | M20 field tracking | Live location for field/sales | `field` |
| R6 | M09 CCTV adapter + edge CCTV service | CCTV attendance | `capture` |
| R7 | M23 student attendance, edition depth, RFID / kiosk / more OEM adapters | Industry depth | `student`, `capture` |
| R8 | H01–H10, M18 workflows depth, M21 lifecycle | Full HRMS | per HRMS module |

## Notes

- M02 flags and M22 editions must exist before R4, so the mobile app is built against tenant config. R3 payroll uses the same tenant config on the web. Platform console MFA is not required.
- M06 decides the day from the shift. Grace lowers the present bar only for a late arrival or early exit it actually covered (#87, revised 2026-12-17). It still grows when a release needs another effective-dated rule. Edition default templates (R2) are policy seeds, not edition code.
- Later (DEFERRED): SSO/SCIM, WhatsApp, analytics beyond muster, non-India payroll.
