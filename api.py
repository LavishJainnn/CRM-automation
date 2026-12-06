from contextlib import asynccontextmanager
import os
from fastapi import FastAPI, HTTPException, Request
import database
from crm_logic import build_summary, get_today_date, refresh_saved_check_after_followup, run_all_checks
from schemas import (
    AcknowledgeDuplicateResponse,
    ApproveFollowUpRequest,
    ApproveFollowUpResponse,
    CRMChecksResponse,
    LeadCreateRequest,
    LeadRecord,
    LeadSource,
    LeadsListResponse,
    ResetResponse,
)


def _get_db_url(request: Request) -> str | None:
    return getattr(request.app.state, "database_url", None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_url = getattr(app.state, "database_url", None)
    await database.init_db(database_url=db_url)
    yield


app = FastAPI(title="Mini CRM Workflow Automation API", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/leads", response_model=LeadsListResponse)
async def list_leads(request: Request) -> LeadsListResponse:
    db_url = _get_db_url(request)
    leads = await database.get_all_leads(database_url=db_url)
    logs = await database.get_activity_logs(database_url=db_url)
    checked_map = await database.get_checked_results(database_url=db_url)
    pending_leads = [lead for lead in leads if lead.id not in checked_map]
    checked_results = [checked_map[lead.id] for lead in leads if lead.id in checked_map]
    summary = build_summary(checked_results, today=get_today_date()) if checked_results else None
    return LeadsListResponse(
        leads=leads,
        pending_leads=pending_leads,
        checked_results=checked_results,
        summary=summary,
        activity_log=logs,
    )


async def _ingest_lead(
    request: Request,
    source: LeadSource,
    payload: LeadCreateRequest,
) -> LeadRecord:
    db_url = _get_db_url(request)
    today = get_today_date()
    return await database.create_lead(
        source=source,
        payload=payload,
        default_today=today,
        database_url=db_url,
    )


@app.post("/leads/website", response_model=LeadRecord, status_code=201)
async def create_website_lead(request: Request, payload: LeadCreateRequest) -> LeadRecord:
    return await _ingest_lead(request=request, source="website", payload=payload)


@app.post("/leads/linkedin", response_model=LeadRecord, status_code=201)
async def create_linkedin_lead(request: Request, payload: LeadCreateRequest) -> LeadRecord:
    return await _ingest_lead(request=request, source="linkedin", payload=payload)


@app.post("/leads/referral", response_model=LeadRecord, status_code=201)
async def create_referral_lead(request: Request, payload: LeadCreateRequest) -> LeadRecord:
    return await _ingest_lead(request=request, source="referral", payload=payload)


@app.post("/run-checks", response_model=CRMChecksResponse)
async def run_crm_checks(request: Request) -> CRMChecksResponse:
    db_url = _get_db_url(request)
    leads = await database.get_all_leads(database_url=db_url)
    existing_logs = await database.get_activity_logs(database_url=db_url)
    existing_checks = await database.get_checked_results(database_url=db_url)
    check_response = run_all_checks(
        leads=leads,
        activity_log=existing_logs,
        existing_checks=existing_checks,
    )
    await database.save_checked_results(check_response.results, database_url=db_url)

    log_details = (
        f"Checked {check_response.summary.newly_checked_count} remaining lead(s) "
        f"(skipped {check_response.summary.skipped_checked_count} already-checked): "
        f"{check_response.summary.high_priority_count} High priority, "
        f"{check_response.summary.overdue_count} overdue, "
        f"{check_response.summary.missing_follow_up_count} missing follow-up, "
        f"{check_response.summary.duplicate_lead_count} duplicate-flagged. "
        f"AI status: {'OK' if check_response.summary.ai_available else 'Unavailable/Error'}."
    )
    await database.add_activity_log(
        action="Run CRM Checks",
        details=log_details,
        database_url=db_url,
    )
    check_response.activity_log = await database.get_activity_logs(database_url=db_url)
    return check_response


@app.post("/leads/{lead_id}/approve-followup", response_model=ApproveFollowUpResponse)
async def approve_follow_up(
    request: Request,
    lead_id: str,
    payload: ApproveFollowUpRequest,
) -> ApproveFollowUpResponse:
    db_url = _get_db_url(request)
    existing = await database.get_lead_by_id(lead_id=lead_id, database_url=db_url)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Lead '{lead_id}' not found.")

    if existing.next_follow_up is not None and not payload.overwrite_approved:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Lead '{lead_id}' already has next_follow_up={existing.next_follow_up.isoformat()}. "
                "Set overwrite_approved=true to replace it."
            ),
        )

    updated_lead = await database.update_lead_follow_up(
        lead_id=lead_id,
        new_follow_up=payload.next_follow_up,
        database_url=db_url,
    )
    checked_map = await database.get_checked_results(database_url=db_url)
    if lead_id in checked_map and updated_lead is not None:
        refreshed_check = refresh_saved_check_after_followup(
            updated_lead=updated_lead,
            existing_check=checked_map[lead_id],
        )
        await database.save_checked_results([refreshed_check], database_url=db_url)
    await database.add_activity_log(
        action="Follow-up Approved",
        details=(
            f"User approved next_follow_up={payload.next_follow_up.isoformat()} for {lead_id} "
            f"(previous: {existing.next_follow_up.isoformat() if existing.next_follow_up else 'Not set'})."
        ),
        database_url=db_url,
    )
    return ApproveFollowUpResponse(
        message=f"Follow-up date updated to {payload.next_follow_up.isoformat()} for {lead_id}.",
        lead=updated_lead,
    )


@app.post("/leads/{lead_id}/acknowledge-duplicate", response_model=AcknowledgeDuplicateResponse)
async def acknowledge_duplicate(request: Request, lead_id: str) -> AcknowledgeDuplicateResponse:
    db_url = _get_db_url(request)
    existing = await database.get_lead_by_id(lead_id=lead_id, database_url=db_url)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Lead '{lead_id}' not found.")

    await database.add_activity_log(
        action="Duplicate Reviewed",
        details=f"User reviewed duplicate flag for {lead_id} ({existing.name}) and kept records intact.",
        database_url=db_url,
    )
    checked_map = await database.get_checked_results(database_url=db_url)
    if lead_id in checked_map:
        reviewed_check = checked_map[lead_id].model_copy(update={"duplicate_reviewed": True})
        await database.save_checked_results([reviewed_check], database_url=db_url)
    return AcknowledgeDuplicateResponse(
        message=f"Duplicate warning acknowledged for {lead_id}; no records were deleted.",
        lead_id=lead_id,
    )


@app.post("/reset", response_model=ResetResponse)
async def reset_demo(request: Request) -> ResetResponse:
    db_url = _get_db_url(request)
    seeded_count = await database.reset_sample_data(database_url=db_url)
    return ResetResponse(
        message="Database reset to the 5 assignment sample leads.",
        seeded_count=seeded_count,
    )