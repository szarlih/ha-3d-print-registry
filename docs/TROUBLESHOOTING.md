# Troubleshooting

[Back to project overview](../README.md)

| Symptom | Checks |
| --- | --- |
| Card missing or outdated | Check the JavaScript module registration, resource version and browser cache. |
| Printer offline | Check Moonraker connectivity. Persisted history can remain available while live costs are hidden. |
| Wrong active spool | Disable auto-sync, check physical slot mapping and external-spool use. |
| Unknown material or cost | Check the available printer data, 3MF plan, spool mapping and weight entities. Do not replace missing data with zero. |
| Unrecognized pause | Inspect firmware messages and available raw log excerpts; re-analyse if evidence is available. |
| Inventory sync blocked | Reconcile the stored plan and applied operations with actual Spoolman `used_weight` before further writes. |
| Automatic resume blocked | Inspect the fault and journal, including HTTP result and observed job state. Do not blindly resend RESUME. |

## Pause diagnostics

The documented diagnostic workflow uses bounded HTTP Range requests (up to 512 KiB per log per attempt), timestamp correlation and a follow-up read. Version 0.2.2 describes a -60/+30-second window and a second attempt after 31 seconds. Clock mismatch, log rotation, busy logs or unsupported Range requests can prevent useful evidence from being obtained. Confirm the current constants against source code.

QIDI error `QDE_004_013` is documented as filament tangling. Additional stepper errors can be relevant. Treat the physical printer condition as authoritative; a diagnostic label or exception rule does not prove that the obstruction is gone.

## Uncertain inventory write

Do not retry blindly. Compare the persisted planned and applied changes against current Spoolman values. If reconciliation requires manual inventory changes, record them before any future correction. The documented workflow has no guaranteed multi-spool transaction or automatic rollback. An automated recovery UI is not established by the current README.

## Reporting a problem

Provide the registry version, Home Assistant version, printer and firmware, Moonraker and Spoolman versions, relevant job state, reproduction steps and sanitized logs. Distinguish expected from observed results. Remove tokens, credentials, private network addresses and unrelated personal data before posting publicly.
