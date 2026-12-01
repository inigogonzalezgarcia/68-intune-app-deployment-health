"""The review. First the installs: apps that fail on a share of the devices they target, with the error codes behind it
(a detection rule that does not match is its own finding), and devices that have been pending for days. Then the
assignments: apps assigned to nobody, groups with nobody in them, non-core apps required for everyone, and the same group
told to install and uninstall an app. Then the versions: an old package still required after a newer one superseded it,
the same app packaged twice and both deployed, devices still running an older version than the newest package, and
required packages nobody has updated for a year. Then the hygiene of each package: an owner and an uninstall command.
Each finding has a severity, an owner and a due date; a score; decisions."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from .model import DETECTION, Data, _norm, base_name, error_text, version_key

AREAS = {"installs": "Installs", "assignments": "Assignments", "versions": "Versions", "hygiene": "Package hygiene"}
SEV = {"RED": 0, "AMBER": 1}
APP_CODES = ("FAILING", "DETECTION", "STUCK-PENDING", "NO-ASSIGNMENT", "EMPTY-GROUP", "BROAD-REQUIRED", "CONFLICT", "SUPERSEDED-STILL-ASSIGNED",
             "DUPLICATE", "STALE-PACKAGE", "NO-OWNER", "NO-UNINSTALL")


@dataclass
class Finding:
    code: str
    severity: str
    area: str
    subject: str
    text: str
    owner: str = ""
    due: datetime | None = None
    action: str = ""


@dataclass
class Review:
    findings: list[Finding] = field(default_factory=list)
    apps: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    versions: list[dict] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    score: float = 0.0
    status: str = "GREEN"


def pl(n: int, word: str, plural: str | None = None) -> str:
    return f"{n:g} {word if n == 1 else plural or word + 's'}"


def _list(xs, n: int = 6) -> str:
    xs = list(xs)
    return ", ".join(xs[:n]) + (f" and {len(xs) - n} more" if len(xs) > n else "")


def _pct(a: int, b: int) -> float:
    return round(100 * a / b, 1) if b else 0.0


def review(d: Data) -> Review:
    s, own = d.settings, d.settings.owners
    rv = Review()
    today = s.review.date()
    core = {_norm(x) for x in s.core_apps}

    def add(f: Finding):
        f.due = f.due or datetime.combine(today + timedelta(days=6 if f.severity == "RED" else 24), time(17, 0))
        rv.findings.append(f)

    apps = {a.id: a for a in d.apps}
    assigned = defaultdict(list)
    for x in d.assignments:
        assigned[x.app].append(x)
    superseded_by = defaultdict(list)
    for a in d.apps:
        for old in a.supersedes:
            superseded_by[old].append(a.id)
    fails = defaultdict(list)
    for f in d.failures:
        fails[f.app].append(f)
    bad = defaultdict(set)

    # --- installs
    all_errors = Counter()
    for a in d.apps:
        st = d.status.get(a.id)
        fs = [f for f in fails.get(a.id, []) if f.state == "failed"]
        codes = Counter(f.error for f in fs)
        all_errors.update({(c, a.id): n for c, n in codes.items()})
        failed = st.failed if st else len(fs)
        targeted = st.targeted if st else 0
        pct = _pct(failed, targeted)
        if targeted and failed >= s.min_failed and pct >= s.fail_pct:
            top, n = codes.most_common(1)[0] if codes else (None, 0)
            if top == DETECTION and n >= len(fs) / 2:
                bad[a.id].add("DETECTION")
                add(Finding("DETECTION", "RED", "installs", a.name,
                            f"Failed on {failed} of {targeted} devices ({pct} %), {n} of them with {error_text(top)}. The install probably worked; Intune cannot see it",
                            own["packaging"], None, "Install it on a test device and fix the detection rule to what the installer really writes (path, version, product code)"))
            else:
                bad[a.id].add("FAILING")
                spread = "; ".join(f"{error_text(c)} on {m}" for c, m in codes.most_common(3))
                add(Finding("FAILING", "RED" if pct >= s.fail_red_pct else "AMBER", "installs", a.name,
                            f"Failed on {failed} of {targeted} devices ({pct} %)" + (f": {spread}" if spread else ""),
                            own["packaging"], None, "Reproduce it on one of the failed devices with the install log, fix the package or its requirements, and redeploy"))
        pend = [f for f in fails.get(a.id, []) if f.state == "pending" and f.last and (s.review - f.last).days > s.pending_days]
        if len(pend) >= s.min_failed:
            bad[a.id].add("STUCK-PENDING")
            oldest = min(f.last for f in pend)
            add(Finding("STUCK-PENDING", "AMBER", "installs", a.name,
                        f"{pl(len(pend), 'device')} pending for more than {s.pending_days} days, the oldest since {oldest:%d %b}: " + _list(sorted(f.device for f in pend), 6),
                        own["servicedesk"], None, "Check that they are online and syncing; if they are, look at the IME log for the content download or a reboot it waits for"))
    for (c, aid), n in sorted(all_errors.items(), key=lambda kv: -kv[1]):
        rv.errors.append({"error": error_text(c), "app": apps[aid].name, "devices": n})

    # --- assignments
    unassigned = [a for a in d.apps if not assigned.get(a.id)]
    for a in unassigned:
        bad[a.id].add("NO-ASSIGNMENT")
    if unassigned:
        old = [a for a in unassigned if superseded_by.get(a.id)]
        add(Finding("NO-ASSIGNMENT", "AMBER", "assignments", "Apps assigned to nobody",
                    f"{pl(len(unassigned), 'app')} with no assignment" + (f", {len(old)} of them already superseded" if old else "") + ": "
                    + _list(sorted(a.name for a in unassigned), 8),
                    own["packaging"], None, "Delete the old ones (keep the newest package of each app) and assign or delete the rest"))
    for a in d.apps:
        xs = assigned.get(a.id, [])
        empty = [x for x in xs if x.members == 0 and x.intent != "excluded"]
        if empty:
            bad[a.id].add("EMPTY-GROUP")
            add(Finding("EMPTY-GROUP", "AMBER", "assignments", a.name,
                        f"Assigned ({_list(sorted({x.intent for x in empty}))}) to {_list(sorted(x.group for x in empty))}, with nobody in "
                        + ("it" if len(empty) == 1 else "them"),
                        own["packaging"], None, "Fill the group, point the assignment at the right group, or remove it"))
        broad = [x for x in xs if x.intent == "required" and x.everyone]
        if broad and not any(_norm(a.name).startswith(c) or a.base == c for c in core):
            bad[a.id].add("BROAD-REQUIRED")
            add(Finding("BROAD-REQUIRED", "AMBER", "assignments", a.name,
                        f"Required for {_list(sorted({x.group for x in broad}))}, but it is not on the list of core apps: every device installs it whether it is needed or not",
                        own["endpoint"], None, "Make it available in the Company Portal, or required only for the groups that need it"))
        groups = defaultdict(set)
        for x in xs:
            groups[_norm(x.group)].add(x.intent)
        clash = [g for g, i in groups.items() if "required" in i and "uninstall" in i]
        if clash:
            bad[a.id].add("CONFLICT")
            add(Finding("CONFLICT", "RED", "assignments", a.name,
                        f"The same group is told to install and to uninstall it: {_list(x.group for x in xs if _norm(x.group) in clash and x.intent == 'required')}; "
                        "devices go back and forth, or Intune reports a conflict and does neither",
                        own["packaging"], None, "Keep one intent per group; remove the old uninstall assignment once the clean-up is done"))

    # --- versions
    for old_id, new_ids in sorted(superseded_by.items()):
        old = apps.get(old_id)
        if not old:
            continue
        req = [x for x in assigned.get(old_id, []) if x.intent == "required"]
        if req:
            bad[old_id].add("SUPERSEDED-STILL-ASSIGNED")
            add(Finding("SUPERSEDED-STILL-ASSIGNED", "AMBER", "versions", old.name,
                        f"Superseded by {_list(apps[n].name for n in new_ids if n in apps)}, but still required for {_list(sorted(x.group for x in req))}: "
                        "the old version keeps installing on new devices and the new one replaces it again",
                        own["packaging"], None, "Remove the old app's assignments (the supersedence upgrades the devices that have it) and delete it later"))
    by_base = defaultdict(list)
    for a in d.apps:
        by_base[a.base].append(a)
    for base, xs in sorted(by_base.items()):
        live = [a for a in xs if any(x.intent == "required" for x in assigned.get(a.id, []))]
        linked = {a.id for a in xs for o in a.supersedes} | {o for a in xs for o in a.supersedes}
        twins = [a for a in live if a.id not in linked]
        if len(twins) > 1:
            for a in twins:
                bad[a.id].add("DUPLICATE")
            add(Finding("DUPLICATE", "AMBER", "versions", twins[0].name,
                        f"The same app is packaged {len(twins)} times and each is required for someone, with no supersedence between them: "
                        + _list(f"{a.name} ({a.type}, {a.version or 'no version'})" for a in twins),
                        own["packaging"], None, "Keep one package, make it supersede the others and move their assignments to it"))
    newest = {}
    for base, xs in by_base.items():
        live = [a for a in xs if assigned.get(a.id)]
        if live:
            newest[base] = max(live, key=lambda a: version_key(a.version))
    found = defaultdict(list)
    for f in d.inventory:
        found[base_name(f.name)].append(f)
    for base, top in sorted(newest.items()):
        fs = found.get(base, [])
        if not fs or not top.version:
            continue
        older = [f for f in fs if version_key(f.version) < version_key(top.version)]
        n_old = sum(f.devices for f in older)
        total = sum(f.devices for f in fs)
        rv.versions.append({"app": top.name, "packaged": top.version, "devices": total, "older": n_old,
                            "versions": "; ".join(f"{f.version} on {f.devices}" for f in sorted(fs, key=lambda f: version_key(f.version), reverse=True))})
        if n_old >= s.old_devices:
            add(Finding("OLD-VERSION", "AMBER", "versions", top.name,
                        f"{pl(n_old, 'device')} of {total} still run an older version than the newest package ({top.version}): "
                        + _list((f"{f.version} on {f.devices}" for f in sorted(older, key=lambda f: -f.devices)), 4),
                        own["endpoint"], None, "Find why they did not upgrade: no assignment for them, the old package still required, or installs that failed"))
    rv.versions.sort(key=lambda x: (-x["older"], x["app"]))
    for a in d.apps:
        req = any(x.intent == "required" for x in assigned.get(a.id, []))
        when = a.updated or a.created
        if req and when and (s.review - when).days > s.stale_days and not superseded_by.get(a.id):
            bad[a.id].add("STALE-PACKAGE")
            add(Finding("STALE-PACKAGE", "AMBER", "versions", a.name,
                        f"Required, and the package has not changed since {when:%d %b %Y} ({(s.review - when).days} days): check that the version it installs is still supported",
                        own["packaging"], None, "Package the current version with a supersedence, or write down why this one stays"))

    # --- hygiene
    no_owner = [a for a in d.apps if assigned.get(a.id) and not a.owner.strip()]
    for a in no_owner:
        bad[a.id].add("NO-OWNER")
    if no_owner:
        add(Finding("NO-OWNER", "AMBER", "hygiene", "Owners",
                    f"{pl(len(no_owner), 'assigned app')} with no owner, so nobody is asked when it breaks or needs an update: " + _list(sorted(a.name for a in no_owner), 8),
                    own["packaging"], None, "Fill the Owner field of each app with the team that requested it"))
    no_un = [a for a in d.apps if a.type == "Win32" and assigned.get(a.id) and not a.uninstall.strip()]
    for a in no_un:
        bad[a.id].add("NO-UNINSTALL")
    if no_un:
        add(Finding("NO-UNINSTALL", "AMBER", "hygiene", "Uninstall commands",
                    f"{pl(len(no_un), 'Win32 app')} with no uninstall command, so an uninstall assignment or a supersedence that uninstalls cannot remove them: "
                    + _list(sorted(a.name for a in no_un), 8),
                    own["packaging"], None, "Add the uninstall command (msiexec /x {product code} /qn or the vendor's silent uninstall) and test it"))

    # --- every app, score and decisions
    for a in d.apps:
        st = d.status.get(a.id)
        xs = assigned.get(a.id, [])
        rv.apps.append({"app": a.name, "type": a.type, "version": a.version, "publisher": a.publisher, "owner": a.owner,
                        "assignments": "; ".join(f"{x.intent} → {x.group}" + (f" ({x.members})" if x.members is not None else "") for x in xs),
                        "installed": st.installed if st else "", "failed": st.failed if st else "", "pending": st.pending if st else "",
                        "fail_pct": _pct(st.failed, st.targeted) if st else "", "updated": f"{(a.updated or a.created):%Y-%m-%d}" if (a.updated or a.created) else "",
                        "superseded_by": ", ".join(apps[n].name for n in superseded_by.get(a.id, []) if n in apps),
                        "findings": " ".join(c for c in APP_CODES if c in bad[a.id])})
    rv.apps.sort(key=lambda x: (not x["findings"], x["app"].lower()))
    healthy = [a for a in d.apps if not bad[a.id]]
    rv.score = round(100 * len(healthy) / len(d.apps), 1) if d.apps else 100.0

    def dec(t, detail, owner, due):
        rv.decisions.append({"decision": t, "detail": detail, "owner": owner, "due": due})

    def subj(codes):
        return _list(dict.fromkeys(f.subject for f in rv.findings if f.code in codes))
    soon = datetime.combine(today + timedelta(days=6), time(17, 0))
    if any(f.code in ("CONFLICT",) for f in rv.findings):
        dec("Stop the apps that install and uninstall in a loop", subj(("CONFLICT",)), own["packaging"], datetime.combine(today + timedelta(days=1), time(17, 0)))
    if any(f.code in ("FAILING", "DETECTION") for f in rv.findings):
        dec("Fix the packages that fail", subj(("DETECTION", "FAILING")), own["packaging"], soon)
    if any(f.code in ("SUPERSEDED-STILL-ASSIGNED", "DUPLICATE", "OLD-VERSION") for f in rv.findings):
        dec("Leave one current version of each app", "; ".join(x for x in (
            f"old packages still required: {subj(('SUPERSEDED-STILL-ASSIGNED',))}" if any(f.code == "SUPERSEDED-STILL-ASSIGNED" for f in rv.findings) else "",
            f"packaged twice: {subj(('DUPLICATE',))}" if any(f.code == "DUPLICATE" for f in rv.findings) else "",
            f"devices on older versions: {subj(('OLD-VERSION',))}" if any(f.code == "OLD-VERSION" for f in rv.findings) else "") if x),
            own["packaging"], soon + timedelta(days=7))
    if any(f.code in ("BROAD-REQUIRED", "EMPTY-GROUP") for f in rv.findings):
        dec("Point the assignments at the right people", subj(("BROAD-REQUIRED", "EMPTY-GROUP")), own["endpoint"], soon + timedelta(days=7))
    if any(f.code == "STUCK-PENDING" for f in rv.findings):
        dec("Unblock the devices stuck in pending", subj(("STUCK-PENDING",)), own["servicedesk"], soon + timedelta(days=7))
    if any(f.code in ("STALE-PACKAGE",) for f in rv.findings):
        dec("Update or justify the packages nobody has touched in a year", subj(("STALE-PACKAGE",)), own["packaging"], soon + timedelta(days=18))
    if any(f.code in ("NO-ASSIGNMENT", "NO-OWNER", "NO-UNINSTALL") for f in rv.findings):
        dec("Tidy the catalogue: unassigned apps, owners and uninstall commands",
            "; ".join(f.text.split(":")[0] for f in rv.findings if f.code in ("NO-ASSIGNMENT", "NO-OWNER", "NO-UNINSTALL")), own["packaging"], soon + timedelta(days=18))

    red = any(f.severity == "RED" for f in rv.findings)
    amber = any(f.severity == "AMBER" for f in rv.findings)
    rv.status = "RED" if red or rv.score < s.score_red else "AMBER" if amber or rv.score < s.score_amber else "GREEN"
    rv.findings.sort(key=lambda f: (SEV[f.severity], list(AREAS).index(f.area), f.code, f.subject))
    return rv


def summary(d: Data, rv: Review) -> dict:
    st = list(d.status.values())
    return {"status": rv.status, "score": rv.score, "previous": d.settings.previous_score, "apps": len(d.apps),
            "healthy": sum(1 for x in rv.apps if not x["findings"]), "assigned": len({x.app for x in d.assignments}),
            "installs": sum(x.installed for x in st), "failed": sum(x.failed for x in st), "pending": sum(x.pending for x in st),
            "red": sum(1 for f in rv.findings if f.severity == "RED"), "amber": sum(1 for f in rv.findings if f.severity == "AMBER"),
            "decisions": len(rv.decisions)}
