#!/usr/bin/env python3
"""Which genres, languages and ages the bought figures of an account carry.

Signs in once with e-mail and password (asked for in the terminal, never
stored; a plain session, no offline token, so Home Assistant's login stays
untouched), reads every household's content figures from the cloud's
GraphQL library with the fields the web app my.tonies.com asks for, and
prints per field the values that occur with how many figures carry each.

Usage: python3 scripts/library_values.py [e-mail] [--examples N] [--out FILE]

--examples N  names up to N figures per genre (default 3, 0: none)
--out FILE    also writes every figure's values as JSON, for later work
              (titles and IDs of the account: keep the file private)

Standard library only.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import getpass
import json
import sys
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

TOKEN_URL = "https://login.tonies.com/auth/realms/tonies/protocol/openid-connect/token"
CLIENT_ID = "meine-tonies"
GRAPHQL_URL = "https://api.prod.tcs.toys/v2/graphql"
QUERY = """
query {
  households {
    id
    name
    contentTonies {
      id
      title
      languageUnicode
      minAge
      genre { key title }
      series { name group { name } }
      secondsPresent
    }
  }
}
"""


def _post(url: str, data: bytes, headers: dict[str, str]) -> Any:
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="replace")[:300]
        sys.exit(f"{url} answered {err.code}: {body}")


def sign_in(email: str, password: str) -> str:
    form = urllib.parse.urlencode(
        {
            "client_id": CLIENT_ID,
            "grant_type": "password",
            "username": email,
            "password": password,
            "scope": "openid",
        }
    ).encode()
    body = _post(TOKEN_URL, form, {"Content-Type": "application/x-www-form-urlencoded"})
    token = body.get("access_token") if isinstance(body, dict) else None
    if not isinstance(token, str):
        sys.exit("The login answered without a token")
    return token


def read_library(token: str) -> list[dict[str, Any]]:
    body = _post(
        GRAPHQL_URL,
        json.dumps({"query": QUERY}).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    if body.get("errors"):
        print("GraphQL errors:", json.dumps(body["errors"], indent=1), file=sys.stderr)
    data = body.get("data") or {}
    figures = []
    for household in data.get("households") or []:
        for tonie in household.get("contentTonies") or []:
            figures.append({**tonie, "household": household.get("name")})
    if not figures and body.get("errors"):
        sys.exit("No figures read")
    return figures


def _table(title: str, counts: Counter[Any], total: int, label: Any = str) -> None:
    print(f"\n{title} ({len(counts)} values)")
    for value, count in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0]))):
        print(f"  {count:4d}  {count * 100 / total:5.1f} %  {label(value)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("email", nargs="?")
    parser.add_argument("--examples", type=int, default=3)
    parser.add_argument("--out")
    args = parser.parse_args()
    email = args.email or input("E-mail of the tonies account: ").strip()
    token = sign_in(email, getpass.getpass("Password (not shown): "))
    figures = read_library(token)
    total = len(figures)
    print(f"{total} content figures in {len({f['household'] for f in figures})} household(s)")
    if not total:
        return

    genres: Counter[tuple[str | None, str | None]] = Counter()
    examples: dict[tuple[str | None, str | None], list[str]] = defaultdict(list)
    languages: Counter[str | None] = Counter()
    ages: Counter[int | None] = Counter()
    by_genre_age: Counter[tuple[str | None, int | None]] = Counter()
    for f in figures:
        g = f.get("genre") or {}
        genre = (g.get("key"), g.get("title"))
        genres[genre] += 1
        if len(examples[genre]) < args.examples:
            examples[genre].append(f.get("title") or "?")
        languages[f.get("languageUnicode")] += 1
        ages[f.get("minAge")] += 1
        by_genre_age[(genre[0], f.get("minAge"))] += 1

    _table(
        "Genres (key · title)",
        genres,
        total,
        lambda v: (
            f"{v[0] or '(none)'} · {v[1] or '(none)'}"
            + (f"   e.g. {'; '.join(examples[v])}" if examples[v] else "")
        ),
    )
    _table("Languages", languages, total, lambda v: v or "(none)")
    _table("Minimum age", ages, total, lambda v: "(none)" if v is None else f"{v}+")

    age_values = sorted({a for _, a in by_genre_age}, key=lambda a: (a is None, a or 0))
    genre_keys = sorted({k for k, _ in by_genre_age}, key=lambda k: (k is None, k or ""))
    print("\nGenre by minimum age (figures)")
    head = "".join(f"{('-' if a is None else f'{a}+'):>6}" for a in age_values)
    print(f"  {'':24}{head}")
    for key in genre_keys:
        row = "".join(f"{by_genre_age.get((key, a), 0) or '':>6}" for a in age_values)
        print(f"  {(key or '(none)')[:24]:24}{row}")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as file:
            json.dump(figures, file, ensure_ascii=False, indent=1)
        print(f"\nEvery figure written to {args.out} (private: titles and IDs)")


if __name__ == "__main__":
    main()
