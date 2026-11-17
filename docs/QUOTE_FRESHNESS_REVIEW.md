# Quote freshness review — 2026-11-04

Reviewed main e4f9145 and independent PR heads #2 6655615, #3 3cabb70,
#4 463934c, #5 3cbea32. None was merged at review time.

## Decision

Use PR #4's conservative policy for formal price alerts and workbook monitoring:
real/non-demo, data_available exactly true, finite positive price, timezone-aware
provider market_time, age <= 86,400 seconds, future skew <= 60 seconds. Do not use
last_updated, cache insertion time, HTTP success or timestamp as a substitute.
Reject source.provider=mock even if is_demo is absent/false.

This is an age limit, not a trading-session or real-time guarantee. The previous
five-day rule cannot distinguish an ordinary closure from a provider frozen during
several trading days. Making alerting more permissive than reference-only display
is inappropriate without explicit user-configured historical-close alerting.

| Scenario | Expected behavior |
| --- | --- |
| Friday close during weekend | Eligible through exactly 24h; thereafter reference-only, monitoring paused |
| Market holiday / long closure | Same rule; no unverified holiday exemption |
| Provider exception / unavailable / demo fallback | Pause; never clear prior triggered state |
| Old quote fetched or cached again today | Provider time controls age; fresh fetch never revives it |
| Two-day-old quote crosses threshold | No event and no rearming of earlier event |
| Recovery still satisfies triggered condition | No duplicate event |
| Valid recovered quote clears then recrosses | Rearm, then emit one new event |
| First valid observation satisfies condition | Emit once; this is level-based first observation, not proof of an intraday crossing |
| Timestamp missing, unzoned, malformed or >60s ahead | Pause |

## Limits

A quote frozen for less than 24h can still qualify. Live-provider failure may be
hidden by a still-eligible cache; the frontend additionally suppresses comparison
on an observed refresh error. Thus age and identity rules align, but retrieval
paths and observed failure state are not identical. No claim of eliminating every
intraday stale quote, out-of-order provider snapshot or concurrent duplicate race.
A future session-aware policy needs verified exchange identity/calendar, explicit
session/quote type, latency and provider-health semantics, and persistence of last
accepted quote time. A fixed five-day allowance is not a substitute.

Yahoo and Eastmoney snapshot adapters currently omit market_time. They remain
unverifiable, intentionally; do not fabricate it from fetch time. Provider timestamp
correctness and real exchange calendars were not validated against live feeds.
Company overview currently redirects to Workbench; the overview DOM tests do not
constitute browser validation of all routes or other DCF endpoints.

## Isolation and validation

The isolated local snapshot combined exact changed-file versions from PRs #2–#5
on main with no overlapping changed paths. Added backend boundary/cache/recovery
regressions, replaced the old four-day acceptance test with a 23-hour quote.
Integration-only frontend boundary tests exercise the actual #4 marketStatus
function with matching 24h/60s boundary cases.

Local combined results: backend 381 passed, 35 skipped (original workbooks absent),
3 deselected (live social sites); frontend 130 passed across 17 files; source and
post-build TypeScript checks and Next.js production build passed. Existing warnings
remain. Tests use temporary SQLite, empty model roots, network guards and mock
feeds; original workbooks and formal investment assumptions were not changed.
Local dependencies were installed from project manifests/lockfile; the host pnpm
was 11.25.0 and ignored esbuild's install script. Direct installed Node tools passed.
Host-generated workspace policy edits were reverted. CI uses pinned pnpm 9.15.9.

PR #2's recorded GitHub run 41022833170 succeeded on its own head, with 107 frontend
and 271 backend passes. No runs were attached to #3/#4/#5 original heads at review.
The separate integration PR is a validation vehicle, not a merge proposal. Its
Actions result must be reported separately from local results.

Suggested sequence after explicit approval: #2 first; #3 independently; #4; #5;
then the narrowly scoped freshness follow-up (retarget from #5 to main after #5
merges). Rebase/update each surviving PR and obtain checks on its actual head and
merge result. In particular #5 alone still allows five-day quotes, so do not deploy
it without the follow-up. Do not merge the integration validation PR.
