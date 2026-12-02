# StudyCards: lecture PDFs → Anki flashcards (with LaTeX)

StudyCards turns your lecture notes into exam-style [Anki](https://apps.ankiweb.net/) flashcards. Gemini reads the PDFs, whether typed, scanned or handwritten, and writes cards covering:

- definitions and the physical meaning of quantities
- key equations, plus what each symbol means and when the equation holds
- the main idea of each important derivation
- "why" and "what happens if" questions, limiting cases and typical values

The maths is real LaTeX, which Anki shows with its built-in MathJax. I built it to study for the theoretical cosmology and physics exams in my MSc, but it works for any subject.

## Example card

> **Q:** How does the magnitude of the three-momentum of a free-falling particle scale in an FRW universe?
> **A:** It redshifts as \(a^{-1}\). Since \(p^\alpha = m u^\alpha\), the three-momentum falls as \(a^{-1}\), and the same holds for photons.
> *FRW, p. 1-7*

## Setup

```bash
git clone https://github.com/haimant/StudyCards.git
cd StudyCards
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                 # then paste your Gemini API key into .env
```

You can get a free API key from [Google AI Studio](https://aistudio.google.com/apikey).

## Make a deck

```bash
# one PDF
python make_cards.py notes/FRW.pdf --course "Theoretical Cosmology"

# a whole course folder, with the level of the cards set
python make_cards.py notes/ --course "Theoretical Cosmology" --level "master's student in physics"
```

Then double-click `output/<course>.apkg` to import it into Anki as the deck **StudyCards::<course>**. The script also writes `output/<course>.tsv`, a plain-text copy you can skim.

| Option | Default | What it does |
|---|---|---|
| `--per-page` | 2 | roughly how many cards per page |
| `--level` | university student | who the cards are written for |
| `--deck-prefix` | StudyCards | parent deck in Anki (`""` for none) |

## How it works

- Big PDFs are sent to Gemini **8 pages at a time**.
- Each finished chunk is cached in `.cache/`. If you hit a rate limit, re-running only redoes the missing chunks, so free-tier quota isn't wasted.
- Every card gets a **stable ID**. Re-importing a course updates the existing cards instead of adding duplicates.
- Each card shows its source (PDF name and pages) under the answer.
- If a model is busy, the script tries the fallback models from `.env`, then waits and retries.

**Check the cards before you trust them.** They come straight from your notes, but AI can still get a sign or a factor wrong. Fix or suspend bad cards in Anki.

## Tests

```bash
python test_make_cards.py
```

## License

MIT
