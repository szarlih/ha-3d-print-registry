# Configuration

[Back to project overview](../README.md)

## Data sources

| Source | Role |
| --- | --- |
| Home Assistant | Integration configuration, permissions, dashboard, energy and optional weight entities |
| Moonraker | Print state, history, active spool, box state and available logs |
| Spoolman | Spool properties, inventory and reported consumption |
| 3MF | Job-specific material plan and tool mapping, when available |
| SQLite | Persistent registry, corrections, diagnostics and operation records |

Do not publish installation-specific addresses, credentials or entity IDs. The exact configuration-flow fields need validation against the source code.

## QIDI Box mapping

Map physical slots 1A–1D to Spoolman spool IDs. Save the mapping with automatic synchronization disabled. Compare the reported slot with the physical loaded slot before enabling synchronization. Mapping is maintained in Home Assistant entry options, not in firmware or RFID data.

Automatic synchronization updates the Moonraker active spool only for an eligible, known mapped slot. Unknown slots do not change the active ID. Disable synchronization if slot reporting is unreliable or when using an external spool. Slot observations are not atomic with tool changes and do not guarantee precise inventory attribution.

## Dashboard entity overrides

The existing documentation identifies these optional YAML keys:

| Card | Keys |
| --- | --- |
| Cost | `remaining_time_entity`, `eta_entity`, `power_entity`, `print_state_entity` |
| Filament | `active_spool_entity`, `print_state_entity` |

Use actual Home Assistant entity IDs for your installation. Missing source data should remain unknown, rather than being represented as a measured zero. Exact defaults and other supported options require source-code verification.

## Operational permissions

Version 0.2.8 allows administrators to grant selected box, history, inventory and manual-resume rights to individual Home Assistant users through the automation card. Configuration remains administrator-only. Grant only the rights required by each user.

## Resume settings

Resume request and verification timeouts are configurable, with documented defaults of 60 seconds each in 0.2.8. Earlier versions describe a recurrence window of 15–3600 seconds (default 120 seconds); confirm the current accepted range in code. The optional stepper-message exception is disabled by default in its documented introduction.

A supported error code or a cleared message alone does not establish physical safety. Do not synthesize a fault-clear signal using a timer. Operate under supervision and leave automatic resume disabled when the fault cannot be reliably assessed.
