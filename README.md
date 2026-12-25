# Ultra High-Trust Email Creator

**Automated iCloud+ Hide My Email pool builder, harvester, and atomic 1:1 recovery-email database — powered by a USB-connected iPhone.**

Build a pool of **100+ unique, consumer-grade `@icloud.com` email aliases overnight** that all forward into one Apple inbox, with zero custom-domain clustering, full Apple Mail Privacy Protection, and an atomic SQLite + PostgreSQL pool CLI so every account gets its own guaranteed-unique address.

<p align="center">
  <img src="docs/screenshots/overview-flow.png" alt="iPhone Hide My Email list and automated Create New Address modal (censored)" width="760" />
</p>

---

## Why This Exists

If you attach 50–300 accounts to a custom domain (`acct1@yourdomain.com`, `acct2@yourdomain.com`), major platforms trivially link the entire fleet by **domain**, **MX record**, and **mailserver IP**.

**iCloud+ Hide My Email (`@icloud.com`) solves this cleanly:**
- **Zero cross-account domain link:** Every alias ends in `@icloud.com` and routes through Apple's shared `mx*.mail.icloud.com` consumer infrastructure. To any external platform, two aliases look like completely unrelated regular Apple users.
- **One centralized inbox:** All verification codes forward into one iCloud inbox — no juggling 100 IMAP passwords.
- **No blocklisted temp-mail domains:** `@icloud.com` is one of the highest-reputation consumer email domains on the internet.
- **Costs $0.99/mo:** Included with the base 50 GB iCloud+ plan on any iPhone.

---

## Features

- **Autonomous Overnight Creator (`uht-email run`):** Drives real iOS Settings -> Apple Account -> iCloud+ -> Hide My Email over USB via Accessibility Tree + humanized taps (no private Apple web scraping or broken unofficial APIs).
- **Apple Rate-Limit Safe:** Creates aliases in paced bursts (default: 5 per burst with 30–55s natural jitter), **locks the iPhone screen** between bursts, cools down 32–39 min, and automatically detects & backs off 62–72 min if Apple displays a rate-limit alert.
- **Existing Alias Harvester (`uht-email harvest`):** Scrolls your existing Hide My Email list and indexes every address into SQLite before minting new ones (automatically excluding your primary Apple ID forwarding address).
- **Atomic 1:1 Pool Database (`uht-email claim` / `release` / `stats` / `export`):** SQLite WAL database + JSON/CSV mirror + optional PostgreSQL schema (`sql/schema.postgres.sql`) guaranteeing no alias is ever assigned twice.
- **Bilingual iOS Support (English + German):** Automatically normalizes Apple's hidden Unicode characters (`U+2060` word joiner before `@icloud.com`, `U+2011` non-breaking hyphen in German `E-Mail-Adresse verbergen`) and uses QWERTY/QWERTZ-safe alphanumeric labels (`gm001`, `gm002`, ...).
- **Multi-iPhone Ready:** Run multiple USB iPhones on separate daemon ports (`8090`, `8091`) staggered into the same WAL-mode database.

---

## Architecture

```mermaid
flowchart LR
  USB["USB iPhone (iCloud+ Hide My Email)"] <--> Daemon["Local iOS HID + AX HTTP Daemon (:8090)"]
  Daemon <--> Worker["uht-email Worker (EN + DE, Burst + Cooldown)"]
  Worker --> SQLite["SQLite WAL Pool (icloud_recovery_emails.db)"]
  SQLite --> Mirror["JSON / CSV Mirror & Optional Postgres"]
  CLI["uht-email claim --slot SLOT-01 --target-email ..."] --> SQLite
```

---

## Quick Start

### 1. Install

```bash
git clone https://github.com/konradschrein-star/ultra-high-trust-email-creator.git
cd ultra-high-trust-email-creator

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

pip install -e .
cp .env.example .env
```

Edit `.env` with your local USB iPhone automation daemon URL/token, iPhone passcode, and `PRIMARY_APPLE_ID` (excluded from the assignable pool).

### 2. Harvest Your Existing Aliases

```bash
uht-email harvest --device iphone11pm
```

### 3. Run Overnight Creation (Rate-Limit Safe)

```bash
uht-email run \
  --device iphone11pm \
  --target 100 \
  --burst-size 5 \
  --cooldown-min 32 \
  --max-hours 14
```

Example live output:
```text
[2026-12-25 14:51:05 UTC] [iphone11pm][CREATED] gm101 -> <redacted>@icloud.com (db_total=103)
[2026-12-25 14:51:05 UTC] [iphone11pm] Intra-burst pause: 37s (67/150)
[2026-12-25 14:52:01 UTC] [iphone11pm][CREATED] gm102 -> <redacted>@icloud.com (db_total=104)
[2026-12-25 14:55:19 UTC] [iphone11pm] Burst complete (+5, total 70/150). Cooling down 37.0 min (screen locked)...
```

### 4. Claim Guaranteed 1:1 Aliases for Your Accounts

```bash
# Atomically claim 1 virgin alias (never used anywhere before)
uht-email claim --slot "ACCT-01" --target-email "your.account@gmail.com" --virgin-only

# Check live pool inventory
uht-email stats

# Export to CSV
uht-email export --format csv --out ./exports/pool.csv
```

---

## Documentation

- **[Full Setup Guide](docs/SETUP-GUIDE.md)** — USB iPhone daemon contract, device viewport presets (`iphone11pm` through `iphone17pm`), multi-iPhone scaling, and PostgreSQL mirroring.
- **[OpSec & Deliverability Checklist](docs/OPSEC-CHECKLIST.md)** — Why `@icloud.com` beats custom domains, Apple Mail Privacy Protection rules, session warm-up timing, and scaling past 100+ accounts.
- **[PostgreSQL Schema](sql/schema.postgres.sql)** — Optional shared database schema for multi-machine / multi-agent teams.

---

## Real-World Throughput

Tested overnight on a single USB-connected iPhone on the base $0.99/mo iCloud+ plan (`--burst-size 5 --cooldown-min 32`):
- **~100–120+ new `@icloud.com` aliases per 12-hour run** with zero Apple locks or account warnings.
- Every alias is immediately synced across all Apple devices on that Apple ID and stored atomically in SQLite.

---

## Testing

```bash
pip install -e ".[dev]"
pytest -v
```

---

## License

[MIT](LICENSE)
