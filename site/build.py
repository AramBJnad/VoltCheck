"""Builds site/index.html from site/explorer.template.html.

The page shows nothing that is not in the source files: this script embeds the
three files verbatim, and the page parses them in the browser at load time.
Run it again whenever one of the source files changes:

    python site/build.py
"""
import json
import pathlib

SITE = pathlib.Path(__file__).resolve().parent
ROOT = SITE.parent

SOURCES = {
    "__SRC_TYPES__": "checklist.types.ts",
    "__SRC_EXAMPLE__": "checklist.example.en.json",
    "__SRC_CONTEXT__": "CONTEXT.md",
}


def embed(name: str) -> str:
    text = (ROOT / name).read_text(encoding="utf-8-sig")
    # A JSON string literal, safe inside <script type="application/json">.
    return json.dumps(text, ensure_ascii=False).replace("</", "<\\/")


def main() -> None:
    page = (SITE / "explorer.template.html").read_text(encoding="utf-8")
    for placeholder, name in SOURCES.items():
        if placeholder not in page:
            raise SystemExit(f"placeholder {placeholder} missing from template")
        page = page.replace(placeholder, embed(name))
    out = SITE / "index.html"
    out.write_text(page, encoding="utf-8")
    print(f"wrote {out} ({len(page.encode('utf-8')):,} bytes)")

    # Full HTML document for opening the page straight from disk.
    preview = SITE / "preview.html"
    preview.write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        "<style>body{margin:0}</style></head><body>\n" + page + "\n</body></html>\n",
        encoding="utf-8",
    )
    print(f"wrote {preview}")


if __name__ == "__main__":
    main()
