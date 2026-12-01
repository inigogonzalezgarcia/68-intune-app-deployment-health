"""Loading: the apps in Intune (apps.csv: type, version, owner, commands, what each supersedes), their assignments
(assignments.csv: group, intent and how many members the group has), each app's install summary (status.csv), the devices
where an install failed or is still pending (failures.csv, with the error code), the versions found on the devices
(inventory.csv, Intune's discovered apps) and the review settings (settings.json). Forgiving column names, into plain
dataclasses. apps.csv is required."""
from __future__ import annotations

import csv
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

APP_ALIASES = {
    "id": ["AppId", "Id"],
    "name": ["App", "DisplayName", "Name"],
    "publisher": ["Publisher"],
    "version": ["Version", "DisplayVersion"],
    "type": ["Type", "AppType", "@odata.type"],
    "created": ["Created", "CreatedDateTime"],
    "updated": ["Updated", "LastModifiedDateTime", "Modified"],
    "owner": ["Owner"],
    "install": ["InstallCommand", "InstallCommandLine"],
    "uninstall": ["UninstallCommand", "UninstallCommandLine"],
    "supersedes": ["Supersedes", "SupersededApps"],
}
ASSIGN_ALIASES = {
    "app": ["AppId", "App"],
    "group": ["Group", "Target", "GroupName"],
    "intent": ["Intent"],
    "members": ["Members", "GroupMembers", "MemberCount"],
}
STATUS_ALIASES = {
    "app": ["AppId", "App"],
    "installed": ["Installed", "InstalledDeviceCount"],
    "failed": ["Failed", "FailedDeviceCount"],
    "pending": ["Pending", "PendingInstallDeviceCount"],
    "not_installed": ["NotInstalled", "NotInstalledDeviceCount"],
    "not_applicable": ["NotApplicable", "NotApplicableDeviceCount"],
}
FAILURE_ALIASES = {
    "app": ["AppId", "App"],
    "device": ["Device", "DeviceName"],
    "user": ["User", "UserPrincipalName"],
    "state": ["State", "InstallState"],
    "error": ["ErrorCode", "Error"],
    "last": ["LastAttempt", "LastSyncDateTime", "LastModifiedDateTime"],
}
INVENTORY_ALIASES = {
    "name": ["App", "DisplayName", "Name"],
    "version": ["Version"],
    "publisher": ["Publisher"],
    "devices": ["Devices", "DeviceCount"],
}
FILES = {"apps.csv": "Apps", "assignments.csv": "Assignments", "status.csv": "Install summaries", "failures.csv": "Failed and pending installs",
         "inventory.csv": "Discovered apps"}
ALL_TARGETS = ("all devices", "all users", "all licensed users", "alldevicesassignmenttarget", "alllicensedusersassignmenttarget")

# install errors Intune reports often enough to name: Windows Installer exit codes and the Intune management extension's
ERRORS = {
    0x87D1041C: "the app was not detected after the install finished: the detection rule does not match what the installer puts on the device",
    1603: "fatal error during installation",
    0x80070643: "fatal error during installation (MSI 1603)",
    1618: "another installation was already in progress",
    0x80070652: "another installation was already in progress (MSI 1618)",
    1602: "the user cancelled the installation",
    0x80070642: "the user cancelled the installation (MSI 1602)",
    0x80072EE7: "the server name could not be resolved while downloading the content",
}
DETECTION = 0x87D1041C


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def parse_dt(v) -> datetime | None:
    s = str(v or "").strip().replace("Z", "")
    if "." in s and "T" in s:
        s = s.split(".")[0]
    s = re.sub(r"[+-]\d\d:\d\d$", "", s) if "T" in s else s
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def error_code(v) -> int | None:
    """'0x87D1041C', '-2016345060', '2278622236', '1603' -> the same unsigned 32-bit number (or None)."""
    s = str(v or "").strip()
    if not s:
        return None
    try:
        n = int(s, 16) if s.lower().startswith("0x") else int(s)
    except ValueError:
        return None
    return n & 0xFFFFFFFF


def error_text(code: int | None) -> str:
    if code is None:
        return "no error code"
    name = f"0x{code:08X}" if code > 0xFFFF else str(code)
    return f"{name}: {ERRORS[code]}" if code in ERRORS else name


def app_type(v) -> str:
    """'#microsoft.graph.win32LobApp', 'Win32', 'winGetApp', 'officeSuiteApp' -> Win32, MSI, Store, Microsoft 365, Web or the text."""
    t = _norm(v).replace("#microsoft.graph.", "").replace(" ", "")
    if "win32" in t:
        return "Win32"
    if "msi" in t or "windowsmobilemsi" in t:
        return "MSI"
    if "winget" in t or "store" in t:
        return "Store"
    if "office" in t or "microsoft365" in t:
        return "Microsoft 365"
    if "web" in t:
        return "Web"
    return v or "Win32"


def intent(v) -> str:
    t = _norm(v).replace(" ", "")
    if t.startswith("required"):
        return "required"
    if t.startswith("uninstall"):
        return "uninstall"
    if t.startswith("exclu"):
        return "excluded"
    return "available"


def version_key(v: str) -> tuple:
    """'131.0.6778.86' -> (131, 0, 6778, 86); text parts sort after numbers."""
    return tuple(int(p) if p.isdigit() else 0 for p in re.split(r"[.\-_ ]", str(v or "")) if p != "") or (0,)


def base_name(name: str) -> str:
    """The app's name without its version, to compare packages and discovered apps: '7-Zip 23.01 (x64)' -> '7-zip'."""
    s = _norm(name)
    s = re.sub(r"\((x64|x86|64-bit|32-bit|64 bit|32 bit)\)", "", s)
    s = re.sub(r"\b(v|version)?\s*\d+(\.\d+)+[a-z0-9.\-]*\b", "", s)
    s = re.sub(r"\s+\d+$", "", s.strip())
    return re.sub(r"\s+", " ", s).strip(" -")


@dataclass
class App:
    id: str
    name: str
    publisher: str = ""
    version: str = ""
    type: str = "Win32"
    created: datetime | None = None
    updated: datetime | None = None
    owner: str = ""
    install: str = ""
    uninstall: str = ""
    supersedes: list = field(default_factory=list)

    @property
    def base(self) -> str:
        return base_name(self.name)


@dataclass
class Assignment:
    app: str
    group: str
    intent: str = "available"
    members: int | None = None

    @property
    def everyone(self) -> bool:
        return _norm(self.group).replace(" ", "") in {t.replace(" ", "") for t in ALL_TARGETS}


@dataclass
class Status:
    installed: int = 0
    failed: int = 0
    pending: int = 0
    not_installed: int = 0
    not_applicable: int = 0

    @property
    def targeted(self) -> int:
        return self.installed + self.failed + self.pending + self.not_installed


@dataclass
class Failure:
    app: str
    device: str
    user: str = ""
    state: str = "failed"               # failed or pending
    error: int | None = None
    last: datetime | None = None


@dataclass
class Found:
    name: str
    version: str
    publisher: str = ""
    devices: int = 0


@dataclass
class Settings:
    organisation: str = "Your organisation"
    review: datetime = field(default_factory=datetime.now)
    fail_pct: float = 10.0              # share of targeted devices where the install failed
    fail_red_pct: float = 25.0
    min_failed: int = 5                 # ...and at least this many devices
    pending_days: int = 7               # pending for longer than this
    stale_days: int = 365               # a required package not updated for longer than this
    old_devices: int = 25               # devices still on an older version than the newest package
    core_apps: list = field(default_factory=list)   # apps allowed to be required for all users or devices
    score_amber: float = 90.0
    score_red: float = 75.0
    previous_score: float | None = None
    owners: dict = field(default_factory=lambda: {"packaging": "Packaging team", "endpoint": "Endpoint engineering", "servicedesk": "Service desk"})


@dataclass
class Data:
    apps: list[App]
    assignments: list[Assignment] = field(default_factory=list)
    status: dict = field(default_factory=dict)        # app id -> Status
    failures: list[Failure] = field(default_factory=list)
    inventory: list[Found] = field(default_factory=list)
    settings: Settings = field(default_factory=Settings)
    sources: dict = field(default_factory=dict)


def _read(path: Path) -> list[dict]:
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else raw.decode("utf-8-sig")
    head = text.splitlines()[0] if text else ""
    delim = "," if head.count(",") >= head.count(";") else ";"
    return list(csv.DictReader(text.splitlines(), delimiter=delim))


def _rows(path: Path, aliases: dict) -> list[dict]:
    rows = _read(path)
    fields = list(rows[0].keys()) if rows else []
    lower = {_norm(f): f for f in fields if f}
    pick = {}
    for k, names in aliases.items():
        for n in names:
            if _norm(n) in lower:
                pick[k] = lower[_norm(n)]
                break
    return [{k: str(r.get(col) or "").strip() for k, col in pick.items()} for r in rows]


def _int(v) -> int:
    s = re.sub(r"[^\d]", "", str(v or ""))
    return int(s) if s else 0


def _settings(path: Path) -> Settings:
    s = Settings()
    if not path.exists():
        return s
    for k, v in json.loads(path.read_text(encoding="utf-8")).items():
        if k == "review":
            s.review = parse_dt(v) or s.review
        elif k == "owners" and isinstance(v, dict):
            s.owners.update(v)
        elif hasattr(s, k):
            setattr(s, k, v)
    return s


def load(folder: Path) -> Data:
    folder = Path(folder)
    if not (folder / "apps.csv").exists():
        raise FileNotFoundError(f"{folder / 'apps.csv'} not found: see docs/data-format.md (export_intune_apps.py writes it)")
    d = Data(apps=[], settings=_settings(folder / "settings.json"))
    by_name = {}
    for r in _rows(folder / "apps.csv", APP_ALIASES):
        if r.get("name"):
            a = App(r.get("id") or r["name"], r["name"], r.get("publisher", ""), r.get("version", ""), app_type(r.get("type")), parse_dt(r.get("created")),
                    parse_dt(r.get("updated")), r.get("owner", ""), r.get("install", ""), r.get("uninstall", ""),
                    [x.strip() for x in re.split(r"[;|]", r.get("supersedes", "")) if x.strip()])
            d.apps.append(a)
            by_name[_norm(a.name)] = a.id
    ids = {a.id for a in d.apps}
    ref = lambda v: v if v in ids else by_name.get(_norm(v), v)          # noqa: E731  (an app by its ID or its name)
    for a in d.apps:
        a.supersedes = [ref(x) for x in a.supersedes]
    f = folder / "assignments.csv"
    if f.exists():
        for r in _rows(f, ASSIGN_ALIASES):
            if r.get("app") and r.get("group"):
                m = r.get("members", "")
                d.assignments.append(Assignment(ref(r["app"]), r["group"], intent(r.get("intent")), _int(m) if m != "" else None))
    f = folder / "status.csv"
    if f.exists():
        for r in _rows(f, STATUS_ALIASES):
            if r.get("app"):
                d.status[ref(r["app"])] = Status(_int(r.get("installed")), _int(r.get("failed")), _int(r.get("pending")), _int(r.get("not_installed")),
                                                 _int(r.get("not_applicable")))
    f = folder / "failures.csv"
    if f.exists():
        for r in _rows(f, FAILURE_ALIASES):
            if r.get("app") and r.get("device"):
                st = "pending" if "pend" in _norm(r.get("state")) else "failed"
                d.failures.append(Failure(ref(r["app"]), r["device"], r.get("user", ""), st, error_code(r.get("error")), parse_dt(r.get("last"))))
    f = folder / "inventory.csv"
    if f.exists():
        for r in _rows(f, INVENTORY_ALIASES):
            if r.get("name"):
                d.inventory.append(Found(r["name"], r.get("version", ""), r.get("publisher", ""), _int(r.get("devices"))))
    d.sources = {"apps.csv": len(d.apps)}
    for name, n in (("assignments.csv", len(d.assignments)), ("status.csv", len(d.status)), ("failures.csv", len(d.failures)),
                    ("inventory.csv", len(d.inventory))):
        if (folder / name).exists():
            d.sources[name] = n
    return d
