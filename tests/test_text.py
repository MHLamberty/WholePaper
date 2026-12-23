"""Characters to words, with styles, raised and lowered letters, and symbols that text cannot show."""
import pytest
from simple import BODY, ITALIC, page, put
from wholepaper.text import clean, words


def shown(tokens):
    """A readable form: ^raised^, _lowered_, *italic*, [picture]."""
    out = []
    for t in tokens:
        if t.picture:
            out.append("[pic]")
            continue
        s = ""
        for r in t.runs:
            body = f"*{r.text}*" if r.italic else r.text
            s += {0: body, 1: f"^{body}^", -1: f"_{body}_"}[r.shift]
        out.append(s)
    return " ".join(out)


def get(tmp_path, draw, marks=()):
    inv = page(tmp_path / "a.pdf", draw)
    tokens = words(inv.chars, marks)
    assert sorted(i for t in tokens for i in t.ids) == [c.id for c in inv.chars]     # nothing lost
    return tokens


def test_plain_lines_in_order(tmp_path):
    def draw(c):
        put(c, 80, 588, "second line here")          # drawn first on purpose
        put(c, 80, 600, "first line here")
    t = get(tmp_path, draw)
    assert shown(t) == "first line here second line here"
    assert [x.last for x in t] == [False, False, True, False, False, True]


def test_raised_lowered_and_italic(tmp_path):
    t = get(tmp_path, lambda c: put(c, 80, 600, "about 10", ("5", BODY, 6.5, 4), " cells and ", ("E", ITALIC, 10, 0),
                                    ("min", BODY, 6.5, -2), ", then"))
    assert shown(t) == "about 10^5^ cells and *E*_min_, then"


def test_stacked_scripts_are_not_mixed_up(tmp_path):
    def draw(c):
        x = put(c, 80, 600, "the ", ("C", ITALIC, 10, 0))
        put(c, x, 600, ("ij", BODY, 6.5, -2.5))
        put(c, x, 600, ("(k)", BODY, 6.5, 4))
        put(c, x + 14, 600, "value of it")
    assert shown(get(tmp_path, draw)) == "the *C*_ij_^(k)^ value of it"


def test_script_of_a_script_becomes_a_picture(tmp_path):
    t = get(tmp_path, lambda c: put(c, 80, 600, "so e", ("x", BODY, 6.5, 4), ("2", BODY, 4.5, 7), " grows a lot"))
    assert shown(t) == "so [pic] grows a lot"


def test_accent_over_a_letter_becomes_a_picture(tmp_path):
    def draw(c):
        x = put(c, 80, 600, "now ")
        put(c, x, 600, "F")
        put(c, x + 1, 603, "~")
        put(c, x + 12, 600, "is known here")
    assert shown(get(tmp_path, draw)) == "now [pic] is known here"


def test_drawn_mark_makes_its_word_a_picture(tmp_path):
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "the mean x of all"))
    x = inv.chars[7]
    assert x.text == "x"
    bar = (x.box[0], x.box[3] + 1, x.box[2], x.box[3] + 1.5)
    t = words(inv.chars, [bar])
    assert shown(t) == "the mean [pic] of all"
    assert t[2].ids == (7,) and t[2].picture[3] >= bar[3] and t[2].picture[1] <= x.box[1]


def test_symbol_drawn_between_words_gets_its_place(tmp_path):
    def draw(c):
        put(c, 80, 600, "operator")
        put(c, 150, 600, "acts here")
    t = words(page(tmp_path / "a.pdf", draw).chars, [(135, 599, 142, 607)])
    assert shown(t) == "operator [pic] acts here"
    assert t[1].ids == ()


def test_large_first_letter_starts_the_paragraph(tmp_path):
    def draw(c):
        put(c, 80, 576, ("S", BODY, 34, 0))
        put(c, 106, 600, "oft tissue is")
        put(c, 106, 588, "strong and also")
        put(c, 80, 564, "quite stretchy too")
    assert shown(get(tmp_path, draw)).startswith("S oft tissue is strong") or \
        shown(get(tmp_path, draw)).startswith("Soft tissue is strong")


def test_unknown_character_becomes_a_picture(tmp_path):
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "the long value q is here as in the text"))
    from dataclasses import replace
    chars = [replace(c, text="\ufffd") if c.text == "q" else c for c in inv.chars]
    assert shown(words(chars, [])) == "the long value [pic] is here as in the text"


@pytest.mark.parametrize("raw,expected", [
    ("ﬁ", ("fi", False, False)), ("ﬄ", ("ffl", False, False)),
    ("𝐅", ("F", True, False)), ("𝑖", ("i", False, True)), ("𝝈", ("σ", True, True)),
    ("²", ("²", False, False)), ("ℝ", ("ℝ", False, False)), ("𝓛", ("𝓛", False, False)), ("Å", ("Å", False, False)),
])
def test_clean(raw, expected):
    assert clean(raw) == expected


def test_joined_letters_reported_as_two_characters_in_one_place(tmp_path):
    from dataclasses import replace
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "the xeld here"))
    chars = []
    for c in inv.chars:                      # one "fi" shape, read back as f and i with the same box
        chars += [replace(c, text="f"), replace(c, text="i")] if c.text == "x" else [c]
    chars = [replace(c, id=k) for k, c in enumerate(chars)]
    assert shown(words(chars, [])) == "the field here"


def test_small_label_above_a_caption_is_its_own_line(tmp_path):
    def draw(c):
        put(c, 80, 607, ("FIGURE 1", BODY, 5.5, 0))
        put(c, 80, 600, ("Experimental workflow for", BODY, 7, 0))
        put(c, 80, 591, ("the measurements in this test", BODY, 7, 0))
    assert shown(get(tmp_path, draw)) == "FIGURE 1 Experimental workflow for the measurements in this test"


def test_tight_italic_letters_are_not_an_accent(tmp_path):
    from dataclasses import replace
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, ("California", ITALIC, 10, 0)))
    i, f = inv.chars[3], inv.chars[4]
    chars = list(inv.chars)
    chars[4] = replace(f, box=(i.box[2] - 0.7 * (i.box[2] - i.box[0]), f.box[1], f.box[2], f.box[3]))
    assert shown(words(chars, [])) == "*California*"


def test_symbol_font_with_wrong_codes_becomes_pictures(tmp_path):
    """Some publishers' fonts store '(' as 'ð'. Such text would look plausible and be wrong."""
    from dataclasses import replace
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "so E = 5 and h = 2 here"))
    odd = [replace(c, font="AdvP4C4E74", text="¼") if c.text == "=" else c for c in inv.chars]
    assert shown(words(odd, [])) == "so E [pic] 5 and h [pic] 2 here"
    # The 'h' in the same font is not believed either.
    odd = [replace(c, font="Odd+Math", text="\x05" if c.text == "=" else c.text) if c.text in "=h" else c for c in inv.chars]
    assert shown(words(odd, [])) == "so E [pic] 5 and [pic] [pic] 2 [pic]"


def test_a_real_space_counts_even_when_a_letter_leans_over_it(tmp_path):
    from dataclasses import replace
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "University of Michigan"))
    f, m = inv.chars[11], inv.chars[12]
    assert (f.text, m.text, m.space_before) == ("f", "M", 2)
    chars = list(inv.chars)
    chars[11] = replace(f, box=(*f.box[:2], m.box[0] - 0.1, f.box[3]))
    assert shown(words(chars, [])) == "University of Michigan"


def test_space_between_small_lowered_words(tmp_path):
    def draw(c):
        x = put(c, 80, 600, "so the value of E", ("max", BODY, 5, -2))
        put(c, x + 0.9, 600, ("shear", BODY, 5, -2))
    assert shown(get(tmp_path, draw)) == "so the value of E_max_ _shear_"


def test_coded_font_name_used_for_normal_words_is_believed(tmp_path):
    from dataclasses import replace
    inv = page(tmp_path / "a.pdf", lambda c: put(c, 80, 600, "The fibres stretch when E = 5 here"))
    chars = [replace(c, font="AdvP41153C") for c in inv.chars]
    assert shown(words(chars, [])) == "The fibres stretch when E = 5 here"
    chars = [replace(c, text="¼") if c.text == "=" else c for c in chars]       # one sign is still wrong
    assert shown(words(chars, [])) == "The fibres stretch when E [pic] 5 here"


@pytest.mark.parametrize("name, expected", [
    ("AdvGulliv-R", (False, False)), ("AdvGulliv-B", (True, False)), ("AdvGulliv-I", (False, True)),
    ("AdvGulliv-BI", (True, True)), ("AdvOTd67905e7.B", (True, False)), ("AdvOT1ef757c0.I+fb", (False, True)),
    ("SFBBX10", (True, False)), ("SFBMR10", (False, False)), ("CMBX12", (True, False)), ("CMMI10", (False, True)),
    ("CMBSY10", (True, False)), ("AdvSPSMI", (False, True)),
    ("Times-Roman", (False, False)), ("TimesTen-BoldItalic", (True, True)), ("AdvFENICE-L", (False, False)),
])
def test_bold_and_italic_are_read_from_short_font_codes(name, expected):
    from wholepaper.inventory import style
    assert style(name, 4, 0) == expected


def test_symbol_whose_style_the_pdf_does_not_name_stays_a_picture(tmp_path):
    from dataclasses import replace

    from wholepaper.text import unstyled_fonts
    inv = page(tmp_path / "a.pdf", lambda c: put(
        c, 60, 600, "The tensor ", ("C", ITALIC, 10, 0), " is found in the tissue ", ("in vivo", ITALIC, 10, 0), " by the author"))
    chars = [replace(c, font="AdvP4818C4", italic=False) if c.italic else c for c in inv.chars]
    unsure = unstyled_fonts(chars)
    assert unsure == {"AdvP4818C4"}
    assert shown(words(chars, [], set(), unsure)) == "The tensor [pic] is found in the tissue in vivo by the author"
    assert unstyled_fonts([replace(c, font="AdvP43534B") for c in inv.chars]) == set()      # the main font
    assert unstyled_fonts([replace(c, font="", italic=False) for c in inv.chars]) == {""}   # no names at all


def test_a_tall_sign_and_its_limit_are_one_word(tmp_path):
    def draw(c):                                      # the integral hangs below the line, its limit lower still
        put(c, 60, 700, ("\u222b", "Greek", 10, 0))
        put(c, 66, 697, ("\u03a9", "Greek", 7, 0))
    assert len(get(tmp_path, draw)) == 1


def spelled(font, text="material"):
    from wholepaper.inventory import Char
    return [Char(k, ch, (10.0 * k, 0.0, 10.0 * k + 8, 10.0), True, 0, font=font, size=10.0) for k, ch in enumerate(text)]


@pytest.mark.parametrize("font", ["AdvPSMPT-R", "AdvPSMPT-I", "AdvPSMPT-B", "AdvPSMP-R"])
def test_text_font_with_a_name_like_a_symbol_font_is_believed(font):
    """A 2004 journal paper became 99% pictures, because its text font is called AdvPSMPT-R."""
    from wholepaper.text import odd_fonts
    assert odd_fonts(spelled(font)) == set()


@pytest.mark.parametrize("font", ["AdvPSMP10", "AdvPSMPE2", "AdvPSSym", "AdvPSMMM-OL", "AdvPi1"])
def test_symbol_fonts_are_still_not_believed(font):
    from wholepaper.text import odd_fonts
    assert odd_fonts(spelled(font)) == {font}


def test_text_font_that_never_spells_a_word_is_not_believed():
    from wholepaper.text import odd_fonts
    assert odd_fonts(spelled("AdvPSMPT-R", "x1y2")) == {"AdvPSMPT-R"}


def test_tall_sign_hanging_from_its_origin_stays_in_its_line(tmp_path):
    """TeX stores the place of large brackets, roots and integrals at their top. They ended up in the line above."""
    from dataclasses import replace
    from wholepaper.text import _lines
    inv = page(tmp_path / "a.pdf", lambda c: (put(c, 60, 700, "the first line of it"), put(c, 60, 688, "so d = (a + b) holds")))
    chars = []
    for c in inv.chars:
        if c.text in "()":
            y = c.origin[1]
            c = replace(c, origin=(c.origin[0], y + 0.95 * c.size), box=(c.box[0], y - 0.4 * c.size, c.box[2], y + 0.9 * c.size))
        chars.append(c)
    said = ["".join(c.text for c in sorted(row, key=lambda c: c.origin[0])) for _, _, row in _lines(chars)]
    assert [s.replace(" ", "") for s in said] == ["thefirstlineofit", "sod=(a+b)holds"]
    signs = [t for t in words(chars) if {c.text for c in chars if c.id in t.ids} & set("()")]
    assert signs and all(t.picture is not None and t.base < 690 for t in signs)


@pytest.mark.parametrize("name, weight, bold", [
    ("CharisSIL", 630, False), ("TimesNewRomanPS-ItalicMT", 610, False), ("Fourier-Math-Extension", 1220, False),
    ("CharisSIL-Bold", 630, True), ("NimbusRomNo9L-Medi", 700, True), ("NimbusRomNo9L-MediItal", 600, True), ("Futura-Medium", 500, False)])
def test_weight_that_the_pdf_library_guesses_does_not_make_bold(name, weight, bold):
    from wholepaper.inventory import style
    assert style(name, 0, weight)[0] == bold


def test_bar_of_a_root_stays_with_its_root(tmp_path):
    """The bar lay nearer to the line above and was shown there, so the root covered only the first term."""
    from dataclasses import replace
    inv = page(tmp_path / "a.pdf", lambda c: (put(c, 60, 700, "the first line of it"), put(c, 60, 688, "so d = |a + b holds")))
    root = next(c for c in inv.chars if c.text == "|")
    x, y, size = root.box[2], root.origin[1], root.size
    root = replace(root, text="√", origin=(root.origin[0], y + 0.95 * size), box=(root.box[0], y - 0.2 * size, x, y + 0.95 * size))
    chars = [root if c.text == "|" else c for c in inv.chars]
    b = next(c for c in chars if c.text == "b")
    tokens = words(chars, [(x - 0.5, y + 0.9 * size, b.box[2] + 0.5, y + 0.95 * size + 0.5)])
    assert [t.base > 695 for t in tokens if t.picture] == [False]
    shown = next(t for t in tokens if t.picture)
    assert {c.text for c in chars if c.id in shown.ids} == {"√", "a", "+", "b"}


def test_bar_of_a_root_made_of_letters(tmp_path):
    """Some journals build the bar from flat signs of a font, stored as letters."""
    from dataclasses import replace
    inv = page(tmp_path / "a.pdf", lambda c: (put(c, 60, 700, "the first line of it"), put(c, 60, 688, "so d = |a + b holds")))
    root = next(c for c in inv.chars if c.text == "|")
    x, y, size, end = root.box[2], root.origin[1], root.size, next(c for c in inv.chars if c.text == "b" and c.origin[1] < 695).box[2]
    top, step = y + 0.95 * size, (end - x) / 6
    root = replace(root, text="q", origin=(root.origin[0], top), box=(root.box[0], y - 0.2 * size, x, top))
    bar = [replace(root, id=500 + k, text="f", origin=(x + k * step, top), box=(x + k * step - 0.1, top - 0.3, x + (k + 1) * step + 0.1, top)) for k in range(6)]
    chars = [root if c.text == "|" else c for c in inv.chars] + bar
    tokens = words(chars)
    shown = [t for t in tokens if t.picture]
    assert len(shown) == 1 and shown[0].base < 695
    assert {c.text for c in chars if c.id in shown[0].ids} == {"q", "a", "+", "b", "f"}


def test_raised_number_at_the_start_of_a_line_stays_there(tmp_path):
    """The number before an address went to the end of the address above."""
    from wholepaper.text import _lines
    def draw(c):
        for y, n in ((700, "1"), (691, "2")):
            c.setFont(BODY, 4)
            c.drawString(60, y + 2.8, n)
            c.setFont(BODY, 7)
            c.drawString(62.5, y, "Department of Somewhere,")
    inv = page(tmp_path / "a.pdf", draw)
    assert ["".join(c.text for c in sorted(r, key=lambda c: c.origin[0]))[:4] for _, _, r in _lines(inv.chars)] == ["1Dep", "2Dep"]


def test_low_index_just_after_its_letter_stays_with_it(tmp_path):
    from wholepaper.text import _lines
    def draw(c):
        put(c, 60, 700, "where S")
        x = 60 + c.stringWidth("where S", BODY, 10)
        c.setFont(BODY, 6)
        c.drawString(x + 0.5, 691, "T")
        put(c, 60, 687, "is the tensor here")
    inv = page(tmp_path / "a.pdf", draw)
    assert ["T" in [c.text for c in r] for _, _, r in _lines(inv.chars)] == [True, False]
