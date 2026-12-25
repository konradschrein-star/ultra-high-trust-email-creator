"""CLI entrypoint for `uht-email` (Ultra High-Trust Email Creator)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .db import AliasPoolDB
from .worker import DEVICE_PRESETS, WorkerConfig, run_worker


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="uht-email",
        description="Automated iCloud+ Hide My Email pool builder & 1:1 recovery-email database.",
    )
    parser.add_argument("--db", type=Path, default=None, help="Path to SQLite database file")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # harvest
    p_h = sub.add_parser("harvest", help="Harvest all existing Hide My Email aliases from your USB iPhone into SQLite")
    p_h.add_argument("--url", default=None, help="Override PHONE_DAEMON_URL")
    p_h.add_argument("--device", choices=sorted(DEVICE_PRESETS), default="iphone11pm")
    p_h.add_argument("--device-tag", default=None)

    # run
    p_r = sub.add_parser("run", help="Run the rate-limit-safe overnight Hide My Email creator")
    p_r.add_argument("--url", default=None, help="Override PHONE_DAEMON_URL (e.g. http://127.0.0.1:8090)")
    p_r.add_argument("--device", choices=sorted(DEVICE_PRESETS), default="iphone11pm")
    p_r.add_argument("--device-tag", default=None)
    p_r.add_argument("--label-prefix", default="gm", help="Alphanumeric label prefix (default: gm -> gm001)")
    p_r.add_argument("--target", type=int, default=50, help="New aliases to create in this run (default: 50)")
    p_r.add_argument("--burst-size", type=int, default=5, help="Aliases per burst before cooldown (default: 5)")
    p_r.add_argument("--cooldown-min", type=float, default=32.0, help="Base cooldown minutes between bursts")
    p_r.add_argument("--max-hours", type=float, default=12.0, help="Hard runtime cap in hours")
    p_r.add_argument("--initial-delay-min", type=float, default=0.0, help="Optional stagger delay for multi-iPhone setups")
    p_r.add_argument("--skip-harvest", action="store_true", help="Skip scrolling existing aliases before creating")

    # claim
    p_c = sub.add_parser("claim", help="Atomically claim 1 unique unused @icloud.com alias for a target account")
    p_c.add_argument("--slot", required=True, help="Account/profile slot ID (e.g. SLOT-01)")
    p_c.add_argument("--target-email", required=True, help="Target account email (e.g. account@gmail.com)")
    p_c.add_argument("--virgin-only", action="store_true", help="Only pick aliases newly created by this tool")
    p_c.add_argument("--notes", default="", help="Optional binding note")

    # release
    p_rel = sub.add_parser("release", help="Release an alias back into the available pool")
    p_rel.add_argument("email", help="The @icloud.com alias to release")

    # stats
    sub.add_parser("stats", help="Show current pool counts by status")

    # export
    p_e = sub.add_parser("export", help="Export pool to JSON or CSV")
    p_e.add_argument("--format", choices=("json", "csv"), default="csv")
    p_e.add_argument("--out", type=Path, required=True, help="Output file path")

    args = parser.parse_args(argv)

    with AliasPoolDB(db_path=args.db) as db:
        if args.cmd == "harvest":
            cfg = WorkerConfig(
                base_url=args.url,
                logical_viewport=DEVICE_PRESETS[args.device],
                device_tag=args.device_tag or args.device,
                harvest_only=True,
            )
            run_worker(cfg, db)
            print(json.dumps(db.stats(), indent=2))
            return 0

        if args.cmd == "run":
            cfg = WorkerConfig(
                base_url=args.url,
                logical_viewport=DEVICE_PRESETS[args.device],
                device_tag=args.device_tag or args.device,
                label_prefix=args.label_prefix,
                target=args.target,
                burst_size=args.burst_size,
                cooldown_min=args.cooldown_min,
                max_hours=args.max_hours,
                initial_delay_min=args.initial_delay_min,
                skip_harvest=args.skip_harvest,
            )
            created = run_worker(cfg, db)
            print(json.dumps({"created": created, "stats": db.stats()}, indent=2))
            return 0

        if args.cmd == "claim":
            res = db.claim(
                slot=args.slot,
                target_email=args.target_email,
                virgin_only=args.virgin_only,
                notes=args.notes,
            )
            if not res:
                print("ERROR: No available @icloud.com aliases in pool.", file=sys.stderr)
                return 1
            print(json.dumps(res, indent=2))
            return 0

        if args.cmd == "release":
            ok = db.release(args.email)
            print(json.dumps({"released": ok, "email": args.email}))
            return 0 if ok else 1

        if args.cmd == "stats":
            print(json.dumps(db.stats(), indent=2))
            return 0

        if args.cmd == "export":
            n = db.export_csv(args.out) if args.format == "csv" else db.export_json(args.out)
            print(json.dumps({"exported": n, "path": str(args.out), "format": args.format}))
            return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
