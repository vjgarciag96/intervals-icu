"""`intervals` command line. Prints JSON so people, scripts and AI agents can pipe it."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import timedelta

from intervals_icu.client import SPORTS, IntervalsClient, IntervalsError, today


def _add_range(p: argparse.ArgumentParser, back: int, ahead: int) -> None:
    p.add_argument("--from", dest="oldest", default=(today() - timedelta(days=back)).isoformat(),
                   help=f"first day, YYYY-MM-DD (default: {back} days ago)")
    p.add_argument("--to", dest="newest", default=(today() + timedelta(days=ahead)).isoformat(),
                   help="last day, YYYY-MM-DD" + (f" (default: {ahead} days ahead)" if ahead else " (default: today)"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="intervals", description="Intervals.icu training data and workout planning.")
    sub = parser.add_subparsers(dest="command", required=True)

    _add_range(sub.add_parser("activities", help="list completed activities"), back=14, ahead=0)

    p = sub.add_parser("activity", help="one activity with its intervals")
    p.add_argument("id")

    _add_range(sub.add_parser("fitness", help="daily fitness/fatigue/form and wellness"), back=28, ahead=0)
    _add_range(sub.add_parser("calendar", help="planned workouts and events"), back=0, ahead=14)

    p = sub.add_parser("create", help="plan a workout (Intervals.icu pushes it to connected devices)")
    p.add_argument("--date", required=True)
    p.add_argument("--sport", required=True, choices=SPORTS)
    p.add_argument("--name", required=True)
    p.add_argument("--description", required=True,
                   help="Intervals.icu workout syntax; use '-' to read it from stdin")

    p = sub.add_parser("update", help="change a planned workout")
    p.add_argument("id")
    p.add_argument("--date")
    p.add_argument("--sport", choices=SPORTS)
    p.add_argument("--name")
    p.add_argument("--description", help="use '-' to read from stdin")

    p = sub.add_parser("delete", help="delete a planned workout")
    p.add_argument("id")
    return parser


def _description(value: str | None) -> str | None:
    return sys.stdin.read() if value == "-" else value


def run(args: argparse.Namespace, client: IntervalsClient) -> object:
    match args.command:
        case "activities":
            return client.activities(args.oldest, args.newest)
        case "activity":
            return client.activity(args.id)
        case "fitness":
            return client.wellness(args.oldest, args.newest)
        case "calendar":
            return client.calendar(args.oldest, args.newest)
        case "create":
            return client.create_workout(args.date, args.sport, args.name, _description(args.description))
        case "update":
            return client.update_workout(args.id, day=args.date, sport=args.sport, name=args.name,
                                         description=_description(args.description))
        case "delete":
            client.delete_workout(args.id)
            return {"deleted": args.id}
    raise AssertionError(args.command)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with IntervalsClient() as client:
            result = run(args, client)
    except IntervalsError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
