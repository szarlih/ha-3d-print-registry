# Architecture

[Back to project overview](../README.md)

This is a conceptual architecture derived from the existing README, not a source-code audit.

```mermaid
flowchart LR
    M[Moonraker / printer] --> R[Registry integration]
    S[Spoolman] <--> R
    H[Home Assistant entities] --> R
    R <--> D[(SQLite)]
    R --> C[Lovelace cards]
    R --> E[HA event bus]
    E --> N[Optional notification automations]
    R -->|Controlled operations| M
```

## Acquisition and persistence

The documented integration uses polling, WebSocket-driven updates and polling fallbacks. Earlier releases describe a 15-second coordinator cadence and a 5-second event polling cadence; current implementation constants require verification. Inventory can be cached independently from Moonraker availability.

SQLite persists history, corrections, inventory synchronization plans and progress, and event diagnostics. Documented inventory tables include `inventory_sync` and `inventory_sync_log`. The event journal has 90-day retention; earlier inventory and slot diagnostic samples have 14-day retention. These are distinct retention scopes.

## Accounting model

Manual allocation takes precedence over inferred allocation. Job-specific mapped plans and eligible boundary inventory samples can support estimates. Boundary sampling requires sufficiently consistent printer length and no known competing overlapping job. Shared spools, asynchronous reporting and manual stock edits can invalidate assumptions. Current mapping must not be used to fabricate historical job allocations.

Live estimates are distinct from persisted measured usage. Unknown values remain unknown; zero denotes an actual zero where supported by evidence.

## Inventory write safeguards

The documented workflow persists a plan before writing, verifies updates after PATCH requests and records progress. Uncertain writes block further synchronization for the job. Spoolman API operations do not provide a guaranteed cross-spool transaction or compare-and-swap protection in this design.

## Resume safeguards

The documented design reserves attempts persistently, sends a single resume request and verifies the observed job identity and printing state using reads. Uncertain outcomes and recurrence conditions may block further automatic attempts. Version 0.2.8 tracks a guard deadline based on configured timeouts and records late observed resumes without assuming attribution. No firmware-side atomic safety guard is established.

## Validation

Earlier release notes report Python accounting tests and simulated JavaScript scenarios. They do not establish live HA/printer/browser compatibility. A release validation matrix should cover clean install, upgrade, offline operation, multi-material accounting, permissions, inventory reconciliation and supervised fault recovery. Exact module layout, schema definitions, API contracts and test commands should be verified against source before this guide is finalized.
