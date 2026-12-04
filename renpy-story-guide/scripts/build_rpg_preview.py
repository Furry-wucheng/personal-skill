"""Build a self-contained, Chinese walkthrough preview from the game's guide.json."""
import argparse
import html
import json
from pathlib import Path

from validate_guide import unique_object, validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("guide", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--title")
    args = parser.parse_args()
    if args.output.resolve() == args.guide.resolve() or args.output.suffix.lower() != ".html":
        parser.error("Choose a separate .html output file.")
    with args.guide.open(encoding="utf-8-sig") as source:
        guide = json.load(source, object_pairs_hook=unique_object)
    validate(guide, None)
    if not guide.get("walkthrough", {}).get("sections"):
        parser.error("The guide needs walkthrough sections.")
    template = (Path(__file__).resolve().parents[1] / "assets/rpg-preview.html").read_text(encoding="utf-8")
    payload = json.dumps(guide, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    title = html.escape(args.title or guide["chapter"]["title"][0])
    document = template.replace("__GUIDE_TITLE__", title).replace("__GUIDE_JSON__", payload, 1)
    args.output.write_text(document, encoding="utf-8")


if __name__ == "__main__":
    main()
