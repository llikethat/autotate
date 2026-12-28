import numpy as np

from common.polygons import mask_to_pieces, signed_area
from common.rle import decode, encode


def area(points: list[tuple[float, float]], width: int, height: int) -> float:
    ring = np.array(points) * [width, height]
    return abs(signed_area(ring))


def test_rectangle_becomes_four_corners() -> None:
    mask = np.zeros((20, 40), dtype=bool)
    mask[5:15, 10:30] = True
    (piece,) = mask_to_pieces(mask)
    assert sorted(piece.outer) == [(0.25, 0.25), (0.25, 0.75), (0.75, 0.25), (0.75, 0.75)]
    assert piece.holes == []


def test_hole_and_separate_piece_are_kept() -> None:
    mask = np.zeros((40, 80), dtype=bool)
    mask[4:36, 4:40] = True
    mask[12:28, 12:30] = False  # a hole, like the gap between an arm and the body
    mask[10:20, 60:70] = True  # a second piece
    mask[14:16, 63:66] = False  # a hole in the second piece
    small, big = mask_to_pieces(mask)
    assert area(big.outer, 80, 40) == 32 * 36 and area(small.outer, 80, 40) == 100
    assert [area(h, 80, 40) for h in big.holes] == [16 * 18]
    assert [area(h, 80, 40) for h in small.holes] == [6]


def test_diagonal_neighbours_are_two_pieces_and_specks_are_dropped() -> None:
    mask = np.zeros((20, 20), dtype=bool)
    mask[2:8, 2:8] = True
    mask[8:14, 8:14] = True
    mask[18, 18] = True
    assert len(mask_to_pieces(mask)) == 2


def test_circle_is_simplified_but_keeps_its_area() -> None:
    rows, cols = np.ogrid[:200, :200]
    mask = (rows - 100) ** 2 + (cols - 100) ** 2 <= 80**2
    (piece,) = mask_to_pieces(mask, tolerance=1.5)
    assert len(piece.outer) < 60
    assert abs(area(piece.outer, 200, 200) - mask.sum()) / mask.sum() < 0.02


def test_empty_mask_has_no_outline() -> None:
    assert mask_to_pieces(np.zeros((8, 8), dtype=bool)) == []


def test_rle_round_trip() -> None:
    mask = np.zeros((6, 9), dtype=bool)
    mask[0, 0] = mask[2:5, 3:7] = True
    assert (decode(encode(mask)) == mask).all()


def test_outline_becomes_the_mask_it_came_from() -> None:
    import numpy as np

    from common.polygons import mask_to_pieces, pieces_to_mask

    mask = np.zeros((60, 80), dtype=bool)
    mask[10:50, 20:70] = True
    mask[20:30, 30:40] = False  # a hole
    again = pieces_to_mask(mask_to_pieces(mask, tolerance=0), 80, 60)
    assert (again != mask).mean() < 0.03
    assert not again[25, 35] and again[15, 25]
