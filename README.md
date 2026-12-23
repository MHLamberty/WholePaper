# WholePaper

WholePaper turns research paper PDFs into EPUBs that are comfortable to read on an e-reader, tablet or phone. After each conversion it opens the finished EPUB and compares it with the PDF, letter by letter and picture by picture. If something is missing, it tells you and does not hand you a book that only looks finished.

It runs on your own computer. Your papers are never uploaded.

> **Status: beta.** Five of the seven planned checks work. Reading order is not checked yet, so keep the PDF at hand. See [Known limits](docs/limits.md).

![The WholePaper window: a finished paper, one being read page by page, and one waiting](docs/window.png)

## What you get

- **Text you can resize**, taken from the PDF itself. No AI writes or rewrites a word.
- **Figures, tables and equations** cut out of the page as pictures, exactly as printed.
- **Symbols that text cannot show faithfully**, such as an x with a bar, as small pictures inside the sentence.
- **Links that jump.** Tap a citation to see its entry in the reference list, or a mention of a figure, table, equation or section to go there. Your reader's back button returns you.
- **Two kinds of EPUB** from one conversion:
  - *Standard* for iPad, Kindle, Kobo, phones and computers, with full-size colour figures.
  - *X4* for the Xteink X4 with CrossInk, with grey figures sized for its small screen.
- **A comparison view** that shows a PDF page next to the same place in the book.

## Install

> **There is no release yet.** The Windows and Mac downloads will appear on the [Releases page](../../releases). Until then, install WholePaper [with Python](#with-python).

### With Python

This works on Windows, macOS 14 or later, and Linux. You need [Python](https://www.python.org/downloads/) 3.11 or later and [Git](https://git-scm.com/downloads). You also need about 1 GB of free space.

**1. Get the program**

```
git clone https://github.com/MHLamberty/WholePaper.git
cd WholePaper
```

Without Git, press *Code*, then *Download ZIP* at the top of this page. Unpack it and open a terminal in that folder.

**2. Install it in a folder of its own**

On Windows, in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install .
.venv\Scripts\python -m wholepaper --get-model
```

On macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m wholepaper --get-model
```

The last line downloads the layout model once (171 MB, from Hugging Face) and checks its fingerprint.

**3. Open it**

| Windows | macOS or Linux |
|---|---|
| `.venv\Scripts\python -m wholepaper.app.main` | `.venv/bin/python -m wholepaper.app.main` |

**To update**, run `git pull`, then the `pip install .` line again. **To remove it**, delete the `WholePaper` folder. Your EPUBs are somewhere else and stay.

### With a download

Once there is a release, get the file for your computer from the [latest release](../../releases/latest).

| Computer | File |
|---|---|
| Windows 10 or 11, 64-bit | `…-windows-x64-setup.exe`, or the `portable.zip` if you do not want to install anything |
| Mac with Apple silicon, macOS 14 or later | `…-macos-apple-silicon.dmg` |
| Mac with Intel, macOS 14 or later | `…-macos-intel.dmg` |

The downloads are not signed yet, so your computer will warn you:

- **Windows** may say "Windows protected your PC". If you trust this project, choose *More info*, then *Run anyway*.
- **Windows with Smart App Control** may block the installer and offer no such choice. Please do not turn that protection off for WholePaper. Install it [with Python](#with-python) instead. If the installer did run, open WholePaper from the Start menu and not with `WholePaper.exe`: the Start menu entry uses a Python that its makers have signed.
- **macOS** says that it cannot check the app. Open *System Settings*, *Privacy & Security*, and choose *Open Anyway*.

To check that a download is the one built here, compare it with `SHA256SUMS.txt` in the release.

## Use

1. Start WholePaper and drop PDFs or a whole folder into the window.
2. Choose your readers and the folder for the EPUBs. By default they go to `Documents/WholePaper`.
3. Press **Convert**.
4. On a finished paper, press **Compare with the PDF** to look it over, or a **Copy** button to put it on an e-reader.

The strip under each paper shows what became of every page: text and figures, mostly pictures, or kept as one picture.

[Getting books onto your device](docs/devices.md) covers iPad, Kindle, Kobo and the X4.

### On the command line

```
python -m wholepaper paper.pdf
python -m wholepaper *.pdf --for standard,x4 --out books --name-by title
python -m wholepaper --help
```

Use the `python` from the `.venv` folder, as above. The command ends with 0 if every check passed, 2 if a book failed a check, and 1 for other problems.

## How it makes sure nothing is lost

Before it looks at the layout, WholePaper records every character and every mark on each page. Then a layout model finds text blocks, figures, tables and equations. Whatever the model misses is still on the record, and is added as text or as a picture. Finally the EPUB is reopened and compared with a second reading of the PDF. [How it works](docs/how-it-works.md) has the details and the reasons.

The checks cannot tell you that:

- the paragraphs are in the right order;
- the PDF itself stores the right letter. If a PDF shows "µm" but stores "mm", the book will say "mm".

## Documentation

| Page | What it covers |
|---|---|
| [Getting books onto your device](docs/devices.md) | iPad, Kindle, Kobo and Xteink X4 |
| [Known limits](docs/limits.md) | What the checks cannot see, and what does not work well yet |
| [How it works](docs/how-it-works.md) | The steps, the checks and the reasons for them |
| [Roadmap](docs/roadmap.md) | What is planned |
| [Changes](CHANGELOG.md) | What is new in each version |

## Help and contributing

Found something missing in a book? That is the most useful report you can make: [open an issue](../../issues/new/choose). [CONTRIBUTING.md](CONTRIBUTING.md) explains how to run the tests and where to find things in the code.

## Licence

[Apache License 2.0](LICENSE). The layout model is [docling-layout-heron-onnx](https://huggingface.co/docling-project/docling-layout-heron-onnx) by the Docling project, also Apache 2.0. [NOTICE](NOTICE) lists everything else in the downloads.

Convert only papers that you may copy for your own use, and check the paper's licence before you share an EPUB.
