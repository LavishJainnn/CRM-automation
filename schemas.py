from datetime import date
from typing import List, Literal, Optional
import re
from pydantic import BaseModel, Field, field_validator

LeadSource = Literal["website", "linkedin", "referral"]
LeadStatus = Literal["New", "Contacted", "Qualified", "Converted", "Closed"]
PriorityLevel = Literal["High", "Medium", "Low"]


class LeadCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    company: str = Field(..., min_length=1, max_length=120)
    status: LeadStatus = "New"
    note: str = Field(..., min_length=1, max_length=2000)
    email: Optional[str] = Field(default=None, max_length=254)
    phone: Optional[str] = Field(default=None, max_length=30)
    last_contact: Optional[date] = None
    next_follow_up: Optional[date] = None
    referred_by: Optional[str] = Field(default=None, max_length=120)

    @field_validator("name", "company", "note")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank or whitespace only.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", cleaned):
            raise ValueError("Invalid email address format.")
        return cleaned

    @field_validator("phone")
    @classmethod
    def validate_phone_format(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) < 7:
            raise ValueError("Phone number must contain at least 7 digits.")
        return cleaned

    @field_validator("referred_by")
    @classmethod
    def validate_referred_by(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class LeadRecord(BaseModel):
    id: str
    name: str
    company: str
    source: LeadSource
    status: LeadStatus
    note: str
    email: Optional[str] = None
    phone: Optional[str] = None
    last_contact: Optional[date] = None
    next_follow_up: Optional[date] = None


class AIAnalysisResult(BaseModel):
    status: Literal["ok", "error"]
    summary: Optional[str] = None
    buying_intent: Optional[PriorityLevel] = None
    suggested_next_action: Optional[str] = None
    error_message: Optional[str] = None


class LeadCheckResult(BaseModel):
    lead: LeadRecord
    priority: PriorityLevel
    priority_reason: str
    is_duplicate: bool
    duplicate_with: List[str]
    duplicate_reason: Optional[str] = None
    follow_up_status: Literal["overdue", "missing", "scheduled"]
    overdue_days: int = Field(default=0, ge=0)
    suggested_next_step: Optional[str] = None
    suggested_follow_up_date: Optional[date] = None
    requires_overwrite_approval: bool = False
    follow_up_approved: bool = False
    duplicate_reviewed: bool = False
    ai_analysis: AIAnalysisResult


class CRMCheckSummary(BaseModel):
    today_date: date
    total_leads: int = Field(..., ge=0)
    high_priority_count: int = Field(..., ge=0)
    overdue_count: int = Field(..., ge=0)
    missing_follow_up_count: int = Field(..., ge=0)
    duplicate_lead_count: int = Field(..., ge=0)
    ai_available: bool
    ai_error: Optional[str] = None
    newly_checked_count: int = Field(default=0, ge=0)
    skipped_checked_count: int = Field(default=0, ge=0)


class ActivityLogEntry(BaseModel):
    id: int
    action: str
    details: str
    created_at: str


class CRMChecksResponse(BaseModel):
    summary: CRMCheckSummary
    results: List[LeadCheckResult]
    activity_log: List[ActivityLogEntry]


class LeadsListResponse(BaseModel):
    leads: List[LeadRecord]
    pending_leads: List[LeadRecord] = Field(default_factory=list)
    checked_results: List[LeadCheckResult] = Field(default_factory=list)
    summary: Optional[CRMCheckSummary] = None
    activity_log: List[ActivityLogEntry]


class ApproveFollowUpRequest(BaseModel):
    next_follow_up: date
    overwrite_approved: bool = False


class ApproveFollowUpResponse(BaseModel):
    message: str
    lead: LeadRecord


class AcknowledgeDuplicateResponse(BaseModel):
    message: str
    lead_id: str


class ResetResponse(BaseModel):
    message: str
    seeded_count: int