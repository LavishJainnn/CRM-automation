import calendar
from collections import defaultdict
from datetime import date
import html
import os
from dotenv import load_dotenv
import requests
import streamlit as st
from schemas import (
    ApproveFollowUpRequest,
    CRMChecksResponse,
    LeadCreateRequest,
    LeadsListResponse,
)

load_dotenv()

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TODAY_LABEL = os.getenv("CRM_TODAY_DATE", "2026-12-04")
TODAY_DATE = date.fromisoformat(TODAY_LABEL)

st.set_page_config(page_title="CRM Assistant", layout="wide")

st.markdown(
    """
    <style>
    .block-container {
        max-width: 1080px;
        padding-top: 2rem;
        padding-bottom: 3rem;
        font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;
    }
    .crm-header {
        margin-bottom: 0.25rem;
    }
    .crm-subtitle {
        color: #6e6e73;
        font-size: 0.92rem;
        margin-bottom: 1.25rem;
    }
    .pill {
        display: inline-block;
        padding: 0.18rem 0.6rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-right: 0.35rem;
    }
    .pill-high { background: rgba(255, 59, 48, 0.14); color: #ff453a; }
    .pill-medium { background: rgba(255, 159, 10, 0.16); color: #ff9f0a; }
    .pill-low { background: rgba(142, 142, 147, 0.18); color: #8e8e93; }
    .pill-ok { background: rgba(52, 199, 89, 0.16); color: #30d158; }
    .pill-neutral { background: rgba(120, 120, 128, 0.14); color: inherit; }
    .note-box {
        padding: 0.75rem 0.95rem;
        border-radius: 10px;
        background: rgba(120, 120, 128, 0.08);
        margin: 0.6rem 0;
        font-size: 0.94rem;
        line-height: 1.45;
    }
    .ai-box {
        padding: 0.75rem 0.95rem;
        border-radius: 10px;
        border: 1px solid rgba(10, 132, 255, 0.24);
        background: rgba(10, 132, 255, 0.06);
        margin-top: 0.65rem;
        font-size: 0.9rem;
        line-height: 1.5;
    }
    .cal-table {
        width: 100%;
        border-collapse: separate;
        border-spacing: 6px;
        table-layout: fixed;
    }
    .cal-table th {
        text-align: center;
        font-size: 0.78rem;
        font-weight: 600;
        color: #8e8e93;
        padding-bottom: 0.35rem;
    }
    .cal-cell {
        vertical-align: top;
        height: 98px;
        padding: 0.45rem;
        border-radius: 10px;
        border: 1px solid rgba(120, 120, 128, 0.18);
        background: rgba(120, 120, 128, 0.04);
    }
    .cal-cell-empty {
        border: none;
        background: transparent;
    }
    .cal-cell-today {
        border: 1.5px solid #0a84ff;
        background: rgba(10, 132, 255, 0.06);
    }
    .cal-day-num {
        font-size: 0.82rem;
        font-weight: 600;
        margin-bottom: 0.3rem;
    }
    .cal-event {
        display: block;
        padding: 0.18rem 0.4rem;
        border-radius: 6px;
        font-size: 0.73rem;
        font-weight: 500;
        margin-bottom: 0.22rem;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .cal-event-overdue { background: rgba(255, 59, 48, 0.16); color: #ff453a; }
    .cal-event-upcoming { background: rgba(52, 199, 89, 0.16); color: #30d158; }
    </style>
    """,
    unsafe_allow_html=True,
)


def api_request(method: str, path: str, json_body: dict | None = None) -> dict | None:
    session = requests.Session()
    if "127.0.0.1" in API_BASE_URL or "localhost" in API_BASE_URL:
        session.trust_env = False
    try:
        resp = session.request(method, f"{API_BASE_URL}{path}", json=json_body, timeout=30)
    except requests.RequestException as exc:
        st.error(f"Could not connect to FastAPI at {API_BASE_URL}: {exc}")
        return None
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except ValueError:
            detail = resp.text
        st.error(f"Request error ({resp.status_code}): {detail}")
        return None
    return resp.json()


def is_solved_lead(item) -> bool:
    return item.follow_up_status == "scheduled" and (not item.is_duplicate or item.duplicate_reviewed)


def priority_pill(priority: str) -> str:
    cls = {"High": "pill-high", "Medium": "pill-medium", "Low": "pill-low"}.get(priority, "pill-neutral")
    return f'<span class="pill {cls}">{html.escape(priority)} Priority</span>'


def render_lead_card(item, show_actions: bool = True) -> None:
    lead = item.lead
    solved = is_solved_lead(item)
    with st.container(border=True):
        top_left, top_right = st.columns([3, 2.2])
        with top_left:
            st.markdown(f"#### {lead.id} · {lead.name}")
            st.caption(f"{lead.company} · Last contact: {lead.last_contact or 'Not set'} · Next follow-up: {lead.next_follow_up or 'Not set'}")
        with top_right:
            solved_badge = '<span class="pill pill-ok">Approved / Solved</span>' if solved else ""
            st.markdown(
                f'<div style="text-align:right;">'
                f'{solved_badge}'
                f'{priority_pill(item.priority)}'
                f'<span class="pill pill-neutral">{html.escape(lead.source.title())}</span>'
                f'<span class="pill pill-neutral">{html.escape(lead.status)}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )

        st.markdown(f'<div class="note-box">{html.escape(lead.note)}</div>', unsafe_allow_html=True)
        st.caption(f"**Priority Reason:** {item.priority_reason}")

        if item.is_duplicate:
            if item.duplicate_reviewed:
                st.success(f"**Duplicate Reviewed:** {item.duplicate_reason}")
            elif show_actions:
                dup_col, btn_col = st.columns([4, 1.3])
                with dup_col:
                    st.error(item.duplicate_reason)
                with btn_col:
                    if st.button("Keep Both", key=f"dup_{lead.id}", width="stretch"):
                        ack = api_request("POST", f"/leads/{lead.id}/acknowledge-duplicate")
                        if ack is not None:
                            st.session_state["status_notice"] = ack["message"]
                            st.rerun()
            else:
                st.error(item.duplicate_reason)

        if item.follow_up_status == "overdue":
            st.error(f"**Overdue Follow-up:** {item.suggested_next_step}")
        elif item.follow_up_status == "missing":
            st.warning(f"**Missing Follow-up:** {item.suggested_next_step}")
        else:
            label = "Approved & Scheduled" if item.follow_up_approved else "Scheduled"
            st.success(f"**{label}:** Next follow-up on {lead.next_follow_up}.")

        if show_actions and item.suggested_follow_up_date is not None:
            d_col, b_col = st.columns([2, 1])
            with d_col:
                chosen_date = st.date_input(
                    "Follow-up date",
                    value=item.suggested_follow_up_date,
                    key=f"date_{lead.id}",
                    label_visibility="collapsed",
                )
            with b_col:
                approve_clicked = st.button("Approve Follow-up", key=f"approve_{lead.id}", width="stretch")

            overwrite_ok = False
            if item.requires_overwrite_approval:
                overwrite_ok = st.checkbox(
                    f"Confirm replacing existing date ({lead.next_follow_up})",
                    key=f"overwrite_{lead.id}",
                )

            if approve_clicked:
                req = ApproveFollowUpRequest(next_follow_up=chosen_date, overwrite_approved=overwrite_ok)
                approved = api_request("POST", f"/leads/{lead.id}/approve-followup", req.model_dump(mode="json"))
                if approved is not None:
                    st.session_state["status_notice"] = approved["message"]
                    st.rerun()

        if item.ai_analysis.status == "ok":
            st.markdown(
                f'<div class="ai-box">'
                f'<strong>AI Summary:</strong> {html.escape(item.ai_analysis.summary or "")}<br>'
                f'<strong>Buying Intent:</strong> {html.escape(item.ai_analysis.buying_intent or "")} · '
                f'<strong>Next Action:</strong> {html.escape(item.ai_analysis.suggested_next_action or "")}'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.caption(f"AI Assistant unavailable: {item.ai_analysis.error_message}")


def render_calendar_view(leads) -> None:
    scheduled_leads = [lead for lead in leads if lead.next_follow_up is not None]
    by_date = defaultdict(list)
    for lead in scheduled_leads:
        by_date[lead.next_follow_up].append(lead)

    month_options = sorted(
        {(TODAY_DATE.year, TODAY_DATE.month)}
        | {(lead.next_follow_up.year, lead.next_follow_up.month) for lead in scheduled_leads}
    )
    default_index = month_options.index((TODAY_DATE.year, TODAY_DATE.month))

    selected_ym = st.selectbox(
        "Select Month",
        options=month_options,
        index=default_index,
        format_func=lambda ym: date(ym[0], ym[1], 1).strftime("%B %Y"),
    )

    year, month = selected_ym
    cal = calendar.Calendar(firstweekday=6)
    weeks = cal.monthdatescalendar(year, month)

    rows_html = ""
    for week in weeks:
        cells_html = ""
        for day_date in week:
            if day_date.month != month:
                cells_html += '<td class="cal-cell cal-cell-empty"></td>'
                continue
            cell_cls = "cal-cell cal-cell-today" if day_date == TODAY_DATE else "cal-cell"
            today_tag = " · Today" if day_date == TODAY_DATE else ""
            events_html = ""
            for lead in by_date.get(day_date, []):
                evt_cls = "cal-event-overdue" if day_date < TODAY_DATE else "cal-event-upcoming"
                label = html.escape(f"{lead.id} {lead.name}")
                events_html += f'<span class="cal-event {evt_cls}" title="{html.escape(lead.company)}">{label}</span>'
            cells_html += (
                f'<td class="{cell_cls}">'
                f'<div class="cal-day-num">{day_date.day}{today_tag}</div>'
                f'{events_html}'
                f'</td>'
            )
        rows_html += f"<tr>{cells_html}</tr>"

    calendar_html = (
        '<table class="cal-table">'
        '<thead><tr><th>Sun</th><th>Mon</th><th>Tue</th><th>Wed</th><th>Thu</th><th>Fri</th><th>Sat</th></tr></thead>'
        f'<tbody>{rows_html}</tbody>'
        '</table>'
    )
    st.markdown(calendar_html, unsafe_allow_html=True)

    st.subheader(f"Scheduled Follow-ups ({len(scheduled_leads)})")
    if not scheduled_leads:
        st.info("No follow-up dates are scheduled yet.")
    else:
        ordered = sorted(scheduled_leads, key=lambda item: (item.next_follow_up, item.id))
        st.dataframe(
            [
                {
                    "Follow-up Date": str(lead.next_follow_up),
                    "Schedule State": "Overdue" if lead.next_follow_up < TODAY_DATE else "Upcoming",
                    "ID": lead.id,
                    "Lead": lead.name,
                    "Company": lead.company,
                    "Status": lead.status,
                    "Note": lead.note,
                }
                for lead in ordered
            ],
            width="stretch",
            hide_index=True,
        )


head_left, head_right = st.columns([2.6, 2.4])
with head_left:
    st.markdown('<h1 class="crm-header">CRM Assistant</h1>', unsafe_allow_html=True)
    st.markdown(f'<div class="crm-subtitle">Today: {html.escape(TODAY_LABEL)} · Smart lead triage &amp; follow-up review</div>', unsafe_allow_html=True)
with head_right:
    st.write("")
    btn_run, btn_refresh, btn_reset = st.columns([1.4, 1, 0.9])
    with btn_run:
        if st.button("Run CRM checks", type="primary", width="stretch"):
            data = api_request("POST", "/run-checks")
            if data is not None:
                parsed = CRMChecksResponse.model_validate(data)
                st.session_state["status_notice"] = (
                    f"Checked {parsed.summary.newly_checked_count} remaining lead(s) "
                    f"(skipped {parsed.summary.skipped_checked_count} already-checked)."
                )
                st.rerun()
    with btn_refresh:
        if st.button("Refresh", width="stretch"):
            st.session_state["status_notice"] = "Refreshed leads from database."
            st.rerun()
    with btn_reset:
        if st.button("Reset", width="stretch"):
            reset_data = api_request("POST", "/reset")
            if reset_data is not None:
                st.session_state["status_notice"] = reset_data["message"]
                st.rerun()

status_notice = st.session_state.pop("status_notice", None)
if status_notice:
    st.info(status_notice)

leads_payload: LeadsListResponse | None = None
raw_leads = api_request("GET", "/leads")
if raw_leads is not None:
    leads_payload = LeadsListResponse.model_validate(raw_leads)

checked_results = leads_payload.checked_results if leads_payload is not None else []
solved_results = [item for item in checked_results if is_solved_lead(item)]
solved_label = f"Solved / Approved ({len(solved_results)})" if checked_results else "Solved / Approved"

tab_overview, tab_solved, tab_calendar, tab_add, tab_logs = st.tabs(
    ["Overview", solved_label, "Follow-up Calendar", "Add Lead", "Activity Log"]
)

with tab_overview:
    if leads_payload is not None:
        pending_leads = leads_payload.pending_leads
        summary = leads_payload.summary

        if pending_leads:
            st.subheader(f"Pending CRM Checks ({len(pending_leads)})")
            st.caption("These leads have not been processed yet. Click Run CRM checks to analyze only these remaining leads.")
            st.dataframe(
                [
                    {
                        "ID": lead.id,
                        "Name": lead.name,
                        "Company": lead.company,
                        "Source": lead.source,
                        "Status": lead.status,
                        "Last Contact": str(lead.last_contact) if lead.last_contact else "Not set",
                        "Next Follow-up": str(lead.next_follow_up) if lead.next_follow_up else "Not set",
                        "Note": lead.note,
                    }
                    for lead in pending_leads
                ],
                width="stretch",
                hide_index=True,
            )

        if checked_results and summary is not None:
            st.subheader(f"Processed CRM Checks ({len(checked_results)})")
            if not summary.ai_available and summary.ai_error:
                st.warning(f"AI Assistant Notice: {summary.ai_error}")

            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Checked Leads", summary.total_leads)
            c2.metric("High Priority", summary.high_priority_count)
            c3.metric("Overdue", summary.overdue_count)
            c4.metric("Missing Date", summary.missing_follow_up_count)
            c5.metric("Solved", len(solved_results))

            view_filter = st.segmented_control(
                "Filter leads",
                ["Needs Action", "All", "High Priority", "Duplicates"],
                default="Needs Action",
                label_visibility="collapsed",
            )

            filtered = checked_results
            if view_filter == "Needs Action":
                filtered = [r for r in filtered if not is_solved_lead(r)]
            elif view_filter == "High Priority":
                filtered = [r for r in filtered if r.priority == "High"]
            elif view_filter == "Duplicates":
                filtered = [r for r in filtered if r.is_duplicate]

            if not filtered:
                st.info("No leads need action right now. Check the Solved / Approved tab for completed leads.")
            for item in filtered:
                render_lead_card(item, show_actions=True)
        elif not pending_leads:
            st.info("No leads in database yet.")

with tab_solved:
    if not solved_results:
        st.info("No solved or approved leads yet. Approve a follow-up date or review a duplicate flag to move leads here.")
    else:
        st.caption("Leads with a scheduled/approved follow-up date and no unresolved duplicate warnings.")
        for item in solved_results:
            render_lead_card(item, show_actions=False)

with tab_calendar:
    if leads_payload is None:
        st.info("Unable to load scheduled follow-ups.")
    else:
        render_calendar_view(leads_payload.leads)

with tab_add:
    with st.form("add_lead_form", clear_on_submit=True):
        st.subheader("New Lead")
        source = st.segmented_control("Source", ["website", "linkedin", "referral"], default="website") or "website"
        left_col, right_col = st.columns(2)
        with left_col:
            name = st.text_input("Full Name", placeholder="Neha Kapoor")
            company = st.text_input("Company", placeholder="Horizon Labs")
            email = st.text_input("Email", placeholder="neha@horizonlabs.in")
        with right_col:
            status = st.selectbox("Status", ["New", "Contacted", "Qualified", "Converted", "Closed"])
            phone = st.text_input("Phone", placeholder="+91 98111 22334")
            referred_by = st.text_input("Referred By (optional)", placeholder="Kabir Shah")
        note = st.text_area("Latest Note", placeholder="Needs pricing for 10 episodes next week.")
        set_date = st.checkbox("Set initial follow-up date")
        follow_up_val = st.date_input("Follow-up Date", value=date(2026, 12, 6))
        submitted = st.form_submit_button("Add Lead", type="primary")

        if submitted:
            try:
                payload = LeadCreateRequest(
                    name=name,
                    company=company,
                    status=status,
                    note=note,
                    email=email or None,
                    phone=phone or None,
                    next_follow_up=follow_up_val if set_date else None,
                    referred_by=referred_by or None,
                )
            except Exception as exc:
                st.error(f"Validation error: {exc}")
            else:
                created = api_request("POST", f"/leads/{source}", payload.model_dump(mode="json"))
                if created is not None:
                    st.session_state["status_notice"] = (
                        f"Added {created['id']} ({created['name']}) via /leads/{source}. "
                        "It now appears in Pending CRM Checks under Overview."
                    )
                    st.rerun()

with tab_logs:
    logs = leads_payload.activity_log if leads_payload is not None else []
    if not logs:
        st.info("No activity recorded yet.")
    else:
        st.dataframe(
            [
                {"Time": entry.created_at, "Action": entry.action, "Details": entry.details}
                for entry in logs
            ],
            width="stretch",
            hide_index=True,
        )
