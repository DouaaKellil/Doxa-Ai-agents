"""In-memory stand-in for the real Backend. Keep these methods when adding HTTP calls."""
import os
from datetime import datetime, timedelta

REPLANNABLE_STATES = {"SCHEDULED", "NEEDS_RESCHEDULE"}
OCCUPIED_STATES = {"SCHEDULED", "NEEDS_RESCHEDULE", "PROPOSED"}
SHORTLISTABLE_STATES = {"NEW"}
BOOKED_STATES = {"SCHEDULED", "PROPOSED"}
WITHDRAWABLE_STATES = {"SCHEDULED", "PROPOSED", "NEEDS_RESCHEDULE"}
REQUEST_STATES = {"DRAFT", "SUBMITTED", "APPROVED", "DENIED", "NEEDS_INFO"}
REQUEST_EDITABLE_STATES = {"DRAFT", "NEEDS_INFO"}
REQUEST_REQUIRED_FIELDS = (
    "title", "reason", "positions", "location", "responsibilities", "must_have_skills",
)
REQUEST_TRANSITIONS = {
    "manager": {
        "DRAFT": {"SUBMITTED"},
        "NEEDS_INFO": {"SUBMITTED"},
    },
    "hr": {
        "SUBMITTED": {"APPROVED", "NEEDS_INFO", "DENIED"},
    },
}
_UNSET = object()


class BackendError(Exception):
    pass


class NotFound(BackendError):
    pass


class MockBackend:
    def __init__(self, now=None):
        self.now = now if now is not None else datetime.now
        self.assessors = {
            "mehdi": {"skills": ["architecture"]},
            "lina": {"skills": ["architecture", "databases"]},
        }
        self.interviews = {
            "I-1": {"candidate": "C-11", "assessor": "mehdi", "slot": "2026-12-22T14:00", "status": "SCHEDULED"},
            "I-2": {"candidate": "C-12", "assessor": "mehdi", "slot": "2026-12-22T15:00", "status": "SCHEDULED"},
            "I-3": {"candidate": "C-13", "assessor": "lina", "slot": "2026-12-23T10:00", "status": "SCHEDULED"},
            "I-4": {"candidate": "C-14", "assessor": "lina", "slot": "2026-12-20T10:00", "status": "COMPLETED"},
        }
        # TODO: support multi-criterion rubrics; one score plus notes for now.
        self.scores = {
            "I-4": {
                "lina": {"submitted": True, "score": 4},
                "mehdi": {"submitted": False, "score": None},
            }
        }
        self.unavailability = {}
        self.notices = []
        self.outbox = []
        self.jobs = {
            "J-1": {
                "title": "Solutions Architect",
                "required_skills": ["architecture"],
                "interview_type": "Technical interview",
                "place": "Doxa HQ",
                "assigned_users": ["ines"],
                "request_id": "R-4",
            },
            "J-2": {
                "title": "Database Engineer",
                "required_skills": ["databases"],
                "interview_type": "Technical interview",
                "place": "Doxa HQ",
                "assigned_users": ["ines"],
                "request_id": "R-6",
            },
        }
        self.applications = {
            "A-11": {"candidate": "C-11", "job": "J-1", "status": "NEW"},
            "A-12": {"candidate": "C-12", "job": "J-1", "status": "REJECTED"},
            "A-13": {"candidate": "C-13", "job": "J-2", "status": "NEW"},
            "A-14": {"candidate": "C-15", "job": "J-1", "status": "SHORTLISTED"},
            "A-15": {"candidate": "C-16", "job": "J-2", "status": "SHORTLISTED"},
        }
        self.question_bank = {
            "architecture": [
                "How would you split this system into services, and why?",
                "Describe a trade-off you made in a recent architecture.",
            ],
            "databases": [
                "How did you design and tune a database schema for a real project?",
                "When would you choose SQL over NoSQL, and why?",
            ],
        }
        self.interview_questions = {}
        self.requests = {
            "R-1": {
                "manager_id": "nadia",
                "title": "Frontend Developer",
                "reason": "Support Q1 portal launch",
                "positions": 1,
                "location": "Algiers",
                "responsibilities": "Build recruitment UI screens",
                "must_have_skills": ["typescript", "react"],
                "learnable_skills": ["nextjs"],
                "status": "DRAFT",
                "history": [{
                    "actor": "nadia", "role": "manager", "from": None, "to": "DRAFT",
                    "reason": "Draft created", "time": "2026-12-18T09:00:00",
                }],
            },
            "R-2": {
                "manager_id": "nadia",
                "title": "Cloud Engineer",
                "reason": "Replace departing engineer",
                "positions": 1,
                "location": "Remote",
                "responsibilities": "Maintain CI/CD and Kubernetes clusters",
                "must_have_skills": ["kubernetes", "linux"],
                "learnable_skills": ["terraform"],
                "status": "SUBMITTED",
                "history": [
                    {
                        "actor": "nadia", "role": "manager", "from": None, "to": "DRAFT",
                        "reason": "Draft created", "time": "2026-12-15T10:00:00",
                    },
                    {
                        "actor": "nadia", "role": "manager", "from": "DRAFT", "to": "SUBMITTED",
                        "reason": "Replace departing engineer", "time": "2026-12-16T11:00:00",
                    },
                ],
            },
            "R-3": {
                "manager_id": "nadia",
                "title": "QA Engineer",
                "reason": "Automate release checks",
                "positions": 1,
                "location": "Algiers",
                "responsibilities": "Write automated integration tests",
                "must_have_skills": ["pytest", "automation"],
                "learnable_skills": ["playwright"],
                "status": "NEEDS_INFO",
                "history": [
                    {
                        "actor": "nadia", "role": "manager", "from": None, "to": "DRAFT",
                        "reason": "Draft created", "time": "2026-12-12T09:00:00",
                    },
                    {
                        "actor": "nadia", "role": "manager", "from": "DRAFT", "to": "SUBMITTED",
                        "reason": "Automate release checks", "time": "2026-12-13T10:00:00",
                    },
                    {
                        "actor": "hanane", "role": "hr", "from": "SUBMITTED", "to": "NEEDS_INFO",
                        "reason": "Specify contract type", "time": "2026-12-14T15:00:00",
                    },
                ],
            },
            "R-4": {
                "manager_id": "karim",
                "title": "Solutions Architect",
                "reason": "Lead platform design",
                "positions": 1,
                "location": "Algiers",
                "responsibilities": "Design scalable recruitment services",
                "must_have_skills": ["architecture", "databases"],
                "learnable_skills": [],
                "status": "APPROVED",
                "history": [
                    {
                        "actor": "karim", "role": "manager", "from": None, "to": "DRAFT",
                        "reason": "Draft created", "time": "2026-12-08T09:00:00",
                    },
                    {
                        "actor": "karim", "role": "manager", "from": "DRAFT", "to": "SUBMITTED",
                        "reason": "Lead platform design", "time": "2026-12-09T14:00:00",
                    },
                    {
                        "actor": "hanane", "role": "hr", "from": "SUBMITTED", "to": "APPROVED",
                        "reason": "Budget confirmed", "time": "2026-12-10T16:00:00",
                    },
                ],
            },
            "R-5": {
                "manager_id": "karim",
                "title": "Security Analyst",
                "reason": "Expand security team",
                "positions": 1,
                "location": "Oran",
                "responsibilities": "Monitor security alerts",
                "must_have_skills": ["siem", "networking"],
                "learnable_skills": [],
                "status": "DENIED",
                "history": [
                    {
                        "actor": "karim", "role": "manager", "from": None, "to": "DRAFT",
                        "reason": "Draft created", "time": "2026-12-05T09:00:00",
                    },
                    {
                        "actor": "karim", "role": "manager", "from": "DRAFT", "to": "SUBMITTED",
                        "reason": "Expand security team", "time": "2026-12-06T12:00:00",
                    },
                    {
                        "actor": "hanane", "role": "hr", "from": "SUBMITTED", "to": "DENIED",
                        "reason": "Position deferred to next year", "time": "2026-12-07T10:00:00",
                    },
                ],
            },
            "R-6": {
                "manager_id": "nadia",
                "title": "Database Engineer",
                "reason": "Scale reporting queries",
                "positions": 1,
                "location": "Algiers",
                "responsibilities": "Tune schemas and backups",
                "must_have_skills": ["databases"],
                "learnable_skills": [],
                "status": "APPROVED",
                "history": [
                    {
                        "actor": "nadia", "role": "manager", "from": None, "to": "DRAFT",
                        "reason": "Draft created", "time": "2026-12-08T10:00:00",
                    },
                    {
                        "actor": "nadia", "role": "manager", "from": "DRAFT", "to": "SUBMITTED",
                        "reason": "Scale reporting queries", "time": "2026-12-09T11:00:00",
                    },
                    {
                        "actor": "hanane", "role": "hr", "from": "SUBMITTED", "to": "APPROVED",
                        "reason": "Approved for Q1", "time": "2026-12-10T12:00:00",
                    },
                ],
            },
        }
        self.candidate_opinions = {}

        if os.environ.get("DOXA_RAG") == "on":
            self._enable_rag_demo_data()

    def _enable_rag_demo_data(self):
        """Demo data for local RAG wiring. Enabled only when DOXA_RAG=on."""
        self.jobs["J-CV"] = {
            "title": "CV Demo",
            "required_skills": ["python"],
            "interview_type": "Technical interview",
            "place": "Doxa HQ",
            "assigned_users": ["ines"],
            "request_id": "R-4",
        }
        for n in range(1, 401):
            candidate_id = f"CV-{n:04d}"
            self.applications[f"A-{candidate_id}"] = {
                "candidate": candidate_id,
                "job": "J-CV",
                "status": "NEW",
            }
        self.interviews["I-CV-1"] = {
            "candidate": "CV-0001", "assessor": "mehdi",
            "slot": "2026-12-24T09:00", "status": "SCHEDULED",
        }
        self.interviews["I-CV-2"] = {
            "candidate": "CV-0002", "assessor": "mehdi",
            "slot": "2026-12-24T10:00", "status": "SCHEDULED",
        }

    @staticmethod
    def validate_score(score):
        if isinstance(score, bool):
            raise BackendError("bad_score")
        try:
            value = int(score)
        except (TypeError, ValueError):
            raise BackendError("bad_score")
        if isinstance(score, float) and not score.is_integer():
            raise BackendError("bad_score")
        if not 1 <= value <= 5:
            raise BackendError("bad_score")
        return value

    def _current_time(self):
        value = self.now() if callable(self.now) else self.now
        return datetime.fromisoformat(value) if isinstance(value, str) else value

    def validate_window(self, unavailable_from, unavailable_until):
        start_dt = self._parse_slot(unavailable_from, "bad_window")
        end_dt = self._parse_slot(unavailable_until, "bad_window")
        if end_dt <= start_dt:
            raise BackendError("bad_window")
        return start_dt, end_dt

    # reads
    def get_interview(self, interview_id):
        if interview_id not in self.interviews:
            raise NotFound(f"unknown_interview:{interview_id}")
        return self.interviews[interview_id]

    def list_interviews(self, assessor_id=None):
        return [
            {"id": iid, **interview}
            for iid, interview in self.interviews.items()
            if assessor_id in (None, interview["assessor"])
        ]

    def has_submitted(self, interview_id, assessor_id):
        return self.scores.get(interview_id, {}).get(assessor_id, {}).get("submitted", False)

    def get_scores(self, interview_id):
        self.get_interview(interview_id)
        return {a: v for a, v in self.scores.get(interview_id, {}).items() if v["submitted"]}

    def get_application(self, application_id):
        if application_id not in self.applications:
            raise NotFound(f"unknown_application:{application_id}")
        return self.applications[application_id]

    def accessible_application_ids(self, user_id, role):
        """Applications this user may access. Decided by code, never by the model.

        B2: a recruiter sees only applications for the recruitments assigned to them.
        B3: an internal evaluator sees what is needed to organize evaluations.
        B4/B5: an assessor sees only candidates whose assigned interview is still
        active - access ends when the interview is cancelled or completed, or when
        the assessor has withdrawn.
        """
        if role == "recruiter":
            owned = {job_id for job_id, job in self.jobs.items()
                     if user_id in job.get("assigned_users", [])}
            return sorted(app_id for app_id, app in self.applications.items()
                          if app["job"] in owned)
        if role == "internal_evaluator":
            return sorted(self.applications)
        if role == "assessor":
            assigned = {
                interview["candidate"]
                for interview in self.interviews.values()
                if interview["assessor"] == user_id
                and user_id not in interview.get("withdrawn_assessors", [])
                and interview.get("status") not in ("CANCELLED", "COMPLETED")
            }
            return sorted(
                app_id for app_id, app in self.applications.items()
                if app["candidate"] in assigned
            )
        return []

    def has_schedulable_shortlist(self):
        return any(
            application["status"] == "SHORTLISTED" and not application.get("interview_id")
            for application in self.applications.values()
        )

    def has_interview_questions(self, interview_id):
        self.get_interview(interview_id)
        return interview_id in self.interview_questions

    def get_interview_questions(self, interview_id):
        self.get_interview(interview_id)
        if interview_id not in self.interview_questions:
            raise BackendError("no_questions")
        return self.interview_questions[interview_id]

    def is_before_interview(self, interview_id):
        interview = self.get_interview(interview_id)
        return self._current_time() < self._parse_slot(interview["slot"])

    def can_assess_interview(self, interview_id, assessor_id):
        interview = self.get_interview(interview_id)
        return assessor_id not in interview.get("withdrawn_assessors", [])

    # availability
    def _is_unavailable(self, assessor_id, slot):
        windows = self.unavailability.get(assessor_id, [])
        if not windows:
            return False
        slot_dt = self._parse_slot(slot)
        return any(
            self._parse_slot(window["from"]) <= slot_dt < self._parse_slot(window["until"])
            for window in windows
        )

    def is_evaluator_available(self, assessor_id, slot, ignore_interview_id=None):
        if self._is_unavailable(assessor_id, slot):
            return False
        return not any(
            iid != ignore_interview_id
            and interview["assessor"] == assessor_id
            and interview["status"] in OCCUPIED_STATES
            and (interview["slot"] == slot or interview.get("proposed_slot") == slot)
            for iid, interview in self.interviews.items()
        )

    def is_candidate_available(self, candidate_id, slot, ignore_interview_id=None):
        return not any(
            iid != ignore_interview_id
            and interview["candidate"] == candidate_id
            and interview["status"] in OCCUPIED_STATES
            and (interview["slot"] == slot or interview.get("proposed_slot") == slot)
            for iid, interview in self.interviews.items()
        )

    # writes
    def save_draft(self, interview_id, assessor_id, score=None, notes=None):
        interview = self.get_interview(interview_id)
        if interview["assessor"] != assessor_id:
            raise BackendError("not_assigned")
        if interview["status"] == "CANCELLED":
            raise BackendError("cancelled_interview")
        if self.has_submitted(interview_id, assessor_id):
            raise BackendError("already_submitted")
        existing = self.scores.get(interview_id, {}).get(assessor_id, {})
        draft_score = existing.get("score")
        draft_notes = existing.get("notes", "")
        if score is not None and str(score).strip() != "":
            draft_score = self.validate_score(score)
        if notes is not None:
            draft_notes = str(notes)
        self.scores.setdefault(interview_id, {})[assessor_id] = {
            "submitted": False, "score": draft_score, "notes": draft_notes, "draft": True,
        }
        return {"interview": interview_id, "assessor": assessor_id, "draft": True}

    def submit_evaluation(self, interview_id, assessor_id, score, notes=None):
        interview = self.get_interview(interview_id)
        if interview["assessor"] != assessor_id:
            raise BackendError("not_assigned")
        if interview["status"] == "CANCELLED":
            raise BackendError("cancelled_interview")
        if self.has_submitted(interview_id, assessor_id):
            raise BackendError("already_submitted")
        if self.is_before_interview(interview_id):
            raise BackendError("before_interview")
        score = self.validate_score(score)
        existing = self.scores.get(interview_id, {}).get(assessor_id, {})
        if notes is None:
            notes = existing.get("notes", "")
        self.scores.setdefault(interview_id, {})[assessor_id] = {
            "submitted": True, "score": score, "notes": str(notes), "draft": False,
        }
        return {"interview": interview_id, "assessor": assessor_id, "submitted": True}

    def withdraw_interview(self, interview_id, assessor_id, reason):
        interview = self.get_interview(interview_id)
        if interview["assessor"] != assessor_id:
            raise BackendError("not_assigned")
        if not reason or not str(reason).strip():
            raise BackendError("reason_required")
        if interview["status"] not in WITHDRAWABLE_STATES:
            raise BackendError("bad_state")
        withdrawn = interview.setdefault("withdrawn_assessors", [])
        if assessor_id in withdrawn:
            raise BackendError("already_withdrawn")
        reason = str(reason).strip()
        withdrawn.append(assessor_id)
        interview["status"] = "NEEDS_RESCHEDULE"
        interview.pop("proposed_slot", None)
        self.notices.append({
            "role": "internal_evaluator",
            "kind": "withdraw",
            "interview_id": interview_id,
            "assessor_id": assessor_id,
            "reason": reason,
        })
        return {"interview": interview_id, "status": "NEEDS_RESCHEDULE"}

    def _availability_conflicts(self, assessor_id, unavailable_from, unavailable_until):
        start_dt, end_dt = self.validate_window(unavailable_from, unavailable_until)
        conflicts = []
        for iid, interview in self.interviews.items():
            if interview["assessor"] != assessor_id or interview["status"] not in BOOKED_STATES:
                continue
            slots = [interview["slot"]]
            if interview.get("proposed_slot"):
                slots.append(interview["proposed_slot"])
            if any(start_dt <= self._parse_slot(slot) < end_dt for slot in slots):
                conflicts.append(iid)
        return sorted(conflicts)

    def propose_availability(self, assessor_id, unavailable_from, unavailable_until):
        if assessor_id not in self.assessors:
            raise NotFound(f"unknown_assessor:{assessor_id}")
        conflicts = self._availability_conflicts(assessor_id, unavailable_from, unavailable_until)
        return {
            "assessor": assessor_id,
            "from": unavailable_from,
            "until": unavailable_until,
            "conflicts": conflicts,
        }

    def apply_availability(self, plan, assessor_id, unavailable_from, unavailable_until):
        if not plan:
            raise BackendError("no_plan")
        if assessor_id not in self.assessors:
            raise NotFound(f"unknown_assessor:{assessor_id}")
        conflicts = self._availability_conflicts(assessor_id, unavailable_from, unavailable_until)
        if conflicts != plan.get("conflicts", []):
            raise BackendError("conflicts_changed")
        self.unavailability.setdefault(assessor_id, []).append({
            "from": unavailable_from, "until": unavailable_until,
        })
        for iid in conflicts:
            interview = self.interviews[iid]
            interview["status"] = "NEEDS_RESCHEDULE"
            interview.pop("proposed_slot", None)
            self.notices.append({
                "role": "internal_evaluator",
                "kind": "availability_conflict",
                "interview_id": iid,
                "assessor_id": assessor_id,
                "unavailable_from": unavailable_from,
                "unavailable_until": unavailable_until,
            })
        return {
            "assessor": assessor_id,
            "unavailable_from": unavailable_from,
            "unavailable_until": unavailable_until,
            "interviews": conflicts,
        }

    def shortlist_application(self, application_id, reason):
        application = self.get_application(application_id)
        if application["status"] == "REJECTED":
            raise BackendError("rejected_application")
        if application["status"] not in SHORTLISTABLE_STATES:
            raise BackendError("not_shortlistable")
        application["status"] = "SHORTLISTED"
        return {"application": application_id, "status": "SHORTLISTED"}

    def _qualified_assessors(self, required):
        required_set = set(required)
        qualified = [
            assessor_id for assessor_id, data in self.assessors.items()
            if required_set <= set(data["skills"])
        ]
        return sorted(
            qualified,
            key=lambda assessor_id: (
                len(set(self.assessors[assessor_id]["skills"]) - required_set),
                assessor_id,
            ),
        )

    def _schedule_start(self):
        return (self._current_time() + timedelta(days=1)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )

    def _find_shortlist_slot(self, candidate, assessors, start,
                             reserved_evaluator, reserved_candidate):
        for step in range(24 * 14):
            slot_dt = start + timedelta(hours=step)
            if slot_dt.weekday() >= 5 or not 9 <= slot_dt.hour < 17:
                continue
            slot = slot_dt.isoformat(timespec="minutes")
            if (candidate, slot) in reserved_candidate:
                continue
            if not self.is_candidate_available(candidate, slot):
                continue
            for assessor_id in assessors:
                if (assessor_id, slot) in reserved_evaluator:
                    continue
                if self.is_evaluator_available(assessor_id, slot):
                    return assessor_id, slot
        return None, None

    def _next_interview_id(self):
        number = 1
        while f"I-{number}" in self.interviews:
            number += 1
        return f"I-{number}"

    def _build_questions(self, interview_id, assessor_id, skills):
        questions = []
        for skill in skills:
            prompts = self.question_bank.get(
                skill, [f"Describe a real project where you used {skill}."]
            )
            questions.extend({"skill": skill, "question": prompt} for prompt in prompts)
        return {
            "interview_id": interview_id,
            "assessor_id": assessor_id,
            "skills": list(skills),
            "questions": questions,
        }

    def propose_shortlist_schedule(self):
        waiting = [
            (application_id, application)
            for application_id, application in sorted(self.applications.items())
            if application["status"] == "SHORTLISTED" and not application.get("interview_id")
        ]
        if not waiting:
            raise BackendError("no_shortlisted_applications")
        start = self._schedule_start()
        reserved_evaluator = set()
        reserved_candidate = set()
        changes = []
        for application_id, application in waiting:
            job = self.jobs.get(application["job"])
            if not job:
                raise BackendError(f"unknown_job:{application['job']}")
            required = list(job.get("required_skills", []))
            if not required:
                raise BackendError(f"no_required_skills:{application['job']}")
            assessors = self._qualified_assessors(required)
            if not assessors:
                raise BackendError(f"no_qualified_assessor:{application_id}")
            assessor_id, slot = self._find_shortlist_slot(
                application["candidate"], assessors, start,
                reserved_evaluator, reserved_candidate,
            )
            if not slot:
                raise BackendError(f"no_available_slot:{application_id}")
            reserved_evaluator.add((assessor_id, slot))
            reserved_candidate.add((application["candidate"], slot))
            changes.append({
                "application_id": application_id,
                "candidate": application["candidate"],
                "job": application["job"],
                "required_skills": required,
                "assessor_id": assessor_id,
                "slot": slot,
            })
        return {"changes": changes}

    def _validate_schedule_change(self, change, seen_evaluator, seen_candidate):
        application_id = change["application_id"]
        application = self.get_application(application_id)
        if application["status"] != "SHORTLISTED" or application.get("interview_id"):
            raise BackendError(f"state_changed:{application_id}")
        if application["job"] != change["job"]:
            raise BackendError(f"job_changed:{application_id}")
        job = self.jobs.get(application["job"])
        if not job:
            raise BackendError(f"unknown_job:{application['job']}")
        required = list(job.get("required_skills", []))
        if set(required) != set(change["required_skills"]):
            raise BackendError(f"job_changed:{application_id}")
        assessor_id = change["assessor_id"]
        if assessor_id not in self._qualified_assessors(required):
            raise BackendError(f"assessor_not_qualified:{application_id}")
        slot = change["slot"]
        if self._parse_slot(slot) <= self._current_time():
            raise BackendError(f"past_slot:{application_id}")
        if ((assessor_id, slot) in seen_evaluator
                or (application["candidate"], slot) in seen_candidate):
            raise BackendError(f"double_booking:{application_id}")
        if not self.is_evaluator_available(assessor_id, slot):
            raise BackendError(f"evaluator_unavailable:{application_id}")
        if not self.is_candidate_available(application["candidate"], slot):
            raise BackendError(f"candidate_unavailable:{application_id}")
        seen_evaluator.add((assessor_id, slot))
        seen_candidate.add((application["candidate"], slot))
        return application, job, required

    def apply_shortlist_schedule(self, plan):
        if not plan or not plan.get("changes"):
            raise BackendError("no_changes")
        seen_evaluator = set()
        seen_candidate = set()
        checked = []
        for change in plan["changes"]:
            application, job, required = self._validate_schedule_change(
                change, seen_evaluator, seen_candidate
            )
            checked.append((change, application, job, required))
        created = []
        questions = []
        for change, application, job, required in checked:
            interview_id = self._next_interview_id()
            slot = change["slot"]
            assessor_id = change["assessor_id"]
            self.interviews[interview_id] = {
                "candidate": application["candidate"],
                "job": application["job"],
                "assessor": assessor_id,
                "slot": slot,
                "proposed_slot": slot,
                "status": "PROPOSED",
                "required_skills": required,
            }
            application["interview_id"] = interview_id
            self.outbox.append({
                "to": application["candidate"],
                "subject": f"Interview invitation: {slot}",
                "interview_id": interview_id,
                "job": application["job"],
                "slot": slot,
                "assessor_id": assessor_id,
                "type": job.get("interview_type", "Interview"),
                "place": job.get("place", ""),
            })
            packet = self._build_questions(interview_id, assessor_id, required)
            self.interview_questions[interview_id] = packet
            questions.append(packet)
            created.append(interview_id)
        return {"interviews": created, "questions": questions, "invitations": len(created)}

    def reassign_interview(self, interview_id, new_assessor_id, reason):
        interview = self.get_interview(interview_id)
        if new_assessor_id not in self.assessors:
            raise NotFound(f"unknown_assessor:{new_assessor_id}")
        if not self.can_assess_interview(interview_id, new_assessor_id):
            raise BackendError("withdrew_from_interview")
        if not self.is_evaluator_available(new_assessor_id, interview["slot"], ignore_interview_id=interview_id):
            raise BackendError("slot_taken")
        interview["assessor"] = new_assessor_id
        return {"interview": interview_id, "assessor": new_assessor_id}

    def reschedule_interview(self, interview_id, new_slot, reason):
        interview = self.get_interview(interview_id)
        try:
            datetime.fromisoformat(new_slot)
        except ValueError:
            raise BackendError("bad_datetime")
        if not self.can_assess_interview(interview_id, interview["assessor"]):
            raise BackendError("withdrew_from_interview")
        if not self.is_evaluator_available(interview["assessor"], new_slot, ignore_interview_id=interview_id):
            raise BackendError("slot_taken")
        if not self.is_candidate_available(interview["candidate"], new_slot, ignore_interview_id=interview_id):
            raise BackendError("candidate_unavailable")
        interview["slot"] = new_slot
        interview["status"] = "SCHEDULED"
        self.outbox.append({"to": interview["candidate"], "subject": f"New time: {new_slot}"})
        return {"interview": interview_id, "slot": new_slot, "notified": [interview["candidate"]]}

    # replanning an absent evaluator
    @staticmethod
    def _parse_slot(value, error="bad_datetime"):
        try:
            return datetime.fromisoformat(value)
        except (TypeError, ValueError):
            raise BackendError(error)

    @staticmethod
    def _is_withdrawn(value):
        if isinstance(value, bool):
            return value
        return str(value or "").strip().lower() in {"true", "1", "yes"}

    def _is_qualified(self, assessor_id, absent_id, interview):
        required = interview.get("required_skills")
        if required is None:
            required = self.assessors.get(absent_id, {}).get("skills", [])
        return set(required) <= set(self.assessors.get(assessor_id, {}).get("skills", []))

    def _alternative_evaluators(self, absent_id, interview):
        withdrawn = interview.get("withdrawn_assessors", [])
        return sorted(
            assessor_id for assessor_id in self.assessors
            if assessor_id != absent_id
            and assessor_id not in withdrawn
            and self._is_qualified(assessor_id, absent_id, interview)
        )

    def _find_new_slot(self, interview_id, candidate, assessors, start, blocked_window=None,
                       reserved_evaluator=None, reserved_candidate=None):
        reserved_evaluator = reserved_evaluator or set()
        reserved_candidate = reserved_candidate or set()
        for step in range(24 * 14):
            new_dt = start + timedelta(hours=step)
            if blocked_window and blocked_window[0] <= new_dt < blocked_window[1]:
                continue
            new_slot = new_dt.isoformat(timespec="minutes")
            if (candidate, new_slot) in reserved_candidate:
                continue
            for assessor_id in assessors:
                if (assessor_id, new_slot) in reserved_evaluator:
                    continue
                evaluator_free = self.is_evaluator_available(
                    assessor_id, new_slot, ignore_interview_id=interview_id
                )
                candidate_free = self.is_candidate_available(
                    candidate, new_slot, ignore_interview_id=interview_id
                )
                if evaluator_free and candidate_free:
                    return assessor_id, new_slot
        return None, None

    def _replan_window(self, withdrawn_flag, unavailable_from, unavailable_until):
        if withdrawn_flag:
            return None
        if not unavailable_from or not unavailable_until:
            raise BackendError("window_required")
        start_dt = self._parse_slot(unavailable_from, "bad_window")
        end_dt = self._parse_slot(unavailable_until, "bad_window")
        if end_dt <= start_dt:
            raise BackendError("bad_window")
        return start_dt, end_dt

    def _affected_interviews(self, evaluator_id, withdrawn_flag, window):
        affected = []
        for iid, interview in self.interviews.items():
            if interview["assessor"] != evaluator_id or interview["status"] not in REPLANNABLE_STATES:
                continue
            slot_dt = self._parse_slot(interview["slot"])
            if withdrawn_flag or (window[0] <= slot_dt < window[1]):
                affected.append((slot_dt, iid, interview))
        return sorted(affected, key=lambda item: (item[0], item[1]))

    def _same_time_change(self, iid, interview, evaluator_id, alternatives, reserved_evaluator):
        slot = interview["slot"]
        replacement = next(
            (assessor_id for assessor_id in alternatives
             if (assessor_id, slot) not in reserved_evaluator
             and self.is_evaluator_available(assessor_id, slot, ignore_interview_id=iid)),
            None,
        )
        if not replacement:
            return None
        reserved_evaluator.add((replacement, slot))
        return {
            "interview_id": iid,
            "candidate": interview["candidate"],
            "action": "reassign",
            "from_assessor": evaluator_id,
            "to_assessor": replacement,
            "assessor": replacement,
            "old_slot": slot,
            "new_slot": None,
        }

    def _new_time_change(self, iid, slot_dt, interview, evaluator_id, alternatives,
                         withdrawn_flag, window, reserved_evaluator, reserved_candidate):
        candidate = interview["candidate"]
        assessors = alternatives
        if not withdrawn_flag:
            assessors = [evaluator_id] if self.can_assess_interview(iid, evaluator_id) else []
        if withdrawn_flag:
            new_assessor, new_slot = self._find_new_slot(
                iid, candidate, assessors, slot_dt + timedelta(hours=1),
                reserved_evaluator=reserved_evaluator, reserved_candidate=reserved_candidate,
            )
        else:
            new_assessor, new_slot = self._find_new_slot(
                iid, candidate, assessors, window[1], blocked_window=window,
                reserved_evaluator=reserved_evaluator, reserved_candidate=reserved_candidate,
            )
        if not new_slot:
            raise BackendError(f"no_alternative:{iid}")
        reserved_evaluator.add((new_assessor, new_slot))
        reserved_candidate.add((candidate, new_slot))
        return {
            "interview_id": iid,
            "candidate": candidate,
            "action": "reschedule",
            "from_assessor": evaluator_id,
            "to_assessor": new_assessor,
            "assessor": new_assessor,
            "old_slot": interview["slot"],
            "new_slot": new_slot,
        }

    def propose_replan(self, evaluator_id, reason, unavailable_from=None,
                       unavailable_until=None, withdrawn=None):
        if evaluator_id not in self.assessors:
            raise NotFound(f"unknown_assessor:{evaluator_id}")
        withdrawn_flag = self._is_withdrawn(withdrawn)
        window = self._replan_window(withdrawn_flag, unavailable_from, unavailable_until)
        affected = self._affected_interviews(evaluator_id, withdrawn_flag, window)
        if not affected:
            raise BackendError("no_affected_interviews")

        changes = []
        reserved_evaluator = set()
        reserved_candidate = set()
        for slot_dt, iid, interview in affected:
            alternatives = self._alternative_evaluators(evaluator_id, interview)
            change = self._same_time_change(iid, interview, evaluator_id, alternatives, reserved_evaluator)
            if not change:
                change = self._new_time_change(
                    iid, slot_dt, interview, evaluator_id, alternatives, withdrawn_flag,
                    window, reserved_evaluator, reserved_candidate,
                )
            changes.append(change)

        return {
            "evaluator_id": evaluator_id,
            "reason": reason,
            "withdrawn": withdrawn_flag,
            "window": None if withdrawn_flag else {
                "from": unavailable_from, "until": unavailable_until
            },
            "changes": changes,
        }

    def _validate_reassignment(self, change, interview, reserved_evaluator):
        iid = change["interview_id"]
        new_assessor = change["to_assessor"]
        if new_assessor not in self.assessors:
            raise BackendError(f"unknown_assessor:{new_assessor}")
        if not self.can_assess_interview(iid, new_assessor):
            raise BackendError(f"withdrew_from_interview:{iid}")
        slot = interview["slot"]
        if (new_assessor, slot) in reserved_evaluator:
            raise BackendError(f"evaluator_unavailable:{iid}")
        if not self.is_evaluator_available(new_assessor, slot, ignore_interview_id=iid):
            raise BackendError(f"evaluator_unavailable:{iid}")
        reserved_evaluator.add((new_assessor, slot))

    def _validate_reschedule(self, change, window, reserved_evaluator, reserved_candidate):
        iid = change["interview_id"]
        new_slot = change["new_slot"]
        new_dt = self._parse_slot(new_slot)
        new_assessor = change["assessor"]
        if new_assessor not in self.assessors:
            raise BackendError(f"unknown_assessor:{new_assessor}")
        if not self.can_assess_interview(iid, new_assessor):
            raise BackendError(f"withdrew_from_interview:{iid}")
        if window:
            start_dt = self._parse_slot(window["from"], "bad_window")
            end_dt = self._parse_slot(window["until"], "bad_window")
            if start_dt <= new_dt < end_dt:
                raise BackendError(f"slot_in_absence_window:{iid}")
        if (new_assessor, new_slot) in reserved_evaluator:
            raise BackendError(f"evaluator_unavailable:{iid}")
        if (change["candidate"], new_slot) in reserved_candidate:
            raise BackendError(f"candidate_unavailable:{iid}")
        if not self.is_evaluator_available(new_assessor, new_slot, ignore_interview_id=iid):
            raise BackendError(f"evaluator_unavailable:{iid}")
        if not self.is_candidate_available(change["candidate"], new_slot, ignore_interview_id=iid):
            raise BackendError(f"candidate_unavailable:{iid}")
        reserved_evaluator.add((new_assessor, new_slot))
        reserved_candidate.add((change["candidate"], new_slot))

    def _validate_replan_change(self, change, window, reserved_evaluator, reserved_candidate):
        iid = change["interview_id"]
        interview = self.get_interview(iid)
        if interview["status"] not in REPLANNABLE_STATES:
            raise BackendError(f"state_changed:{iid}")
        if interview["assessor"] != change["from_assessor"]:
            raise BackendError(f"assessor_changed:{iid}")
        if change["action"] == "reassign":
            self._validate_reassignment(change, interview, reserved_evaluator)
        elif change["action"] == "reschedule":
            self._validate_reschedule(change, window, reserved_evaluator, reserved_candidate)
        else:
            raise BackendError("bad_action")

    def _apply_replanned_changes(self, changes):
        notified = []
        for change in changes:
            interview = self.interviews[change["interview_id"]]
            if change["action"] == "reassign":
                interview["assessor"] = change["to_assessor"]
                interview["status"] = "SCHEDULED"
            else:
                interview["assessor"] = change["assessor"]
                interview["proposed_slot"] = change["new_slot"]
                interview["status"] = "PROPOSED"
                notified.append({
                    "to": change["candidate"],
                    "subject": f"New proposed time: {change['new_slot']}",
                })
        return notified

    def apply_replan(self, plan, evaluator_id, reason, unavailable_from=None,
                     unavailable_until=None, withdrawn=None):
        if not plan or not plan.get("changes"):
            raise BackendError("no_changes")

        window = plan.get("window")
        reserved_evaluator = set()
        reserved_candidate = set()
        for change in plan["changes"]:
            self._validate_replan_change(change, window, reserved_evaluator, reserved_candidate)

        notified = self._apply_replanned_changes(plan["changes"])
        # Emails are queued only after every change succeeded.
        self.outbox.extend(notified)
        return {
            "evaluator": evaluator_id,
            "changes": plan["changes"],
            "notified": [mail["to"] for mail in notified],
        }

    def confirm_proposed_slot(self, interview_id, accepted=True):
        """Candidate-side response; not exposed as a chatbot tool."""
        interview = self.get_interview(interview_id)
        if interview["status"] != "PROPOSED" or not interview.get("proposed_slot"):
            raise BackendError("no_proposal")
        if accepted:
            new_slot = interview["proposed_slot"]
            if not self.is_evaluator_available(
                interview["assessor"], new_slot, ignore_interview_id=interview_id
            ):
                raise BackendError(f"evaluator_unavailable:{interview_id}")
            if not self.is_candidate_available(
                interview["candidate"], new_slot, ignore_interview_id=interview_id
            ):
                raise BackendError(f"candidate_unavailable:{interview_id}")
            interview["slot"] = interview.pop("proposed_slot")
            interview["status"] = "SCHEDULED"
            return {"interview": interview_id, "slot": interview["slot"], "status": "SCHEDULED"}
        interview.pop("proposed_slot", None)
        interview["status"] = "NEEDS_RESCHEDULE"
        return {"interview": interview_id, "status": "NEEDS_RESCHEDULE"}

    # -------------------------------------------------------- hiring requests
    def _next_request_id(self):
        existing = [int(rid.split("-")[1]) for rid in self.requests if rid.startswith("R-")]
        return f"R-{max(existing, default=0) + 1}"

    def _record_transition(self, req, actor, role, to_status, reason):
        entry = {
            "actor": actor,
            "role": role,
            "from": req["status"],
            "to": to_status,
            "reason": reason,
            "time": self._current_time().isoformat(timespec="seconds"),
        }
        req["status"] = to_status
        req["history"].append(entry)

    def _transition_request(self, req, actor, role, to_status, reason):
        allowed = REQUEST_TRANSITIONS.get(role, {}).get(req["status"], set())
        if to_status not in allowed:
            raise BackendError(f"bad_state:{req['status']}")
        self._record_transition(req, actor, role, to_status, reason)

    @staticmethod
    def _missing_request_fields(req):
        missing = []
        for field in REQUEST_REQUIRED_FIELDS:
            value = req.get(field)
            if field == "positions":
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    missing.append(field)
            elif field == "must_have_skills":
                if not isinstance(value, list) or not [s for s in value if str(s or "").strip()]:
                    missing.append(field)
            elif not str(value or "").strip():
                missing.append(field)
        return missing

    def _require_owner(self, req, manager_id):
        if req["manager_id"] != manager_id:
            raise BackendError("not_owner")

    def get_request(self, request_id):
        if request_id not in self.requests:
            raise NotFound(f"unknown_request:{request_id}")
        return self.requests[request_id]

    def list_requests(self, status=None):
        if status is not None and status not in REQUEST_STATES:
            raise BackendError("bad_status")
        return [
            {"id": rid, **req}
            for rid, req in self.requests.items()
            if status in (None, req["status"])
        ]

    def get_my_requests(self, manager_id, status=None):
        if status is not None and status not in REQUEST_STATES:
            raise BackendError("bad_status")
        return [
            {"id": rid, **req}
            for rid, req in self.requests.items()
            if req["manager_id"] == manager_id and status in (None, req["status"])
        ]

    def get_request_history(self, request_id):
        return list(self.get_request(request_id)["history"])

    def save_request_draft(self, manager_id, request_id=None, title=_UNSET, reason=_UNSET,
                           positions=_UNSET, location=_UNSET, responsibilities=_UNSET,
                           must_have_skills=_UNSET, learnable_skills=_UNSET):
        updates = {
            name: value
            for name, value in (
                ("title", title),
                ("reason", reason),
                ("positions", positions),
                ("location", location),
                ("responsibilities", responsibilities),
                ("must_have_skills", must_have_skills),
                ("learnable_skills", learnable_skills),
            )
            if value is not _UNSET
        }
        if request_id is None:
            rid = self._next_request_id()
            req = {
                "manager_id": manager_id,
                "title": updates.get("title", ""),
                "reason": updates.get("reason", ""),
                "positions": updates.get("positions"),
                "location": updates.get("location", ""),
                "responsibilities": updates.get("responsibilities", ""),
                "must_have_skills": list(updates["must_have_skills"]) if updates.get("must_have_skills") is not None else [],
                "learnable_skills": list(updates["learnable_skills"]) if updates.get("learnable_skills") is not None else [],
                "status": None,
                "history": [],
            }
            self._record_transition(req, manager_id, "manager", "DRAFT", "Draft created")
            self.requests[rid] = req
            return {"id": rid, **req}

        req = self.get_request(request_id)
        self._require_owner(req, manager_id)
        if req["status"] not in REQUEST_EDITABLE_STATES:
            raise BackendError(f"bad_state:{req['status']}")
        for key, value in updates.items():
            req[key] = list(value) if key in ("must_have_skills", "learnable_skills") and value is not None else value
        return {"id": request_id, **req}

    def submit_request(self, request_id, manager_id):
        req = self.get_request(request_id)
        self._require_owner(req, manager_id)
        if req["status"] not in REQUEST_EDITABLE_STATES:
            raise BackendError(f"bad_state:{req['status']}")
        missing = self._missing_request_fields(req)
        if missing:
            raise BackendError(f"missing_fields:{','.join(missing)}")
        self._transition_request(req, manager_id, "manager", "SUBMITTED", req["reason"].strip())
        return {"id": request_id, **req}

    def owns_application(self, application_id, manager_id):
        app = self.get_application(application_id)
        job = self.jobs.get(app["job"])
        req_id = job.get("request_id") if job else None
        req = self.requests.get(req_id) if req_id else None
        return req is not None and req["manager_id"] == manager_id

    def give_candidate_opinion(self, application_id, manager_id, opinion):
        app = self.get_application(application_id)
        if not self.owns_application(application_id, manager_id):
            raise BackendError("not_owner")
        if app["status"] != "SHORTLISTED":
            raise BackendError(f"bad_state:{app['status']}")
        text = str(opinion or "").strip()
        if not text:
            raise BackendError("blank_opinion")
        record = {
            "application_id": application_id,
            "manager_id": manager_id,
            "opinion": text,
            "advisory": True,
            "time": self._current_time().isoformat(timespec="seconds"),
        }
        self.candidate_opinions[(application_id, manager_id)] = record
        return record

    def approve_request(self, request_id, hr_id, reason=None):
        req = self.get_request(request_id)
        self._transition_request(req, hr_id, "hr", "APPROVED", str(reason or "").strip())
        return {"id": request_id, **req}

    def ask_clarification(self, request_id, hr_id, reason):
        req = self.get_request(request_id)
        if req["status"] not in REQUEST_TRANSITIONS["hr"]:
            raise BackendError(f"bad_state:{req['status']}")
        text = str(reason or "").strip()
        if not text:
            raise BackendError("blank_reason")
        self._transition_request(req, hr_id, "hr", "NEEDS_INFO", text)
        return {"id": request_id, **req}

    def deny_request(self, request_id, hr_id, reason):
        req = self.get_request(request_id)
        if req["status"] not in REQUEST_TRANSITIONS["hr"]:
            raise BackendError(f"bad_state:{req['status']}")
        text = str(reason or "").strip()
        if not text:
            raise BackendError("blank_reason")
        self._transition_request(req, hr_id, "hr", "DENIED", text)
        return {"id": request_id, **req}
