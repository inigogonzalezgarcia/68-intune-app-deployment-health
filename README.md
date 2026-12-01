# Intune App Deployment Health

The question for the endpoint review once a month: do the apps in Intune install where they should, once, in their
current version, and could anyone fix or remove them tomorrow? It reads the apps in Intune, their assignments, each app's
install summary, the devices where an install failed or is still pending, and the versions Intune found on the devices,
and puts together:

- **Installs:** apps that fail on a share of the devices they target, with the error codes behind it; a detection rule that does not match the installer is its own finding; devices pending for days.
- **Assignments:** apps assigned to nobody, groups with nobody in them, non-core apps required for every device or user, and one group told to install and uninstall the same app.
- **Versions:** an old package still required after a newer one superseded it, the same app packaged twice and both deployed, devices still running an older version than the newest package, and required packages nobody has updated for a year.
- **Package hygiene:** assigned apps with no owner, and Win32 apps with no uninstall command.

Every finding has an owner and a due date, the share of apps with no finding is the **score**, the choices (stop the
install loops, fix the packages that fail, leave one current version of each app, point the assignments at the right
people, unblock the pending devices, update or justify the old packages, tidy the catalogue) become **decisions**, and
`app-pack.md` is the page for the review.

Python 3.10+, standard library only. It runs with fictional demo data out of the box. A read-only Python script exports
everything it reads from Microsoft Graph.

It sits next to [18-mecm-intune-comanagement-tracker](https://github.com/inigogonzalezgarcia/18-mecm-intune-comanagement-tracker),
for moving workloads from ConfigMgr to Intune, [41-windows-update-ring-tracker](https://github.com/inigogonzalezgarcia/41-windows-update-ring-tracker),
for the Windows updates, and [02-intune-compliance-report](https://github.com/inigogonzalezgarcia/02-intune-compliance-report),
for device compliance.

![Report generated from the demo data](docs/report.webp)

## Why

App deployment rarely fails loudly. It fills up with small contradictions:

- the VPN client "failed" on one device in five, but it is installed: the detection rule still looks for the previous version's folder;
- 7-Zip 23.01 supersedes 22.01, but 22.01 is still required for all devices, so every new laptop installs the old one first;
- a clean-up project added an uninstall assignment for Java to the same group that requires it;
- a pilot assignment for SAP GUI points at a group nobody was ever added to;
- the print driver package is two years old and nobody is down as its owner.

The review reads the apps, the assignments, the install results and the devices together, and turns them into a short
list of decisions. The limits are in `settings.json`; the rules are in `appdeploy/checks.py`.

## What it checks

| Area | Code | Finding | Severity |
|---|---|---|---|
| Installs | FAILING | Failed on a share of the devices it targets, with the error codes | AMBER, RED from 25 % |
| Installs | DETECTION | Most failures are 0x87D1041C: installed, but not detected | RED |
| Installs | STUCK-PENDING | Devices pending for more than a week | AMBER |
| Assignments | CONFLICT | One group told to install and to uninstall the app | RED |
| Assignments | NO-ASSIGNMENT, EMPTY-GROUP, BROAD-REQUIRED | Assigned to nobody; to an empty group; required for everyone and not a core app | AMBER |
| Versions | SUPERSEDED-STILL-ASSIGNED, DUPLICATE | The old package still required; the same app packaged twice and both required | AMBER |
| Versions | OLD-VERSION, STALE-PACKAGE | Devices on an older version than the newest package; a required package not updated for a year | AMBER |
| Package hygiene | NO-OWNER, NO-UNINSTALL | No owner; a Win32 app with no uninstall command | AMBER |

The limits are this tool's example of an organisation's own, not Microsoft's defaults or a standard. [docs/data-format.md](docs/data-format.md) has every rule, column, setting and how the score is calculated.

## Outputs

| File | What |
|---|---|
| `report.html` | Score with its trend, tiles, decisions, every finding by area, the most common install errors, the versions on the devices, every app with a finding |
| `app-pack.md` | One page for the review: result, decisions, red and amber findings, errors, versions, headlines |
| `apps-review.csv` | Each app with its type, version, owner, assignments, installed, failed and pending devices, failure rate, last update, what supersedes it and its findings |
| `errors.csv`, `versions.csv` | Each error code by app and how many devices; each app's newest package against the versions found on the devices |
| `findings.csv`, `actions.csv` | Every finding with severity, owner and due date; the same as actions with a reference and a done column |

## Try it

```bash
git clone https://github.com/inigogonzalezgarcia/68-intune-app-deployment-health.git
cd 68-intune-app-deployment-health
python -m appdeploy demo
```

Open `output/report.html` and `output/app-pack.md`.

### The demo data

The demo is a made-up logistics company, Tailwind Traders, with its head office in Madrid, a warehouse in Zaragoza and an
office in Lisbon, reviewing its Intune apps on Tuesday 1 December 2026: 860 Windows devices, 46 apps (36 of them
assigned) with 37 assignments, 10,002 installs, 362 failed and 55 pending, and 20 versions found on the devices.

Everything is fictional: the company, the names, the apps' owners and the figures. The problems are placed on purpose:

- **Installs:** Cisco Secure Client failed on 172 of 860 devices, 150 of them because the detection rule does not match; the Zebra label printer driver failed on 58 of the 210 warehouse devices (1603 and 1618); Adobe Acrobat Reader failed on 97 (another installation in progress, or cancelled by the user); 31 devices have been waiting for Power BI Desktop since early November.
- **Assignments:** Java 8 Update 401 is required for the ERP clients and also set to uninstall for the same group; SAP GUI and Visio are assigned to empty groups; Notepad++ and Paint.NET are required for every device or user; ten apps are assigned to nobody, six of them already superseded.
- **Versions:** 7-Zip 22.01 and Chrome 128 are still required after being superseded; Power BI Desktop is packaged twice (Win32 and Store) and both are required; 313 devices still run an older 7-Zip, 162 an older Chrome, 96 an older Acrobat Reader and 41 an older Java; the FortiClient VPN and HP print driver packages have not changed for 560 and 759 days.
- **Package hygiene:** nine assigned apps have no owner and four Win32 apps have no uninstall command.

The result: **RED**; 16 of 46 apps (34.8 %) with no finding, 1.4 points down on the last review; 3 red and 18 amber
findings and 7 decisions.

## Use it with your own data

1. Get a Microsoft Graph access token with read-only permissions (`DeviceManagementApps.Read.All`, `DeviceManagementManagedDevices.Read.All`, `GroupMember.Read.All`) and export:
   ```bash
   export GRAPH_TOKEN=...
   python scripts/export_intune_apps.py --out data
   ```
   On a big tenant, `--no-devices` skips the per-device failed and pending installs; the failure rates still come from each app's install summary.
2. Adjust `data/settings.json`: the apps allowed to be required for everyone (`core_apps`), the limits and the owners, then build the outputs:
   ```bash
   python -m appdeploy review data/
   ```

The install summaries, device statuses and supersedence come from Graph's beta endpoints, which can change: check the
output against your own tenant before relying on it. [docs/review-runbook.md](docs/review-runbook.md) has the monthly cycle
and what to do when an app fails, is not detected, is superseded but still assigned, or devices stay on an old version.

The exports contain app, group and device names. Keep them inside your organisation:

- real files at the top level (`apps*.csv`, `assignments*.csv`, `status*.csv`, `failures*.csv`, `inventory*.csv`, `settings.json`, `data/`) and the `output/` folder are excluded from Git by `.gitignore`;
- only the fictional files in `sample_data/` are committed;
- the token is read from the environment, never written to a file.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

GitHub Actions runs them on Python 3.10 and 3.12 on every push, checks that the committed sample data is what the simulator writes, and keeps the demo report and a screenshot as build artifacts.

12 tests: error codes in hex and decimal, app types, intents, names without versions and version order; healthy apps with no findings; failing installs and detection rules; devices stuck in pending; empty groups, apps required for everyone, install and uninstall in the same group, and apps assigned to nobody; superseded apps still assigned and duplicates; older versions on the devices; old packages, owners and uninstall commands; the score and the status; other column names and missing files; the demo end to end; and a deterministic demo.

## Next steps

- Run it every month and keep the score as `previous_score`.
- Read the failed devices' Intune Management Extension logs for the first error line of each failure.
- Add macOS apps (PKG and DMG) next to Windows.
- Open a ticket for each red finding in the packaging team's queue.

## Background

Built from my work on endpoint management:

- packaging and deploying applications with SCCM and Intune;
- managing Windows devices with Intune and MECM;
- leading the Windows 11 migration of the Madrid offices.

Written from scratch with fictional data; no employer data, systems or exports are used.

## Customisation and contact

Want this adapted to your environment? For example:

- your own core apps, groups and owners;
- ConfigMgr deployments next to Intune;
- the pack in your team's wiki or ticketing tool;
- tickets opened from the red findings.

Get in touch:

- Website (contact form): [inigogonzalezgarcia.github.io](https://inigogonzalezgarcia.github.io/about.html#contacto)
- LinkedIn: [linkedin.com/in/igonzalez93](https://www.linkedin.com/in/igonzalez93)

## License

MIT
