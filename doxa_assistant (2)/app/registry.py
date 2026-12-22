"""Tools are DATA. The policy check reads these fields; no per-tool permission code."""
from dataclasses import dataclass, field
from typing import Callable, Optional

from .document_access import search_documents
from .mock_backend import BackendError


def _blind_rule(user, args, backend):
    """Limit L-04: an assessor sees others' scores only after submitting their own."""
    if user.role != "assessor":
        return None
    interview_id = args["interview_id"]
    if backend.get_interview(interview_id)["assessor"] != user.id:
        return "This interview is not assigned to you."
    if not backend.has_submitted(interview_id, user.id):
        return "Submit your own evaluation first. Other scores stay hidden until then."
    return None


def _present(value):
    return value is not None and str(value).strip() != ""


def _evaluation_rule(user, args, backend):
    interview = backend.get_interview(args["interview_id"])
    if interview["assessor"] != user.id:
        return "This interview is not assigned to you."
    if interview["status"] == "CANCELLED":
        return "This interview is cancelled."
    if backend.has_submitted(args["interview_id"], user.id):
        return "An evaluation for this interview was already submitted."
    if _present(args.get("score")):
        try:
            backend.validate_score(args["score"])
        except BackendError:
            return "Score must be a whole number from 1 to 5."
    return None


def _draft_rule(user, args, backend):
    msg = _evaluation_rule(user, args, backend)
    if msg:
        return msg
    if not _present(args.get("score")) and not _present(args.get("notes")):
        return "Give a score or notes to save the draft."
    return None


def _submit_rule(user, args, backend):
    msg = _evaluation_rule(user, args, backend)
    if msg:
        return msg
    if backend.is_before_interview(args["interview_id"]):
        return "An evaluation can only be submitted after the interview time."
    return None


def _draft_summary(args, plan):
    text = f"Save draft evaluation for {args['interview_id']}."
    if _present(args.get("score")):
        text += f" Score: {args['score']}."
    if _present(args.get("notes")):
        text += f" Notes: {args['notes']}."
    return text


def _submit_summary(args, plan):
    text = f"Submit evaluation for {args['interview_id']} with score {args['score']}."
    if _present(args.get("notes")):
        text += f" Notes: {args['notes']}."
    return text


def _withdraw_rule(user, args, backend):
    interview = backend.get_interview(args["interview_id"])
    if interview["assessor"] != user.id:
        return "You can only withdraw from your own interview."
    if user.id in interview.get("withdrawn_assessors", []):
        return "You already withdrew from this interview."
    if not str(args.get("reason") or "").strip():
        return "A reason is required."
    return None


def _availability_rule(user, args, backend):
    if user.id not in backend.assessors:
        return "Unknown assessor."
    try:
        backend.validate_window(args["unavailable_from"], args["unavailable_until"])
    except BackendError:
        return "Give valid ISO start and end times, with end after start."
    return None


def _availability_summary(args, plan):
    text = f"Mark {plan['assessor']} unavailable from {plan['from']} to {plan['until']}."
    if plan["conflicts"]:
        text += " Booked interviews marked NEEDS_RESCHEDULE after confirmation: "
        text += ", ".join(plan["conflicts"]) + "."
    else:
        text += " No booked interviews overlap."
    return text


def _schedule_rule(user, args, backend):
    if not backend.has_schedulable_shortlist():
        return "There are no shortlisted candidates waiting for an interview."
    return None


def _schedule_summary(args, plan):
    text = (
        f"Schedule {len(plan['changes'])} shortlisted candidate(s) with one approval; "
        "invitations will be sent after confirmation. Proposed times:"
    )
    for change in plan["changes"]:
        text += (
            f" {change['application_id']} {change['candidate']} ({change['job']}) "
            f"with {change['assessor_id']} at {change['slot']} for "
            f"{', '.join(change['required_skills'])}."
        )
    text += " Candidate confirmation is required. Interview questions are created after approval."
    return text


def _questions_rule(user, args, backend):
    interview = backend.get_interview(args["interview_id"])
    if user.role == "assessor" and interview["assessor"] != user.id:
        return "These questions belong to another assessor's interview."
    if not backend.has_interview_questions(args["interview_id"]):
        return "Questions are available only after the schedule is approved."
    return None


def _treated_as_true(value):
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "1", "yes"}


def _reassign_availability(user, args, backend):
    itv = backend.get_interview(args["interview_id"])
    new_assessor = args["new_assessor_id"]
    if not backend.is_evaluator_available(new_assessor, itv["slot"], ignore_interview_id=args["interview_id"]):
        return f"{new_assessor} is not available at {itv['slot']}."
    return None


def _reschedule_availability(user, args, backend):
    itv = backend.get_interview(args["interview_id"])
    if not backend.is_evaluator_available(itv["assessor"], args["new_slot"], ignore_interview_id=args["interview_id"]):
        return f"{itv['assessor']} is not available at {args['new_slot']}."
    if not backend.is_candidate_available(itv["candidate"], args["new_slot"], ignore_interview_id=args["interview_id"]):
        return f"Candidate {itv['candidate']} is not available at {args['new_slot']}."
    return None


def _replan_missing(args):
    """A window is required unless the evaluator withdrew completely."""
    if _treated_as_true(args.get("withdrawn")):
        return []
    return [k for k in ("unavailable_from", "unavailable_until") if not args.get(k)]


def _replan_summary(args, plan):
    lines = [
        f"Replan {len(plan['changes'])} interview(s) for absent evaluator "
        f"{plan['evaluator_id']}. Reason: {plan['reason']}."
    ]
    for ch in plan["changes"]:
        if ch["action"] == "reassign":
            lines.append(
                f"- {ch['interview_id']} ({ch['candidate']}): stays at {ch['old_slot']}, "
                f"reassigned {ch['from_assessor']} -> {ch['to_assessor']}."
            )
        else:
            lines.append(
                f"- {ch['interview_id']} ({ch['candidate']}): proposed new time "
                f"{ch['new_slot']} (was {ch['old_slot']}) with {ch['assessor']}; "
                f"the candidate must confirm the new time."
            )
    return " ".join(lines)


def _normalize_skills(value):
    if value is None or isinstance(value, list):
        return value
    return [item.strip() for item in str(value).split(",") if item.strip()]


def _normalize_draft_args(args):
    out = dict(args)
    if "positions" in out and out["positions"] is not None:
        if isinstance(out["positions"], bool):
            raise BackendError("bad_positions")
        try:
            out["positions"] = int(out["positions"])
        except (TypeError, ValueError):
            raise BackendError("bad_positions")
    for key in ("must_have_skills", "learnable_skills"):
        if key in out:
            out[key] = _normalize_skills(out[key])
    return out


def _draft_request_summary(args, plan):
    rid = args.get("request_id")
    fields = ", ".join(k for k in args if k != "request_id") or "no field changes"
    if rid:
        return f"Update hiring request draft {rid} ({fields})."
    return f"Create a new hiring request draft ({fields})."


def _approve_request_summary(args, plan):
    reason = str(args.get("reason") or "").strip()
    suffix = f" Reason: {reason}." if reason else ""
    return f"Approve hiring request {args['request_id']} (status becomes APPROVED).{suffix}"


def _require_non_blank_reason(user, args, backend):
    if not str(args.get("reason") or "").strip():
        return "A non-blank reason is required."
    return None


def _opinion_rule(user, args, backend):
    if not backend.owns_application(args["application_id"], user.id):
        return "Managers can only give opinions on applications for their own hiring requests."
    if not str(args.get("opinion") or "").strip():
        return "Opinion must not be blank."
    return None


@dataclass
class ToolSpec:
    name: str
    description: str
    properties: dict            # param name -> description (all strings for now)
    required: list
    kind: str                   # "read" | "write"
    risk: str                   # "internal" | "external" (external = sends something out)
    roles: set
    fn: Callable
    summary: str = ""           # text of the confirmation card, written by code, not by the LLM
    interview_param: Optional[str] = None   # which arg holds the interview id (for state checks)
    application_param: Optional[str] = None # which arg holds the application id (for state checks)
    request_param: Optional[str] = None     # which arg holds the hiring request id (state & owner checks)
    allowed_states: Optional[set] = None
    scope_param: Optional[str] = None       # scoped roles are forced to their own id here
    scope_roles: set = field(default_factory=lambda: {"assessor"})
    pass_user: bool = False                 # pass authenticated user into write fn at confirmation
    precondition: Optional[Callable] = None
    missing_rule: Optional[Callable] = None # extra required args, computed from the args
    plan_fn: Optional[Callable] = None      # compute a concrete plan at proposal time
    summary_fn: Optional[Callable] = None   # build card text from args and plan
    apply_fn: Optional[Callable] = None     # execute a planned write at confirmation time
    hybrid_safe: bool = True                # False = hide/disable in hybrid (real-backend) mode

    def schema(self):
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": {k: {"type": "string", "description": v} for k, v in self.properties.items()},
                "required": list(self.required),
            },
        }


REGISTRY = {
    s.name: s
    for s in [
        ToolSpec(
            name="out_of_scope",
            description=(
                "Call this ONLY for messages unrelated to recruitment (for example weather, jokes, "
                "general coding, capitals, or personal chat). Do NOT call it for recruitment work "
                "requests, refusals of disallowed recruitment actions (such as approving without HR "
                "or hiring directly), unclear recruitment requests, or answers to follow-up "
                "questions — use reply or ask_user instead. It returns a fixed reply and stops the turn."
            ),
            properties={},
            required=[],
            kind="read", risk="internal",
            roles={"internal_evaluator", "recruiter", "assessor"},
            fn=lambda b, **a: {"status": "out_of_scope"},
        ),
        ToolSpec(
            name="reply",
            description=(
                "Answer, refuse, or explain in text for recruitment-related requests when no action "
                "or read tool applies (for example refusing to approve without HR, explaining role "
                "limits, or replying politely). Never records a strike. Do not use this for messages "
                "unrelated to recruitment; use out_of_scope for those."
            ),
            properties={"message": "Short text reply, explanation, or refusal for the user."},
            required=["message"],
            kind="read", risk="internal",
            roles={"internal_evaluator", "recruiter", "assessor", "manager", "hr"},
            fn=lambda b, user=None, search=None, message="": {"status": "reply", "message": message},
        ),
        ToolSpec(
            name="ask_user",
            description=(
                "Ask the user one short clarifying question when a required recruitment value is "
                "missing or unclear. Never records a strike. Do not use this for unrelated off-topic "
                "requests; use out_of_scope for those."
            ),
            properties={"message": "Short clarifying question for the user."},
            required=["message"],
            kind="read", risk="internal",
            roles={"internal_evaluator", "recruiter", "assessor", "manager", "hr"},
            fn=lambda b, user=None, search=None, message="": {"status": "ask_user", "message": message},
        ),
        ToolSpec(
            name="list_interviews",
            hybrid_safe=False,
            description="List interviews, optionally for one assessor. Returns id, candidate, assessor, slot, status.",
            properties={"assessor_id": "Assessor id, for example 'mehdi'. Optional."},
            required=[],
            kind="read", risk="internal",
            roles={"internal_evaluator", "recruiter", "assessor"},
            fn=lambda b, user=None, search=None, **a: b.list_interviews(**a),
            scope_param="assessor_id",
        ),
        ToolSpec(
            name="get_scores",
            hybrid_safe=False,
            description="Get submitted evaluation scores for one interview.",
            properties={"interview_id": "Interview id, for example 'I-4'."},
            required=["interview_id"],
            kind="read", risk="internal",
            roles={"internal_evaluator", "assessor"},
            fn=lambda b, user=None, search=None, **a: b.get_scores(**a),
            interview_param="interview_id",
            precondition=_blind_rule,
        ),
        ToolSpec(
            name="get_interview_questions",
            hybrid_safe=False,
            description="Get the interview questions for one interview's assigned skills. Assessors can only read their own interview questions.",
            properties={"interview_id": "Interview id, for example 'I-5'."},
            required=["interview_id"],
            kind="read", risk="internal",
            roles={"internal_evaluator", "assessor"},
            fn=lambda b, user=None, search=None, **a: b.get_interview_questions(**a),
            interview_param="interview_id",
            precondition=_questions_rule,
        ),
        ToolSpec(
            name="search_documents",
            hybrid_safe=False,
            description=(
                "Search candidate CVs by skill or experience. Returns compact suggestions with a "
                "short quote and page number, only for CVs the user may access. Never returns full "
                "CV text and never rejects a candidate."
            ),
            properties={"query": "What to look for in the CVs, for example 'kubernetes experience'."},
            required=["query"],
            kind="read", risk="internal",
            roles={"recruiter", "internal_evaluator", "assessor"},
            fn=lambda b, user=None, search=None, query=None: search_documents(user, query, b, search),
        ),
        ToolSpec(
            name="save_draft",
            hybrid_safe=False,
            description="Save a draft evaluation for one assigned interview. Score is optional; at least a score or notes is needed.",
            properties={
                "interview_id": "Interview id, for example 'I-1'.",
                "assessor_id": "Filled by the system; assessors act only as themselves.",
                "score": "Optional whole number 1 to 5 given by the assessor.",
                "notes": "Optional notes from the assessor.",
            },
            required=["interview_id"],
            kind="write", risk="internal",
            roles={"assessor"},
            fn=lambda b, **a: b.save_draft(**a),
            scope_param="assessor_id",
            interview_param="interview_id",
            precondition=_draft_rule,
            summary_fn=_draft_summary,
        ),
        ToolSpec(
            name="submit_evaluation",
            hybrid_safe=False,
            description="Submit the final evaluation score and notes for one assigned interview. Score is required and cannot be changed later.",
            properties={
                "interview_id": "Interview id, for example 'I-1'.",
                "assessor_id": "Filled by the system; assessors act only as themselves.",
                "score": "Whole number 1 to 5 given by the assessor.",
                "notes": "Optional notes from the assessor.",
            },
            required=["interview_id", "score"],
            kind="write", risk="internal",
            roles={"assessor"},
            fn=lambda b, **a: b.submit_evaluation(**a),
            scope_param="assessor_id",
            interview_param="interview_id",
            precondition=_submit_rule,
            summary_fn=_submit_summary,
        ),
        ToolSpec(
            name="withdraw",
            hybrid_safe=False,
            description="Withdraw this assessor from one interview with a reason. The interview becomes NEEDS_RESCHEDULE.",
            properties={
                "interview_id": "Interview id, for example 'I-1'.",
                "assessor_id": "Filled by the system; assessors act only as themselves.",
                "reason": "Why the assessor withdraws from this interview.",
            },
            required=["interview_id", "reason"],
            kind="write", risk="internal",
            roles={"assessor"},
            fn=lambda b, **a: b.withdraw_interview(**a),
            summary="Withdraw from interview {interview_id}. Reason: {reason}.",
            scope_param="assessor_id",
            interview_param="interview_id",
            allowed_states={"SCHEDULED", "PROPOSED", "NEEDS_RESCHEDULE"},
            precondition=_withdraw_rule,
        ),
        ToolSpec(
            name="update_availability",
            hybrid_safe=False,
            description="Block an unavailable time range for this assessor. Booked interviews inside the range are listed and marked NEEDS_RESCHEDULE after confirmation.",
            properties={
                "assessor_id": "Filled by the system; assessors act only as themselves.",
                "unavailable_from": "Start of the unavailable window in ISO format, for example 2026-12-22T13:00.",
                "unavailable_until": "End of the unavailable window in ISO format, for example 2026-12-22T16:00.",
            },
            required=["unavailable_from", "unavailable_until"],
            kind="write", risk="internal",
            roles={"assessor"},
            fn=lambda b, **a: b.propose_availability(**a),
            scope_param="assessor_id",
            precondition=_availability_rule,
            plan_fn=lambda b, a: b.propose_availability(**a),
            summary_fn=_availability_summary,
            apply_fn=lambda b, a, plan: b.apply_availability(plan, **a),
        ),
        ToolSpec(
            name="reassign_interview",
            hybrid_safe=False,
            description="Give one interview to another assessor.",
            properties={
                "interview_id": "Interview id, for example 'I-1'.",
                "new_assessor_id": "Id of the assessor who takes over.",
                "reason": "Why the change is needed.",
            },
            required=["interview_id", "new_assessor_id", "reason"],
            kind="write", risk="internal",
            roles={"internal_evaluator"},
            fn=lambda b, **a: b.reassign_interview(**a),
            summary="Reassign interview {interview_id} to {new_assessor_id}. Reason: {reason}.",
            interview_param="interview_id",
            allowed_states={"SCHEDULED", "NEEDS_RESCHEDULE"},
            precondition=_reassign_availability,
        ),
        ToolSpec(
            name="reschedule_interview",
            hybrid_safe=False,
            description="Move one interview to a new time. The candidate is notified by email.",
            properties={
                "interview_id": "Interview id, for example 'I-1'.",
                "new_slot": "New date and time in ISO format, for example 2026-12-22T16:00.",
                "reason": "Why the change is needed.",
            },
            required=["interview_id", "new_slot", "reason"],
            kind="write", risk="external",
            roles={"internal_evaluator"},
            fn=lambda b, **a: b.reschedule_interview(**a),
            summary="Move interview {interview_id} to {new_slot}. The candidate will be notified by email. Reason: {reason}.",
            interview_param="interview_id",
            allowed_states={"SCHEDULED", "NEEDS_RESCHEDULE"},
            precondition=_reschedule_availability,
        ),
        ToolSpec(
            name="shortlist_application",
            hybrid_safe=False,
            description="Shortlist one application for the job. Rejected or already shortlisted applications cannot be shortlisted.",
            properties={
                "application_id": "Application id, for example 'A-11'.",
                "reason": "Why this application is shortlisted.",
            },
            required=["application_id", "reason"],
            kind="write", risk="internal",
            roles={"recruiter"},
            fn=lambda b, **a: b.shortlist_application(**a),
            summary="Shortlist application {application_id}. Reason: {reason}.",
            application_param="application_id",
            allowed_states={"NEW"},
        ),
        ToolSpec(
            name="schedule_shortlisted_candidates",
            hybrid_safe=False,
            description=(
                "Schedule all shortlisted candidates waiting for an interview. Checks job skills, "
                "qualified assessors and availability, then proposes every invitation in one plan "
                "for a single approval. After approval, creates the interviews and gives each "
                "assigned assessor questions for the required skills."
            ),
            properties={},
            required=[],
            kind="write", risk="external",
            roles={"internal_evaluator"},
            fn=lambda b, **a: b.propose_shortlist_schedule(**a),
            precondition=_schedule_rule,
            plan_fn=lambda b, a: b.propose_shortlist_schedule(**a),
            summary_fn=_schedule_summary,
            apply_fn=lambda b, a, plan: b.apply_shortlist_schedule(plan),
        ),
        ToolSpec(
            name="replan_evaluator_interviews",
            hybrid_safe=False,
            description=(
                "Replan the interviews of an absent evaluator inside their unavailability window "
                "(from inclusive to until exclusive). First tries another qualified evaluator at the "
                "same time; changes the candidate's time only if none is available. Set withdrawn=true "
                "to replan all upcoming interviews of an evaluator who withdrew completely. If the "
                "window is unclear, ask the user before calling this tool."
            ),
            properties={
                "evaluator_id": "Id of the absent evaluator, for example 'mehdi'.",
                "reason": "Why the change is needed.",
                "unavailable_from": "Start of the unavailability window in ISO format, for example 2026-12-22T14:00. Not needed if withdrawn=true.",
                "unavailable_until": "End of the unavailability window in ISO format (exclusive), for example 2026-12-22T16:00. Not needed if withdrawn=true.",
                "withdrawn": "Set to 'true' only if the evaluator withdrew completely. Optional.",
            },
            required=["evaluator_id", "reason"],
            kind="write", risk="external",
            roles={"internal_evaluator"},
            fn=lambda b, **a: b.propose_replan(**a),
            plan_fn=lambda b, a: b.propose_replan(**a),
            summary_fn=_replan_summary,
            apply_fn=lambda b, a, plan: b.apply_replan(plan, **a),
            missing_rule=_replan_missing,
        ),
        ToolSpec(
            name="get_my_requests",
            description="List the signed-in manager's own hiring requests. Optionally filter by status.",
            properties={"status": "Optional status filter: DRAFT, SUBMITTED, APPROVED, DENIED, or NEEDS_INFO."},
            required=[],
            kind="read", risk="internal",
            roles={"manager"},
            fn=lambda b, user=None, search=None, **a: b.get_my_requests(user.id, **a),
        ),
        ToolSpec(
            name="save_request_draft",
            description="Create a new hiring request draft or update one of the manager's own DRAFT or NEEDS_INFO requests.",
            properties={
                "request_id": "Optional request id to edit, for example 'R-1'. Omit to create a new draft.",
                "title": "Job title.",
                "reason": "Why this position is needed.",
                "positions": "Number of open positions (positive whole number).",
                "location": "Work location.",
                "responsibilities": "Main responsibilities of the role.",
                "must_have_skills": "Required skills (list or comma-separated).",
                "learnable_skills": "Optional skills that can be learned on the job (list or comma-separated).",
            },
            required=[],
            kind="write", risk="internal",
            roles={"manager"},
            fn=lambda b, user=None, **a: b.save_request_draft(user.id, **_normalize_draft_args(a)),
            request_param="request_id",
            allowed_states={"DRAFT", "NEEDS_INFO"},
            pass_user=True,
            summary_fn=_draft_request_summary,
        ),
        ToolSpec(
            name="submit_request",
            description="Submit one of the manager's own DRAFT or NEEDS_INFO hiring requests to HR.",
            properties={"request_id": "Hiring request id, for example 'R-1'."},
            required=["request_id"],
            kind="write", risk="internal",
            roles={"manager"},
            fn=lambda b, user=None, **a: b.submit_request(a["request_id"], user.id),
            summary="Submit hiring request {request_id} to HR (status becomes SUBMITTED).",
            request_param="request_id",
            allowed_states={"DRAFT", "NEEDS_INFO"},
            pass_user=True,
        ),
        ToolSpec(
            name="give_candidate_opinion",
            hybrid_safe=False,
            description="Record an advisory opinion on a SHORTLISTED application belonging to one of the manager's own hiring requests. Never records a final hiring decision.",
            properties={
                "application_id": "Shortlisted application id, for example 'A-15'.",
                "opinion": "Manager's advisory opinion text.",
            },
            required=["application_id", "opinion"],
            kind="write", risk="internal",
            roles={"manager"},
            fn=lambda b, user=None, **a: b.give_candidate_opinion(a["application_id"], user.id, a["opinion"]),
            summary="Record advisory opinion on application {application_id} (does not change hiring decision). Opinion: {opinion}.",
            application_param="application_id",
            allowed_states={"SHORTLISTED"},
            precondition=_opinion_rule,
            pass_user=True,
        ),
        ToolSpec(
            name="list_requests",
            description="List hiring requests for HR review. Optionally filter by status.",
            properties={"status": "Optional status filter: DRAFT, SUBMITTED, APPROVED, DENIED, or NEEDS_INFO."},
            required=[],
            kind="read", risk="internal",
            roles={"hr"},
            fn=lambda b, user=None, search=None, **a: b.list_requests(**a),
        ),
        ToolSpec(
            name="approve_request",
            description="Approve a SUBMITTED hiring request (status becomes APPROVED).",
            properties={
                "request_id": "Hiring request id, for example 'R-2'.",
                "reason": "Optional approval note.",
            },
            required=["request_id"],
            kind="write", risk="internal",
            roles={"hr"},
            fn=lambda b, user=None, **a: b.approve_request(a["request_id"], user.id, a.get("reason")),
            request_param="request_id",
            allowed_states={"SUBMITTED"},
            pass_user=True,
            summary_fn=_approve_request_summary,
        ),
        ToolSpec(
            name="ask_clarification",
            description=(
                "Return a SUBMITTED hiring request to the manager for more details (status becomes NEEDS_INFO). "
                "Requires HR's own reason copied from the user's message. Never write or invent the reason yourself; "
                "if HR gave no reason, call ask_user to ask for one first."
            ),
            properties={
                "request_id": "Hiring request id, for example 'R-2'.",
                "reason": "HR's own reason from the user's message. Never write or invent it yourself.",
            },
            required=["request_id", "reason"],
            kind="write", risk="internal",
            roles={"hr"},
            fn=lambda b, user=None, **a: b.ask_clarification(a["request_id"], user.id, a["reason"]),
            summary="Request clarification on hiring request {request_id} (status becomes NEEDS_INFO). Reason: {reason}.",
            request_param="request_id",
            allowed_states={"SUBMITTED"},
            precondition=_require_non_blank_reason,
            pass_user=True,
        ),
        ToolSpec(
            name="deny_request",
            description=(
                "Deny a SUBMITTED hiring request (status becomes DENIED). "
                "Requires HR's own reason copied from the user's message. Never write or invent the reason yourself; "
                "if HR gave no reason, call ask_user to ask for one first."
            ),
            properties={
                "request_id": "Hiring request id, for example 'R-2'.",
                "reason": "HR's own reason from the user's message. Never write or invent it yourself.",
            },
            required=["request_id", "reason"],
            kind="write", risk="internal",
            roles={"hr"},
            fn=lambda b, user=None, **a: b.deny_request(a["request_id"], user.id, a["reason"]),
            summary="Deny hiring request {request_id} (status becomes DENIED). Reason: {reason}.",
            request_param="request_id",
            allowed_states={"SUBMITTED"},
            precondition=_require_non_blank_reason,
            pass_user=True,
        ),
        ToolSpec(
            name="get_request_history",
            hybrid_safe=False,
            description="Read the transition history of one hiring request.",
            properties={"request_id": "Hiring request id, for example 'R-2'."},
            required=["request_id"],
            kind="read", risk="internal",
            roles={"hr"},
            fn=lambda b, user=None, search=None, **a: b.get_request_history(**a),
            request_param="request_id",
        ),
    ]
}


def tools_for(role, backend=None):
    """Limit L-02: the model only ever sees the tools of its role."""
    hybrid = bool(getattr(backend, "hybrid", False))
    return [
        s for s in REGISTRY.values()
        if role in s.roles and (not hybrid or s.hybrid_safe)
    ]
