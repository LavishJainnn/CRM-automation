import json
import os
from dotenv import load_dotenv
import requests
from schemas import AIAnalysisResult, LeadRecord

load_dotenv()

DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"


def _build_prompt(lead: LeadRecord) -> str:
    return (
        "You are a concise B2B sales CRM assistant. Read this lead's note and return valid JSON "
        "with exact keys: 'summary' (1-2 short sentences), 'buying_intent' (exactly one of "
        "'High', 'Medium', or 'Low'), and 'suggested_next_action' (one concrete next step).\n"
        f"Lead Name: {lead.name}\n"
        f"Company: {lead.company}\n"
        f"Source: {lead.source}\n"
        f"Status: {lead.status}\n"
        f"Latest Note: {lead.note}"
    )


def analyze_lead_note(lead: LeadRecord) -> AIAnalysisResult:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_name = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL

    if not api_key or api_key == "your_gemini_api_key_here":
        return AIAnalysisResult(
            status="error",
            error_message="GEMINI_API_KEY is missing or unset in .env. Rule-based CRM checks still ran.",
        )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    params = {"key": api_key}
    payload = {
        "contents": [{"parts": [{"text": _build_prompt(lead)}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }

    try:
        response = requests.post(url, params=params, json=payload, timeout=15)
    except requests.RequestException as exc:
        return AIAnalysisResult(
            status="error",
            error_message=f"Gemini API connection error: {exc}",
        )

    if response.status_code == 429:
        return AIAnalysisResult(
            status="error",
            error_message="Gemini API rate limit reached (HTTP 429). Try again shortly; rule-based checks still ran.",
        )

    if response.status_code != 200:
        return AIAnalysisResult(
            status="error",
            error_message=f"Gemini API returned HTTP {response.status_code}. Rule-based checks still ran.",
        )

    try:
        body = response.json()
        raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(raw_text)
        return AIAnalysisResult(
            status="ok",
            summary=str(parsed["summary"]).strip(),
            buying_intent=parsed["buying_intent"],
            suggested_next_action=str(parsed["suggested_next_action"]).strip(),
        )
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return AIAnalysisResult(
            status="error",
            error_message=f"Invalid response from Gemini API: {exc}",
        )