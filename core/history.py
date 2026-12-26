"""Persistent campaign history backed by Supabase (with automatic local SQLite fallback)."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.models import BrandBrief, CampaignState

DEFAULT_DB_PATH = Path("data/campaign_history.db")
TABLE_NAME = "campaigns"


def _supabase_credentials() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_KEY", "").strip()
    return url, key


def get_storage_backend() -> str:
    """Return human-readable active storage backend label."""
    url, key = _supabase_credentials()
    if url and key:
        return "Supabase"
    return "Local SQLite"


def _get_supabase_client() -> Any:
    from supabase import create_client  # type: ignore

    url, key = _supabase_credentials()
    return create_client(url, key)


def _format_timestamp(raw: Any) -> str:
    if not raw:
        return ""
    s = str(raw).replace("T", " ")
    return s[:16]


def _connect_sqlite(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            brand_name TEXT NOT NULL,
            objective TEXT NOT NULL,
            duration_weeks INTEGER NOT NULL,
            qa_score REAL NOT NULL,
            mode TEXT NOT NULL,
            payload_json TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def state_from_dict(data: Dict[str, Any]) -> CampaignState:
    """Rehydrate a CampaignState from its serialized dictionary."""
    brief = BrandBrief.from_dict(data["brief"])
    return CampaignState(
        brief=brief,
        research=data.get("research", {}),
        concepts=data.get("concepts", []),
        platform_plan=data.get("platform_plan", {}),
        copy_kit=data.get("copy_kit", {}),
        production_pack=data.get("production_pack", {}),
        content_calendar=data.get("content_calendar", []),
        growth_plan=data.get("growth_plan", {}),
        critique=data.get("critique", {}),
        revision_count=int(data.get("revision_count", 0)),
        trace=data.get("trace", []),
    )


def save_campaign(state: CampaignState, mode: str = "LIVE", db_path: Path = DEFAULT_DB_PATH) -> int:
    """Persist a generated CampaignState to Supabase or local SQLite."""
    qa_score = float(state.critique.get("overall_score", 0.0))
    payload_dict = state.to_dict()

    if get_storage_backend() == "Supabase":
        sb = _get_supabase_client()
        resp = (
            sb.table(TABLE_NAME)
            .insert(
                {
                    "brand_name": state.brief.brand_name,
                    "objective": state.brief.objective,
                    "duration_weeks": int(state.brief.duration_weeks),
                    "qa_score": qa_score,
                    "mode": mode,
                    "payload_json": payload_dict,
                }
            )
            .execute()
        )
        return int(resp.data[0]["id"])

    created_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _connect_sqlite(db_path) as conn:
        cur = conn.execute(
            f"""
            INSERT INTO {TABLE_NAME} (created_at, brand_name, objective, duration_weeks, qa_score, mode, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                state.brief.brand_name,
                state.brief.objective,
                int(state.brief.duration_weeks),
                qa_score,
                mode,
                json.dumps(payload_dict, ensure_ascii=False),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_campaigns(limit: int = 30, db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    """Return metadata summaries of saved campaigns, newest first."""
    if get_storage_backend() == "Supabase":
        sb = _get_supabase_client()
        resp = (
            sb.table(TABLE_NAME)
            .select("id, created_at, brand_name, objective, duration_weeks, qa_score, mode")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        rows = []
        for r in resp.data or []:
            item = dict(r)
            item["created_at"] = _format_timestamp(item.get("created_at"))
            rows.append(item)
        return rows

    with _connect_sqlite(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT id, created_at, brand_name, objective, duration_weeks, qa_score, mode
            FROM {TABLE_NAME}
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def load_campaign(campaign_id: int, db_path: Path = DEFAULT_DB_PATH) -> Optional[CampaignState]:
    """Load a full CampaignState by its history ID."""
    if get_storage_backend() == "Supabase":
        sb = _get_supabase_client()
        resp = (
            sb.table(TABLE_NAME)
            .select("payload_json")
            .eq("id", campaign_id)
            .limit(1)
            .execute()
        )
        if not resp.data:
            return None
        payload = resp.data[0]["payload_json"]
        if isinstance(payload, str):
            payload = json.loads(payload)
        return state_from_dict(payload)

    with _connect_sqlite(db_path) as conn:
        row = conn.execute(
            f"SELECT payload_json FROM {TABLE_NAME} WHERE id = ?",
            (campaign_id,),
        ).fetchone()
    if not row:
        return None
    return state_from_dict(json.loads(row["payload_json"]))


def delete_campaign(campaign_id: int, db_path: Path = DEFAULT_DB_PATH) -> None:
    """Delete a saved campaign entry by ID."""
    if get_storage_backend() == "Supabase":
        sb = _get_supabase_client()
        sb.table(TABLE_NAME).delete().eq("id", campaign_id).execute()
        return

    with _connect_sqlite(db_path) as conn:
        conn.execute(f"DELETE FROM {TABLE_NAME} WHERE id = ?", (campaign_id,))
        conn.commit()


def format_history_label(row: Dict[str, Any]) -> str:
    """Objective-first naming convention for Supabase / SQLite history dropdowns."""
    obj = str(row.get("objective", "")).strip() or "Untitled Campaign"
    if len(obj) > 42:
        obj = obj[:39].rstrip() + "..."
    score = float(row.get("qa_score", 0.0))
    created = str(row.get("created_at", ""))[:10]
    return f"{obj} · {score:.1f}/10 · {created}"


def get_recent_avoid_list(
    brand_name: str,
    limit: int = 3,
    db_path: Path = DEFAULT_DB_PATH,
) -> List[str]:
    """Collect concept titles, Reel/Carousel titles, and hooks from recent runs for this brand."""
    target = brand_name.strip().lower()
    if not target:
        return []

    rows = list_campaigns(limit=15, db_path=db_path)
    matched_ids = [
        r["id"]
        for r in rows
        if str(r.get("brand_name", "")).strip().lower() == target
    ][:limit]

    avoid: List[str] = []
    seen: set[str] = set()

    def _add(label: str, value: Any) -> None:
        v = str(value or "").strip()
        if not v:
            return
        key = v.lower()
        if key not in seen:
            seen.add(key)
            avoid.append(f"{label}: {v}")

    for cid in matched_ids:
        prev = load_campaign(cid, db_path=db_path)
        if not prev:
            continue
        for c in prev.concepts:
            _add("Concept", c.get("title"))
        for r in prev.production_pack.get("reel_scripts", []):
            _add("Reel", r.get("title"))
        for car in prev.production_pack.get("carousels", []):
            _add("Carousel", car.get("title"))
        for h in prev.copy_kit.get("hooks", [])[:4]:
            _add("Hook", h.get("line"))

    return avoid[:25]
