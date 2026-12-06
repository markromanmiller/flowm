"""The Canvas library: Canvas LMS as a LookupService, read only (GET; it never writes to Canvas).

What it can look up is said in Trunky (VOCAB_ROWS): look-up slots on Course, Assignment and CanvasGroup, each with the
Canvas path it calls (theCanvasPath of the slot statement's handle). A look-up stores what Canvas returned as ordinary
statements in the project's set: each object is an item (found again by its Canvas id: theCanvasUserID for people,
theCanvasID for the rest), its plain fields are attributes (minted once per Canvas field name, in canvas.csv), and the
ids that name other objects are direct relations (a submission's theSubmitter and theAssignment). Ids it can't follow
stay as values, on attributes tagged UnlinkedReference: the relations FlowM doesn't have yet.

Asking again fast-forwards: a changed value is written anew with an aReplacement of the old statement; a slot value
Canvas no longer returns (a student who dropped) gets theRemovalTime. Canvas's student data needs a project protected
as FERPAData (theRequiredProtection, checked in flowm/lookup.py).

The token is CANVAS_API_TOKEN in ~/canvas/.env (or CANVAS_ENV, or the environment); it never leaves the server.
"""
import datetime as dt, json, os, re, time, urllib.error, urllib.request, uuid
from pathlib import Path

from . import store, trunky_sets
from .lookup import FERPA, LOOKUP_SERVICE as THE_LOOKUP_SERVICE, LOOKUP_SERVICE_C, LOOKUP_SLOT, REQUIRED_PROTECTION, UNLINKED

CANVAS = "2cc0fa74-2a81-4e6a-8046-947d723c2ba9"        # Canvas LMS (a LookupService)
CANVAS_PATH = "a9dab664-fbaa-47fa-b42e-f641c9e39ccc"   # theCanvasPath (of a slot statement's handle)
CANVAS_ID = "587577c2-b9af-4fd1-b4f0-9789f9864709"     # theCanvasID
CANVAS_FIELD = "d84a1b93-5907-4400-a7ea-67d3c7dae299"  # theCanvasField (of an attribute: the JSON field it holds)
CANVAS_FIELD_C = "7221f04c-70c2-4856-9973-89c375701520"  # CanvasField (component of those attributes)
BASE_URL = "b7437fd8-0e9d-435d-876d-9882b8411e8a"      # theCanvasBaseURL (of Canvas LMS)
SUBMISSION = "04957970-fa3d-4a80-ae9a-cf99cfdbbb27"     # CanvasSubmission
ENROLLMENT = "19656b66-267b-4bbc-ae73-47e40a2cf809"     # CanvasEnrollment
GROUP = "ff7a3225-9370-43ff-99ff-597a11a5d674"          # CanvasGroup
A_STUDENT = "8f3776d4-fa66-41ad-a5e9-f7a44358bb8d"
AN_ASSIGNMENT = "3df8824a-ca51-4dac-8404-1993433f51f5"
A_SUBMISSION = "b3b1b24f-73dc-45da-80a9-285b8ef57901"
AN_ENROLLMENT = "5d3de5f0-79e9-48bf-abcc-c363578bba34"
A_GROUP = "178149e9-428e-4179-ac1b-e97399b3bc8d"
GRADER = "ecbfe956-a3b2-475b-ad13-d0f24024b61a"         # theGrader
ENROLLED = "7e116418-e818-4ab5-8653-46c391c939c0"       # theEnrolledPerson
# Trunky's own terms, reused with their ids (copied into FlowM's vocabulary; two with widened intentions)
PERSON = "d6408b4d-94af-4ad8-8707-711e2614df79"
COURSE = "f0fbd02d-c146-4848-b8d4-3a5191dd9787"
ASSIGNMENT = "23fc7035-0412-4e29-a469-ea58338290e2"
THE_COURSE = "e3223ddb-464a-4c5b-9c76-8036f8da2a3c"
SUBMITTER = "8f71814c-edc6-405c-8f10-5e45eff02573"
THE_ASSIGNMENT = "9955916a-e9c5-42d5-901d-24a5b4f67b5f"
CANVAS_USER_ID = "b22e3bec-8a6a-483d-bb9e-10b7ddc0414e"
A_MEMBER = "d512b1b7-079f-4447-a5a0-0a761ca3427d"

LOOKUP_SERVICE = CANVAS          # flowm/lookup.py finds this library by it

VOCAB_NEW = [   # (id, name, intention): flowm/vocab.py writes them
    (CANVAS, "Canvas LMS", "The Canvas learning management system's REST API (an instructor's token), read only: a "
     "LookupService for courses, their students, assignments, submissions, enrollments (grades) and groups."),
    (CANVAS_PATH, "theCanvasPath", "Points from an aLookupSlot statement's handle to the Canvas API path that fetches that "
     "slot's values, with {id} for the item's Canvas id and {course} for its course's."),
    (CANVAS_ID, "theCanvasID", "The numeric id Canvas gives this course, assignment, submission, enrollment or group."),
    (CANVAS_FIELD, "theCanvasField", "Points from an attribute to the name of the Canvas JSON field whose values it holds "
     "(a nested field as parent.child)."),
    (CANVAS_FIELD_C, "CanvasField", "Tags an attribute made to hold one field of the objects Canvas returns."),
    (BASE_URL, "theCanvasBaseURL", "The address of a Canvas instance's API, e.g. https://iit.instructure.com."),
    (SUBMISSION, "CanvasSubmission", "One submitter's submission to one Canvas assignment, with its score and grade: "
     "theSubmitter, theAssignment, theGrader."),
    (ENROLLMENT, "CanvasEnrollment", "One person's enrollment in a Canvas course, with their current and final grades "
     "(theEnrolledPerson, theCourse)."),
    (GROUP, "CanvasGroup", "A group of students in a Canvas course; its people are its aMember values."),
    (A_STUDENT, "aStudent", "A person enrolled as a student in this course."),
    (AN_ASSIGNMENT, "anAssignment", "An assignment of this course."),
    (A_SUBMISSION, "aSubmission", "A submission to this assignment, or to any assignment of this course."),
    (AN_ENROLLMENT, "anEnrollment", "A student enrollment in this course (where its grades are)."),
    (A_GROUP, "aGroup", "A group of students in this course."),
    (GRADER, "theGrader", "The person who graded this submission."),
    (ENROLLED, "theEnrolledPerson", "The person this enrollment enrolls."),
]
COPIED = [   # Trunky's terms reused here: (id, name, intention as Trunky has it)
    (PERSON, "Person", "A human being that other records refer to by name."),
    (COURSE, "Course", "A course a student is enrolled in or an instructor teaches; Assignments belong to a Course."),
    (ASSIGNMENT, "Assignment", "A piece of coursework that can be turned in, with its own deadline. Its full shape (course, "
     "due date, etc.) is deliberately left undefined for now."),
    (THE_COURSE, "theCourse", "Which Course an Assignment belongs to."),
    (SUBMITTER, "theSubmitter", "Points from an HW0aSubmission entity to the IITStudent-tagged Person entity who submitted it."),
    (THE_ASSIGNMENT, "theAssignment", "The assignment this late exception request concerns."),
    (CANVAS_USER_ID, "theCanvasUserID", "The numeric Canvas user id (user.id) for this person, used to look up "
     "enrollments/submissions via the Canvas API."),
    (A_MEMBER, "aMember", "This person or agent belongs to this group."),
]
INTENTIONS = [   # widened (flowm/vocab.py writes the new intention and an aReplacement of the old one)
    (SUBMITTER, "Points from a submission (an HW0aSubmission, a CanvasSubmission) to who turned it in: a Person, or a group "
     "when the assignment is turned in by groups."),
    (THE_ASSIGNMENT, "The assignment this item concerns: a submission's assignment, or the one a late exception request is "
     "about."),
    (THE_COURSE, "Which Course this item belongs to: an Assignment's, an enrollment's."),
]

SLOTS = {   # slot statement handle: (component, attribute, Canvas path, kind of object it yields)
    "16d280f6-9731-4470-a46e-94580e3f6357": (COURSE, A_STUDENT, "/courses/{id}/users?enrollment_type[]=student", "user"),
    "179414dd-7d64-4c47-b859-2f3841ae7799": (COURSE, AN_ASSIGNMENT, "/courses/{id}/assignments", "assignment"),
    "c2207482-af04-4878-8bab-06c016223d6d": (COURSE, A_SUBMISSION,
                                             "/courses/{id}/students/submissions?student_ids[]=all&include[]=group", "submission"),
    "6bfe6550-713b-486b-9742-4027db960c97": (COURSE, AN_ENROLLMENT, "/courses/{id}/enrollments?type[]=StudentEnrollment", "enrollment"),
    "099f9ed8-3277-4e78-99d4-55a0f72e8555": (COURSE, A_GROUP, "/courses/{id}/groups", "group"),
    "09cb2d24-cd78-4cf7-89ae-4bb4a6158f89": (GROUP, A_MEMBER, "/groups/{id}/users", "user"),
}
SLOT_ASSIGNMENT_SUBS = "3f54c7bb-88af-4a9d-924d-f419617f90a7"   # (an assignment's own submissions)
SLOTS[SLOT_ASSIGNMENT_SUBS] = (ASSIGNMENT, A_SUBMISSION, "/courses/{course}/assignments/{id}/submissions?include[]=group", "submission")

VOCAB_ROWS = [(store.COMPONENT, CANVAS, LOOKUP_SERVICE_C, "uuid"),
              (REQUIRED_PROTECTION, CANVAS, FERPA, "uuid"),
              (BASE_URL, CANVAS, "https://iit.instructure.com", "str")]
for h, (c, a, path, _) in SLOTS.items():
    VOCAB_ROWS += [(h, LOOKUP_SLOT, c, a, "uuid"), (THE_LOOKUP_SERVICE, h, CANVAS, "uuid"), (CANVAS_PATH, h, path, "str")]

KINDS = {   # kind: (component, the attribute its Canvas id goes in, {field: (attribute, kind)}: its relations)
    "user": (PERSON, CANVAS_USER_ID, {}),
    "course": (COURSE, CANVAS_ID, {}),
    "assignment": (ASSIGNMENT, CANVAS_ID, {"course_id": (THE_COURSE, "course")}),
    "submission": (SUBMISSION, CANVAS_ID, {"user_id": (SUBMITTER, "user"), "assignment_id": (THE_ASSIGNMENT, "assignment"),
                                          "grader_id": (GRADER, "user")}),
    "enrollment": (ENROLLMENT, CANVAS_ID, {"user_id": (ENROLLED, "user"), "course_id": (THE_COURSE, "course")}),
    "group": (GROUP, CANVAS_ID, {"course_id": (THE_COURSE, "course")}),
}
EMBEDDED = {"user": "user", "group": "group"}    # nested objects that are things of their own (an enrollment's user)
FIELD_SET = "canvas.csv"         # the attributes minted for Canvas fields (no student data)
MAX_REQUESTS, PAUSE, PER_PAGE, LOW_BUDGET = 40, 0.25, 100, 150   # per look-up; Canvas's own: 100 a page, a refilling budget


def _token():
    p = Path(os.path.expanduser(os.environ.get("CANVAS_ENV", "~/canvas/.env")))
    if p.exists():
        for line in p.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "CANVAS_API_TOKEN":
                return v.strip().strip('"').strip("'")
    return os.environ.get("CANVAS_API_TOKEN", "")


def _get_all(base, path, token, budget):
    """Every page of a GET (Link: rel="next"), within the request budget. Returns (objects, stopped reason or None)."""
    url = base.rstrip("/") + "/api/v1" + path + ("&" if "?" in path else "?") + f"per_page={PER_PAGE}"
    out = []
    while url:
        if budget["left"] <= 0:
            return out, f"stopped after {MAX_REQUESTS} requests"
        budget["left"] -= 1
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read() or b"[]")
                link, left = r.headers.get("Link", ""), r.headers.get("X-Rate-Limit-Remaining")
        except urllib.error.HTTPError as e:
            return out, f"Canvas said {e.code} for {path.split('?')[0]}"
        budget["requests"] += 1
        out += data if isinstance(data, list) else [data]
        m = re.search(r'<([^>]+)>;\s*rel="next"', link)
        url = m.group(1) if m else None
        if left and float(left) < LOW_BUDGET:
            return out, "stopped: Canvas's rate budget is low; try again in a minute"
        if url:
            time.sleep(PAUSE)
    return out, None


class _Writer:
    """Finds items by Canvas id and writes what changed, fast-forwarding older statements."""

    def __init__(self, project, rows):
        self.set = store.project(project)["set"]
        self.now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        self.cur = {}                                         # (entity, attribute) -> [(handle, value)]
        comps = {}
        for r in rows:
            self.cur.setdefault((r["entity"], r["attribute"]), []).append((r["handle"], r["value"]))
            if r["attribute"] == store.COMPONENT:
                comps.setdefault(r["entity"], set()).add(r["value"])
        self.by_id = {}                                       # (component, canvas id) -> item
        for k, (comp, ida, _) in KINDS.items():
            for r in rows:
                if r["attribute"] == ida and comp in comps.get(r["entity"], ()):
                    self.by_id[(comp, r["value"])] = r["entity"]
        self.fields = {r["value"]: r["entity"] for r in rows if r["attribute"] == CANVAS_FIELD}
        from . import rewrite                                # a value a rule rewrote to an item is the same value
        self.rewritten = {}                                   # attribute -> the target attributes that name its items
        for r in rewrite.rules(rows):
            self.rewritten.setdefault(r["sa"], set()).add(r["ta"])
        self.out, self.new_fields, self.unlinked = [], [], {}
        self.trunky_people = None
        self.n = {"items": 0, "new": 0, "changed": 0, "removed": 0}

    def _person_elsewhere(self, cid):
        """A Person already in a readable Trunky directory with this Canvas user id (the same person, the same item)."""
        if self.trunky_people is None:
            self.trunky_people = {}
            for d in trunky_sets.readable_dirs()[1:]:
                for r in trunky_sets._read(d)["rows"]:
                    if r["attribute"] == CANVAS_USER_ID:
                        self.trunky_people.setdefault(r["value"], r["entity"])
        return self.trunky_people.get(cid)

    def item(self, kind, cid):
        comp, ida, _ = KINDS[kind]
        cid = str(cid)
        i = self.by_id.get((comp, cid))
        if not i:
            i = (kind == "user" and self._person_elsewhere(cid)) or str(uuid.uuid4())
            self.by_id[(comp, cid)] = i
            if comp not in [v for _, v in self.cur.get((i, store.COMPONENT), [])]:
                self.put(i, store.COMPONENT, comp, "uuid")
            self.put(i, ida, cid, "str")
            self.n["new"] += 1
        return i

    def put(self, e, a, v, t="str"):
        """One value of a singular attribute: write it if new, fast-forward it if changed."""
        old = self.cur.get((e, a), [])
        if any(x == v for _, x in old):
            return
        if t == "str" and a in self.rewritten and any(any(y == v for ta in self.rewritten[a] for _, y in self.cur.get((x, ta), [])) for _, x in old):
            return                                            # rewritten by a rule to the item whose id this is
        h = str(uuid.uuid4())
        self.out.append((h, a, e, v, t))
        if old and a != store.COMPONENT:
            self.out.append((store.REPLACEMENT, old[-1][0], h, "uuid")); self.n["changed"] += 1
        self.cur[(e, a)] = [(h, v)]

    def field(self, name):
        if name not in self.fields:
            f = self.fields[name] = str(uuid.uuid4())
            self.new_fields += [(store.COMPONENT, f, CANVAS_FIELD_C, "uuid"), (store.NAME, f, name, "str"), (CANVAS_FIELD, f, name, "str")]
        return self.fields[name]

    def obj(self, kind, o):
        """One Canvas object as an item: its fields, its relations, its embedded objects. Returns the item."""
        comp, ida, rel = KINDS[kind]
        i = self.item(kind, o["id"])
        self.n["items"] += 1
        flat = {}
        for k, v in o.items():
            if k == "id" or v is None or v == "" or isinstance(v, list):
                continue
            if isinstance(v, dict):
                if k in EMBEDDED and v.get("id") is not None:
                    self.obj(EMBEDDED[k], v)
                elif k not in EMBEDDED:
                    flat.update({f"{k}.{kk}": vv for kk, vv in v.items() if vv not in (None, "") and not isinstance(vv, (dict, list))})
                continue
            flat[k] = v
        if kind == "submission" and isinstance(o.get("group"), dict) and o["group"].get("id"):
            flat.pop("user_id", None)                         # turned in by a group: the group is the submitter
            self.put(i, SUBMITTER, self.item("group", o["group"]["id"]), "uuid")
        for k, v in flat.items():
            if k in rel:
                a, tk = rel[k]
                self.put(i, a, self.item(tk, v), "uuid")
            elif k == "name" or (k == "title" and "name" not in flat):
                self.put(i, store.NAME, str(v))
            else:
                f = self.field(k)
                if k.endswith("_id") and isinstance(v, int):
                    self.unlinked[f] = self.unlinked.get(f, 0) + 1
                self.put(i, f, json.dumps(v) if isinstance(v, bool) else str(v), "float" if isinstance(v, (int, float)) and not isinstance(v, bool) and not k.endswith("_id") else "str")
        return i

    def members(self, e, a, items, partial=False):
        """A slot's values for e: add the new ones, give the ones Canvas no longer returns a removal time (not when only
        part came back)."""
        old = self.cur.get((e, a), [])
        have = {v for _, v in old}
        for x in items:
            if x not in have:
                self.out.append((str(uuid.uuid4()), a, e, x, "uuid")); have.add(x)
        for h, v in ([] if partial else old):
            if v not in items:
                self.out.append((store.REMOVAL, h, self.now, "str")); self.n["removed"] += 1

    def name_submissions(self, subs):
        """A submission has no name of its own: call it by its assignment and submitter, so lists read."""
        nm = lambda x: next((v for _, v in self.cur.get((x, store.NAME), [])), "")
        for s in subs:
            a = next((v for _, v in self.cur.get((s, THE_ASSIGNMENT), [])), None)
            w = next((v for _, v in self.cur.get((s, SUBMITTER), [])), None)
            if a and w and nm(a) and nm(w):
                self.put(s, store.NAME, f"{nm(a)} · {nm(w)}")

    def flush(self):
        self.name_submissions([e for (e, a), vs in list(self.cur.items()) if a == store.COMPONENT and any(v == SUBMISSION for _, v in vs)
                               and not self.cur.get((e, store.NAME))])
        if self.new_fields:
            store.write(FIELD_SET, self.new_fields, "Attributes for Canvas fields (flowm/canvas.py).")
        unl = [(store.COMPONENT, f, UNLINKED, "uuid") for f in self.unlinked
               if UNLINKED not in [v for _, v in self.cur.get((f, store.COMPONENT), [])]]
        if unl:
            store.write(FIELD_SET, unl, "Canvas fields that name things FlowM can't look up yet (flowm/canvas.py).")
        if self.out:
            store.write(self.set, self.out, "Fetched from Canvas, read only (flowm/canvas.py).")


def lookup(project, slot, items, rows):
    """Fetch one slot's values for these items from Canvas and store them. {done, fetched, requests, ...} or {error}."""
    if slot not in SLOTS:
        return {"error": "Canvas doesn't know this slot."}
    token = _token()
    if not token:
        return {"error": "No Canvas token (CANVAS_API_TOKEN in ~/canvas/.env)."}
    val = lambda e, a: next((r["value"] for r in rows if r["entity"] == e and r["attribute"] == a), None)
    base = val(CANVAS, BASE_URL) or "https://iit.instructure.com"
    path_t = val(slot, CANVAS_PATH) or SLOTS[slot][2]
    _, attr, _, kind = SLOTS[slot]
    w, budget, done, stopped, fetched = _Writer(project, rows), {"left": MAX_REQUESTS, "requests": 0}, [], None, 0
    for e in items:
        cid = val(e, CANVAS_ID)
        course = val(val(e, THE_COURSE) or "", CANVAS_ID)
        if not cid or ("{course}" in path_t and not course):
            continue
        objs, stopped = _get_all(base, path_t.replace("{id}", cid).replace("{course}", course or ""), token, budget)
        fetched += len(objs)
        got = [w.obj(kind, o) for o in objs if isinstance(o, dict) and o.get("id") is not None]
        if stopped:                                     # partial: keep what came, but don't call it done or remove anything
            w.members(e, attr, got, partial=True)
            break
        w.members(e, attr, got)
        done.append(e)
    w.flush()
    return {"done": done, "fetched": fetched, "requests": budget["requests"], "stopped": stopped,
            "new": w.n["new"], "changed": w.n["changed"], "removed": w.n["removed"]}


def post(h, u, project, S):
    return False
