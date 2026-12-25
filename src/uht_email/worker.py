"""Bilingual (EN + DE) iPhone iCloud+ Hide My Email Harvester & Rate-Limit-Safe Creator."""
from __future__ import annotations

import datetime as dt
import os
import random
import sys
import time
from dataclasses import dataclass
from typing import Any

from .db import AliasPoolDB, default_primary_apple_id, extract_icloud_email, normalize_text
from .phone_client import PhoneClient, ax_frame_to_norm_center, load_dotenv

RATE_LIMIT_PHRASES = (
    "cannot create",
    "could not create",
    "unable to create",
    "try again later",
    "limit reached",
    "maximum number",
    "too many",
    "not available",
    "kann nicht erstellt",
    "konnte nicht erstellt",
    "später erneut",
    "maximale anzahl",
    "nicht verfügbar",
    "limit erreicht",
)

# Logical point viewports for common iPhone models (width, height in pt)
DEVICE_PRESETS: dict[str, tuple[float, float]] = {
    "iphone11pm": (414.0, 896.0),
    "iphone14pm": (430.0, 932.0),
    "iphone15pm": (430.0, 932.0),
    "iphone16pm": (440.0, 956.0),
    "iphone17pm": (440.0, 956.0),
    "iphone15": (393.0, 852.0),
    "iphone16": (393.0, 852.0),
}


@dataclass
class WorkerConfig:
    base_url: str | None = None
    token: str | None = None
    passcode: str = ""
    primary_apple_id: str = ""
    logical_viewport: tuple[float, float] = (414.0, 896.0)
    device_tag: str = "iphone"
    label_prefix: str = "gm"
    target: int = 50
    burst_size: int = 5
    cooldown_min: float = 32.0
    max_hours: float = 12.0
    initial_delay_min: float = 0.0
    skip_harvest: bool = False
    harvest_only: bool = False


def log(msg: str) -> None:
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    print(f"[{ts}] {msg}", flush=True)


def _el_label(el: dict[str, Any]) -> str:
    raw = str(el.get("label") or el.get("name") or el.get("title") or el.get("value") or "")
    return normalize_text(raw)


def _find_el(ax: dict[str, Any], pred: Any) -> dict[str, Any] | None:
    for el in ax.get("elements") or []:
        lbl = _el_label(el)
        if lbl and pred(lbl):
            return el
    return None


def _is_create_btn(s: str) -> bool:
    low = s.lower()
    return "create new address" in low or "neue adresse erstellen" in low


def _is_hme_row(s: str) -> bool:
    low = s.lower()
    return "hide my email" in low or "mail-adresse verbergen" in low


def safe_ax_tree(pc: PhoneClient, *, device_tag: str, max_items: int = 120) -> dict[str, Any]:
    for attempt in range(4):
        try:
            return pc.ax_tree(max_items=max_items, include_frames=True)
        except Exception as exc:
            if attempt == 3:
                log(f"[{device_tag}][WARN] ax_tree failed after 4 retries: {exc}")
                return {"elements": []}
            time.sleep(1.5 * (attempt + 1))
    return {"elements": []}


def tap_el(pc: PhoneClient, el: dict[str, Any], logical_viewport: tuple[float, float]) -> None:
    x, y = ax_frame_to_norm_center(el["frame"], logical_viewport=logical_viewport)
    pc.tap(x, y)


def unlock_phone(pc: PhoneClient, passcode: str, device_tag: str) -> bool:
    if not passcode:
        try:
            pc.post("/wake", {})
        except Exception:
            pass
        return True
    try:
        res = pc.post("/unlock", {"passcode": passcode, "wake_first": True})
        time.sleep(1.5)
        return bool(res.get("ok", True))
    except Exception as exc:
        log(f"[{device_tag}][WARN] unlock failed: {exc}")
        return False


def lock_phone(pc: PhoneClient) -> None:
    try:
        pc.post("/lock", {})
    except Exception:
        pass


def ensure_on_hide_my_email(pc: PhoneClient, cfg: WorkerConfig) -> bool:
    """Self-healing EN + DE navigator to Settings -> Apple Account -> iCloud -> Hide My Email."""
    unlock_phone(pc, cfg.passcode, cfg.device_tag)
    lvp = cfg.logical_viewport

    for attempt in range(3):
        ax = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=120)
        if _find_el(ax, _is_create_btn):
            return True

        done_btn = _find_el(ax, lambda s: s.lower() in ("done", "fertig"))
        if done_btn and _find_el(
            ax, lambda s: any(w in s.lower() for w in ("all set", "alles bereit", "erstellt", "created"))
        ):
            tap_el(pc, done_btn, lvp)
            time.sleep(2.0)
            continue

        cancel_btn = _find_el(ax, lambda s: s.lower() in ("cancel", "abbrechen"))
        if cancel_btn:
            tap_el(pc, cancel_btn, lvp)
            time.sleep(1.8)
            continue

        if _find_el(ax, lambda s: s.lower() in ("hide my email", "e-mail-adresse verbergen")):
            for _ in range(6):
                pc.scroll("down", distance=0.65)
                time.sleep(0.9)
                ax_up = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=80)
                if _find_el(ax_up, _is_create_btn):
                    return True

        log(f"[{cfg.device_tag}] Navigating to Hide My Email (attempt {attempt + 1})...")
        try:
            pc.launch("com.apple.Preferences")
        except Exception as exc:
            log(f"[{cfg.device_tag}][WARN] launch Settings failed: {exc}")
            time.sleep(2.0)
            continue
        time.sleep(2.2)

        for _ in range(6):
            ax = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=120)
            if _find_el(ax, _is_create_btn):
                return True

            ok_btn = _find_el(ax, lambda s: s.lower() in ("ok", "cancel", "abbrechen"))
            if ok_btn and not _find_el(ax, lambda s: s.lower().startswith("icloud")):
                tap_el(pc, ok_btn, lvp)
                time.sleep(1.5)
                continue

            if _find_el(ax, lambda s: s.lower() == "icloud+") or _find_el(
                ax,
                lambda s: any(w in s.lower() for w in ("manage storage", "speicher verwalten", "icloud+-funktionen")),
            ):
                hme = _find_el(ax, _is_hme_row)
                for _sc in range(4):
                    if hme:
                        break
                    pc.scroll("up", distance=0.45)
                    time.sleep(1.3)
                    ax = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=120)
                    hme = _find_el(ax, _is_hme_row)
                if hme:
                    tap_el(pc, hme, lvp)
                    time.sleep(4.0)
                    continue

            ic_row = _find_el(ax, lambda s: s.lower().startswith("icloud"))
            if ic_row and not _find_el(ax, lambda s: "apple account, icloud+" in s.lower()):
                tap_el(pc, ic_row, lvp)
                time.sleep(3.0)
                continue

            acct = _find_el(ax, lambda s: "apple account" in s.lower() and "icloud" in s.lower())
            if acct:
                tap_el(pc, acct, lvp)
                time.sleep(2.5)
                continue

            back = _find_el(ax, lambda s: s.lower() in ("settings", "einstellungen", "apple account", "icloud+"))
            if back:
                tap_el(pc, back, lvp)
                time.sleep(1.8)
                continue

            pc.scroll("down", distance=0.7)
            time.sleep(1.2)

    return False


def harvest_existing(pc: PhoneClient, db: AliasPoolDB, cfg: WorkerConfig) -> int:
    """Scroll through the Hide My Email list and store every existing alias into SQLite."""
    seen: set[str] = set()
    newly_added = 0
    stagnant = 0

    for _ in range(30):
        ax = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=200)
        els = ax.get("elements") or []
        before = len(seen)
        for i, el in enumerate(els):
            lbl = _el_label(el)
            em = extract_icloud_email(lbl, exclude_primary=cfg.primary_apple_id)
            if not em:
                continue
            prev_lbl = ""
            if i > 0:
                p = _el_label(els[i - 1])
                if p and "@icloud.com" not in p.lower() and p.lower() not in (
                    "create new address",
                    "neue adresse erstellen",
                    "hide my email",
                    "e-mail-adresse verbergen",
                    "icloud+",
                    "forward to",
                    "weiterleiten an",
                ):
                    prev_lbl = p
            if em not in seen:
                seen.add(em)
                if db.upsert_alias(
                    em,
                    prev_lbl,
                    source="iphone_hide_my_email_existing",
                    apple_id=cfg.primary_apple_id,
                    notes="Harvested from iPhone Settings -> iCloud+ -> Hide My Email",
                    exclude_primary=cfg.primary_apple_id,
                ):
                    newly_added += 1

        els_low = [_el_label(e).lower() for e in els]
        stagnant = 0 if len(seen) > before else stagnant + 1
        if (
            any(
                l.startswith(("inactive addresses", "inaktive adressen", "forward to", "weiterleiten an"))
                for l in els_low
            )
            or stagnant >= 3
        ):
            break
        pc.scroll("up", distance=0.38)
        time.sleep(1.2)

    for _ in range(10):
        ax = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=60)
        if _find_el(ax, _is_create_btn):
            break
        pc.scroll("down", distance=0.68)
        time.sleep(0.9)

    total = db.stats()["total"]
    log(f"[{cfg.device_tag}] Harvest complete: seen={len(seen)}, newly_added={newly_added}, db_total={total}")
    return total


def create_one_alias(
    pc: PhoneClient, db: AliasPoolDB, cfg: WorkerConfig, label: str
) -> tuple[str, str | None]:
    """Create 1 Hide My Email alias. Returns ('created'|'rate_limited'|'error', email_or_none)."""
    lvp = cfg.logical_viewport
    ax = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=80)
    create_btn = _find_el(ax, _is_create_btn)
    if not create_btn:
        return "error", None

    tap_el(pc, create_btn, lvp)
    time.sleep(random.uniform(3.2, 4.5))

    ax1 = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=80)
    all1 = " | ".join(_el_label(e) for e in (ax1.get("elements") or [])).lower()
    if any(p in all1 for p in RATE_LIMIT_PHRASES):
        log(f"[{cfg.device_tag}][RATE_LIMIT] Detected on open: {all1[:160]}")
        dismiss = _find_el(ax1, lambda s: s.lower() in ("ok", "cancel", "abbrechen", "done", "fertig"))
        if dismiss:
            tap_el(pc, dismiss, lvp)
            time.sleep(1.5)
        return "rate_limited", None

    gen_email = None
    for el in ax1.get("elements") or []:
        gen_email = extract_icloud_email(_el_label(el), exclude_primary=cfg.primary_apple_id)
        if gen_email:
            break

    if not gen_email:
        time.sleep(3.0)
        ax1 = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=80)
        all1 = " | ".join(_el_label(e) for e in (ax1.get("elements") or [])).lower()
        if any(p in all1 for p in RATE_LIMIT_PHRASES):
            log(f"[{cfg.device_tag}][RATE_LIMIT] Detected after wait: {all1[:160]}")
            dismiss = _find_el(ax1, lambda s: s.lower() in ("ok", "cancel", "abbrechen", "done", "fertig"))
            if dismiss:
                tap_el(pc, dismiss, lvp)
                time.sleep(1.5)
            return "rate_limited", None
        for el in ax1.get("elements") or []:
            gen_email = extract_icloud_email(_el_label(el), exclude_primary=cfg.primary_apple_id)
            if gen_email:
                break

    if not gen_email:
        log(f"[{cfg.device_tag}][WARN] No generated @icloud.com found: {all1[:160]}")
        cancel = _find_el(ax1, lambda s: s.lower() in ("cancel", "abbrechen"))
        if cancel:
            tap_el(pc, cancel, lvp)
            time.sleep(1.5)
        return "error", None

    lbl_field = _find_el(ax1, lambda s: "label your address" in s.lower() or "kennzeichne" in s.lower())
    if lbl_field:
        tap_el(pc, lbl_field, lvp)
        time.sleep(random.uniform(0.8, 1.3))
        pc.type_text(label, wpm=random.uniform(58.0, 74.0), typo_rate=0.0)
        time.sleep(random.uniform(0.9, 1.4))

    ax_mid = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=80)
    cont_btn = _find_el(ax_mid, lambda s: s.lower() in ("continue", "fortfahren")) or _find_el(
        ax_mid, lambda s: s.lower() in ("next", "weiter", "done", "fertig")
    )
    if not cont_btn:
        log(f"[{cfg.device_tag}][WARN] Continue/Fortfahren button not found")
        return "error", None

    tap_el(pc, cont_btn, lvp)
    time.sleep(random.uniform(3.5, 4.8))

    ax2 = safe_ax_tree(pc, device_tag=cfg.device_tag, max_items=80)
    all2 = " | ".join(_el_label(e) for e in (ax2.get("elements") or [])).lower()
    if any(p in all2 for p in RATE_LIMIT_PHRASES):
        log(f"[{cfg.device_tag}][RATE_LIMIT] Detected on Continue: {all2[:160]}")
        dismiss = _find_el(ax2, lambda s: s.lower() in ("ok", "cancel", "abbrechen", "done", "fertig"))
        if dismiss:
            tap_el(pc, dismiss, lvp)
            time.sleep(1.5)
        return "rate_limited", None

    done_btn = _find_el(ax2, lambda s: s.lower() in ("done", "fertig"))
    if any(w in all2 for w in ("all set", "alles bereit", "erstellt", "created")) or done_btn is not None:
        for el in ax2.get("elements") or []:
            confirmed = extract_icloud_email(_el_label(el), exclude_primary=cfg.primary_apple_id)
            if confirmed:
                gen_email = confirmed
                break
        if done_btn:
            tap_el(pc, done_btn, lvp)
            time.sleep(random.uniform(2.0, 3.0))
        db.upsert_alias(
            gen_email,
            label,
            source=f"{cfg.device_tag}_hide_my_email",
            apple_id=cfg.primary_apple_id,
            notes=f"Created via {cfg.device_tag} (label={label})",
            exclude_primary=cfg.primary_apple_id,
        )
        total = db.stats()["total"]
        log(f"[{cfg.device_tag}][CREATED] {label} -> {gen_email} (db_total={total})")
        return "created", gen_email

    log(f"[{cfg.device_tag}][WARN] Unexpected post-Continue screen: {all2[:160]}")
    cancel = _find_el(ax2, lambda s: s.lower() in ("cancel", "abbrechen", "ok"))
    if cancel:
        tap_el(pc, cancel, lvp)
        time.sleep(1.5)
    return "error", None


def run_worker(cfg: WorkerConfig, db: AliasPoolDB) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    env = load_dotenv()
    if not cfg.passcode:
        cfg.passcode = (os.environ.get("IPHONE_PASSCODE") or env.get("IPHONE_PASSCODE") or "").strip()
    if not cfg.primary_apple_id:
        cfg.primary_apple_id = default_primary_apple_id()

    deadline = time.time() + cfg.max_hours * 3600.0
    log(
        f"=== [{cfg.device_tag}] Hide My Email Worker Starting "
        f"(lvp={cfg.logical_viewport}, target={cfg.target}, burst={cfg.burst_size}, "
        f"cooldown={cfg.cooldown_min}m, max_hours={cfg.max_hours}h) ==="
    )

    if cfg.initial_delay_min > 0:
        log(f"[{cfg.device_tag}] Initial stagger delay: {cfg.initial_delay_min:.1f} min...")
        time.sleep(cfg.initial_delay_min * 60.0)

    created_count = 0
    consecutive_rate_limits = 0
    consecutive_errors = 0

    with PhoneClient(base_url=cfg.base_url, token=cfg.token, timeout=60.0) as pc:
        if not cfg.skip_harvest:
            if ensure_on_hide_my_email(pc, cfg):
                harvest_existing(pc, db, cfg)
        if cfg.harvest_only:
            lock_phone(pc)
            return 0

        while created_count < cfg.target and time.time() < deadline:
            if not ensure_on_hide_my_email(pc, cfg):
                log(f"[{cfg.device_tag}][WARN] Phone unreachable or nav failed; retrying in 5 min...")
                lock_phone(pc)
                time.sleep(300)
                continue

            burst_created = 0
            hit_limit = False

            while burst_created < cfg.burst_size and created_count < cfg.target and time.time() < deadline:
                idx = db.next_label_index()
                label = f"{cfg.label_prefix}{idx:03d}"
                status, email = create_one_alias(pc, db, cfg, label)

                if status == "created" and email:
                    created_count += 1
                    burst_created += 1
                    consecutive_rate_limits = 0
                    consecutive_errors = 0
                    if burst_created < cfg.burst_size and created_count < cfg.target:
                        pause = random.uniform(30.0, 55.0)
                        log(f"[{cfg.device_tag}] Intra-burst pause: {pause:.0f}s ({created_count}/{cfg.target})")
                        time.sleep(pause)
                elif status == "rate_limited":
                    hit_limit = True
                    consecutive_rate_limits += 1
                    break
                else:
                    consecutive_errors += 1
                    log(f"[{cfg.device_tag}][WARN] Alias creation error (streak={consecutive_errors}); re-syncing...")
                    if consecutive_errors >= 5:
                        log(f"[{cfg.device_tag}][WARN] 5 errors in a row; cooling down 15 min before retry.")
                        consecutive_errors = 0
                        lock_phone(pc)
                        time.sleep(900)
                        break
                    time.sleep(8.0)
                    ensure_on_hide_my_email(pc, cfg)

            lock_phone(pc)

            if created_count >= cfg.target:
                log(f"=== [{cfg.device_tag}] Target reached: {created_count}/{cfg.target} created! ===")
                break

            if hit_limit:
                if consecutive_rate_limits >= 8:
                    log(f"=== [{cfg.device_tag}] Hit Apple cap 8 windows in a row (created {created_count}). Stopping cleanly. ===")
                    break
                backoff = random.uniform(62.0 * 60.0, 72.0 * 60.0)
                log(f"[{cfg.device_tag}] Apple rate-limit backoff: sleeping {backoff / 60:.1f} min (screen locked)...")
                time.sleep(backoff)
            else:
                cooldown = random.uniform(cfg.cooldown_min * 60.0, (cfg.cooldown_min + 7.0) * 60.0)
                log(
                    f"[{cfg.device_tag}] Burst complete (+{burst_created}, total {created_count}/{cfg.target}). "
                    f"Cooling down {cooldown / 60:.1f} min (screen locked)..."
                )
                time.sleep(cooldown)

    return created_count
