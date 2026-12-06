# User guide

[Back to project overview](../README.md)

## Print history

Use the history card to inspect stored jobs, material allocation, costs and available event statistics. History remains available from persisted data when Moonraker is offline. Unfinished jobs may retain their last observed state. Journal statistics are limited to retained and observed events; missing coverage must not be interpreted as zero events.

## Costs and energy

Live values include available power, remaining time, ETA and material cost. Energy and historical prices may be estimates. A live material estimate based on printer length and a mapped 3MF plan is marked with `~` and is not written to inventory as measured consumption. A missing plan or inconsistent active spool can prevent estimation.

## Filaments and box

The filament card displays the mapped job plan, available reported consumption and active spool. Live remaining weight depends on Home Assistant Spoolman sensors. When idle, it shows the last active spool. If the mapping or plan is missing, it can show available spools and a warning instead of inventing an allocation.

For multi-colour jobs, the plan describes intended materials, not necessarily actual consumption. Purge consumption is not guaranteed to be separated precisely.

## Correcting material usage

For a completed job, use the history correction action to enter target grams per spool, for example `12:15.5, 18:42.0` (illustrative IDs and amounts). A local correction adjusts the registry's material accounting without modifying Spoolman stock. Clearing a local correction does not undo a previous inventory synchronization.

If inventory synchronization is selected, enter the amount actually already charged to each spool. Use zero only if nothing was deducted. The operation applies the difference between the previously accounted and desired amount, rather than deducting the entire job again. Do not guess the previous accounting from the slicer plan.

Perform inventory corrections with the printer idle, Moonraker and Spoolman connected and the pending reports queue empty. Do not start a print or edit the same spools concurrently. See [troubleshooting](TROUBLESHOOTING.md) for uncertain writes.

## Event journal and diagnostics

The journal records observed pauses, resumes, errors, cancellations and message changes. Diagnostics combine available firmware messages and bounded log excerpts; heuristic matches are not definitive causes. Unknown codes remain visible. Use individual re-analysis or the documented bulk re-analysis of unrecognized events where source evidence exists.

## Resume operations

Inspect the printer and resolve the physical fault before requesting a resume. A command being accepted is not proof that printing resumed. The integration checks the observed job and print state, and an uncertain result can block further automatic attempts. Late observed resumes do not establish attribution.

## Notifications

The example automations can report events and print summaries. Notifications are best-effort: a Home Assistant restart may interrupt delays, and filename comparison is not a unique job identifier. Verify important events directly in the registry.
