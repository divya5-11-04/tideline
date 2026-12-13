import argparse
import sys

from .config import Config, ROOT
from .db import connect, init_db, now_utc
from .search import RunbookIndex, load_runbooks
from .triage import triage


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tideline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="fill the database with synthetic requests and incidents")
    s.add_argument("--count", type=int, default=600)
    s.add_argument("--days", type=int, default=60)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--reset", action="store_true", help="delete existing rows first")
    e = sub.add_parser("evaluate", help="measure triage accuracy")
    e.add_argument("--out", help="write the markdown table to this file")
    sv = sub.add_parser("serve", help="run the development server")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=5000)
    args = ap.parse_args(argv)
    cfg = Config.from_env()

    if args.cmd == "seed":
        from .datagen import seed_database
        conn = connect(cfg.db_path)
        init_db(conn)
        if args.reset:
            conn.executescript("DELETE FROM requests; DELETE FROM incidents;")
        index = RunbookIndex(load_runbooks(cfg.runbook_dir))
        seed_database(conn, lambda t: triage(t, index), count=args.count, days=args.days, end=now_utc(), seed=args.seed)
        print(f"seeded {args.count} requests into {cfg.db_path}")
    elif args.cmd == "evaluate":
        from .evaluate import errors, load_heldout, run_all, to_markdown
        index = RunbookIndex(load_runbooks(cfg.runbook_dir))
        table = to_markdown(run_all(index, ROOT / "tests/data/heldout.csv"))
        print(table)
        hard = ROOT / "tests/data/heldout_hard.csv"
        if hard.exists():
            print("\nErrors on the hard held-out set (lexicon + retrieval):")
            for text, field, want, got in errors(load_heldout(hard), index):
                print(f"  {field}: expected {want}, got {got} | {text}")
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(table + "\n")
    elif args.cmd == "serve":
        from .app import create_app
        create_app(cfg).run(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
