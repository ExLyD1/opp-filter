# Phase 1 review

Independent review of the Phase 1 diff.

## Secrets
- `scripts/session_tools.py` prints only api_id, device_model, app_version, dc, and env var names.
- Tests assert synthetic api_hash/phone/auth_key/twoFA never appear on stdout.
- `.env.monitor` and `.session-string` are gitignored.

## Joins
- Public-channel collect path never calls JoinChannelRequest.
- PENDING_JOIN is used only after ChannelPrivateError.
- resolve_pending_channels uses get_entity only.

## Concurrent MTProto clients
- Worker opens one client at startup and reuses it.
- Bot still never opens MTProto.

## Residual
- Real account verification is human gate H1.
- Personal session files are absent here; H2 remains for the owner.
