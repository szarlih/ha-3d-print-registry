# Changelog

## 0.3.0

- Use validated inventory samples for live multi-spool costs and show individual material costs.
- Save QIDI Box spool assignments immediately on selection.
- Update GitHub Actions to Node 24 and add manifest category.

## 0.2.10

- Fix history card crash while loading or when no jobs match the filter.
- Preserve per-job pause statistics and add regression tests for empty and populated views.

## 0.2.9

- Bundle frontend cards inside the integration for HACS distribution.
- Register frontend resources automatically; preserve existing card YAML and registry database paths.
- Replace installation-specific backend configuration defaults with generic examples.
- Keep manual ZIP installation available; remove legacy dashboard resource entries during migration.

Condensed history derived from the existing README. Dates are not supplied in that source. Historical installation instructions are intentionally omitted; use the current installation guide.

## 0.2.8
- Configurable resume request and verification timeouts (default 60 seconds each).
- Persistent guard deadline and separate late-resume observations.
- Per-user operational permissions; configuration remains admin-only.
- Available per-job journal statistics and revised event/summary notification examples.

## 0.2.7
- Restored 0.2.x numbering and incorporated 2.6.2.
- Single resume POST with read-only verification and detailed API diagnostics; uncertain results block automatic retries.

## 2.6.2
- Distinguished zero from missing data; improved single-spool plan and measured-zero filtering.

## 0.2.6
- Separate live material-cost estimate based on reported length and a complete mapped plan; no inventory write from estimates.

## 0.2.5
- Optional narrowly scoped stepper-message exception with existing guards retained.

## 0.2.4
- Controlled resume attempt, recurrence window and persistent blocking after recurrence or failed attempt.

## 0.2.3
- Historical re-diagnosis, automation card and initial guarded automatic-resume workflow.

## 0.2.2
- Improved firmware error classification and log correlation.
- Manual inventory reconciliation based on delta changes, persistent operation plans and verified writes.

## 0.2.1
- Bounded log retrieval, pause classification and historical re-analysis.

## 0.2.0
- Persistent printer event journal, events card, notifications and guarded manual resume.

## 0.1.9
- Active filament card supporting mapped plans, reported usage and live remaining weight; history-card fix.

## 0.1.8
- WebSocket-triggered slot observations and cache invalidation; inventory boundary samples and plan-based estimates.

## 0.1.7
- Job-specific 3MF plan, multi-spool allocations and manual gram corrections.

## 0.1.6
- Offline persisted history and independently cached inventory; graphical Box card 0.1.5.

## 0.1.4
- Cost card remaining time, ETA and power; Box mapping and synchronization workflow documented in the existing README.
