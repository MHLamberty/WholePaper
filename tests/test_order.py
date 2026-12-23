"""Reading order from block positions alone."""
import random

import pytest

from wholepaper.order import reading_order

# left, bottom, right, top on a 612 x 792 page
L, R = (54, 294), (318, 558)


def col(side, top, bottom):
    return side[0], bottom, side[1], top


CASES = {
    "one column": [(54, 700, 558, 740), (54, 600, 558, 690), (54, 500, 558, 590)],
    "two columns": [col(L, 740, 500), col(L, 490, 60), col(R, 740, 300), col(R, 290, 60)],
    "gaps line up across the columns": [
        col(L, 740, 500), col(L, 490, 300), col(L, 290, 60), col(R, 740, 500), col(R, 490, 300), col(R, 290, 60)],
    "title above two columns": [(54, 700, 558, 740), (100, 670, 400, 690), col(L, 650, 60), col(R, 650, 60)],
    "wide figure between two-column parts": [
        col(L, 740, 500), col(R, 740, 500), (54, 300, 558, 480), (54, 270, 558, 295), col(L, 250, 60), col(R, 250, 60)],
    "wide figure at the foot": [col(L, 740, 500), col(R, 740, 620), col(R, 610, 500), (54, 60, 558, 480)],
    "left column longer than right": [col(L, 740, 500), col(L, 490, 400), col(L, 390, 60), col(R, 740, 600)],
    "narrow side panel beside an abstract": [
        (54, 700, 558, 740), (54, 600, 180, 680), (54, 520, 180, 590), (210, 520, 558, 680), col(L, 500, 60), col(R, 500, 60)],
    "boxes that overlap by a hair": [col(L, 740, 498), col(L, 501, 60), (292, 400, 558, 740), col(R, 401.5, 60)],
    "three columns": [(50, 60, 200, 740), (220, 400, 380, 740), (220, 60, 380, 390), (400, 60, 560, 740)],
}


@pytest.mark.parametrize("name", CASES)
def test_order(name):
    boxes = CASES[name]
    for seed in range(5):
        mixed = list(range(len(boxes)))
        random.Random(seed).shuffle(mixed)
        order = reading_order([boxes[i] for i in mixed])
        assert [mixed[i] for i in order] == list(range(len(boxes)))


def test_every_block_appears_once_even_when_boxes_overlap():
    boxes = [(0, 0, 600, 700), (50, 50, 300, 400), (100, 100, 500, 600), (0, 0, 600, 700)]
    assert sorted(reading_order(boxes)) == [0, 1, 2, 3]
    assert reading_order([]) == []


def test_two_stacked_two_column_parts_follow_the_pdfs_own_order():
    """End matter in two columns, then references in two columns, with one gap across the page."""
    boxes = [col(L, 740, 500), col(R, 740, 510), col(L, 480, 60), col(R, 480, 60)]
    assert reading_order(boxes, [0, 10, 20, 30]) == [0, 1, 2, 3]
    assert reading_order(boxes, [0, 20, 10, 30]) == [0, 2, 1, 3]        # columns run the full height
    assert reading_order(boxes, [None, 10, None, 30]) == [0, 1, 2, 3]


# From a review of 51 real pages -------------------------------------------------------------------------------------

def test_heading_under_a_side_panel_and_abstract_comes_after_both():
    """An abstract was printed under "1. Introduction", because heading and panel share the left edge."""
    boxes = [(54, 520, 160, 690), (190, 520, 558, 690), (54, 480, 140, 492), (54, 60, 558, 470)]
    assert reading_order(boxes, [0, 10, 20, 30]) == [0, 1, 2, 3]


def test_short_line_above_a_block_that_starts_further_right():
    boxes = [(54, 700, 180, 712), (200, 500, 558, 690), (54, 60, 558, 480)]
    assert reading_order(boxes, [0, 10, 20]) == [0, 1, 2]


def test_left_column_longer_than_the_right_one_is_read_to_its_end():
    boxes = [col(L, 740, 500), col(L, 490, 400), (54, 380, 120, 392), col(R, 740, 500), (54, 60, 558, 370)]
    assert reading_order(boxes, [0, 10, 20, 30, 40]) == [0, 1, 2, 3, 4]


def test_headings_side_by_side_stay_with_their_columns():
    """ARTICLE INFO and ABSTRACT are often drawn first, before the text of either."""
    title, info, abstract = (60, 700, 550, 740), (60, 640, 180, 648), (280, 640, 370, 648)
    history, keys, body = (60, 560, 200, 630), (60, 480, 150, 550), (280, 460, 550, 630)
    boxes = [title, info, abstract, history, keys, body]
    assert reading_order(boxes, [0, 10, 20, 30, 40, 50]) == [0, 1, 3, 4, 2, 5]


def test_headings_side_by_side_below_a_title_with_a_logo():
    """The logo beside the title looked like a column, which kept the headings with the title."""
    title, logo, authors = (57, 720, 607, 760), (682, 720, 723, 762), (57, 690, 644, 705)
    info, abstract = (57, 606, 185, 614), (279, 606, 367, 614)
    history, body = (57, 530, 195, 590), (279, 440, 760, 590)
    boxes = [title, logo, authors, info, abstract, history, body]
    assert reading_order(boxes, [0, 5, 10, 20, 30, 40, 50]) == [0, 1, 2, 3, 5, 4, 6]
