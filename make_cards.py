"""Turn lecture-note PDFs into Anki flashcards with LaTeX (MathJax) equations.

    python make_cards.py notes/FRW.pdf --course "Theoretical Cosmology"
    python make_cards.py notes/ --course "Theoretical Cosmology" --level "master's student in physics"

Gemini reads each PDF in chunks of pages (scans and handwriting work too), writes exam-style cards,
and everything lands in one .apkg per course in output/. Double-click it to import into Anki.
Re-running is cheap: finished chunks are cached, and cards keep stable IDs so re-importing updates
them instead of making duplicates.
"""
import argparse
import hashlib
import io
import json
import re
import sys
import time
from pathlib import Path

import genanki
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter

HERE = Path(__file__).parent
OUT = HERE / "output"
CACHE = HERE / ".cache" / "v2"
load_dotenv(HERE / ".env")

import os  # noqa: E402  (after load_dotenv on purpose)

PAGES_PER_CHUNK = 8
DEFAULT_MODEL = "gemini-2.5-flash"

PROMPT = """You are making Anki flashcards for a {level}
preparing the oral/written exam for the course "{course}".
These are pages {first}-{last} of the lecture notes "{name}".

Write flashcards that would help pass a demanding exam on this material:
- definitions and the physical meaning of quantities;
- key equations: ask for the equation AND what each symbol means, or its assumptions/regime of validity;
- the main steps or idea of important derivations (not every line of algebra);
- "why" and "what happens if" questions, limits and special cases, orders of magnitude, typical values;
- connections between ideas from these pages.
Rules:
- One idea per card. Fronts are specific questions; backs are short (1-4 lines), complete and correct.
- Use the notation of the notes. Write ALL maths in LaTeX: inline $...$, display $$...$$.
  Plain text outside maths, no Markdown.
- Only use what is in these pages (fix obvious typos). Skip title pages, references and admin.
- Roughly {per_page} cards per page of real content; fewer for thin pages, none for empty ones.
- Output format, exactly like this for every card, nothing before or after:
Q: <question>
A: <answer, may span several lines>
TAGS: <1-3 short lowercase topic tags with hyphens, comma-separated, e.g. friedmann-equations>
---
"""

# Anki note type: stable IDs so re-imports update the same deck and cards.
MODEL = genanki.Model(
    1607392319,
    "StudyCards (LaTeX)",
    fields=[{"name": "Front"}, {"name": "Back"}, {"name": "Source"}],
    templates=[{
        "name": "Card 1",
        "qfmt": "<div class=front>{{Front}}</div>",
        "afmt": "{{FrontSide}}<hr id=answer><div class=back>{{Back}}</div><div class=src>{{Source}}</div>",
    }],
    css=".card{font-family:Georgia,serif;font-size:20px;text-align:left;color:#111;background:#fff;line-height:1.45;padding:8px}"
        ".nightMode .card,.night_mode .card{color:#eee;background:#1e1e1e}.src{margin-top:14px;font-size:13px;color:#888}",
)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def stable_id(text: str) -> int:
    return int(hashlib.sha1(text.encode()).hexdigest()[:10], 16)


def clean_latex(text: str) -> str:
    """Converts $...$ / $$...$$ to Anki's MathJax delimiters, and newlines to <br>."""
    text = re.sub(r"\$\$(.+?)\$\$", r"\\[\1\\]", text, flags=re.S)
    text = re.sub(r"(?<!\\)\$(.+?)(?<!\\)\$", r"\\(\1\\)", text)
    return text.strip().replace("\n", "<br>")


def chunks(pdf: Path, size: int = PAGES_PER_CHUNK):
    """Yields (first_page, last_page, pdf_bytes) for each run of `size` pages (1-based page numbers)."""
    reader = PdfReader(pdf)
    n = len(reader.pages)
    for start in range(0, n, size):
        writer = PdfWriter()
        for i in range(start, min(start + size, n)):
            writer.add_page(reader.pages[i])
        buf = io.BytesIO()
        writer.write(buf)
        yield start + 1, min(start + size, n), buf.getvalue()


def parse_cards(text: str) -> list[dict]:
    """Reads the plain-text Q/A/TAGS blocks (plain text keeps LaTeX backslashes intact, unlike JSON)."""
    cards = []
    for block in re.split(r"^\s*---+\s*$", text, flags=re.M):
        m = re.search(r"^\s*Q:\s*(.+?)^\s*A:\s*(.+?)(?:^\s*TAGS:(.*))?\Z", block.strip() + "\n", flags=re.M | re.S)
        if m and m[1].strip() and m[2].strip():
            tags = [t.strip() for t in (m[3] or "").split(",") if t.strip()]
            cards.append({"front": m[1].strip(), "back": m[2].strip(), "tags": tags})
    return cards


def ask_gemini(client, models: list[str], pdf_bytes: bytes, prompt: str) -> list[dict]:
    config = types.GenerateContentConfig(temperature=0.3)
    contents = [types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"), prompt]
    last = None
    for attempt in range(3):
        for model in models:
            try:
                resp = client.models.generate_content(model=model, contents=contents, config=config)
                cards = parse_cards(resp.text or "")
                if cards:
                    return cards
                raise ValueError("no cards in the reply")
            except Exception as e:  # busy, rate limit, empty reply: try the next model, then wait and retry
                last = e
                print(f"    {model}: {str(e)[:120]}")
        if attempt < 2:
            time.sleep(20 * (attempt + 1))
    raise RuntimeError(f"Gemini failed on this chunk: {last}")


def cards_for_pdf(client, models, pdf: Path, course: str, per_page: float, level: str) -> list[dict]:
    cards = []
    for first, last, data in chunks(pdf):
        key = hashlib.sha1(data + course.encode() + str(per_page).encode() + level.encode()).hexdigest()[:16]
        cached = CACHE / f"{key}.json"
        if cached.exists():
            got = json.loads(cached.read_text(encoding="utf-8"))
            print(f"  pages {first}-{last}: {len(got)} cards (cached)")
        else:
            prompt = PROMPT.format(course=course, name=pdf.stem, first=first, last=last,
                                   per_page=per_page, level=level)
            got = [c for c in ask_gemini(client, models, data, prompt) if c.get("front") and c.get("back")]
            CACHE.mkdir(parents=True, exist_ok=True)
            cached.write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"  pages {first}-{last}: {len(got)} cards")
        for c in got:
            c["source"] = f"{pdf.stem}, p. {first}-{last}"
        cards += got
    return cards


def build_deck(course: str, cards: list[dict], prefix: str = "StudyCards") -> genanki.Deck:
    deck_name = f"{prefix}::{course}" if prefix else course
    deck = genanki.Deck(stable_id(deck_name), deck_name)
    seen = set()
    for c in cards:
        front, back = clean_latex(c["front"]), clean_latex(c["back"])
        if front.lower() in seen:
            continue
        seen.add(front.lower())
        tags = [slug(course)] + [slug(t) for t in c.get("tags", []) if slug(t)]
        deck.add_note(genanki.Note(model=MODEL, fields=[front, back, c["source"]], tags=tags, guid=genanki.guid_for(course, front)))
    return deck


def main():
    ap = argparse.ArgumentParser(description="Lecture PDFs -> Anki flashcards with LaTeX.")
    ap.add_argument("path", help="a PDF, or a folder of PDFs (one course)")
    ap.add_argument("--course", required=True, help='course name, e.g. "Theoretical Cosmology" (becomes the deck name)')
    ap.add_argument("--per-page", type=float, default=2, help="roughly how many cards per page (default 2)")
    ap.add_argument("--level", default="university student",
                    help='who the cards are for, e.g. "master\'s student in physics"')
    ap.add_argument("--deck-prefix", default="StudyCards",
                    help='parent deck in Anki (default "StudyCards"; "" for none)')
    args = ap.parse_args()

    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        sys.exit("No GEMINI_API_KEY: copy .env.example to .env and add your key.")
    models = [m for m in [os.getenv("STUDYCARDS_MODEL", "").strip(), os.getenv("GEMINI_MODEL", "").strip()]
              + [m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", "").split(",")] if m]
    models = list(dict.fromkeys(models)) or [DEFAULT_MODEL]
    client = genai.Client(api_key=key)

    path = Path(args.path)
    pdfs = sorted(path.glob("*.pdf")) if path.is_dir() else [path]
    if not pdfs or not all(p.exists() for p in pdfs):
        sys.exit(f"No PDF found at {path}")

    cards = []
    for pdf in pdfs:
        print(f"{pdf.name}")
        try:
            cards += cards_for_pdf(client, models, pdf, args.course, args.per_page, args.level)
        except Exception as e:  # keep going: one bad PDF shouldn't lose the rest
            print(f"  skipped: {e}")

    if not cards:
        sys.exit("No cards were made.")
    OUT.mkdir(exist_ok=True)
    deck = build_deck(args.course, cards, args.deck_prefix)
    apkg = OUT / f"{slug(args.course)}.apkg"
    genanki.Package(deck).write_to_file(apkg)
    with (OUT / f"{slug(args.course)}.tsv").open("w", encoding="utf-8") as f:  # readable copy to skim
        for n in deck.notes:
            f.write("\t".join(n.fields) + "\n")
    print(f"\n{len(deck.notes)} cards -> {apkg}\nDouble-click the .apkg to import into Anki.")


if __name__ == "__main__":
    main()
