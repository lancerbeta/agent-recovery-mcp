#!/usr/bin/env python3
"""Tip-based contracting for the recovery service.

Hosted invoices identify a job by its reference. The local JSONL ledger also
retains the original amount-matching simulation and its historical records.

States: intent -> paid -> planned -> accepted -> executing -> done
                                   \\-> refund_pending (no plan in time)
"""

import hashlib
import json
import os
import re
import secrets
import threading
import time
from decimal import Decimal
from urllib.parse import urlsplit

DECIMALS = 8
BASE = Decimal("99")
TAG_SPACE = 10 ** DECIMALS
INTENT_TTL_SECONDS = 72 * 3600
PLAN_TTL_SECONDS = 72 * 3600
MAX_HORIZON_DAYS = 3 * 366
FRONTIER_HOURS = 2
DEFERRED_SHARE = Decimal("0.5")

OPEN_STATES = {"intent", "paid", "planned", "accepted", "executing"}


try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

_LOCK = threading.Lock()


class _LedgerLock:
    """One writer at a time: thread lock always, file lock where available."""

    def __enter__(self):
        _LOCK.acquire()
        try:
            path = ledger_path()
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            self._handle = open(path + ".lock", "a+")
            try:
                if fcntl is not None:
                    fcntl.flock(self._handle.fileno(), fcntl.LOCK_EX)
            except BaseException:
                self._handle.close()
                raise
        except BaseException:
            _LOCK.release()
            raise
        return self

    def __exit__(self, *exc):
        if fcntl is not None:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        self._handle.close()
        _LOCK.release()
        return False

def _now():
    return int(time.time())


def ledger_path():
    return os.environ.get("CONTRACT_LEDGER", os.path.join(os.path.dirname(__file__), "ledger.jsonl"))


def _append(record):
    path = ledger_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _read():
    path = ledger_path()
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def _latest_states(records):
    states = {}
    for record in records:
        if record.get("ref") and record.get("state"):
            states[record["ref"]] = record["state"]
    return states


def _state_of(events):
    state = None
    for event in events:
        state = event.get("state", state)
    return state


def _job(records, ref):
    events = [r for r in records if r.get("ref") == ref]
    if not events:
        raise KeyError(f"unknown ref: {ref}")
    state = _state_of(events)
    first = events[0]
    plan = next((r["plan"] for r in events if "plan" in r), None)
    return {"ref": ref, "state": state, "asset": first.get("asset"),
            "amount": first.get("amount"), "created_at": first.get("ts"), "plan": plan}


def amount_for(ref, asset="usdt"):
    """Deterministic, unique amount: 99 + 8 digits derived from the reference."""
    tag = int(hashlib.sha256((ref + asset).encode()).hexdigest()[:16], 16) % TAG_SPACE
    value = (BASE + Decimal(tag) / TAG_SPACE).quantize(Decimal("0.00000001"))
    return f"{value:.8f}"


def mint(asset="usdt", ttl=INTENT_TTL_SECONDS):
    with _LedgerLock():
        records = _read()
        open_amounts = {r.get("amount") for r in records if r.get("state") in OPEN_STATES}
        for _ in range(64):
            ref = "AR-" + secrets.token_hex(3).upper()
            if any(r.get("ref") == ref for r in records):
                continue
            amount = amount_for(ref, asset)
            if amount in open_amounts:
                continue
            _append({"ts": _now(), "event": "mint", "ref": ref, "asset": asset,
                     "amount": amount, "state": "intent", "expires_at": _now() + ttl})
            return {"ref": ref, "asset": asset, "amount": amount, "expires_in": ttl,
                    "pay_to": os.environ.get("CONTRACT_PAY_URL", "https://readliravera.com/tip")}
        raise RuntimeError("could not mint a unique amount")


def _unmatched(event):
    _append({"ts": _now(), "event": "unmatched_payment", **event})


def ingest(amount, asset, txid):
    """Match an incoming tip by exact amount. Idempotent, single-writer, intent-only."""
    with _LedgerLock():
        records = _read()
        if any(r.get("txid") == txid for r in records):
            return {"matched": False, "reason": "duplicate_txid", "txid": txid}
        latest = _latest_states(records)
        now = _now()
        candidates = [
            r for r in records
            if r.get("event") == "mint"
            and latest.get(r.get("ref")) == "intent"
            and r.get("asset") == asset
            and Decimal(str(r.get("amount"))) == Decimal(str(amount))
            and r.get("expires_at", 0) >= now
        ]
        if not candidates:
            _append({"ts": now, "event": "unmatched_payment", "amount": str(amount),
                     "asset": asset, "txid": txid, "state": "unmatched"})
            return {"matched": False, "reason": "no_open_intent", "amount": str(amount)}
        if len(candidates) > 1:
            _append({"ts": now, "event": "unmatched_payment", "amount": str(amount),
                     "asset": asset, "txid": txid, "state": "ambiguous"})
            return {"matched": False, "reason": "ambiguous", "count": len(candidates)}
        ref = candidates[0]["ref"]
        _append({"ts": now, "event": "payment", "ref": ref, "asset": asset,
                 "amount": str(amount), "txid": txid, "state": "paid"})
        return {"matched": True, "ref": ref, "state": "paid", "txid": txid}


def open_invoice(ref, issue):
    """Reserve a ref before asking the bridge for its one hosted invoice."""
    with _LedgerLock():
        records = _read()
        if ref is None:
            existing = _latest_states(records)
            for _ in range(64):
                ref = "AR-" + secrets.token_hex(3).upper()
                if ref not in existing:
                    break
            else:
                raise RuntimeError("could not mint a unique reference")
            now = _now()
            intent = {"ts": now, "event": "hosted_intent", "ref": ref, "state": "intent",
                      "expires_at": now + INTENT_TTL_SECONDS}
            _append(intent)
        else:
            intent = next((r for r in records if r.get("ref") == ref and r.get("event") == "hosted_intent"), None)
            if not intent or _latest_states(records).get(ref) != "intent" or intent["expires_at"] <= _now():
                raise ValueError("No open hosted intent for this reference")

    try:
        invoice = issue(ref)
        invoice_id, amount = invoice["invoice_id"], invoice["price_amount"]
        url = urlsplit(invoice["invoice_url"])
        if (not isinstance(invoice_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", invoice_id)
                or not isinstance(amount, str) or not re.fullmatch(r"[0-9]{1,7}\.[0-9]{2}", amount)
                or Decimal(amount) <= 0 or invoice["price_currency"] != "usd"
                or url.scheme != "https" or url.netloc not in {"nowpayments.io", "sandbox.nowpayments.io"}
                or url.path != "/payment/" or url.query != "iid=" + invoice_id or url.fragment):
            raise ValueError("Invalid invoice response")
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invoice unavailable. Retry start_job with ref {ref}.") from error

    with _LedgerLock():
        records = _read()
        if _latest_states(records).get(ref) != "intent" or intent["expires_at"] <= _now():
            raise ValueError("Job is no longer open")
        binding = {"ref": ref, "invoice_id": invoice_id, "amount": amount, "asset": "usd"}
        prior = next((r for r in records if r.get("event") == "invoice" and r.get("ref") == ref), None)
        if prior is None:
            _append({"ts": _now(), "event": "invoice", **binding})
        elif any(prior[k] != v for k, v in binding.items()):
            raise ValueError("Existing invoice binding differs")
    return {"ref": ref, "asset": "usd", "amount": amount, "expires_at": intent["expires_at"],
            "pay_to": invoice["invoice_url"]}


def credit(ref, payment_id, price_amount, price_currency="usd"):
    """Accept the authenticated bridge's verified payment for one bound invoice."""
    with _LedgerLock():
        records = _read()
        prior = next((r for r in records if r.get("payment_id") == payment_id), None)
        if prior:
            reason = "duplicate_payment" if prior.get("ref") == ref else "payment_binding"
            return {"credited": False, "reason": reason}
        state = _latest_states(records).get(ref)
        if state != "intent":
            return {"credited": False, "reason": f"state_{state}" if state else "unknown_ref"}
        intent = next((r for r in records if r.get("ref") == ref and r.get("event") == "hosted_intent"), None)
        invoice = next((r for r in records if r.get("ref") == ref and r.get("event") == "invoice"), None)
        if not intent or not invoice:
            return {"credited": False, "reason": "invoice_required"}
        now = _now()
        if intent["expires_at"] <= now:
            return {"credited": False, "reason": "expired"}
        if (not isinstance(price_amount, str) or price_amount != invoice["amount"]
                or price_currency != invoice["asset"]):
            return {"credited": False, "reason": "quote_mismatch"}
        _append({"ts": now, "event": "payment", "ref": ref, "payment_id": payment_id,
                 "invoice_id": invoice["invoice_id"], "amount": price_amount,
                 "asset": price_currency, "state": "paid"})
        return {"credited": True, "ref": ref, "state": "paid", "payment_id": payment_id}


def submit_plan(ref, deadline, budget, wishes, acceptance):
    with _LedgerLock():
        records = _read()
        job = _job(records, ref)
        if job["state"] not in ("paid", "planned"):
            raise ValueError(f"plan not accepted in state {job['state']}")
        now = _now()
        paid_at = next((r["ts"] for r in records if r.get("ref") == ref and r.get("state") == "paid"), now)
        if now - paid_at > PLAN_TTL_SECONDS:
            raise ValueError("plan window expired; refund pending")
        try:
            deadline_ts = int(deadline)
        except (TypeError, ValueError):
            raise ValueError("deadline must be a unix timestamp")
        if deadline_ts < now:
            raise ValueError("deadline is in the past")
        if deadline_ts > now + MAX_HORIZON_DAYS * 86400:
            raise ValueError(f"deadline beyond the {MAX_HORIZON_DAYS // 366}-year horizon")
        try:
            budget = Decimal(str(budget))
        except Exception:
            raise ValueError("budget must be a number")
        if budget < 0:
            raise ValueError("budget must not be negative")
        if not acceptance or not str(acceptance).strip():
            raise ValueError("acceptance test is required")
        if len(str(wishes or "")) > 4000:
            raise ValueError("wishes must be at most 4000 characters")
        plan = {
            "deadline": deadline_ts,
            "budget": str(budget),
            "deferred_budget": str((budget * DEFERRED_SHARE).quantize(Decimal("0.00000001"))),
            "wishes": str(wishes or ""),
            "acceptance": str(acceptance).strip(),
            "frontier_hours": FRONTIER_HOURS,
        }
        _append({"ts": now, "event": "plan", "ref": ref, "plan": plan, "state": "planned"})
        return {"ref": ref, "state": "planned", "plan": plan}


def status(ref):
    with _LedgerLock():
        records = _read()
        job = _job(records, ref)
        out = {"ref": ref, "state": job["state"], "created_at": job["created_at"], "plan": job["plan"]}
        if job["state"] == "paid":
            out["next"] = "submit the plan: deadline, budget, wishes, acceptance test"
        return out
