# Automation Design & Decisions

## How the Automation Works
1. **Lead Ingestion (`POST /leads/website`, `/leads/linkedin`, `/leads/referral`)**
   Incoming leads are validated strictly with Pydantic (`LeadCreateRequest`) for required text, valid email/phone formatting, allowed status values, and ISO dates, then stored in PostgreSQL (`leads` table) and logged in `activity_log`.
2. **Deterministic Rules Engine (`crm_logic.py`)**
   - **Duplicate Check:** Normalizes email addresses (lowercase/trimmed) and phone numbers (digits only), scanning both dedicated fields and embedded text inside notes. Matching pairs (such as `L-104` and `L-105`) are flagged with an explanation so a human reviews them—neither record is silently merged or deleted.
   - **Follow-up Reminders:** Compares `next_follow_up` against `CRM_TODAY_DATE` (`2026-12-04`). Past dates (`L-101`) are flagged overdue; missing dates (`L-102`, `L-103`, `L-105`) receive a suggested next step and date based on priority; existing dates are never overwritten unless the user explicitly approves (`overwrite_approved=true`).
   - **Priority Scoring:** Scores each lead `High`, `Medium`, or `Low` with a concise reason based on buying intent, near deadlines, overdue state, and exploratory phrasing.
3. **AI Note Assistant (`ai_assistant.py`)**
   Calls Google Gemini (`gemini-3.1-flash-lite`) via `GEMINI_API_KEY` from `.env` to extract a 1–2 line summary, buying intent, and one recommended next action from unstructured notes. If the AI API key is missing, hits HTTP `429` rate limits, or fails over the network, the error is surfaced clearly while all rule-based checks continue running.

## Why Rules vs. AI & Human-in-the-Loop
- **Rules for exact facts:** Comparing emails, normalizing phone digits, and checking calendar dates are 100% deterministic—AI should not do date arithmetic or equality checks.
- **AI for messy text:** Free-text sales notes vary wildly, so Gemini adds value by summarizing intent and recommending a concrete next step.
- **Human approval for risky actions:** Deleting duplicate leads, overwriting scheduled follow-up dates, or sending external messages are irreversible or customer-facing actions. This assistant strictly **recommends** actions and only updates CRM records after explicit user confirmation.
