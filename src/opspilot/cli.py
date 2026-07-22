from __future__ import annotations
import argparse, json
from .events import make_event, EVENTS
from .repository import Repository
from .tools import tool_specs
from .seed import reseed
from .uc05_cicd_agent import analyze_pipeline_failure


def main():
    parser = argparse.ArgumentParser(prog='opspilot')
    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('seed')
    sub.add_parser('list-tools')
    ev = sub.add_parser('emit-event')
    ev.add_argument('name', choices=sorted(EVENTS.keys()))
    sub.add_parser('audit')

    uc05 = sub.add_parser('uc05')
    uc05.add_argument('run_id')
    uc05.add_argument('request_id')
    uc05.add_argument('--approval-token', default=None)
    uc05.add_argument('--dry-run', dest='dry_run', action='store_true')
    uc05.add_argument('--no-dry-run', dest='dry_run', action='store_false')
    uc05.set_defaults(dry_run=True)

    args = parser.parse_args()
    repo = Repository()
    if args.cmd == 'seed':
        reseed()
        print('seed ok')
    elif args.cmd == 'list-tools':
        print(json.dumps(tool_specs(), indent=2, ensure_ascii=False))
    elif args.cmd == 'emit-event':
        event = make_event(args.name)
        repo.record_event(**event)
        print(json.dumps(event, indent=2, ensure_ascii=False))
    elif args.cmd == 'audit':
        print(json.dumps(repo.list_audit(), indent=2, ensure_ascii=False))
    elif args.cmd == 'uc05':
        result = analyze_pipeline_failure(
            run_id=args.run_id,
            request_id=args.request_id,
            approval_token=args.approval_token,
            dry_run=args.dry_run,
        )
        print(json.dumps(result.model_dump(), indent=2, ensure_ascii=False))

if __name__ == '__main__':
    main()
