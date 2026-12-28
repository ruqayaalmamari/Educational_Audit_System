"""توزيع المعلمين على الفاحصين: لكل مادة عدد المعلمين مقابل عدد الفاحصين، والحمل اليومي حسب خطة الزيارات."""

import math
from collections import defaultdict
from statistics import median

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render

# مواد يفحصها الفاحصون أنفسهم، فتُعرض صفًا واحدًا ويُحسب حملها معًا
SHARED_ALL = [("english_core", "english_elective")]  # فاحص اللغة الإنجليزية يفحص المهارات أيضًا
SHARED_PRIVATE = [
    ("social_studies", "history", "geography"),  # المدارس الخاصة: فاحص التاريخ أو الجغرافيا يفحص الدراسات الاجتماعية
    ("biology", "environmental_science"),         # المدارس الخاصة: فاحص الأحياء يفحص العلوم البيئية
]


def examiner_family(spec):
    """مادة الفاحص من خانة المادة/الوظيفة، مع تقبّل الكتابة دون «ال» (رياضة مدرسية، لغة عربية …)."""
    from schools.roster import family_for_subject

    spec = (spec or "").strip()
    if not spec or set(spec) <= set("ـ- "):
        return ""
    fam = family_for_subject(spec)
    if fam:
        return fam
    with_al = " ".join(w if w.startswith("ال") else "ال" + w for w in spec.split())
    return family_for_subject(with_al)


def _level(ratio, ref):
    if ratio is None:
        return "none"
    if ref and ratio > ref * 1.6:
        return "high"
    if ref and ratio > ref * 1.25:
        return "warn"
    return "ok"


def compute_load(team_id, team):
    """صفوف المواد (المعلمون مقابل الفاحصين) لفريق: {"rows", "totals", "unmatched"}."""
    from forms_library.models import PhysicsAudit
    from members.models import MemberAccess, TeamMember
    from schools.models import SchoolVisit, TeacherRoster
    from schools.roster import FAMILY_LABELS, family_for_form, norm_file

    from .visit_plan import WEEKDAYS

    # ---------- الفاحصون ----------
    members = list(TeamMember.objects.filter(team=team_id, role="examiner").order_by("list_order", "name"))
    users = dict(MemberAccess.objects.filter(member__in=members).values_list("member_id", "user_id"))
    emails = dict(MemberAccess.objects.filter(member__in=members).values_list("member_id", "user__email"))
    name_by_user = {users[m.id]: m.name for m in members if m.id in users}
    ex_by_family = defaultdict(list)
    unmatched = []
    for m in members:
        fam = examiner_family(m.specialization)
        m.family = fam
        m.email = emails.get(m.id) or ""
        m.user_id = users.get(m.id)
        if fam:
            ex_by_family[fam].append(m)
        else:
            unmatched.append(m)

    # ---------- الاستمارات: من فحص كل معلم ----------
    forms_by_key = {}
    forms_per_examiner = defaultdict(int)
    for school_id, fn, subject, ex_id in PhysicsAudit.objects.filter(team=team_id).values_list(
            "school_id", "teacher_file_number", "subject", "examiner_id"):
        fam = family_for_form(subject)
        forms_by_key[(school_id, norm_file(fn), fam)] = ex_id
        forms_per_examiner[(ex_id, fam)] += 1

    # ---------- المعلمون ----------
    visits = dict(SchoolVisit.objects.filter(team=team_id).values_list("school_id", "visit_date"))
    teachers = list(TeacherRoster.objects.filter(team=team_id, reserve=False, excluded=False)
                    .exclude(family="").select_related("school").order_by("school__name", "name"))
    by_family = defaultdict(list)
    for t in teachers:
        t.visit_date = visits.get(t.school_id)
        ex_id = forms_by_key.get((t.school_id, norm_file(t.file_number), t.family))
        t.done = ex_id is not None
        t.done_by = name_by_user.get(ex_id, "") if ex_id else ""
        by_family[t.family].append(t)

    # دمج المواد التي يفحصها الفاحصون أنفسهم
    labels = dict(FAMILY_LABELS)
    fam_members = {f: (f,) for f in set(by_family) | set(ex_by_family)}
    groups = SHARED_ALL + (SHARED_PRIVATE if "الخاصة" in team["scope"] else [])
    for grp in groups:
        present = [f for f in grp if f in by_family or f in ex_by_family]
        if len(present) < 2:
            continue
        key = "+".join(present)
        by_family[key] = [t for f in present for t in by_family.pop(f, [])]
        seen, exs = set(), []
        for f in present:
            for m in ex_by_family.pop(f, []):
                if m.id not in seen:
                    seen.add(m.id); exs.append(m)
        ex_by_family[key] = exs
        labels[key] = " + ".join(FAMILY_LABELS.get(f, f) for f in present)
        for f in present:
            fam_members.pop(f, None)
        fam_members[key] = tuple(present)

    # ---------- الصفوف ----------
    rows = []
    for fam in sorted(set(by_family) | set(ex_by_family), key=lambda f: labels.get(f, f)):
        tl = by_family.get(fam, [])
        exs = ex_by_family.get(fam, [])
        parts = fam_members.get(fam, (fam,))
        covered_note = "يفحصها الفاحصون أنفسهم، ويُحسب حملها معًا" if len(parts) > 1 else ""
        n, e = len(tl), len(exs)
        days = defaultdict(list)
        for t in tl:
            days[t.visit_date].append(t)
        day_rows = []
        for d in sorted(days, key=lambda x: (x is None, x)):
            lst = sorted(days[d], key=lambda t: (t.school.name, t.name))
            schools = defaultdict(int)
            for t in lst:
                schools[t.school.name] += 1
            day_rows.append({
                "date": d, "weekday": WEEKDAYS[d.weekday()] if d else "", "teachers": lst, "n": len(lst),
                "per_ex": math.ceil(len(lst) / e) if e else None,
                "schools": sorted(schools.items(), key=lambda kv: -kv[1]),
            })
        dated = [r for r in day_rows if r["date"]]
        avg_day = (n / e / len(dated)) if (e and dated) else 0
        for r in day_rows:
            r["hi"] = bool(r["per_ex"] and avg_day and r["per_ex"] > avg_day * 1.5)
        ex_rows = []
        for m in exs:
            ex_rows.append({"m": m, "forms": sum(forms_per_examiner.get((m.user_id, f), 0) for f in parts),
                            "own": labels.get(m.family, "")})
        rows.append({
            "family": fam,
            "label": labels.get(fam, fam),
            "teachers": n,
            "done": sum(1 for t in tl if t.done),
            "examiners": e,
            "ex_rows": ex_rows,
            "covered_note": covered_note,
            "ratio": round(n / e, 1) if e else None,
            "max_day": max((r["per_ex"] or 0) for r in dated) if dated and e else None,
            "avg_day": round(avg_day, 1) if avg_day else None,
            "max_day_total": max((r["n"] for r in dated), default=0),
            "days": day_rows,
            "n_days": len(dated),
            "undated": sum(r["n"] for r in day_rows if not r["date"]),
        })
    ratios = [r["ratio"] for r in rows if r["ratio"] is not None and r["teachers"]]
    ref = median(ratios) if ratios else 0
    for r in rows:
        r["level"] = "none" if r["teachers"] and not r["examiners"] else ("idle" if not r["teachers"] else _level(r["ratio"], ref))
        r["bar"] = min(100, round((r["ratio"] or 0) / (max(ratios) if ratios else 1) * 100)) if r["ratio"] else 0

    totals = {
        "teachers": len(teachers),
        "examiners": len(members),
        "ratio": round(len(teachers) / len(members), 1) if members else None,
        "ref": round(ref, 1) if ref else None,
        "no_examiner": sum(1 for r in rows if r["level"] == "none"),
        "high": sum(1 for r in rows if r["level"] == "high"),
    }
    return {"rows": rows, "totals": totals, "unmatched": unmatched}


@login_required(login_url="/login/")
def team_load(request, team_id):
    from .views import TEAMS, can_follow_team

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404("الفريق غير موجود")
    if not can_follow_team(request.user, team_id):
        raise PermissionDenied("هذا الكشف لرئيس الفريق والمقرر والمشرف العام")
    data = compute_load(team_id, team)
    return render(request, "dashboard/team_load.html", {
        "team": {"id": team_id, "name": "توزيع المعلمين على الفاحصين – " + team["name"], "scope": team["scope"]},
        "team_id": team_id,
        "team_name": team["name"],
        "id_label": __import__("schools.roster", fromlist=["x"]).id_label(team_id),
        "page_title": "توزيع المعلمين على الفاحصين",
        "rows": data["rows"],
        "totals": data["totals"],
        "unmatched": data["unmatched"],
    })
