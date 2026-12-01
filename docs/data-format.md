# Data format

Up to five CSV files and a settings file in one folder. Comma or semicolon, UTF-8 or UTF-16. Column names are forgiving:
the names in brackets are also accepted. Only `apps.csv` is required; without the others the checks that need them have
nothing to look at. `scripts/export_intune_apps.py` writes all five from Microsoft Graph (read-only).

## apps.csv: the apps in Intune

| Column | Meaning |
|---|---|
| AppId (Id) | Intune's app ID; the other files refer to it (the app's name also works) |
| App (DisplayName, Name) | Name |
| Publisher | Publisher |
| Version (DisplayVersion) | The version the package installs; used to compare with the devices |
| Type (AppType, @odata.type) | `#microsoft.graph.win32LobApp` or `Win32`, `windowsMobileMSI`, `winGetApp` (Store), `officeSuiteApp` (Microsoft 365) |
| Created, Updated (CreatedDateTime, LastModifiedDateTime) | When the package was created and last changed |
| Owner | Who answers for the app |
| InstallCommand, UninstallCommand (…CommandLine) | Win32 apps' commands |
| Supersedes (SupersededApps) | The apps this one supersedes, by ID or name, separated by `;` |

The app's name without its version (`7-Zip 23.01 (x64)` → `7-zip`) is what groups the packages of one app and matches
them with the discovered apps.

## assignments.csv

| Column | Meaning |
|---|---|
| AppId (App) | The app |
| Group (Target) | The group's name, or `All devices` / `All users` |
| Intent | `required`, `available`, `uninstall` or `excluded` |
| Members (GroupMembers) | How many members the group has (the exporter counts them); `0` is an empty group |

## status.csv: each app's install summary

| Column | Meaning |
|---|---|
| AppId (App) | The app |
| Installed, Failed, Pending, NotInstalled, NotApplicable (…DeviceCount) | Devices in each state |

The failure rate is Failed over Installed + Failed + Pending + NotInstalled.

## failures.csv: devices where an install failed or is pending

| Column | Meaning |
|---|---|
| AppId (App), Device (DeviceName), User | Where |
| State (InstallState) | `failed` or `pendingInstall` |
| ErrorCode | `0x87D1041C`, `-2016345060` or `1603` (all read as the same 32-bit code) |
| LastAttempt (LastSyncDateTime) | When the device last reported it |

Error codes that are named in the report: 0x87D1041C (the app was not detected after the install: the detection rule),
1603 and 0x80070643 (fatal error during installation), 1618 and 0x80070652 (another installation in progress), 1602 and
0x80070642 (cancelled by the user) and 0x80072EE7 (name not resolved while downloading). The rest are shown as numbers.

## inventory.csv: discovered apps

| Column | Meaning |
|---|---|
| App (DisplayName), Version, Publisher | As Intune found it on the devices |
| Devices (DeviceCount) | On how many devices |

## settings.json

| Setting | Default | Meaning |
|---|---|---|
| organisation | | Name in the title |
| review | now | When the review runs |
| fail_pct, fail_red_pct | 10, 25 | Failure rate that makes an app amber or red |
| min_failed | 5 | ...with at least this many failed (or pending) devices |
| pending_days | 7 | Pending for longer than this |
| stale_days | 365 | A required package not changed for longer than this |
| old_devices | 25 | Devices on an older version than the newest package |
| core_apps | | Apps allowed to be required for all devices or users (matched by the start of their name) |
| score_amber, score_red | 90, 75 | Below these the result turns amber or red |
| previous_score | | Last review's score, for the trend |
| owners | | `packaging`, `endpoint` and `servicedesk` |

## The checks

| Code | When | Severity |
|---|---|---|
| FAILING | Failed on `fail_pct` % of the devices it targets, and at least `min_failed` | AMBER, RED from `fail_red_pct` |
| DETECTION | The same, and most failures are 0x87D1041C: the detection rule, not the install | RED |
| STUCK-PENDING | `min_failed` or more devices pending for over `pending_days` | AMBER |
| NO-ASSIGNMENT | Apps with no assignment | AMBER |
| EMPTY-GROUP | An assignment to a group with no members | AMBER |
| BROAD-REQUIRED | Required for all devices or all users and not in `core_apps` | AMBER |
| CONFLICT | One group told to install and to uninstall the same app | RED |
| SUPERSEDED-STILL-ASSIGNED | A superseded app still required for a group | AMBER |
| DUPLICATE | One app packaged more than once, each required, with no supersedence between them | AMBER |
| OLD-VERSION | `old_devices` or more devices on an older version than the newest assigned package | AMBER |
| STALE-PACKAGE | Required and not changed for over `stale_days` | AMBER |
| NO-OWNER, NO-UNINSTALL | Assigned apps with no owner; assigned Win32 apps with no uninstall command | AMBER |

Red findings are due in six days and amber ones in 24, unless the check says otherwise.

## The score

The share of apps with no finding of their own: assigned to real groups and not to everyone unless they are core, no
install loop, not failing, not stuck, the current version, updated in the last year, with an owner and an uninstall
command. OLD-VERSION is about the devices, not the package, and does not count against the score.
