"""A figure with several panels is one picture. The layout model often returns a box for each panel."""
import pytest

from simple import BODY, BOLD, put
from test_silent_loss import made, pictures

LABEL = (BOLD, 7, 0)
CAPTION = "Fig 3. Summary of the four pathways that were tested in this work."
PROSE = "The samples were kept in saline and loaded in steps, and the strain was read after each of the steps."


def panel(c, x, y, name, w=150, h=100):
    """A framed drawing with letters in it, and its layout box."""
    c.setLineWidth(1)
    c.roundRect(x, y, w, h, 8)
    c.circle(x + 40, y + 60, 12)
    c.line(x + 52, y + 60, x + 110, y + 30)
    put(c, x + 60, y + 10, (name, *LABEL))
    return "picture", (x, y, x + w, y + h)


def words_of(b):
    return " ".join(p.text() for p in b.paras())


def grid(c):
    """Four panels with a title over each, a heading with lines beside it over the first column, and a caption."""
    for x in (80, 260):
        for y in (400, 540):
            panel(c, x, y, "AST")
            put(c, x + 50, y + 106, ("Memory", *LABEL))
    put(c, 105, 660, ("Anesthesia Sensitive", *LABEL))
    c.line(82, 662, 100, 662)
    c.line(200, 662, 228, 662)
    put(c, 80, 380, CAPTION)
    put(c, 80, 340, PROSE[:70])


PANELS = [("picture", (x, y, x + 150, y + 100)) for x in (80, 260) for y in (400, 540)]
TITLES = [("section_header", (x + 48, y + 104, x + 90, y + 114)) for x in (80, 260) for y in (400, 540)]
UNDER = [("caption", (78, 377, 480, 390)), ("text", (78, 337, 520, 350))]


@pytest.mark.parametrize("kind", ["standard", "x4"])
@pytest.mark.parametrize("titles", [TITLES, []])
def test_panels_with_one_caption_are_one_picture(tmp_path, kind, titles):
    b, text, problems = made(tmp_path, (grid, PANELS + titles + UNDER), kind=kind)
    assert problems == []
    assert [c.name for c in b.pages[0].crops] == ["picture"]
    x0, y0, x1, y1 = b.pages[0].crops[0].box
    assert x0 < 81 and y0 < 401 and x1 > 409 and y1 > 666              # from the lowest panel to the heading at the top
    assert "Memory" not in words_of(b) and "Anesthesia" not in words_of(b)
    assert CAPTION in words_of(b) and "The samples were kept" in words_of(b)


def test_short_caption_below_the_gap_between_two_panels(tmp_path):
    def draw(c):
        panel(c, 80, 500, "a")
        panel(c, 300, 500, "b")
        put(c, 245, 480, ("Fig. 2.", BODY, 8, 0))
    b, _, problems = made(tmp_path, (draw, [("picture", (80, 500, 230, 600)), ("picture", (300, 500, 450, 600)), ("caption", (243, 477, 290, 490))]))
    assert problems == [] and len(pictures(b)) == 1


def stacked(c):
    for y, n in ((560, 1), (400, 2)):
        panel(c, 80, y, "AST")
        put(c, 80, y - 20, f"Fig {n}. One of two figures on the page.")


def beside(c):
    for x, n in ((60, 1), (320, 2)):
        panel(c, x, 500, "AST")
        put(c, x, 480, (f"Fig {n}. One of two figures.", BODY, 8, 0))


def text_between(c):
    panel(c, 80, 560, "AST")
    put(c, 60, 530, PROSE[:80])
    panel(c, 80, 400, "AST")
    put(c, 80, 380, CAPTION)


def heading_between(c):
    panel(c, 80, 560, "AST")
    put(c, 60, 530, ("4.2 Loading tests", BOLD, 11, 0))
    panel(c, 80, 400, "AST")
    put(c, 80, 380, CAPTION)


def no_caption(c):
    panel(c, 80, 500, "AST")
    panel(c, 300, 500, "AST")


TWO = [("picture", (80, 560, 230, 660)), ("picture", (80, 400, 230, 500))]


@pytest.mark.parametrize("draw, blocks, kept", [
    (stacked, TWO + [("caption", (78, 537, 330, 550)), ("caption", (78, 377, 330, 390))], "Fig 1. One of"),
    (beside, [("picture", (60, 500, 210, 600)), ("picture", (320, 500, 470, 600)), ("caption", (58, 477, 200, 488)), ("caption", (318, 477, 460, 488))], "Fig 2. One of"),
    (text_between, TWO + [("text", (58, 527, 540, 540)), ("caption", (78, 377, 480, 390))], "The samples were kept in saline"),
    (heading_between, TWO + [("section_header", (58, 527, 200, 541)), ("caption", (78, 377, 480, 390))], "4.2 Loading tests"),
    (no_caption, [("picture", (80, 500, 230, 600)), ("picture", (300, 500, 450, 600))], ""),
])
def test_separate_figures_stay_separate(tmp_path, draw, blocks, kept):
    b, _, problems = made(tmp_path, (draw, blocks))
    assert problems == [] and len(b.pages[0].crops) == 2 and kept in words_of(b)


@pytest.mark.parametrize("above", [("Discussion", BOLD, 11, 0), ("as shown below", BODY, 10, 0)])
def test_heading_or_text_above_a_figure_stays_text(tmp_path, above):
    def draw(c):
        put(c, 80, 606, above)
        panel(c, 80, 500, "AST")
        panel(c, 260, 500, "AST")
        put(c, 80, 480, CAPTION)
        put(c, 80, 440, PROSE[:80])
    blocks = [("section_header" if above[2] == 11 else "text", (78, 602, 200, 618)), ("picture", (80, 500, 230, 600)), ("picture", (260, 500, 410, 600)),
              ("caption", (78, 477, 480, 490)), ("text", (78, 437, 560, 450))]
    b, _, problems = made(tmp_path, (draw, blocks))
    assert problems == [] and len(b.pages[0].crops) == 1 and above[0] in words_of(b)


def test_label_left_outside_a_single_figure_belongs_to_it(tmp_path):
    def draw(c):
        panel(c, 80, 500, "AST")
        put(c, 120, 606, ("Chronic Tolerance", *LABEL))
        put(c, 80, 480, CAPTION)
        put(c, 80, 440, PROSE[:80])
    b, _, problems = made(tmp_path, (draw, [("section_header", (118, 603, 200, 614)), ("picture", (80, 500, 230, 600)), ("caption", (78, 477, 480, 490)),
                                            ("text", (78, 437, 560, 450))]))
    assert problems == [] and len(pictures(b)) == 1 and "Chronic" not in words_of(b)


def test_picture_inside_another_picture_is_not_shown_twice(tmp_path):
    def draw(c):
        c.rect(70, 480, 400, 160)
        panel(c, 80, 500, "a")
        panel(c, 300, 500, "b")
        put(c, 80, 460, CAPTION)
    b, _, problems = made(tmp_path, (draw, [("picture", (68, 478, 472, 642)), ("picture", (75, 495, 240, 610)), ("caption", (78, 457, 480, 470))]))
    assert problems == [] and len(b.pages[0].crops) == 1


def test_figures_whose_boxes_touch_stay_separate(tmp_path):
    """The left box reaches a little over the right caption, which is also the nearer one."""
    def draw(c):
        panel(c, 60, 500, "AST", w=230)
        panel(c, 312, 500, "AST", w=200)
        put(c, 60, 478, ("Fig. 6. Means of the parameters found.", BODY, 8, 0))
        put(c, 301, 481, ("Fig. 7. Variation of the parameters found.", BODY, 8, 0))
    b, _, problems = made(tmp_path, (draw, [("picture", (58, 498, 308, 602)), ("picture", (309, 498, 514, 602)),
                                            ("caption", (58, 475, 240, 487)), ("caption", (299, 478, 500, 490))]))
    assert problems == [] and len(b.pages[0].crops) == 2


def test_figure_with_its_caption_inside_the_picture_stays_separate(tmp_path):
    def draw(c):
        panel(c, 80, 560, "AST")
        put(c, 85, 540, ("FIGURE 1", BODY, 7, 0))
        put(c, 85, 530, ("A caption that the layout model took for a part of the picture.", BODY, 7, 0))
        panel(c, 80, 400, "AST")
        put(c, 80, 385, ("FIGURE 2", BODY, 7, 0))
        put(c, 80, 375, ("The caption of the second figure of the page.", BODY, 7, 0))
    b, _, problems = made(tmp_path, (draw, [("picture", (78, 524, 360, 662)), ("picture", (78, 398, 232, 502)), ("caption", (78, 372, 300, 393))]))
    assert problems == [] and len(b.pages[0].crops) == 2


def test_right_panel_goes_with_the_caption_below_the_left_one(tmp_path):
    """And not with the caption of the figure above it."""
    def draw(c):
        panel(c, 60, 560, "AST")
        put(c, 320, 600, ("Fig. 11. Sensitivity to noise.", BODY, 8, 0))
        panel(c, 60, 420, "AST")
        panel(c, 300, 420, "AST")
        put(c, 60, 400, ("Fig. 12. Average of the sensitivity.", BODY, 8, 0))
        put(c, 300, 380, PROSE[:50])
    b, _, problems = made(tmp_path, (draw, [("picture", (60, 560, 210, 660)), ("caption", (318, 597, 450, 610)), ("picture", (60, 420, 210, 520)),
                                            ("picture", (300, 420, 450, 520)), ("caption", (58, 397, 220, 410)), ("text", (298, 377, 580, 390))]))
    assert problems == [] and len(b.pages[0].crops) == 2


def test_right_figure_with_an_unusual_caption_stays_separate(tmp_path):
    def draw(c):
        panel(c, 60, 500, "AST")
        panel(c, 300, 500, "AST")
        put(c, 60, 480, ("Fig. 1. A usual caption.", BODY, 8, 0))
        put(c, 300, 480, ("Photograph of the device", BODY, 8, 0))
    b, _, problems = made(tmp_path, (draw, [("picture", (60, 500, 210, 600)), ("picture", (300, 500, 450, 600)),
                                            ("caption", (58, 477, 170, 490)), ("caption", (298, 477, 420, 490))]))
    assert problems == [] and len(b.pages[0].crops) == 2


@pytest.mark.parametrize("outer", ["formula", "picture"])
def test_framed_figure_found_twice_is_shown_once(tmp_path, outer):
    """A formula at the top of a framed figure grew along the frame, over the picture inside it."""
    def draw(c):
        c.rect(70, 480, 400, 160)
        panel(c, 90, 500, "a", w=350)
        put(c, 200, 625, "F = I + g")
        put(c, 80, 460, CAPTION)
    b, _, problems = made(tmp_path, (draw, [(outer, (195, 620, 300, 645)), ("picture", (88, 498, 442, 602)), ("caption", (78, 457, 480, 470))]))
    assert problems == [] and [c.name for c in b.pages[0].crops] == ["picture"]


def test_pictures_stay_apart_if_joining_them_fails_a_check(tmp_path, monkeypatch):
    from wholepaper import pages
    real = pages._build
    def build(inv, found):
        page = real(inv, found)
        return page if sum(b.name == "picture" for b in found) > 1 else pages._whole(inv, "check failed")
    monkeypatch.setattr(pages, "_build", build)
    b, _, problems = made(tmp_path, (grid, PANELS + TITLES + UNDER))
    assert problems == [] and b.pages[0].note == "" and sum(c.name == "picture" for c in b.pages[0].crops) == 4


def test_figure_beside_an_equation_is_still_shown_on_its_own(tmp_path):
    """A frame joins the two, so the picture of the equation holds the figure as well."""
    def draw(c):
        c.rect(60, 480, 460, 160)
        panel(c, 70, 500, "a", w=150)
        put(c, 330, 560, "F = I + g")
        put(c, 70, 460, CAPTION)
    b, _, problems = made(tmp_path, (draw, [("formula", (325, 555, 525, 645)), ("picture", (68, 498, 222, 602)), ("caption", (68, 457, 480, 470))]))
    assert problems == [] and sorted(c.name for c in b.pages[0].crops) == ["formula", "picture"]
