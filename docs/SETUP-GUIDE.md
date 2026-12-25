# Setup Guide — Ultra High-Trust Email Creator

This guide walks through setting up the full **USB iPhone -> iCloud+ Hide My Email -> Atomic SQLite/Postgres Pool** pipeline from scratch.

---

## 1. Prerequisites

1. **An iPhone with iCloud+ ($0.99/mo 50 GB plan or higher)**
   - iCloud+ unlocks **Hide My Email** (`Settings -> Apple Account -> iCloud -> Hide My Email`).
   - Any modern iPhone (iPhone 11 through iPhone 17 Pro Max, iOS 17+) works over USB.
   - Both **English** and **German** iOS system languages are supported out of the box.
2. **Python 3.11+** on Windows, macOS, or Linux.
3. **A USB iOS HID + Accessibility Automation Daemon**
   - Connect your iPhone over USB (pair & trust the computer once, enable Developer Mode on iOS).
   - Expose the minimal local HTTP interface expected by `uht_email.phone_client.PhoneClient` (for example via `pymobiledevice3` remote `tunneld` + CoreDevice HID/AX bridge, WebDriverAgent, or your local phone controller):

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Verify device connectivity |
| `GET` | `/ax/tree?max_items=120&include_frames=true` | Read live iOS Accessibility labels & bounding frames (`{{x, y}, {w, h}}`) |
| `GET` | `/screenshot?jpeg=1&max_width=828` | Capture screen image (optional) |
| `POST` | `/unlock` | Wake and enter passcode (`{"passcode": "...", "wake_first": true}`) |
| `POST` | `/lock` | Lock screen between bursts so the display rests |
| `POST` | `/launch` | Open iOS Settings (`{"bundle_id": "com.apple.Preferences"}`) |
| `POST` | `/tap` | Tap normalized `(x, y)` in `[0..1]` |
| `POST` | `/scroll` | Scroll `up` or `down` by normalized distance |
| `POST` | `/type` | Type alphanumeric label text |

---

## 2. Install the Package

```bash
git clone https://github.com/konradschrein-star/ultra-high-trust-email-creator.git
cd ultra-high-trust-email-creator

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

pip install -e .
```

Copy `.env.example` to `.env` and fill in your local daemon URL, token, passcode, and primary Apple ID:

```bash
cp .env.example .env
```

> **Security note:** `.env`, `*.db`, `data/`, and `exports/` are all `.gitignore`d by default. Never commit your real passcode, primary Apple ID, or generated aliases to git.

---

## 3. Step-by-Step Usage

### Step A — Harvest Existing Hide My Email Aliases First
Before minting new addresses, index every alias you already have so nothing gets duplicated:

```bash
uht-email harvest --device iphone11pm
```

Supported `--device` logical viewport presets:
- `iphone11pm` (`414 x 896 pt`)
- `iphone14pm`, `iphone15pm` (`430 x 932 pt`)
- `iphone16pm`, `iphone17pm` (`440 x 956 pt`)
- `iphone15`, `iphone16` (`393 x 852 pt`)

Your primary Apple ID (`PRIMARY_APPLE_ID` in `.env`) is automatically filtered out so your real forwarding address can never enter the assignable pool.

### Step B — Run the Overnight Rate-Limit-Safe Creator
Run in gentle, human-paced bursts overnight (locking the screen between bursts so the display isn't left awake):

```bash
uht-email run \
  --device iphone11pm \
  --target 100 \
  --burst-size 5 \
  --cooldown-min 32 \
  --max-hours 14
```

What happens automatically:
1. Unlocks the iPhone and navigates cleanly to **Settings -> Apple Account -> iCloud -> Hide My Email** (self-healing if Settings was on another screen or closed).
2. Creates **5 aliases per burst** with **30–55 seconds** random jitter between each alias (`gm001`, `gm002`, ... — pure lowercase alphanumeric labels so QWERTY and QWERTZ keyboards never swap characters).
3. Strips Apple's hidden Unicode characters (`U+2060` Word Joiner before `@icloud.com`, `U+2011` Non-Breaking Hyphen in German UI).
4. Atomically upserts each confirmed alias into SQLite (WAL mode) + JSON mirror.
5. **Locks the iPhone screen** and cools down **32–39 minutes** before the next burst.
6. If Apple shows a rate-limit alert (`Cannot Create`, `Try Again Later`, `Limit Reached`, or German equivalents), it dismisses the alert, locks the screen, backs off **62–72 minutes**, and resumes cleanly.

### Step C — Check Pool Stats & Claim 1:1 Aliases
Check how many addresses are available:

```bash
uht-email stats
```

Atomically claim **1 guaranteed-unique** alias for a target account (idempotent — calling it twice for the same target returns the same bound alias):

```bash
uht-email claim \
  --slot "ACCT-01" \
  --target-email "target.account@gmail.com" \
  --virgin-only
```

Release an unused alias back to the pool:

```bash
uht-email release "sample.alias.4k@icloud.com"
```

Export your pool to CSV or JSON:

```bash
uht-email export --format csv --out ./exports/icloud_pool.csv
```

---

## 4. Multi-iPhone Scaling (Optional)

Because SQLite runs in **WAL mode with a 30-second busy timeout**, you can run two USB iPhones into the same database simultaneously on separate daemon ports (`8090` and `8091`), staggered by ~16 minutes:

```bash
# Terminal 1 — iPhone 11 Pro Max (port 8090)
uht-email run --url http://127.0.0.1:8090 --device iphone11pm --skip-harvest --target 120 --initial-delay-min 16

# Terminal 2 — iPhone 17 Pro Max (port 8091)
uht-email run --url http://127.0.0.1:8091 --device iphone17pm --skip-harvest --target 120
```

- If both phones share **one Apple ID**, they share one Hide My Email quota (~100–140+ aliases overnight across bursts) and every alias syncs automatically across both phones.
- If each phone is signed into a **separate Apple ID with iCloud+**, you multiply throughput cleanly across independent quotas while storing all aliases in one unified database (`apple_id` column tracks which Apple ID owns each alias).

---

## 5. Optional PostgreSQL Mirror

If multiple machines or autonomous agents need to read/claim from the pool, apply `sql/schema.postgres.sql` to your PostgreSQL database:

```bash
psql "$POSTGRES_DSN" -f sql/schema.postgres.sql
```
