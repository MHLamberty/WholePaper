# Contributing

The most useful contribution is a paper that WholePaper gets wrong. Open an issue with a DOI or link, the page, and what is missing or changed. Please do not attach papers that may not be shared.

## Set up

```
python -m venv .venv
.venv\Scripts\activate            (Windows)
source .venv/bin/activate         (macOS and Linux)
python -m pip install -e ".[test]"
python -m wholepaper --get-model
python -m pytest -n auto
```

The tests draw their own small PDFs. They need neither the layout model nor real papers.

## Where things are

| Folder or file | What it holds |
|---|---|
| `src/wholepaper/` | The converter |
| `inventory.py`, `layout.py`, `repair.py` | Record everything on a page, find its blocks, add what the layout model missed |
| `text.py`, `underline.py`, `order.py`, `book.py` | Letters to words, reading order, pages to a book |
| `jumps.py` | Links from citations and mentions to their targets |
| `pictures.py`, `epub.py` | Crop and size the pictures, write the EPUB |
| `checks.py`, `verify.py`, `looks.py` | The checks |
| `cli.py`, `app/` | The command line and the window |
| `tests/` | Tests. `simple.py` and `papers.py` draw the PDFs they use |
| `packaging/` | Builds the Windows and Mac downloads |
| `docs/` | Documentation |
| `.github/` | Automatic tests, the release build and the issue forms |

## Rules of the house

- **Nothing may be lost silently.** If the program cannot show something faithfully, it keeps a picture. If it cannot do that, it says so.
- **Test first.** For a lost or changed character, write a test that draws the smallest page with the fault and watch it fail. `tests/test_silent_loss.py` and `tests/test_hostile.py` are full of examples.
- **Checks must not share the mistake.** `verify.py` reads the PDF again and has its own copy of small tables on purpose. Do not import the rule that you are checking.
- **Licences.** No code or packages under GPL or AGPL.
- **Never commit papers or books.** `.gitignore` blocks PDFs and EPUBs.

## Building the downloads

`packaging/build_windows.py` and `packaging/build_macos.py` build them, and `packaging/smoke.py` tries the result. The release workflow runs all three. See [docs/publishing.md](docs/publishing.md).
