import os
from datetime import date
from typing import Dict, List, Optional
import asyncpg
from dotenv import load_dotenv
from schemas import ActivityLogEntry, LeadCheckResult, LeadCreateRequest, LeadRecord, LeadSource

load_dotenv()

SAMPLE_LEADS = [
    {
        "id": "L-101",
        "name": "Kabir Shah",
        "company": "BrightPath Consulting",
        "source": "referral",
        "status": "Qualified",
        "note": "Wants a demo by Monday, 7 Dec. The decision-maker will join.",
        "email": None,
        "phone": None,
        "last_contact": date(2026, 12, 1),
        "next_follow_up": date(2026, 12, 2),
    },
    {
        "id": "L-102",
        "name": "Mira Joshi",
        "company": "EchoWorks",
        "source": "website",
        "status": "New",
        "note": "Needs a studio for 4 sessions next week. Asked about availability.",
        "email": None,
        "phone": None,
        "last_contact": date(2026, 12, 4),
        "next_follow_up": None,
    },
    {
        "id": "L-103",
        "name": "Riya Shah",
        "company": "Northstar Media",
        "source": "linkedin",
        "status": "Contacted",
        "note": "Exploring options for next quarter. Asked for a portfolio.",
        "email": None,
        "phone": None,
        "last_contact": date(2026, 11, 20),
        "next_follow_up": None,
    },
    {
        "id": "L-104",
        "name": "Aarav Mehta",
        "company": "PixelNest Studio",
        "source": "website",
        "status": "New",
        "note": "Wants 20+ podcast episodes per month and asked for pricing. aarav@pixelnest.in | +91 98765 43210",
        "email": "aarav@pixelnest.in",
        "phone": "+91 98765 43210",
        "last_contact": date(2026, 12, 3),
        "next_follow_up": date(2026, 12, 5),
    },
    {
        "id": "L-105",
        "name": "Aarav Mehta",
        "company": "PixelNest Studio",
        "source": "website",
        "status": "New",
        "note": "Submitted the form again. aarav@pixelnest.in | +91 98765 43210",
        "email": "aarav@pixelnest.in",
        "phone": "+91 98765 43210",
        "last_contact": date(2026, 12, 4),
        "next_follow_up": None,
    },
]


def get_database_url(database_url: Optional[str] = None) -> str:
    resolved_url = database_url or os.getenv("DATABASE_URL")
    if not resolved_url:
        raise RuntimeError("DATABASE_URL is not set. Add it to your .env file.")
    return resolved_url


async def get_connection(database_url: Optional[str] = None) -> asyncpg.Connection:
    return await asyncpg.connect(get_database_url(database_url))


def _row_to_lead(row: asyncpg.Record) -> LeadRecord:
    return LeadRecord(
        id=row["id"],
        name=row["name"],
        company=row["company"],
        source=row["source"],
        status=row["status"],
        note=row["note"],
        email=row["email"],
        phone=row["phone"],
        last_contact=row["last_contact"],
        next_follow_up=row["next_follow_up"],
    )


async def _insert_sample_leads(conn: asyncpg.Connection) -> None:
    for item in SAMPLE_LEADS:
        await conn.execute(
            """
            INSERT INTO leads (
                id, name, company, source, status, note, email, phone, last_contact, next_follow_up
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
            """,
            item["id"],
            item["name"],
            item["company"],
            item["source"],
            item["status"],
            item["note"],
            item["email"],
            item["phone"],
            item["last_contact"],
            item["next_follow_up"],
        )


async def init_db(database_url: Optional[str] = None) -> None:
    conn = await get_connection(database_url)
    try:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                company TEXT NOT NULL,
                source TEXT NOT NULL,
                status TEXT NOT NULL,
                note TEXT NOT NULL,
                email TEXT,
                phone TEXT,
                last_contact DATE,
                next_follow_up DATE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS activity_log (
                id SERIAL PRIMARY KEY,
                action TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS lead_checks (
                lead_id TEXT PRIMARY KEY REFERENCES leads(id) ON DELETE CASCADE,
                result_json TEXT NOT NULL,
                checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        existing_count = await conn.fetchval("SELECT COUNT(*) FROM leads")
        if existing_count == 0:
            await _insert_sample_leads(conn)
            await conn.execute(
                "INSERT INTO activity_log (action, details) VALUES ($1, $2)",
                "Database Seeded",
                "Initialized PostgreSQL with the 5 assignment sample leads (L-101 to L-105).",
            )
    finally:
        await conn.close()


async def get_all_leads(database_url: Optional[str] = None) -> List[LeadRecord]:
    conn = await get_connection(database_url)
    try:
        rows = await conn.fetch(
            """
            SELECT id, name, company, source, status, note, email, phone, last_contact, next_follow_up
            FROM leads
            ORDER BY id ASC
            """
        )
        return [_row_to_lead(row) for row in rows]
    finally:
        await conn.close()


async def get_lead_by_id(lead_id: str, database_url: Optional[str] = None) -> Optional[LeadRecord]:
    conn = await get_connection(database_url)
    try:
        row = await conn.fetchrow(
            """
            SELECT id, name, company, source, status, note, email, phone, last_contact, next_follow_up
            FROM leads
            WHERE id = $1
            """,
            lead_id,
        )
        if row is None:
            return None
        return _row_to_lead(row)
    finally:
        await conn.close()


async def _next_lead_id(conn: asyncpg.Connection) -> str:
    rows = await conn.fetch("SELECT id FROM leads")
    max_num = 100
    for row in rows:
        parts = row["id"].split("-")
        if len(parts) == 2 and parts[1].isdigit():
            max_num = max(max_num, int(parts[1]))
    return f"L-{max_num + 1}"


async def create_lead(
    source: LeadSource,
    payload: LeadCreateRequest,
    default_today: date,
    database_url: Optional[str] = None,
) -> LeadRecord:
    conn = await get_connection(database_url)
    try:
        async with conn.transaction():
            new_id = await _next_lead_id(conn)
            final_note = payload.note
            if payload.referred_by:
                final_note = f"{final_note} (Referred by: {payload.referred_by})"
            contact_date = payload.last_contact or default_today
            row = await conn.fetchrow(
                """
                INSERT INTO leads (
                    id, name, company, source, status, note, email, phone, last_contact, next_follow_up
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                RETURNING id, name, company, source, status, note, email, phone, last_contact, next_follow_up
                """,
                new_id,
                payload.name,
                payload.company,
                source,
                payload.status,
                final_note,
                payload.email,
                payload.phone,
                contact_date,
                payload.next_follow_up,
            )
            await conn.execute(
                "INSERT INTO activity_log (action, details) VALUES ($1, $2)",
                f"Lead Added ({source})",
                f"Created {new_id} ({payload.name}, {payload.company}) via {source} endpoint.",
            )
        return _row_to_lead(row)
    finally:
        await conn.close()


async def update_lead_follow_up(
    lead_id: str,
    new_follow_up: date,
    database_url: Optional[str] = None,
) -> Optional[LeadRecord]:
    conn = await get_connection(database_url)
    try:
        row = await conn.fetchrow(
            """
            UPDATE leads
            SET next_follow_up = $2
            WHERE id = $1
            RETURNING id, name, company, source, status, note, email, phone, last_contact, next_follow_up
            """,
            lead_id,
            new_follow_up,
        )
        if row is None:
            return None
        return _row_to_lead(row)
    finally:
        await conn.close()


async def add_activity_log(
    action: str,
    details: str,
    database_url: Optional[str] = None,
) -> ActivityLogEntry:
    conn = await get_connection(database_url)
    try:
        row = await conn.fetchrow(
            """
            INSERT INTO activity_log (action, details)
            VALUES ($1, $2)
            RETURNING id, action, details, created_at
            """,
            action,
            details,
        )
        return ActivityLogEntry(
            id=row["id"],
            action=row["action"],
            details=row["details"],
            created_at=row["created_at"].isoformat(),
        )
    finally:
        await conn.close()


async def get_activity_logs(
    limit: int = 50,
    database_url: Optional[str] = None,
) -> List[ActivityLogEntry]:
    conn = await get_connection(database_url)
    try:
        rows = await conn.fetch(
            """
            SELECT id, action, details, created_at
            FROM activity_log
            ORDER BY id DESC
            LIMIT $1
            """,
            limit,
        )
        return [
            ActivityLogEntry(
                id=row["id"],
                action=row["action"],
                details=row["details"],
                created_at=row["created_at"].isoformat(),
            )
            for row in rows
        ]
    finally:
        await conn.close()


async def get_checked_results(database_url: Optional[str] = None) -> Dict[str, LeadCheckResult]:
    conn = await get_connection(database_url)
    try:
        rows = await conn.fetch(
            """
            SELECT lead_id, result_json
            FROM lead_checks
            ORDER BY lead_id ASC
            """
        )
        return {
            row["lead_id"]: LeadCheckResult.model_validate_json(row["result_json"])
            for row in rows
        }
    finally:
        await conn.close()


async def save_checked_results(
    results: List[LeadCheckResult],
    database_url: Optional[str] = None,
) -> None:
    if not results:
        return
    conn = await get_connection(database_url)
    try:
        async with conn.transaction():
            for item in results:
                await conn.execute(
                    """
                    INSERT INTO lead_checks (lead_id, result_json, checked_at)
                    VALUES ($1, $2, NOW())
                    ON CONFLICT (lead_id) DO UPDATE
                    SET result_json = EXCLUDED.result_json,
                        checked_at = NOW()
                    """,
                    item.lead.id,
                    item.model_dump_json(),
                )
    finally:
        await conn.close()


async def reset_sample_data(database_url: Optional[str] = None) -> int:
    conn = await get_connection(database_url)
    try:
        async with conn.transaction():
            await conn.execute("TRUNCATE TABLE lead_checks, leads, activity_log RESTART IDENTITY")
            await _insert_sample_leads(conn)
            await conn.execute(
                "INSERT INTO activity_log (action, details) VALUES ($1, $2)",
                "Demo Reset",
                "Reset database to the 5 assignment sample leads (L-101 to L-105).",
            )
        return len(SAMPLE_LEADS)
    finally:
        await conn.close()