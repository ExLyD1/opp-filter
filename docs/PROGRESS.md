# Progress

Checklist of every milestone in the Oppfilter v1 spec. `[x]` only after the
milestone TEST GATE passed. `[H]` when the remaining part needs a human
(documented in HUMAN_TODO.md). `[!]` is a blocker.

## Phase 0 — Recon, safety, test scaffolding
- [x] M0.1 Branch, secrets hygiene, baseline
- [x] M0.2 Test fakes and clock
- [x] M0.3 Config consolidation

## Phase 1 — New monitoring account + collector hardening
- [x] M1.1 Session sources and fingerprint
- [x] M1.2 Read-only verification script
- [x] M1.3 Collector reads public channels without joining
- [x] M1.4 Persistent connection
- [x] M1.5 Personal-session quarantine
- [x] M1.6 Pricing table and model-id safety

## Phase 2 — Access model
- [x] M2.1 Schema migration A (access)
- [x] M2.2 Trial starts at onboarding completion
- [x] M2.3 Free-access grants
- [x] M2.4 Entitlement everywhere
- [x] M2.5 Billing: monthly only + Stars subscription mechanics
- [x] M2.6 After-trial and paywall UX

## Phase 3 — Admin panel
- [x] M3.1 Admin gate and navigation
- [x] M3.2 Users list
- [x] M3.3 Grant / revoke flows
- [x] M3.4 Delete user
- [x] M3.5 Stats screen
- [x] M3.6 System health + alerts

## Phase 4 — Weekly check-ins
- [x] M4.1 Data model
- [x] M4.2 Scheduler job
- [x] M4.3 Auto-renew cancellation for paid users
- [x] M4.4 Admin notification plumbing

## Phase 5 — Analytics
- [x] M5.1 Events table and tracker
- [x] M5.2 Instrumentation
- [x] M5.3 Funnel and cohort queries + admin screen
- [x] M5.4 Retention of analytics data

## Phase 6 — Ukrainian + English
- [x] M6.1 i18n infrastructure
- [x] M6.2 Language choice and switching
- [x] M6.3 Localized opportunity content

## Phase 7 — Feedback
- [x] M7.1 Card buttons
- [x] M7.2 Periodic rating form
- [x] M7.3 Admin visibility

## Phase 8 — Model choice and pricing
- [x] M8.1 Evaluation harness
- [x] M8.2 Cost model script
- [H] M8.3 Apply the decision
- [x] M8.4 Spend visibility

## Phase 9 — Channels, schedule, robustness
- [x] M9.1 Remove the per-user channel cap
- [x] M9.2 Digest schedule defaults
- [x] M9.3 Pipeline timing and freshness
- [x] M9.4 Persistent FSM
- [x] M9.5 Failure handling sweep
- [x] M9.6 Seed and pack tooling for the new account

## Phase 10 — Railway deployment
- [x] M10.1 Services layout
- [x] M10.2 Environment variables
- [x] M10.3 Observability and operations
- [x] M10.4 RUNBOOK

## Phase 11 — Final gate
- [x] M11.1 End-to-end simulation
- [x] M11.2 Security review
- [x] M11.3 Documentation
