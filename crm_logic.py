from collections import defaultdict
from datetime import date, timedelta
import os
import re
from typing import Dict, List, Optional, Tuple
from dotenv import load_dotenv
from ai_assistant import analyze_lead_note
from schemas import (
    AIAnalysisResult,
    ActivityLogEntry,
    CRMCheckSummary,
    CRMChecksResponse,
    LeadCheckResult,
    LeadRecord,
    PriorityLevel,
)

load_dotenv()

DEFAULT_TODAY_DATE = date(2026, 12, 4)


def get_today_date() -> date:
    raw_date = os.getenv("CRM_TODAY_DATE", "").strip()
    if raw_date:
        return date.fromisoformat(raw_date)
    return DEFAULT_TODAY_DATE


def extract_contact_identifiers(lead: LeadRecord) -> Tuple[Optional[str], Optional[str]]:
    raw_email = lead.email
    if not raw_email:
        email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", lead.note)
        raw_email = email_match.group(0) if email_match else None
    normalized_email = raw_email.strip().lower() if raw_email else None

    raw_phone = lead.phone
    if not raw_phone:
        phone_match = re.search(r"(?:\+?\d[\d\s\-]{7,}\d)", lead.note)
        raw_phone = phone_match.group(0) if phone_match else None
    normalized_phone = re.sub(r"\D", "", raw_phone) if raw_phone else None
    if normalized_phone and len(normalized_phone) != 12:
        normalized_phone = None

    return normalized_email, normalized_phone


def find_duplicates(leads: List[LeadRecord]) -> Dict[str, Dict[str, object]]:
    email_groups: Dict[str, List[str]] = defaultdict(list)
    phone_groups: Dict[str, List[str]] = defaultdict(list)
    identifiers_by_id: Dict[str, Tuple[Optional[str], Optional[str]]] = {}

    for lead in leads:
        email, phone = extract_contact_identifiers(lead)
        identifiers_by_id[lead.id] = (email, phone)
        if email:
            email_groups[email].append(lead.id)
        if phone:
            phone_groups[phone].append(lead.id)

    duplicate_info: Dict[str, Dict[str, object]] = {}
    for lead in leads:
        email, phone = identifiers_by_id[lead.id]
        matching_ids: List[str] = []
        reasons: List[str] = []

        if email and len(email_groups[email]) > 1:
            others = [lid for lid in email_groups[email] if lid != lead.id]
            matching_ids.extend(others)
            reasons.append(f"same email ({email}) as {', '.join(others)}")

        if phone and len(phone_groups[phone]) > 1:
            others = [lid for lid in phone_groups[phone] if lid != lead.id]
            matching_ids.extend(others)
            reasons.append(f"same phone (+{phone}) as {', '.join(others)}")

        unique_matches = sorted(set(matching_ids))
        duplicate_info[lead.id] = {
            "is_duplicate": len(unique_matches) > 0,
            "duplicate_with": unique_matches,
            "duplicate_reason": (
                f"Possible duplicate: {'; '.join(reasons)}. Kept both records for human review."
                if unique_matches
                else None
            ),
        }

    return duplicate_info


def score_lead_priority(lead: LeadRecord, follow_up_status: str, ai_buying_intent: Optional[PriorityLevel]) -> Tuple[PriorityLevel, str]:
    note_lower = lead.note.lower()

    low_signals = ["next quarter", "exploring options", "just browsing", "next year"]
    if any(signal in note_lower for signal in low_signals):
        return "Low", "Exploratory timeline ('next quarter') with no urgent buying deadline."

    high_reasons: List[str] = []
    if follow_up_status == "overdue":
        high_reasons.append("follow-up is overdue")
    if lead.status == "Qualified":
        high_reasons.append("qualified lead")
    high_keywords = {
        "demo": "requested a demo",
        "decision-maker": "decision-maker joining",
        "decision maker": "decision-maker joining",
        "next week": "needs delivery next week",
        "by monday": "near deadline (Monday)",
        "pricing": "asked for pricing",
        "20+": "high monthly volume",
    }
    for keyword, reason in high_keywords.items():
        if keyword in note_lower:
            high_reasons.append(reason)

    if high_reasons:
        unique_reasons = list(dict.fromkeys(high_reasons))
        if ai_buying_intent == "High":
            return "High", f"{'; '.join(unique_reasons).capitalize()} (AI confirms High intent)."
        return "High", f"{'; '.join(unique_reasons).capitalize()}."

    if ai_buying_intent == "High":
        return "High", "AI detected strong buying intent in the latest note."

    if "submitted the form again" in note_lower:
        return "Medium", "Repeat form submission; verify duplicate record before outreach."

    if ai_buying_intent == "Low":
        return "Low", "AI detected low buying intent in the latest note."

    return "Medium", f"Status is '{lead.status}' with moderate urgency."


def evaluate_follow_up(
    lead: LeadRecord,
    priority: PriorityLevel,
    today: date,
    ai_suggested_action: Optional[str] = None,
) -> Dict[str, object]:
    clean_ai_action = ai_suggested_action.strip() if ai_suggested_action else None
    if lead.next_follow_up is not None:
        if lead.next_follow_up < today:
            days_late = (today - lead.next_follow_up).days
            overdue_step = (
                f"Overdue by {days_late} day(s): {clean_ai_action}"
                if clean_ai_action
                else f"Overdue by {days_late} day(s): contact immediately and confirm demo/next step."
            )
            return {
                "follow_up_status": "overdue",
                "overdue_days": days_late,
                "suggested_next_step": overdue_step,
                "suggested_follow_up_date": today + timedelta(days=1),
                "requires_overwrite_approval": True,
            }
        return {
            "follow_up_status": "scheduled",
            "overdue_days": 0,
            "suggested_next_step": None,
            "suggested_follow_up_date": None,
            "requires_overwrite_approval": True,
        }

    note_lower = lead.note.lower()
    days_ahead = {"High": 1, "Medium": 2, "Low": 7}[priority]
    suggested_date = today + timedelta(days=days_ahead)

    if clean_ai_action:
        step = clean_ai_action
    elif "availability" in note_lower or "studio" in note_lower:
        step = "Share available studio slots for next week and lock in booking."
    elif "portfolio" in note_lower or "next quarter" in note_lower:
        step = "Send portfolio deck now and schedule a light check-in next week."
    elif "submitted the form again" in note_lower:
        step = "Review duplicate lead first, then reply once to confirm inquiry."
    else:
        step = "Send a short follow-up message to confirm requirements and timeline."

    return {
        "follow_up_status": "missing",
        "overdue_days": 0,
        "suggested_next_step": step,
        "suggested_follow_up_date": suggested_date,
        "requires_overwrite_approval": False,
    }


def build_summary(
    results: List[LeadCheckResult],
    today: Optional[date] = None,
    newly_checked_count: int = 0,
    skipped_checked_count: int = 0,
) -> CRMCheckSummary:
    effective_today = today or get_today_date()
    first_ai_error = next(
        (r.ai_analysis.error_message for r in results if r.ai_analysis.status == "error" and r.ai_analysis.error_message),
        None,
    )
    return CRMCheckSummary(
        today_date=effective_today,
        total_leads=len(results),
        high_priority_count=sum(1 for r in results if r.priority == "High"),
        overdue_count=sum(1 for r in results if r.follow_up_status == "overdue"),
        missing_follow_up_count=sum(1 for r in results if r.follow_up_status == "missing"),
        duplicate_lead_count=sum(1 for r in results if r.is_duplicate),
        ai_available=all(r.ai_analysis.status == "ok" for r in results) if results else True,
        ai_error=first_ai_error,
        newly_checked_count=newly_checked_count,
        skipped_checked_count=skipped_checked_count,
    )


def refresh_saved_check_after_followup(
    updated_lead: LeadRecord,
    existing_check: LeadCheckResult,
    today: Optional[date] = None,
) -> LeadCheckResult:
    effective_today = today or get_today_date()
    ai_action = (
        existing_check.ai_analysis.suggested_next_action
        if existing_check.ai_analysis.status == "ok"
        else None
    )
    follow_up_info = evaluate_follow_up(
        lead=updated_lead,
        priority=existing_check.priority,
        today=effective_today,
        ai_suggested_action=ai_action,
    )
    return existing_check.model_copy(
        update={
            "lead": updated_lead,
            "follow_up_status": str(follow_up_info["follow_up_status"]),
            "overdue_days": int(follow_up_info["overdue_days"]),
            "suggested_next_step": follow_up_info["suggested_next_step"],
            "suggested_follow_up_date": follow_up_info["suggested_follow_up_date"],
            "requires_overwrite_approval": bool(follow_up_info["requires_overwrite_approval"]),
            "follow_up_approved": True,
        }
    )


def run_all_checks(
    leads: List[LeadRecord],
    activity_log: List[ActivityLogEntry],
    today: Optional[date] = None,
    existing_checks: Optional[Dict[str, LeadCheckResult]] = None,
) -> CRMChecksResponse:
    effective_today = today or get_today_date()
    duplicates = find_duplicates(leads)
    saved_map = existing_checks or {}

    results: List[LeadCheckResult] = []
    newly_checked_count = 0
    skipped_checked_count = 0

    for lead in leads:
        dup_info = duplicates[lead.id]

        if lead.id in saved_map:
            cached = saved_map[lead.id]
            ai_action = (
                cached.ai_analysis.suggested_next_action
                if cached.ai_analysis.status == "ok"
                else None
            )
            follow_up_info = evaluate_follow_up(
                lead=lead,
                priority=cached.priority,
                today=effective_today,
                ai_suggested_action=ai_action,
            )
            results.append(
                cached.model_copy(
                    update={
                        "lead": lead,
                        "is_duplicate": bool(dup_info["is_duplicate"]),
                        "duplicate_with": list(dup_info["duplicate_with"]),
                        "duplicate_reason": dup_info["duplicate_reason"],
                        "follow_up_status": str(follow_up_info["follow_up_status"]),
                        "overdue_days": int(follow_up_info["overdue_days"]),
                        "suggested_next_step": follow_up_info["suggested_next_step"],
                        "suggested_follow_up_date": follow_up_info["suggested_follow_up_date"],
                        "requires_overwrite_approval": bool(follow_up_info["requires_overwrite_approval"]),
                    }
                )
            )
            skipped_checked_count += 1
            continue

        initial_follow_up_state = (
            "overdue"
            if (lead.next_follow_up is not None and lead.next_follow_up < effective_today)
            else ("scheduled" if lead.next_follow_up is not None else "missing")
        )
        ai_result: AIAnalysisResult = analyze_lead_note(lead)

        priority, priority_reason = score_lead_priority(
            lead=lead,
            follow_up_status=initial_follow_up_state,
            ai_buying_intent=ai_result.buying_intent if ai_result.status == "ok" else None,
        )
        follow_up_info = evaluate_follow_up(
            lead=lead,
            priority=priority,
            today=effective_today,
            ai_suggested_action=ai_result.suggested_next_action if ai_result.status == "ok" else None,
        )

        results.append(
            LeadCheckResult(
                lead=lead,
                priority=priority,
                priority_reason=priority_reason,
                is_duplicate=bool(dup_info["is_duplicate"]),
                duplicate_with=list(dup_info["duplicate_with"]),
                duplicate_reason=dup_info["duplicate_reason"],
                follow_up_status=str(follow_up_info["follow_up_status"]),
                overdue_days=int(follow_up_info["overdue_days"]),
                suggested_next_step=follow_up_info["suggested_next_step"],
                suggested_follow_up_date=follow_up_info["suggested_follow_up_date"],
                requires_overwrite_approval=bool(follow_up_info["requires_overwrite_approval"]),
                ai_analysis=ai_result,
            )
        )
        newly_checked_count += 1

    summary = build_summary(
        results=results,
        today=effective_today,
        newly_checked_count=newly_checked_count,
        skipped_checked_count=skipped_checked_count,
    )

    return CRMChecksResponse(
        summary=summary,
        results=results,
        activity_log=activity_log,
    )