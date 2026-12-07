# HA 3D Print Registry

An experimental Home Assistant integration for recording 3D print jobs, tracking material consumption and energy costs, and diagnosing printer events. Designed around Moonraker, Spoolman and the QIDI Q2 workflow.

**Current documented version: 0.2.10**

> Experimental software. Local accounting tests have been reported for earlier releases, but end-to-end testing against a live Home Assistant, printer and Spoolman installation is not documented. Validate the integration in your environment before relying on its results.

## Features

- Persistent print history and statistics using SQLite.
- Energy and material cost tracking, including live cost estimates.
- Spoolman inventory integration and manual material corrections.
- QIDI Box slot mapping and optional active-spool synchronization.
- Multi-material accounting using available printer data, inventory samples and mapped 3MF plans.
- Printer event journal, pause diagnostics and controlled resume workflows.
- Per-user permissions for selected operational actions.
- Lovelace cards for history, costs, filaments, box management, events and automation settings.
- Optional Home Assistant notifications for printer events and print summaries.

## Install

[![Open Marketplace repository on My Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=szarlih&repository=ha-3d-print-registry&category=integration)

1. Finish any active print and back up your Home Assistant configuration, registry database and Spoolman database.
2. Add this repository to HACS as a custom Integration repository and download the intended release, or use the manual installation ZIP.
3. For ZIP installation, extract into `/config`. For upgrades from 0.2.8, remove the old manual Print Registry JavaScript resources before restarting Home Assistant.
4. Configure the integration and its printer, inventory and energy data sources.
5. Refresh the browser and add the desired cards. JavaScript modules are registered automatically.
6. Verify physical spool mappings and accounting before enabling automatic synchronization.

See the [installation guide](docs/INSTALLATION.md) for details.

## Documentation

| Guide | Purpose |
| --- | --- |
| [Installation](docs/INSTALLATION.md) | Deployment, updates and backups |
| [Configuration](docs/CONFIGURATION.md) | Data sources, spool mapping and permissions |
| [User guide](docs/USER_GUIDE.md) | Daily use and interpretation of registry data |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Diagnostic procedures and recovery |
| [Architecture](docs/ARCHITECTURE.md) | Accounting, persistence and operational safeguards |
| [Changelog](CHANGELOG.md) | Version history |

## Important limitations

A slicer plan is not a measurement of actual consumption. Estimated values may differ from actual material use, particularly during multi-colour printing and purging. Unknown data is not equivalent to zero. Inventory corrections require careful reconciliation of previously recorded consumption.

Automatic resume cannot establish that a physical printer fault has cleared. Use supervised operation and inspect the printer before resuming after a fault. An uncertain resume or inventory operation must not be blindly repeated.

## Project status

This documentation describes the capabilities reported in the existing project README through version 0.2.9. Supported Home Assistant and firmware versions, release distribution and licensing require confirmation before publication.
