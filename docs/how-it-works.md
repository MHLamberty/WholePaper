# How it works

## The rule

Nothing may disappear without a word. So the program first writes down what is on the page, and only then tries to understand it.

## The steps

1. **Inventory** (`inventory.py`). PDFium lists every character with its place, size, font and style. The page is also drawn, and every change of brightness is recorded as a mark. This needs no understanding of the layout, so nothing can be overlooked for being unusual. Signs drawn as something else than their stored text are found here (`looks.py`) and shown as pictures.
2. **Layout** (`layout.py`). A small neural network (Docling's layout model, run with ONNX Runtime) draws boxes round text blocks, figures, tables and equations. It supplies boxes only, never text. It often draws a box round each panel of a figure, so `figures.py` joins the panels that share a caption. If the joined page fails a check, the panels stay apart.
3. **Repair** (`repair.py`). Boxes are fitted to the real letters and marks. Whatever no box covers is added: letters as text, everything else as pictures.
4. **Words** (`text.py`). Letters become words with bold, italic, underlined, raised and lowered text. A thin line is an underline only if it clearly is one (`underline.py`). A word that this cannot show exactly becomes a small picture.
5. **Page checks** (`checks.py`, `pages.py`). If anything on a page is still unaccounted for, the whole page is kept as one picture.
6. **Book** (`order.py`, `book.py`). Pages are joined: columns, sentences that run on past a figure or page, hyphens at line ends, headings and running headers.
7. **Links** (`jumps.py`). Citations and mentions such as "Fig. 2" are compared with the reference list, the captions, the equation numbers and the headings. Links stored in the PDF are used too, but only if the words at the target agree with those of the link: in many papers the stored places are a line, a column or a whole page off.
8. **EPUB** (`epub.py`, `pictures.py`). Every picture is made from a recipe (page, box and scale), so it can be made again.
9. **Final comparison** (`verify.py`). The finished file is opened again and compared with a second reading of the PDF. Several helper processes share that reading, and all versions of the book are compared with it. It never uses anything from the first reading.

## The checks

| | Check | State |
|---|---|---|
| 1 | Every visible character is in the text or inside a picture | works |
| 2 | Every mark on the page is explained by text or lies inside a picture | works |
| 3 | No picture cuts through a mark at its edge | works |
| 4 | Reading order agrees with a second method | planned |
| 5 | Text agrees with what the page looks like, by text recognition | planned |
| 6 | The finished EPUB holds the same letters, styles, spaces and pictures as the PDF | works |
| 7 | The EPUB's structure is sound: files, links, order | works |

Check 2 works by deletion. The text that will be written is removed from a copy of the page, the page is drawn again, and whatever ink remains must be inside a picture. That finds marks no text extraction reports, such as a bar over a letter or a strike-through.

## The app

The window is a web page served by the program itself on your own computer (`app/server.py`). Only that window holds the key. The address that opens it works once, everything lies under a random path so that the browser does not send the key to other local programs, requests from other pages are refused, and the server is not reachable from the network. Each paper is converted in a process of its own (`worker.py`), so a damaged PDF cannot take the app down.

## Choices and reasons

- **No text recognition and no language model for text.** They can produce fluent text that is wrong, which is the worst fault for a scientific paper.
- **Tables as pictures.** A table with one shifted cell looks right and is not.
- **PDFium, not PyMuPDF.** PyMuPDF's licence (AGPL) would bind everyone who builds on WholePaper.
