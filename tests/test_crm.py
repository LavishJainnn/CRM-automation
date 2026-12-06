import asyncio
import os
import sys
from collections.abc import Generator
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from unittest.mock import MagicMock, patch
from dotenv import load_dotenv
import pytest
from fastapi.testclient import TestClient
import database
from api import app

load_dotenv()


def _get_test_db_url() -> str:
    db_url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not db_url:
        pytest.fail("Set TEST_DATABASE_URL or DATABASE_URL in .env to run pytest against PostgreSQL.")
    return db_url


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    db_url = _get_test_db_url()
    app.state.database_url = db_url
    asyncio.run(database.init_db(database_url=db_url))
    asyncio.run(database.reset_sample_data(database_url=db_url))
    with TestClient(app) as test_client:
        yield test_client


def _mock_gemini_ok_response() -> MagicMock:
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": (
                                '{"summary": "Lead shared project interest.", '
                                '"buying_intent": "Medium", '
                                '"suggested_next_action": "Send follow-up message."}'
                            )
                        }
                    ]
                }
            }
        ]
    }
    return mock_resp


def test_duplicate_pair_flagged_and_preserved(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()):
        response = client.post("/run-checks")
    assert response.status_code == 200
    body = response.json()
    by_id = {item["lead"]["id"]: item for item in body["results"]}
    assert by_id["L-104"]["is_duplicate"] is True
    assert "L-105" in by_id["L-104"]["duplicate_with"]
    assert by_id["L-105"]["is_duplicate"] is True
    assert "L-104" in by_id["L-105"]["duplicate_with"]
    assert "aarav@pixelnest.in" in by_id["L-104"]["duplicate_reason"]
    leads_resp = client.get("/leads")
    assert leads_resp.status_code == 200
    stored_ids = [lead["id"] for lead in leads_resp.json()["leads"]]
    assert "L-104" in stored_ids and "L-105" in stored_ids


def test_overdue_follow_up_detected(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRM_TODAY_DATE", "2026-12-04")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()):
        response = client.post("/run-checks")
    assert response.status_code == 200
    by_id = {item["lead"]["id"]: item for item in response.json()["results"]}
    assert by_id["L-101"]["follow_up_status"] == "overdue"
    assert by_id["L-101"]["overdue_days"] == 2
    assert by_id["L-101"]["priority"] == "High"
    assert by_id["L-101"]["requires_overwrite_approval"] is True


def test_missing_follow_up_and_no_silent_overwrite(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRM_TODAY_DATE", "2026-12-04")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()):
        check_resp = client.post("/run-checks")
    assert check_resp.status_code == 200
    by_id = {item["lead"]["id"]: item for item in check_resp.json()["results"]}
    for lead_id in ("L-102", "L-103", "L-105"):
        assert by_id[lead_id]["follow_up_status"] == "missing"
        assert by_id[lead_id]["suggested_next_step"] == "Send follow-up message."
        assert by_id[lead_id]["suggested_follow_up_date"]

    blocked_resp = client.post(
        "/leads/L-101/approve-followup",
        json={"next_follow_up": "2026-12-06", "overwrite_approved": False},
    )
    assert blocked_resp.status_code == 409

    approved_resp = client.post(
        "/leads/L-102/approve-followup",
        json={"next_follow_up": "2026-12-05", "overwrite_approved": False},
    )
    assert approved_resp.status_code == 200
    assert approved_resp.json()["lead"]["next_follow_up"] == "2026-12-05"


def test_future_and_low_urgency_leads(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRM_TODAY_DATE", "2026-12-04")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()):
        response = client.post("/run-checks")
    assert response.status_code == 200
    by_id = {item["lead"]["id"]: item for item in response.json()["results"]}
    assert by_id["L-103"]["priority"] == "Low"
    assert by_id["L-104"]["follow_up_status"] == "scheduled"
    assert by_id["L-104"]["overdue_days"] == 0
    assert by_id["L-104"]["priority"] == "High"


def test_ai_rate_limit_fallback_keeps_crm_checks_working(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    rate_limit_resp = MagicMock()
    rate_limit_resp.status_code = 429
    with patch("ai_assistant.requests.post", return_value=rate_limit_resp):
        response = client.post("/run-checks")
    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["ai_available"] is False
    assert "429" in body["summary"]["ai_error"]
    assert body["summary"]["total_leads"] == 5
    assert body["summary"]["overdue_count"] == 1
    assert body["summary"]["missing_follow_up_count"] == 3
    assert body["summary"]["duplicate_lead_count"] == 2
    by_id = {item["lead"]["id"]: item for item in body["results"]}
    assert "studio slots" in by_id["L-102"]["suggested_next_step"].lower()


def test_source_endpoints_validation_and_persistence(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    bad_resp = client.post(
        "/leads/website",
        json={
            "name": "   ",
            "company": "TestCo",
            "note": "Need pricing",
            "email": "not-an-email",
        },
    )
    assert bad_resp.status_code == 422

    web_resp = client.post(
        "/leads/website",
        json={
            "name": "Sana Verma",
            "company": "WaveMedia",
            "status": "New",
            "note": "Needs pricing for 12 episodes next week.",
            "email": "sana@wavemedia.in",
            "phone": "+91 98222 11100",
        },
    )
    assert web_resp.status_code == 201
    assert web_resp.json()["id"] == "L-106"
    assert web_resp.json()["source"] == "website"

    li_resp = client.post(
        "/leads/linkedin",
        json={
            "name": "Rohan Das",
            "company": "PulseAudio",
            "status": "Contacted",
            "note": "Exploring options for next quarter.",
            "email": "rohan@pulseaudio.in",
        },
    )
    assert li_resp.status_code == 201
    assert li_resp.json()["id"] == "L-107"
    assert li_resp.json()["source"] == "linkedin"

    ref_resp = client.post(
        "/leads/referral",
        json={
            "name": "Aarav Mehta",
            "company": "PixelNest Studio",
            "status": "New",
            "note": "Referred by partner for podcast setup.",
            "email": "aarav@pixelnest.in",
            "referred_by": "Kabir Shah",
        },
    )
    assert ref_resp.status_code == 201
    assert ref_resp.json()["id"] == "L-108"
    assert ref_resp.json()["source"] == "referral"
    assert "Referred by: Kabir Shah" in ref_resp.json()["note"]

    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()):
        checks = client.post("/run-checks")
    assert checks.status_code == 200
    assert checks.json()["summary"]["total_leads"] == 8
    by_id = {item["lead"]["id"]: item for item in checks.json()["results"]}
    assert by_id["L-108"]["is_duplicate"] is True
    assert "L-104" in by_id["L-108"]["duplicate_with"]


def test_incremental_crm_checks_only_processes_remaining_leads(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    before = client.get("/leads")
    assert before.status_code == 200
    assert len(before.json()["pending_leads"]) == 5
    assert len(before.json()["checked_results"]) == 0

    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()) as mock_post:
        first_run = client.post("/run-checks")
    assert first_run.status_code == 200
    assert mock_post.call_count == 5
    assert first_run.json()["summary"]["newly_checked_count"] == 5
    assert first_run.json()["summary"]["skipped_checked_count"] == 0

    add_resp = client.post(
        "/leads/website",
        json={
            "name": "Neha Kapoor",
            "company": "Horizon Labs",
            "status": "New",
            "note": "Needs pricing for 10 episodes next week.",
            "email": "neha@horizonlabs.in",
        },
    )
    assert add_resp.status_code == 201
    assert add_resp.json()["id"] == "L-106"

    mid = client.get("/leads")
    assert mid.status_code == 200
    assert [lead["id"] for lead in mid.json()["pending_leads"]] == ["L-106"]
    assert len(mid.json()["checked_results"]) == 5

    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()) as mock_post_second:
        second_run = client.post("/run-checks")
    assert second_run.status_code == 200
    assert mock_post_second.call_count == 1
    assert second_run.json()["summary"]["newly_checked_count"] == 1
    assert second_run.json()["summary"]["skipped_checked_count"] == 5
    assert second_run.json()["summary"]["total_leads"] == 6

    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()) as mock_post_third:
        third_run = client.post("/run-checks")
    assert third_run.status_code == 200
    assert mock_post_third.call_count == 0
    assert third_run.json()["summary"]["newly_checked_count"] == 0
    assert third_run.json()["summary"]["skipped_checked_count"] == 6

    after = client.get("/leads")
    assert after.status_code == 200
    assert after.json()["pending_leads"] == []
    assert len(after.json()["checked_results"]) == 6


def test_solved_state_persists_on_approval_and_duplicate_review(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CRM_TODAY_DATE", "2026-12-04")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    with patch("ai_assistant.requests.post", return_value=_mock_gemini_ok_response()):
        client.post("/run-checks")

    approve_resp = client.post(
        "/leads/L-102/approve-followup",
        json={"next_follow_up": "2026-12-06", "overwrite_approved": False},
    )
    assert approve_resp.status_code == 200

    ack_resp = client.post("/leads/L-104/acknowledge-duplicate")
    assert ack_resp.status_code == 200

    leads_resp = client.get("/leads")
    assert leads_resp.status_code == 200
    by_id = {item["lead"]["id"]: item for item in leads_resp.json()["checked_results"]}
    assert by_id["L-102"]["follow_up_status"] == "scheduled"
    assert by_id["L-102"]["follow_up_approved"] is True
    assert by_id["L-104"]["duplicate_reviewed"] is True
    assert by_id["L-104"]["follow_up_status"] == "scheduled"