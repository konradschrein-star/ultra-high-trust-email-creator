# OpSec & Deliverability Checklist

Why **iCloud+ Hide My Email (`@icloud.com`)** works far better than custom-domain catch-alls for high-trust recovery and account hygiene — and the rules that keep it clean.

---

## Why Custom Domains Fail at Scale

If you attach 50–300 accounts to `user1@yourdomain.com`, `user2@yourdomain.com`, ..., major identity providers trivially cluster them by:
1. **Shared domain** (`*@yourdomain.com`)
2. **Shared MX record / mailserver IP**
3. **Domain registration age & WHOIS/DNS fingerprint**

One account flag can cascade across the entire cluster sharing that recovery domain.

## Why iCloud+ Hide My Email (`@icloud.com`) Is Structurally Stronger

- **Shared consumer domain:** Every alias ends in `@icloud.com` — the same domain used by hundreds of millions of real Apple consumers.
- **Shared Apple MX infrastructure:** All aliases route through Apple's own `mx*.mail.icloud.com` servers. External platforms cannot tell that two random `@icloud.com` aliases forward to the same Apple inbox.
- **Centralized inbox, zero maintenance:** All recovery codes land in one Apple Mail inbox without maintaining dozens of separate IMAP logins.
- **High long-term survivability:** Unlike disposable/temp-mail domains (which are widely blocklisted), `@icloud.com` is one of the highest-reputation consumer email domains on the internet.

---

## 5 Operational Rules (Follow Strictly)

1. **Strictly 1:1 binding — NEVER reuse an alias across two accounts.**
   - Always allocate via `uht-email claim --slot ... --target-email ...` so SQLite enforces uniqueness.
   - Use `--virgin-only` when assigning to high-value accounts so previously harvested legacy aliases are never mixed in.
2. **Turn ON Apple Mail Privacy Protection & never click remote links.**
   - In Apple Mail (`Settings -> Mail -> Privacy Protection`), enable **Protect Mail Activity** (hides IP and blocks tracking pixels).
   - When verifying a recovery email or security check, **only read/copy the 6-digit verification code** and paste it inside the account's own isolated/proxied browser profile.
   - **Never click** "Yes, it was me" or "Review security activity" links directly inside Apple Mail from your personal unproxied IP.
3. **Warm up sessions before changing recovery settings.**
   - Adding a recovery email within the first 2 minutes of a fresh login on a new IP is a common risk-engine trigger.
   - Let newly signed-in sessions settle for **24–72 hours** before modifying security/recovery settings.
4. **Never deactivate an assigned Hide My Email alias.**
   - Deleting/deactivating an alias in iCloud permanently breaks recovery access for whichever account it was bound to. Keep the `assigned_slot` and `assigned_target` database backed up.
5. **Diversify past 100+ accounts.**
   - Apple enforces rolling hourly/daily creation limits (~5/burst, ~100+/day observed across paced bursts, with a per-Apple-ID total ceiling around ~700–800 active aliases).
   - For fleets beyond ~100–200 accounts, either spread across multiple Apple IDs or mix `@icloud.com` with other top-tier consumer providers (`@outlook.com`, `@yahoo.com`, `@gmx.de`, `@proton.me`).
