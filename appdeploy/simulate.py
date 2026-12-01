"""The fictional demo: Tailwind Traders, a logistics company with its head office in Madrid, a warehouse in Zaragoza and an
office in Lisbon, reviewing its Intune apps on Tuesday 1 December 2026: 860 Windows devices, 46 apps with their
assignments, each app's install summary, the devices where an install failed or is still pending, and the versions Intune
found on the devices. Every company, name and figure is made up; the problems are placed on purpose. The output is
deterministic: the same files every run."""
from __future__ import annotations

import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

REVIEW = datetime(2026, 12, 1, 9, 0)

SETTINGS = {
    "organisation": "Tailwind Traders",
    "review": REVIEW.strftime("%Y-%m-%d %H:%M:%S"),
    "fail_pct": 10,
    "fail_red_pct": 25,
    "min_failed": 5,
    "pending_days": 7,
    "stale_days": 365,
    "old_devices": 25,
    "core_apps": ["Microsoft 365 Apps", "Company Portal", "Google Chrome", "Cisco Secure Client", "7-Zip", "Adobe Acrobat Reader", "HP Universal Print Driver"],
    "score_amber": 90,
    "score_red": 75,
    "previous_score": 36.2,
    "owners": {"packaging": "Rocío Fuentes (Packaging)", "endpoint": "Andrés Molina (Endpoint engineering)", "servicedesk": "Teresa Lago (Service desk lead)"},
}

GROUPS = {"All devices": 860, "All users": 860, "APP-Finance": 64, "APP-Warehouse-Zaragoza": 210, "APP-Engineering-CAD": 38, "APP-SAPGUI-Finance-Pilot": 0,
          "APP-Visio-Users": 0, "APP-ERP-Clients": 145, "APP-Design": 22, "APP-HR": 30, "APP-PowerBI": 120, "APP-Lisbon-Office": 140, "APP-Developers": 45}
SITES = {"MAD": 510, "ZAZ": 210, "LIS": 140}

W, S, M = "Win32", "Store", "Microsoft 365"
MSI = "msiexec /i {f} /qn /norestart"
UN = "msiexec /x {{{g}}} /qn"
# name, publisher, version, type, updated, owner, uninstall?, supersedes, assignments [(group, intent)], extra
APPS = [
    ("Microsoft 365 Apps for enterprise", "Microsoft", "", M, "2026-10-14", "Workplace", True, [], [("All users", "required")], {}),
    ("Company Portal", "Microsoft", "", S, "2026-03-02", "Workplace", True, [], [("All devices", "required")], {}),
    ("Google Chrome 131.0.6778.86", "Google", "131.0.6778.86", W, "2026-11-18", "Workplace", True, ["Google Chrome 128.0.6613.120"], [("All devices", "required")], {}),
    ("Google Chrome 128.0.6613.120", "Google", "128.0.6613.120", W, "2026-08-27", "Workplace", True, ["Google Chrome 126.0.6478.127"], [("APP-Lisbon-Office", "required")], {}),
    ("Google Chrome 126.0.6478.127", "Google", "126.0.6478.127", W, "2026-06-25", "Workplace", True, [], [], {}),
    ("7-Zip 23.01 (x64)", "Igor Pavlov", "23.01", W, "2026-04-08", "Workplace", True, ["7-Zip 22.01 (x64)"], [("All devices", "required")], {}),
    ("7-Zip 22.01 (x64)", "Igor Pavlov", "22.01", W, "2025-02-11", "Workplace", True, ["7-Zip 19.00 (x64)"], [("All devices", "required")], {}),
    ("7-Zip 19.00 (x64)", "Igor Pavlov", "19.00", W, "2023-09-19", "", True, [], [], {}),
    ("Cisco Secure Client 5.1.6.103", "Cisco", "5.1.6.103", W, "2026-10-28", "Network", True, [], [("All devices", "required")],
     {"fail": 172, "codes": [(0x87D1041C, 150), (1603, 22)]}),
    ("Adobe Acrobat Reader 24.004.20220", "Adobe", "24.004.20220", W, "2026-10-06", "Workplace", True, [], [("All devices", "required")],
     {"fail": 97, "codes": [(0x80070652, 70), (0x80070642, 27)]}),
    ("Zebra label printer driver 1.8.3", "Zebra Technologies", "1.8.3", W, "2026-09-15", "Warehouse IT", True, [], [("APP-Warehouse-Zaragoza", "required")],
     {"fail": 58, "codes": [(1603, 44), (0x80070652, 14)]}),
    ("Power BI Desktop 2.138.1452.0", "Microsoft", "2.138.1452.0", W, "2026-11-04", "Data", True, [], [("APP-PowerBI", "required")], {"pending": 31}),
    ("Power BI Desktop", "Microsoft", "", S, "2025-12-10", "", True, [], [("APP-Finance", "required")], {}),
    ("SAP GUI for Windows 8.0", "SAP", "8.0", W, "2026-09-30", "Finance IT", True, [], [("APP-SAPGUI-Finance-Pilot", "required")], {}),
    ("Microsoft Visio (Plan 2)", "Microsoft", "", M, "2026-05-12", "Workplace", True, [], [("APP-Visio-Users", "available")], {}),
    ("Notepad++ 8.6.9", "Notepad++ Team", "8.6.9", W, "2026-07-21", "", True, ["Notepad++ 8.5.8"], [("All devices", "required")], {}),
    ("Notepad++ 8.5.8", "Notepad++ Team", "8.5.8", W, "2025-10-02", "", True, [], [], {}),
    ("Paint.NET 5.0.13", "dotPDN", "5.0.13", W, "2026-03-17", "", False, [], [("All users", "required")], {}),
    ("Java 8 Update 401", "Oracle", "8.0.4010", W, "2026-02-03", "Finance IT", True, ["Java 8 Update 381"], [("APP-ERP-Clients", "required"), ("APP-ERP-Clients", "uninstall")], {}),
    ("Java 8 Update 381", "Oracle", "8.0.3810", W, "2025-08-19", "Finance IT", True, [], [], {}),
    ("FortiClient VPN 7.0.7", "Fortinet", "7.0.7", W, "2025-05-20", "Network", True, [], [("APP-Lisbon-Office", "required")], {}),
    ("HP Universal Print Driver 7.0.1", "HP", "7.0.1", W, "2024-11-02", "", True, [], [("All devices", "required")], {}),
    ("Citrix Workspace 2409", "Citrix", "24.9.0.133", W, "2026-10-21", "Finance IT", True, ["Citrix Workspace 2309"], [("APP-ERP-Clients", "required")], {}),
    ("Citrix Workspace 2309", "Citrix", "23.9.1.104", W, "2025-11-12", "Finance IT", True, [], [], {}),
    ("AutoCAD LT 2025", "Autodesk", "25.0", W, "2026-06-03", "Engineering", True, [], [("APP-Engineering-CAD", "required")], {}),
    ("eDrawings 2025", "Dassault Systèmes", "33.1", W, "2026-04-29", "Engineering", True, [], [("APP-Engineering-CAD", "required")], {}),
    ("draw.io Desktop 24.7.17", "JGraph", "24.7.17", W, "2026-08-11", "", False, [], [("All users", "available")], {}),
    ("Git for Windows 2.47.0", "The Git Development Community", "2.47.0", W, "2026-10-09", "Development", True, [], [("APP-Developers", "available")], {}),
    ("Visual Studio Code 1.95.3", "Microsoft", "1.95.3", W, "2026-11-13", "Development", True, [], [("APP-Developers", "available")], {}),
    ("Python 3.12.7", "Python Software Foundation", "3.12.7", W, "2026-10-02", "", True, [], [("APP-Developers", "available")], {}),
    ("Postman 11.20", "Postman", "11.20", W, "2026-11-06", "Development", False, [], [("APP-Developers", "available")], {}),
    ("WinSCP 6.3.5", "Martin Prikryl", "6.3.5", W, "2026-09-24", "", True, [], [("APP-Developers", "available")], {}),
    ("PuTTY 0.81", "Simon Tatham", "0.81", W, "2026-04-16", "Network", True, [], [("APP-Developers", "available")], {}),
    ("KeePassXC 2.7.9", "KeePassXC Team", "2.7.9", W, "2026-07-08", "Security", True, [], [("APP-Developers", "available")], {}),
    ("Greenshot 1.2.10", "Greenshot", "1.2.10", W, "2026-02-26", "", False, [], [("All users", "available")], {}),
    ("Zoom Workplace 6.2.6", "Zoom", "6.2.6", W, "2026-11-02", "Workplace", True, ["Zoom 5.17.11"], [("All users", "available")], {}),
    ("Zoom 5.17.11", "Zoom", "5.17.11", W, "2025-03-04", "Workplace", True, [], [], {}),
    ("Mozilla Firefox 115 ESR", "Mozilla", "115.16.1", W, "2025-09-30", "", True, [], [], {}),
    ("VLC media player 3.0.18", "VideoLAN", "3.0.18", W, "2024-12-05", "", True, [], [], {}),
    ("Snagit 2022", "TechSmith", "22.1.4", W, "2025-01-20", "", True, [], [], {}),
    ("Snagit 2024", "TechSmith", "24.2.0", W, "2026-05-07", "", True, [], [("APP-Design", "available")], {}),
    ("Adobe Photoshop 2025", "Adobe", "26.0", W, "2026-10-17", "Design", True, [], [("APP-Design", "required")], {}),
    ("Workday Integration Tool", "Tailwind Traders", "3.4", W, "2026-01-28", "HR IT", True, [], [("APP-HR", "required")], {}),
    ("WMS Handheld Sync 4.2", "Tailwind Traders", "4.2.0", W, "2026-06-30", "Warehouse IT", True, [], [("APP-Warehouse-Zaragoza", "required")], {}),
    ("Microsoft Teams classic", "Microsoft", "1.7.00", W, "2024-06-12", "", True, [], [], {}),
    ("ERP Client 11.2", "Tailwind Traders", "11.2", W, "2026-09-09", "Finance IT", True, [], [("APP-ERP-Clients", "required")], {}),
]
INVENTORY = [
    ("Google Chrome", "131.0.6778.86", "Google", 612), ("Google Chrome", "128.0.6613.120", "Google", 141), ("Google Chrome", "126.0.6478.127", "Google", 21),
    ("7-Zip 23.01 (x64)", "23.01", "Igor Pavlov", 523), ("7-Zip 22.01 (x64)", "22.01", "Igor Pavlov", 309), ("7-Zip 19.00 (x64)", "19.00", "Igor Pavlov", 4),
    ("Cisco Secure Client - AnyConnect VPN", "5.1.6.103", "Cisco", 702), ("Cisco Secure Client - AnyConnect VPN", "5.0.05040", "Cisco", 148),
    ("Adobe Acrobat Reader (64-bit)", "24.004.20220", "Adobe", 731), ("Adobe Acrobat Reader (64-bit)", "23.008.20470", "Adobe", 96),
    ("Java 8 Update 401", "8.0.4010", "Oracle", 118), ("Java 8 Update 381", "8.0.3810", "Oracle", 41),
    ("Notepad++ (64-bit x64)", "8.6.9", "Notepad++ Team", 846), ("Notepad++ (64-bit x64)", "8.5.8", "Notepad++ Team", 9),
    ("Citrix Workspace 2409", "24.9.0.133", "Citrix", 139), ("Citrix Workspace 2309", "23.9.1.104", "Citrix", 4),
    ("Zoom Workplace", "6.2.6", "Zoom", 188), ("Zoom", "5.17.11", "Zoom", 61),
    ("Mozilla Firefox ESR", "115.16.1", "Mozilla", 33), ("VLC media player", "3.0.18", "VideoLAN", 57),
]


def _csv(path: Path, header: list[str], rows: list) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def _t(x: datetime) -> str:
    return x.strftime("%Y-%m-%d %H:%M:%S")


def _guid(rnd: random.Random) -> str:
    h = f"{rnd.getrandbits(128):032X}"
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def write(folder: Path) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(68)
    devices = [f"TT-{site}-{i:04d}" for site, n in SITES.items() for i in range(1, n + 1)]
    ids = {a[0]: f"app-{n:03d}" for n, a in enumerate(APPS, 1)}
    apps, assigns, status, fails = [], [], [], []
    for name, pub, ver, typ, upd, owner, has_un, sup, targets, extra in APPS:
        aid = ids[name]
        created = datetime.strptime(upd, "%Y-%m-%d") - timedelta(days=rnd.randint(0, 40))
        f = name.split(" ")[0].lower().replace("+", "p") + ".msi"
        install = MSI.format(f=f) if typ == W else ""
        uninstall = UN.format(g=_guid(rnd)) if typ == W and has_un else ""
        apps.append([aid, name, pub, ver, {"Win32": "#microsoft.graph.win32LobApp", "Store": "#microsoft.graph.winGetApp",
                                         "Microsoft 365": "#microsoft.graph.officeSuiteApp"}[typ], created.strftime("%Y-%m-%d"), upd, owner, install, uninstall,
                     ";".join(ids[x] for x in sup)])
        for g, intent in targets:
            assigns.append([aid, g, intent, GROUPS[g]])
        if not targets:
            continue
        req = [g for g, i in targets if i == "required"]
        site = {"APP-Warehouse-Zaragoza": "ZAZ", "APP-Lisbon-Office": "LIS"}.get(req[0] if req else "")
        pool = [x for x in devices if not site or f"-{site}-" in x]
        targeted = GROUPS[req[0]] if req else rnd.randint(8, 60)     # available: only the devices that asked for it
        if targeted == 0:
            status.append([aid, 0, 0, 0, 0, 0])
            continue
        failed = extra.get("fail", rnd.choice([0, 0, 1, 1, 2, 3]) if targeted > 20 else 0)
        pending = extra.get("pending", rnd.choice([0, 0, 1, 2]))
        not_inst = rnd.randint(0, 4) if req else 0
        installed = targeted - failed - pending - not_inst
        status.append([aid, installed, failed, pending, not_inst, rnd.randint(0, 6)])
        who = rnd.sample(pool, min(failed + pending, len(pool)))
        codes = []
        for c, n in extra.get("codes", []):
            codes += [c] * n
        while len(codes) < failed:
            codes.append(rnd.choice([1603, 0x80070652, 0x80072EE7]))
        rnd.shuffle(codes)
        for k in range(failed):
            fails.append([aid, who[k], "", "failed", f"0x{codes[k]:08X}" if codes[k] > 0xFFFF else str(codes[k]),
                          _t(REVIEW - timedelta(days=rnd.randint(0, 12), hours=rnd.randint(0, 23)))])
        for k in range(failed, failed + pending):
            age = rnd.randint(9, 26) if "pending" in extra else rnd.randint(0, 2)
            fails.append([aid, who[k], "", "pending", "", _t(REVIEW - timedelta(days=age, hours=rnd.randint(0, 23)))])
    _csv(folder / "apps.csv", ["AppId", "App", "Publisher", "Version", "Type", "Created", "Updated", "Owner", "InstallCommand", "UninstallCommand", "Supersedes"], apps)
    _csv(folder / "assignments.csv", ["AppId", "Group", "Intent", "Members"], assigns)
    _csv(folder / "status.csv", ["AppId", "Installed", "Failed", "Pending", "NotInstalled", "NotApplicable"], status)
    _csv(folder / "failures.csv", ["AppId", "Device", "User", "State", "ErrorCode", "LastAttempt"], sorted(fails, key=lambda r: (r[0], r[1])))
    _csv(folder / "inventory.csv", ["App", "Version", "Publisher", "Devices"], [list(x) for x in INVENTORY])
    (folder / "settings.json").write_text(json.dumps(SETTINGS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return folder
