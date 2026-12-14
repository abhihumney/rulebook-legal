"""Atomic daily LLM spend ledger: reservations, settlement, and pricing.

The original budget guard read the day's spend, let the request proceed,
and only later added the actual cost with a read-modify-write helper. Any
number of concurrent jobs could therefore pass the same check and then
race on the spend increment. This module replaces that flow with a small
SQLite ledger:

* ``reserve_budget`` opens a ``BEGIN IMMEDIATE`` transaction, reads the
  committed spend plus every open reservation for the day, and inserts a
  reservation only if it still fits under the cap.
* ``settle_reservation`` atomically moves the actual cost into the
  existing ``spend_usd:<day>`` metadata key and closes the reservation,
  releasing any unused part of the estimate.
* ``release_reservation`` closes a reservation without charging when the
  work failed before producing a billable result.

The day spend metadata key remains the committed-spend source of truth so
existing snapshots, the Drive sync engine, and operator tooling keep
working. Reservations live in the ``budget_reservations`` table added by
schema migration 2.
"""

from __future__ import annotations

import math
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from rulebook.config import RulebookSettings
from rulebook.llm.client import estimate_cost_usd
from rulebook.models import LLMUsage
from rulebook.playbook.store import RulebookDB


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def today_spend_key(day: str | None = None) -> str:
    """Metadata key holding committed spend for ``day`` (UTC, default today)."""
    return f"spend_usd:{day or _today()}"


def today_budget_bonus_key(day: str | None = None) -> str:
    """Metadata key holding today's operator-added budget bonus."""
    return f"budget_bonus_usd:{day or _today()}"


def _read_meta_float(conn: sqlite3.Connection, key: str) -> float:
    row = conn.execute("SELECT value FROM drive_sync_meta WHERE key = ?", (key,)).fetchone()
    if row is None:
        return 0.0
    try:
        return max(0.0, float(row[0]))
    except (TypeError, ValueError):
        return 0.0


def _write_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO drive_sync_meta (key, value, updated_at) VALUES (?, ?, ?)",
        (key, value, _utc_now()),
    )


@contextmanager
def _immediate(conn: sqlite3.Connection) -> Iterator[None]:
    """Run a write transaction that takes the SQLite write lock up front.

    ``BEGIN IMMEDIATE`` serializes budget changes across threads and across
    processes sharing the database file (for example the API and a Drive
    watch process). A plain deferred transaction would let two readers both
    see the old committed spend before either writes.
    """
    if conn.in_transaction:
        # Ledger helpers are called on a fresh per-request connection. If a
        # caller left an implicit transaction open, commit it before taking
        # the write lock so the arithmetic is still based on visible state.
        conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.rollback()
        raise
    else:
        conn.commit()


def get_today_spend(db: RulebookDB) -> float:
    raw = db.get_sync_meta(today_spend_key(), "0.0")
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def add_today_spend(db: RulebookDB, delta_usd: float) -> float:
    """Atomically add ``delta_usd`` to today's committed spend.

    Kept for the Drive sync path and operator compatibility; LLM work in the
    API uses the reservation/settlement functions below. The read, add and
    write now happen inside one ``BEGIN IMMEDIATE`` transaction, so parallel
    calls cannot lose increments.
    """
    delta = max(0.0, float(delta_usd))
    with _immediate(db.conn):
        key = today_spend_key()
        total = round(_read_meta_float(db.conn, key) + delta, 6)
        _write_meta(db.conn, key, f"{total:.6f}")
    return total


def get_today_budget_bonus(db: RulebookDB) -> float:
    raw = db.get_sync_meta(today_budget_bonus_key(), "0.0")
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def add_today_budget_bonus(db: RulebookDB, add_usd: float) -> float:
    delta = max(0.0, float(add_usd))
    with _immediate(db.conn):
        key = today_budget_bonus_key()
        total = round(_read_meta_float(db.conn, key) + delta, 6)
        _write_meta(db.conn, key, f"{total:.6f}")
    return total


def get_effective_daily_budget(db: RulebookDB, base_cap: float) -> float:
    if base_cap <= 0:
        return 0.0
    return round(base_cap + get_today_budget_bonus(db), 6)


def get_reserved_today(db: RulebookDB) -> float:
    row = db.conn.execute(
        "SELECT COALESCE(SUM(amount_usd), 0.0) FROM budget_reservations "
        "WHERE day = ? AND status = 'reserved'",
        (_today(),),
    ).fetchone()
    return round(max(0.0, float(row[0])) if row is not None else 0.0, 6)


def budget_snapshot(db: RulebookDB, base_cap: float) -> dict[str, Any]:
    """Budget state including open reservations.

    ``today_spend_usd`` remains committed spend (the amount already settled);
    ``reserved_usd`` is money currently held by in-flight jobs. The hard
    check compares committed + reserved against the cap.
    """
    bonus = get_today_budget_bonus(db)
    effective_cap = get_effective_daily_budget(db, base_cap)
    today_spend = get_today_spend(db)
    reserved = get_reserved_today(db)
    committed = round(today_spend + reserved, 6)
    exceeded = effective_cap > 0 and committed >= effective_cap
    remaining = max(0.0, round(effective_cap - committed, 6)) if effective_cap > 0 else None
    return {
        "today_spend_usd": round(today_spend, 6),
        "reserved_usd": round(reserved, 6),
        "base_daily_budget_usd": round(base_cap, 4),
        "bonus_usd": round(bonus, 4),
        "daily_budget_usd": round(effective_cap, 4),
        "remaining_usd": remaining,
        "exceeded": exceeded,
        "unlimited": effective_cap <= 0,
    }


def reserve_budget(
    db: RulebookDB,
    *,
    estimate_usd: float,
    base_cap: float,
    kind: str = "",
    reservation_id: str | None = None,
    allow_override: bool = False,
) -> str | None:
    """Reserve ``estimate_usd`` against today's cap, or return ``None``.

    The check and the reservation insert happen inside one immediate
    transaction, so concurrent callers are serialized and cannot all pass
    the same cap. ``allow_override`` is the explicit operator override: the
    reservation is still recorded so the actual cost is accounted for.
    """
    estimate = float(estimate_usd)
    if not math.isfinite(estimate) or estimate < 0:
        raise ValueError("Budget reservation estimate must be a finite, non-negative amount.")
    amount = round(estimate, 6)
    day = _today()
    with _immediate(db.conn):
        bonus = _read_meta_float(db.conn, today_budget_bonus_key(day))
        effective_cap = round(base_cap + bonus, 6) if base_cap > 0 else 0.0
        spent = _read_meta_float(db.conn, today_spend_key(day))
        row = db.conn.execute(
            "SELECT COALESCE(SUM(amount_usd), 0.0) FROM budget_reservations "
            "WHERE day = ? AND status = 'reserved'",
            (day,),
        ).fetchone()
        reserved = float(row[0]) if row is not None else 0.0
        if (
            not allow_override
            and effective_cap > 0
            and (
                spent + reserved + amount > effective_cap + 1e-9
                or (amount <= 0 and spent + reserved >= effective_cap)
            )
        ):
            db.conn.rollback()
            return None
        rid = reservation_id or f"rsv-{uuid.uuid4().hex}"
        now = _utc_now()
        db.conn.execute(
            """
            INSERT INTO budget_reservations (
                reservation_id, day, kind, amount_usd, settled_usd, status,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, NULL, 'reserved', ?, ?)
            """,
            (rid, day, kind, amount, now, now),
        )
    return rid


def settle_reservation(db: RulebookDB, reservation_id: str, actual_usd: float) -> float:
    """Settle a reservation at its actual cost and release any excess.

    The actual amount is added to the reservation day's committed spend
    inside the same transaction that closes the reservation. Settling an
    already-settled reservation is idempotent.
    """
    actual = round(max(0.0, float(actual_usd)), 6)
    with _immediate(db.conn):
        row = db.conn.execute(
            "SELECT day, status, settled_usd FROM budget_reservations WHERE reservation_id = ?",
            (reservation_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Unknown budget reservation: {reservation_id}")
        if row["status"] == "settled":
            return float(row["settled_usd"] or 0.0)
        if row["status"] == "released":
            return 0.0
        key = today_spend_key(str(row["day"]))
        total = round(_read_meta_float(db.conn, key) + actual, 6)
        _write_meta(db.conn, key, f"{total:.6f}")
        db.conn.execute(
            "UPDATE budget_reservations SET status = 'settled', settled_usd = ?, updated_at = ? "
            "WHERE reservation_id = ?",
            (actual, _utc_now(), reservation_id),
        )
    return actual


def release_reservation(db: RulebookDB, reservation_id: str) -> bool:
    """Release an open reservation without charging. Returns True if released."""
    with _immediate(db.conn):
        cur = db.conn.execute(
            "UPDATE budget_reservations SET status = 'released', updated_at = ? "
            "WHERE reservation_id = ? AND status = 'reserved'",
            (_utc_now(), reservation_id),
        )
        return cur.rowcount > 0


def estimate_cost_with_settings(
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    settings: RulebookSettings,
) -> tuple[float, str]:
    """Price a call using the built-in table or an explicit unknown-model price.

    Unknown models return ``(0.0, "unknown")`` unless both configured
    per-million rates are supplied. Callers that could spend money must
    treat the "unknown" result as a hard stop (fail closed).
    """
    cost, source = estimate_cost_usd(provider, model, prompt_tokens, completion_tokens)
    if source != "unknown":
        return cost, source
    in_rate = settings.unknown_model_input_cost_per_1m_usd
    out_rate = settings.unknown_model_output_cost_per_1m_usd
    if in_rate is None or out_rate is None:
        return 0.0, "unknown"
    configured = round(
        (prompt_tokens / 1_000_000.0) * float(in_rate)
        + (completion_tokens / 1_000_000.0) * float(out_rate),
        6,
    )
    return configured, "estimated_table"


def model_pricing_known(provider: str, model: str, settings: RulebookSettings) -> bool:
    """Whether the configured price table can price a call to this model."""
    _cost, source = estimate_cost_with_settings(provider, model, 1, 1, settings)
    return source != "unknown"


def usage_cost_usd(usage: LLMUsage, settings: RulebookSettings) -> float:
    """Dollar cost for an observed usage delta, re-pricing unknown models.

    LLM clients leave an unlisted model's cost at zero with
    ``cost_source == "unknown"``. When the operator configured explicit
    rates we recompute the cost from the token counts; otherwise raise so
    the caller cannot silently treat unknown spend as free.
    """
    if usage.cost_source == "unknown":
        provider = usage.provider or settings.provider
        model = usage.model or settings.model
        cost, source = estimate_cost_with_settings(
            provider, model, usage.prompt_tokens, usage.completion_tokens, settings
        )
        if source == "unknown":
            raise ValueError(
                f"Unknown model pricing for {provider}/{model}; configure explicit rates."
            )
        return cost
    return round(max(0.0, float(usage.estimated_cost_usd)), 6)
