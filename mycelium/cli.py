"""Small HTTP client for the existing app; never opens its store or starts servers."""

import argparse
import json
import os
import sys
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def _parser():
    parser = argparse.ArgumentParser(prog="mycelium", description=__doc__)
    parser.add_argument("--api-url", default=os.environ.get("MYCELIUM_API_URL", "http://127.0.0.1:8000"),
                        help="Running Mycelium backend URL (or MYCELIUM_API_URL)")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("prime", "Restore bounded memory context"),
                            ("search", "Find additional memory evidence"),
                            ("sources", "Read the evidence behind claim IDs")):
        command = commands.add_parser(name, help=help_text)
        if name == "sources":
            command.add_argument("claim_ids", nargs="+")
        else:
            command.add_argument("query", **({"nargs": "?", "default": ""} if name == "prime" else {}))
        command.add_argument("--budget", type=int, default=6000, help="Maximum rendered evidence tokens (256–32768)")
        command.add_argument("--json", action="store_true", help="Print structured evidence and status")
    remember = commands.add_parser("remember", help="Save an explicitly authored statement")
    remember.add_argument("text", help="Statement, or - to read standard input")
    remember.add_argument("--key", help="Stable idempotency key for safe retries")
    remember.add_argument("--subject", help="Existing subject entity ID")
    remember.add_argument("--session", default="saved-memories", help="Source session ID")
    remember.add_argument("--author", default="user", help="Name of the statement's author")
    remember.add_argument("--role", choices=("user", "assistant", "tool"), default="user")
    remember.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    key = None
    if args.command == "remember":
        key = args.key or str(uuid.uuid4())
        payload = {"text": sys.stdin.read() if args.text == "-" else args.text,
                   "idempotency_key": key, "subject_entity_id": args.subject,
                   "session_id": args.session, "author": args.author, "role": args.role}
        endpoint = "remember"
    else:
        payload = {"budget_tokens": args.budget}
        if args.command == "sources":
            payload["claim_ids"] = args.claim_ids
            endpoint = "sources/read"
        else:
            payload["query"] = args.query
            endpoint = "context" if args.command == "prime" else "search"
    url = args.api_url.rstrip("/") + "/api/memory/" + endpoint
    request = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=120) as response:
            result = json.load(response)
    except HTTPError as exc:
        print(f"Mycelium returned HTTP {exc.code}: {exc.read().decode(errors='replace')}", file=sys.stderr)
        if key:
            print(f"Retry unchanged input with --key {key}", file=sys.stderr)
        return 1
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        print(f"Could not read Mycelium's response at {args.api_url}: {exc}. Check that the app is running.", file=sys.stderr)
        if key:
            print(f"The save may have completed. Retry unchanged input with --key {key}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "remember":
        print(f"Saved {result['claim_id']} (source {result['source_id']})")
    else:
        print(result["rendered_context"])
    return 0
