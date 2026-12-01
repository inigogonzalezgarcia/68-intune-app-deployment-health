# Running the Intune app deployment review

## Every month

1. Export the apps, assignments, install summaries, failed and pending installs and discovered apps with
   `scripts/export_intune_apps.py` (read-only).
2. Run `python -m appdeploy review data --out output` and open `output/report.html`.
3. Stop the install loops first (CONFLICT): those devices are changing state every check-in.
4. Take `app-pack.md` to the endpoint review with the packaging team; each decision gets an owner and a date.
5. Keep the score as `previous_score` for next month.

## When an app fails on many devices

Take one failed device and read the logs: `C:\ProgramData\Microsoft\IntuneManagementExtension\Logs\IntuneManagementExtension.log`
(and AppWorkload.log on recent agents) for what Intune ran and what it got back, and the installer's own log (`/l*v`
for an MSI). The usual causes:

- 1603: the installer itself failed (a prerequisite missing, an older version that will not uninstall, a reboot pending);
- 1618: another installation was running; retries usually clear it, but a required app that always collides with
  another needs a dependency or a different schedule;
- 1602: the user cancelled it; install it in the system context or with no interface;
- a download error: proxy, Delivery Optimization or the content not reaching that site.

## When an app is "not detected after install" (0x87D1041C)

The install worked, but the detection rule looks for something the installer does not write: a version that changed,
a path that moved, an MSI product code from the previous build. Install the package on a test device, look at what it
really leaves (folder, file version, registry key, product code) and fix the rule. Then the failed devices report as
installed at their next check-in, without reinstalling.

## When a superseded app is still required

The supersedence upgrades the devices that have the old app, but an assignment to the old app keeps installing it on new
devices, and the new one replaces it again. Remove the old app's assignments; delete the old app once nothing has it.

## When devices stay on an older version

Look at which group they are in: no assignment of the new package, the old one still required for them, or failed
installs. The discovered apps list shows the version, the devices list shows who.

## Tidying the catalogue

Every assigned app has an owner (the team that asked for it) and, for Win32 apps, an uninstall command that has been
tested. Apps assigned to nobody are deleted, keeping only the newest package of each.

## What to keep as evidence

The pack, the CSVs and the exports of the month, stored where the team keeps its service reviews.
