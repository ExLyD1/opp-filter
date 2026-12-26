# Phase reviews

Independent checks against the spec after implementation.

## Phase 2
No path grants free access without an admin grant. Trial starts only at `finish_setup` and is idempotent. Payments are idempotent on charge id.

## Phase 3
Admin callbacks re-check admin id. Non-admins get silence. Delete and revoke require confirm. Payments survive user deletion.

## Phase 4
Paused users fail `is_entitled`. Check-in job does not send twice for an open round. Paid users keep the paid period under the default flag.

## Phase 6
Catalogs have identical keys and placeholders. Cards escape HTML. English users trigger one translate call per uncached description.

## Phase 9
No per-user channel cap. Default slots 8 and 20. FSM stored in Postgres.

## Phase 10
Bot and worker are documented as one replica each. Import of entrypoints does not open a Telegram session.
