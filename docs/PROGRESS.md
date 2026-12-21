# Progress

Checklist of every milestone in the Oppfilter v1 spec. `[x]` only after the
milestone TEST GATE passed. `[H]` when the remaining part needs a human
(documented in HUMAN_TODO.md). `[!]` is a blocker.

## Phase 0 — Recon, safety, test scaffolding
- [x] M0.1 Branch, secrets hygiene, baseline
- [x] M0.2 Test fakes and clock
- [ ] M0.3 Config consolidation

## Phase 1 — New monitoring account + collector hardening
- [ ] M1.1 Session sources and fingerprint
- [ ] M1.2 Read-only verification script
- [ ] M1.3 Collector reads public channels without joining
- [ ] M1.4 Persistent connection
- [ ] M1.5 Personal-session quarantine
- [ ] M1.6 Pricing table and model-id safety

## Phase 2 — Access model
- [ ] M2.1 Schema migration A (access)
- [ ] M2.2 Trial starts at onboarding completion
- [ ] M2.3 Free-access grants
- [ ] M2.4 Entitlement everywhere
- [ ] M2.5 Billing: monthly only + Stars subscription mechanics
- [ ] M2.6 After-trial and paywall UX

## Phase 3 — Admin panel
- [ ] M3.1 Admin gate and navigation
- [ ] M3.2 Users list
- [ ] M3.3 Grant / revoke flows
- [ ] M3.4 Delete user
- [ ] M3.5 Stats screen
- [ ] M3.6 System health + alerts

## Phase 4 — Weekly check-ins
- [ ] M4.1 Data model
- [ ] M4.2 Scheduler job
- [ ] M4.3 Auto-renew cancellation for paid users
- [ ] M4.4 Admin notification plumbing

## Phase 5 — Analytics
- [ ] M5.1 Events table and tracker
- [ ] M5.2 Instrumentation
- [ ] M5.3 Funnel and cohort queries + admin screen
- [ ] M5.4 Retention of analytics data

## Phase 6 — Ukrainian + English
- [ ] M6.1 i18n infrastructure
- [ ] M6.2 Language choice and switching
- [ ] M6.3 Localized opportunity content

## Phase 7 — Feedback
- [ ] M7.1 Card buttons
- [ ] M7.2 Periodic rating form
- [ ] M7.3 Admin visibility

## Phase 8 — Model choice and pricing
- [ ] M8.1 Evaluation harness
- [ ] M8.2 Cost model script
- [ ] M8.3 Apply the decision
- [ ] M8.4 Spend visibility

## Phase 9 — Channels, schedule, robustness
- [ ] M9.1 Remove the per-user channel cap
- [ ] M9.2 Digest schedule defaults
- [ ] M9.3 Pipeline timing and freshness
- [ ] M9.4 Persistent FSM
- [ ] M9.5 Failure handling sweep
- [ ] M9.6 Seed and pack tooling for the new account

## Phase 10 — Railway deployment
- [ ] M10.1 Services layout
- [ ] M10.2 Environment variables
- [ ] M10.3 Observability and operations
- [ ] M10.4 RUNBOOK

## Phase 11 — Final gate
- [ ] M11.1 End-to-end simulation
- [ ] M11.2 Security review
- [ ] M11.3 Documentation
