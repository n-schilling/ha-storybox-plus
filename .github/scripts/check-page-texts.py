"""Check that every language of the page has the texts English has, with the same placeholders.

Every frontend/storybox-plus-texts-<language>.js holds the keys of the English
texts in storybox-plus-common.js, with their placeholders ({name}). English and
German of the page live in storybox-plus-common.js itself and are compared the
same way. Every language of the page has its translations/<language>.json, so
Home Assistant's texts (check-translations.py) cover it too.

Usage: python3 .github/scripts/check-page-texts.py
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2] / "custom_components" / "storybox_plus"
PLACEHOLDER = re.compile(r"\{\w+\}")
PREFIX = "export default "


def compare(name: str, english: dict[str, str], other: dict[str, str]) -> list[str]:
    """What a language lacks, has too much or writes with other placeholders."""
    problems = [f"{name}: missing {key}" for key in sorted(english.keys() - other.keys())]
    problems += [f"{name}: unknown {key}" for key in sorted(other.keys() - english.keys())]
    for key in sorted(english.keys() & other.keys()):
        want = sorted(PLACEHOLDER.findall(english[key]))
        got = sorted(PLACEHOLDER.findall(other[key]))
        if want != got:
            problems.append(f"{name}: {key} has {got}, English {want}")
    return problems


def page_texts(source: str, language: str) -> dict[str, str]:
    """The texts of one language in storybox-plus-common.js, read without running it."""
    body = source.split("export const TEXTS = {", 1)[1]
    start = body.index(f"\n  {language}: {{\n")
    block = body[start:].split("\n  },\n", 1)[0]
    texts: dict[str, str] = {}
    for key, value in re.findall(r'(\w+): ("(?:[^"\\]|\\.)*")', block):
        texts[key] = json.loads(value)
    return texts


def main() -> int:
    frontend = ROOT / "frontend"
    source = (frontend / "storybox-plus-common.js").read_text(encoding="utf-8")
    page_en = page_texts(source, "en")
    problems = compare("page de", page_en, page_texts(source, "de"))
    languages = set(json.loads(re.search(r"export const LANGUAGES = (\[[^\]]*\])", source)[1]))
    for language in sorted(languages):
        if not (ROOT / "translations" / f"{language}.json").exists():
            problems.append(f"translations/{language}.json: missing file")
        if language in {"en", "de"}:
            continue
        path = frontend / f"storybox-plus-texts-{language}.js"
        if not path.exists():
            problems.append(f"{path.name}: missing file")
            continue
        text = path.read_text(encoding="utf-8")
        body = text[text.index(PREFIX) + len(PREFIX) :].rstrip().removesuffix(";")
        problems += compare(path.name, page_en, json.loads(body))

    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
