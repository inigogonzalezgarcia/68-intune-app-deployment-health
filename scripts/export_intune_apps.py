#!/usr/bin/env python3
"""Read-only export from Microsoft Graph for appdeploy: apps.csv (the apps in Intune with their version, owner, commands
and supersedence), assignments.csv (each assignment with its group and how many members the group has), status.csv (each
app's install summary), failures.csv (the devices where an install failed or is pending, with the error code) and
inventory.csv (Intune's discovered apps). GET requests only, standard library only.

    export GRAPH_TOKEN=...      # an access token for Microsoft Graph with the permissions below
    python scripts/export_intune_apps.py --out data

Permissions (application or delegated, read only): DeviceManagementApps.Read.All, DeviceManagementManagedDevices.Read.All
and GroupMember.Read.All. The token is read from the environment and never written anywhere. The install summaries,
device statuses and supersedence come from Graph's beta endpoints, which can change: check the output against your tenant
before relying on it."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GRAPH = "https://graph.microsoft.com"


def get(url: str, token: str, extra: dict | None = None):
    req = urllib.request.Request(url, method="GET", headers={"Authorization": f"Bearer {token}", "Accept": "application/json", **(extra or {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read().decode("utf-8")
    return json.loads(body) if body.strip().startswith(("{", "[")) else body


def get_all(url: str, token: str) -> list:
    out = []
    while url:
        page = get(url, token)
        out += page.get("value", [])
        url = page.get("@odata.nextLink")
    return out


def q(path: str, **params) -> str:
    return GRAPH + path + ("?" + urllib.parse.urlencode(params, safe="$,'()=") if params else "")


def write(path: Path, header: list[str], rows: list) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    print(f"{path}: {len(rows)} rows")


TARGETS = {"#microsoft.graph.allDevicesAssignmentTarget": "All devices", "#microsoft.graph.allLicensedUsersAssignmentTarget": "All users"}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=Path("data"))
    p.add_argument("--no-devices", action="store_true", help="skip the per-device failed and pending installs (slow on big tenants)")
    a = p.parse_args()
    token = os.environ.get("GRAPH_TOKEN")
    if not token:
        print("error: set GRAPH_TOKEN to a Microsoft Graph access token", file=sys.stderr)
        return 2
    a.out.mkdir(parents=True, exist_ok=True)
    groups = {}

    def group(gid: str) -> tuple[str, int | None]:
        if gid not in groups:
            try:
                name = get(q(f"/v1.0/groups/{gid}", **{"$select": "displayName"}), token).get("displayName", gid)
                count = get(q(f"/v1.0/groups/{gid}/transitiveMembers/$count"), token, {"ConsistencyLevel": "eventual"})
                groups[gid] = (name, int(count))
            except (urllib.error.HTTPError, ValueError):
                groups[gid] = (gid, None)
        return groups[gid]

    apps, assigns, status, fails = [], [], [], []
    for m in get_all(q("/beta/deviceAppManagement/mobileApps", **{"$expand": "assignments"}), token):
        typ = m.get("@odata.type", "")
        if not any(t in typ for t in ("win32LobApp", "windowsMobileMSI", "winGetApp", "officeSuiteApp", "windowsWebApp", "windowsUniversalAppX")):
            continue                                    # Windows apps only
        aid = m["id"]
        sup = []
        try:
            for r in get_all(q(f"/beta/deviceAppManagement/mobileApps/{aid}/relationships"), token):
                if r.get("@odata.type", "").endswith("mobileAppSupersedence") and r.get("targetType") == "child":
                    sup.append(r.get("targetId", ""))
        except urllib.error.HTTPError:
            pass
        apps.append([aid, m.get("displayName", ""), m.get("publisher", ""), m.get("displayVersion") or "", typ, (m.get("createdDateTime") or "")[:10],
                     (m.get("lastModifiedDateTime") or "")[:10], m.get("owner") or "", m.get("installCommandLine") or "", m.get("uninstallCommandLine") or "",
                     ";".join(sup)])
        for x in m.get("assignments") or []:
            t = x.get("target") or {}
            name, members = TARGETS.get(t.get("@odata.type", ""), ""), None
            if t.get("groupId"):
                name, members = group(t["groupId"])
            intent = "excluded" if "exclusion" in t.get("@odata.type", "").lower() else x.get("intent", "")
            assigns.append([aid, name, intent, "" if members is None else members])
        try:
            sm = get(q(f"/beta/deviceAppManagement/mobileApps/{aid}/installSummary"), token)
            status.append([aid, sm.get("installedDeviceCount", 0), sm.get("failedDeviceCount", 0), sm.get("pendingInstallDeviceCount", 0),
                           sm.get("notInstalledDeviceCount", 0), sm.get("notApplicableDeviceCount", 0)])
        except urllib.error.HTTPError:
            pass
        if not a.no_devices:
            try:
                flt = "installState eq 'failed' or installState eq 'pendingInstall'"
                for d in get_all(q(f"/beta/deviceAppManagement/mobileApps/{aid}/deviceStatuses", **{"$filter": flt}), token):
                    fails.append([aid, d.get("deviceName", ""), d.get("userPrincipalName", ""), d.get("installState", ""), d.get("errorCode", ""),
                                  (d.get("lastSyncDateTime") or "")[:19]])
            except urllib.error.HTTPError:
                pass
    write(a.out / "apps.csv", ["AppId", "App", "Publisher", "Version", "Type", "Created", "Updated", "Owner", "InstallCommand", "UninstallCommand", "Supersedes"], apps)
    write(a.out / "assignments.csv", ["AppId", "Group", "Intent", "Members"], assigns)
    write(a.out / "status.csv", ["AppId", "Installed", "Failed", "Pending", "NotInstalled", "NotApplicable"], status)
    if not a.no_devices:
        write(a.out / "failures.csv", ["AppId", "Device", "User", "State", "ErrorCode", "LastAttempt"], fails)
    inv = [[x.get("displayName", ""), x.get("version", ""), x.get("publisher", ""), x.get("deviceCount", 0)]
           for x in get_all(q("/v1.0/deviceManagement/detectedApps", **{"$top": "50"}), token) if x.get("platform", "windows") in ("windows", "")]
    write(a.out / "inventory.csv", ["App", "Version", "Publisher", "Devices"], inv)
    print("Add each core app's name (the ones allowed to be required for everyone) to core_apps in settings.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
