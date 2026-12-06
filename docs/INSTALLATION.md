# Installation and updates

[Back to project overview](../README.md)

## Before installation

The documented environment uses Home Assistant, Moonraker, a QIDI Q2 printer and Spoolman. Energy and live weight displays depend on suitable Home Assistant entities. Exact minimum software versions and broader printer compatibility have not been established.

Complete active print jobs. Back up `/config`, including the existing registry SQLite database, and back up Spoolman separately. Retain the previous installation archive.

## Install or update from ZIP

Use the ZIP for the intended version. Upload it to `/config` and extract it there. For example, from a terminal with access to the Home Assistant configuration directory:

```sh
cd /config
unzip -o <archive-name>.zip
```

Replace `<archive-name>` with the actual filename before running the command. Inspect the archive first; `-o` overwrites existing files. Restart Home Assistant. For updates, retain the integration entry and SQLite database; do not delete the database to resolve a frontend issue.

A fresh installation requires creating/configuring the integration entry. The existing README does not document the exact setup form, so this draft does not invent its fields.

## Dashboard resources

Register the following as JavaScript modules in Lovelace. For version 0.2.8, the proposed consistent cache-busting URLs are:

| Resource |
| --- |
| `/local/print-registry-card.js?v=0.2.8` |
| `/local/print-registry-cost-card.js?v=0.2.8` |
| `/local/print-registry-box-card.js?v=0.2.8` |
| `/local/print-registry-events-card.js?v=0.2.8` |
| `/local/print-registry-automation-card.js?v=0.2.8` |

The filament card is registered by the cost-card module; it does not require another resource. Avoid duplicate registrations. Refresh the browser after updating resources.

Known card examples:

```yaml
type: custom:print-registry-filament-card
printer: QIDI Q2
```

```yaml
type: custom:print-registry-box-card
printer: QIDI Q2
```

Use the repository examples for events and automation cards. Exact paths and card schemas should be checked against the release before publication.

## Notifications

Review `examples/notification.yaml` and `examples/summary-notification.yaml`. Replace notification service names and dashboard paths with values from your own installation. Import or create the automations manually; the integration does not automatically create them. Version 0.2.8 no longer requires a counter for these examples.

## Verification

- Confirm that historical records remain available.
- Check printer connectivity and Spoolman inventory.
- Verify dashboard cards load and show expected values.
- Confirm box mapping with automatic synchronization disabled.
- Test notifications and permissions using the intended accounts.

Keep automatic resume disabled until its conditions and physical safety implications have been assessed. If an upgrade fails, preserve logs and database copies before attempting recovery. A safe downgrade across database schema changes has not been established; restore a matching backup if rollback is necessary.
