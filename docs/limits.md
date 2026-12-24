# Known limits

WholePaper says `PARTIAL CHECK passed`, never "verified", because two of the seven planned checks do not exist yet.

## What the checks cannot see

- **Reading order.** The order of paragraphs, columns and figures is worked out by rules and is not checked. First pages, side boxes and unusual layouts are the likeliest to be out of place.
- **Layout inside formulas.** Every sign is present, but a formula in running text can still be built wrongly from it. Anything that is more than letters with raised and lowered signs is therefore shown as a picture.
- **Wrong letters inside the PDF.** Some PDFs show one sign and store another, such as `7` for ±. WholePaper compares the drawing of each unaccented letter, digit and common sign with what it claims to be, and keeps a picture where they differ. The comparison is coarse. It finds ± stored as `7`, but not one letter stored as another that looks much like it, and it does not cover Greek or accented letters.
- **Your reading app.** The EPUB is compared with the PDF. What a reading app or Amazon's conversion makes of it is outside the program's reach.

## What the book does not show

The book's last part, *Conversion notes*, lists these where they occur:

- running headers, footers, page numbers, and logos or download stamps repeated in the margin, which are moved there;
- hyphens removed at line ends;
- coloured shading and frames round text;
- comments that someone added to the PDF;
- fonts that do not say whether they are bold or italic;
- damaged images.

Not listed: the colour of text, and thin lines that only separate parts of a page.

## Other limits

- **Scanned pages** stay one picture per page. The X4 version adds enlarged parts. There is no text recognition.
- **Links** from citations and mentions are left out where the target is not certain, for example if two works fit the same name and year. Raised citation numbers are linked only if the PDF itself contains links. No check tells whether a link leads to the right place.
- **Tables** are always pictures.
- **Figures with several panels** become one picture if the panels share a caption that begins with a label such as "Fig. 3". Without such a caption, or if other text stands between the panels, each panel stays a picture of its own.
- **Framed lists and diagrams** that the layout model misses appear as a picture and again as loose lines of text.
- **Algorithms and program code** in the text can lose their line breaks.
- **Headings** without numbers all get the same level.
- **Right-to-left and vertical scripts** are kept as pictures.
- **Bold and italic** can be missing where the PDF does not name them.
- **Watermarks across the text** appear as extra pictures between paragraphs.
- **Very large pages**, beyond about three A0 posters, are refused.
- **Speed** is a few seconds per page. Up to five pages are read at the same time. Each needs about 0.8 GB of free memory, and 1.5 GB is left for other programs, so conversion is fastest with about 5.5 GB free.
