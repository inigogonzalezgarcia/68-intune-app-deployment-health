import csv
import hashlib
import json
from pathlib import Path

from appdeploy import simulate
from appdeploy.checks import review
from appdeploy.cli import OUTPUTS, run
from appdeploy.model import app_type, base_name, error_code, error_text, intent, load, version_key

REVIEW = "2026-12-01 09:00:00"
AH = ["AppId", "App", "Publisher", "Version", "Type", "Created", "Updated", "Owner", "InstallCommand", "UninstallCommand", "Supersedes"]
GH = ["AppId", "Group", "Intent", "Members"]
SH = ["AppId", "Installed", "Failed", "Pending", "NotInstalled", "NotApplicable"]
FH = ["AppId", "Device", "User", "State", "ErrorCode", "LastAttempt"]
IH = ["App", "Version", "Publisher", "Devices"]


def app(aid, name=None, version="1.0", typ="Win32", updated="2026-10-01", owner="Workplace", uninstall="msiexec /x {X} /qn", supersedes=""):
    return [aid, name or f"App {aid}", "Pub", version, typ, "2026-09-01", updated, owner, "setup.exe /s", uninstall, supersedes]


def write(folder: Path, apps, assigns=None, status=None, failures=None, inventory=None, settings=None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    files = [("apps.csv", AH, apps)]
    for name, header, rows in (("assignments.csv", GH, assigns), ("status.csv", SH, status), ("failures.csv", FH, failures), ("inventory.csv", IH, inventory)):
        if rows is not None:
            files.append((name, header, rows))
    for name, header, rows in files:
        with (folder / name).open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)
    (folder / "settings.json").write_text(json.dumps({"organisation": "Test", "review": REVIEW, **(settings or {})}), encoding="utf-8")
    return folder


def healthy(n):
    apps = [app(f"a{i}") for i in range(n)]
    assigns = [[f"a{i}", "APP-Team", "required", 40] for i in range(n)]
    status = [[f"a{i}", 40, 0, 0, 0, 0] for i in range(n)]
    return apps, assigns, status


def codes(folder: Path) -> dict:
    return {(f.code, f.subject): f for f in review(load(folder)).findings}


def test_parsing_helpers():
    assert error_code("0x87D1041C") == error_code("-2016345060") == 0x87D1041C and error_code("1603") == 1603 and error_code("") is None
    assert "detection rule" in error_text(0x87D1041C) and error_text(0x12345678) == "0x12345678"
    assert app_type("#microsoft.graph.win32LobApp") == "Win32" and app_type("#microsoft.graph.winGetApp") == "Store" and app_type("officeSuiteApp") == "Microsoft 365"
    assert intent("Required") == "required" and intent("uninstall") == "uninstall" and intent("availableWithoutEnrollment") == "available"
    assert base_name("7-Zip 23.01 (x64)") == "7-zip" and base_name("Google Chrome 131.0.6778.86") == "google chrome"
    assert version_key("131.0.6778.86") > version_key("128.0.6613.120") and version_key("8.6.10") > version_key("8.6.9")


def test_healthy_apps_have_no_findings(tmp_path):
    a, g, s = healthy(3)
    rv = review(load(write(tmp_path, a, g, s, [], [])))
    assert rv.findings == [] and rv.score == 100.0 and rv.status == "GREEN"


def test_failing_and_detection(tmp_path):
    a, g, s = healthy(3)
    s[0] = ["a0", 28, 12, 0, 0, 0]
    s[1] = ["a1", 30, 10, 0, 0, 0]
    s[2] = ["a2", 37, 3, 0, 0, 0]                                      # under min_failed: nothing
    fails = [["a0", f"PC{i}", "", "failed", "1603", "2026-11-30"] for i in range(12)]
    fails += [["a1", f"PC{i}", "", "failed", "-2016345060", "2026-11-30"] for i in range(8)] + [["a1", "PCX", "", "failed", "1618", ""], ["a1", "PCY", "", "failed", "", ""]]
    f = codes(write(tmp_path, a, g, s, fails))
    assert f[("FAILING", "App a0")].severity == "RED" and "12 of 40 devices (30.0 %)" in f[("FAILING", "App a0")].text and "1603" in f[("FAILING", "App a0")].text
    assert f[("DETECTION", "App a1")].severity == "RED" and ("FAILING", "App a1") not in f and ("FAILING", "App a2") not in f


def test_stuck_pending(tmp_path):
    a, g, s = healthy(1)
    fails = [["a0", f"PC{i}", "", "Pending install", "", "2026-11-10"] for i in range(6)] + [["a0", "PCZ", "", "pending", "", "2026-11-30"]]
    t = codes(write(tmp_path, a, g, s, fails))[("STUCK-PENDING", "App a0")].text
    assert t.startswith("6 devices pending") and "since 10 Nov" in t and "PCZ" not in t


def test_assignments(tmp_path):
    a, g, s = healthy(5)
    g[1] = ["a1", "APP-Empty", "required", 0]
    g[2] = ["a2", "All devices", "required", 900]
    g[3] = ["a3", "All users", "required", 900]
    g += [["a4", "APP-Team", "uninstall", 40]]
    a += [app("a5")]
    f = codes(write(tmp_path, a, g, s, settings={"core_apps": ["App a3"]}))
    assert ("EMPTY-GROUP", "App a1") in f and ("BROAD-REQUIRED", "App a2") in f and ("BROAD-REQUIRED", "App a3") not in f
    assert f[("CONFLICT", "App a4")].severity == "RED"
    assert "App a5" in f[("NO-ASSIGNMENT", "Apps assigned to nobody")].text


def test_superseded_still_assigned_and_duplicates(tmp_path):
    apps = [app("new", "Tool 2.0", "2.0", supersedes="old"), app("old", "Tool 1.0", "1.0"), app("w", "Viewer 3.1", "3.1"), app("s", "Viewer", "", typ="winGetApp")]
    g = [["new", "All devices", "required", 50], ["old", "APP-Team", "required", 10], ["w", "APP-A", "required", 5], ["s", "APP-B", "required", 5]]
    f = codes(write(tmp_path, apps, g, settings={"core_apps": ["Tool"]}))
    assert "still required for APP-Team" in f[("SUPERSEDED-STILL-ASSIGNED", "Tool 1.0")].text
    assert ("DUPLICATE", "Viewer 3.1") in f and not any(c == "DUPLICATE" and s.startswith("Tool") for c, s in f)


def test_old_versions_on_the_devices(tmp_path):
    a, g, s = healthy(1)
    a[0] = app("a0", "Browser 131.0.1", "131.0.1")
    inv = [["Browser", "131.0.1", "X", 100], ["Browser", "128.0.5", "X", 30], ["Browser (64-bit)", "126.1", "X", 5], ["Other", "1.0", "X", 400]]
    rv = review(load(write(tmp_path, a, g, s, [], inv)))
    f = {(x.code, x.subject): x for x in rv.findings}
    assert f[("OLD-VERSION", "Browser 131.0.1")].text.startswith("35 devices of 135") and rv.versions[0]["older"] == 35


def test_stale_package_owner_and_uninstall(tmp_path):
    a, g, s = healthy(3)
    a[0] = app("a0", updated="2025-06-01")
    a[1] = app("a1", owner="")
    a[2] = app("a2", uninstall="")
    f = codes(write(tmp_path, a, g, s))
    assert "548 days" in f[("STALE-PACKAGE", "App a0")].text
    assert "App a1" in f[("NO-OWNER", "Owners")].text and "App a2" in f[("NO-UNINSTALL", "Uninstall commands")].text


def test_score_and_status(tmp_path):
    a, g, s = healthy(20)
    a[0] = app("a0", owner="")
    rv = review(load(write(tmp_path, a, g, s)))
    assert rv.score == 95.0 and rv.status == "AMBER"
    g += [["a1", "APP-Team", "uninstall", 40]]
    assert review(load(write(tmp_path / "r", a, g, s))).status == "RED"


def test_other_column_names_semicolons_and_missing_files(tmp_path):
    (tmp_path / "apps.csv").write_text("Id;DisplayName;@odata.type;DisplayVersion\nx1;Tool 1.2;#microsoft.graph.win32LobApp;1.2\n", encoding="utf-8")
    d = load(tmp_path)
    assert d.apps[0].type == "Win32" and d.apps[0].version == "1.2"
    assert [f.code for f in review(d).findings] == ["NO-ASSIGNMENT"]
    (tmp_path / "apps.csv").unlink()
    try:
        load(tmp_path)
        assert False
    except FileNotFoundError as exc:
        assert "apps.csv" in str(exc)


def test_demo_end_to_end(tmp_path):
    sm = run(simulate.write(tmp_path / "data"), tmp_path / "out")
    for name in OUTPUTS:
        assert (tmp_path / "out" / name).exists()
    assert sm["status"] == "RED" and sm["score"] == 34.8 and (sm["apps"], sm["healthy"], sm["assigned"]) == (46, 16, 36)
    assert (sm["red"], sm["amber"], sm["decisions"]) == (3, 18, 7)
    pack = (tmp_path / "out" / "app-pack.md").read_text(encoding="utf-8")
    assert "**DETECTION** · Cisco Secure Client" in pack and "**CONFLICT** · Java 8 Update 401" in pack


def test_demo_is_deterministic(tmp_path):
    a, b = simulate.write(tmp_path / "a"), simulate.write(tmp_path / "b")
    for f in sorted(a.iterdir()):
        assert hashlib.sha256(f.read_bytes()).digest() == hashlib.sha256((b / f.name).read_bytes()).digest(), f.name
