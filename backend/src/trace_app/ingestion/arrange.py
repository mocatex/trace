"""Finding the copies in a class stack and the pages that lie upside down, by comparing the
pages' signatures (`page_images.signature`): tiny blurred versions of each page.

Two pages are compared by how alike their signatures are (correlation, from -1 to 1): every
copy of page 1 shows the same title, header and boxes, so copies of page 1 are much more alike
than page 1 and page 2. A page that lies upside down matches better when turned around.

TRACE only uses what it finds when the result is clear; otherwise it splits by the page count.
Either way the teacher checks and fixes the result in the page strip.
"""

from collections.abc import Sequence
from itertools import pairwise

import numpy as np

type Signature = np.ndarray

MIN_GAP: float = 0.15
"""Copies of page 1 must be clearly more alike than any other page (measured on the test
stacks: 0.45-0.6 between the two groups)."""
TURN_MARGIN: float = 0.1
"""A page is turned only if it matches clearly better that way."""
MIN_TO_COMPARE: int = 3
"""With fewer pages at a place there is no majority to tell up from down."""


def find_first_pages(signatures: Sequence[Signature]) -> list[bool] | None:
    """For each page (in order, without empty pages): is it page 1 of a copy? None if that's
    not clear: no clear gap between "like page 1" and the rest, the stack doesn't start with
    page 1, or there's only one copy."""
    if len(signatures) < 2:
        return None
    # Like the stack's first page? Then like the typical page 1 among those.
    scores: list[float] = [_likeness(s, signatures[0]) for s in signatures]
    threshold, _ = _largest_gap(scores)
    reference: Signature = _typical(
        [
            _upright(s, signatures[0])
            for s, score in zip(signatures, scores, strict=True)
            if score > threshold
        ]
    )
    scores = [_likeness(s, reference) for s in signatures]
    threshold, gap = _largest_gap(scores)
    firsts: list[bool] = [score > threshold for score in scores]
    if gap < MIN_GAP or not firsts[0] or sum(firsts) < 2:
        return None
    return firsts


def split_at(firsts: Sequence[bool]) -> list[list[int]]:
    """The copies as lists of page indexes: each starts at a page 1."""
    copies: list[list[int]] = []
    for index, first in enumerate(firsts):
        if first or not copies:
            copies.append([index])
        else:
            copies[-1].append(index)
    return copies


def split_by_count(count: int, per_copy: int) -> list[list[int]]:
    """The copies as lists of page indexes, `per_copy` pages each (the last may have fewer)."""
    return [list(range(start, min(start + per_copy, count))) for start in range(0, count, per_copy)]


def pages_to_turn(undecided: Sequence[Signature], reference: Sequence[Signature]) -> list[bool]:
    """For pages at the same place of their copies (e.g. every page 2): which of `undecided`
    lie upside down? `reference`: pages at that place whose orientation is settled already
    (from earlier uploads, upright as shown). Decided by the majority: the typical page is
    upright, since most pages are."""
    if len(undecided) + len(reference) < MIN_TO_COMPARE:
        return [False] * len(undecided)
    rough: Signature = _typical([*undecided, *reference])
    typical: Signature = _typical([*(_upright(s, rough) for s in undecided), *reference])
    return [_alike(turned(s), typical) > _alike(s, typical) + TURN_MARGIN for s in undecided]


# ---- Comparing --------------------------------------------------------------------------


def _alike(a: Signature, b: Signature) -> float:
    """Correlation: 1 for the same picture, about 0 for unrelated ones."""
    return float((_normalized(a) * _normalized(b)).sum())


def _likeness(signature: Signature, reference: Signature) -> float:
    """How alike, whichever way round the page lies."""
    return max(_alike(signature, reference), _alike(turned(signature), reference))


def _upright(signature: Signature, reference: Signature) -> Signature:
    """The signature turned the way it matches `reference` best."""
    upside_down: Signature = turned(signature)
    return (
        upside_down if _alike(upside_down, reference) > _alike(signature, reference) else signature
    )


def _typical(signatures: Sequence[Signature]) -> Signature:
    """Pixel by pixel the middle value: one unusual page doesn't change it."""
    return np.median(np.stack(signatures), axis=0)


def turned(signature: Signature) -> Signature:
    """The signature of the page turned by 180 degrees."""
    return signature[::-1, ::-1]


def _normalized(signature: Signature) -> Signature:
    centred: Signature = signature - signature.mean()
    return centred / (float(np.linalg.norm(centred)) + 1e-9)


def _largest_gap(scores: Sequence[float]) -> tuple[float, float]:
    """Sorted, where do neighbouring scores lie furthest apart? (threshold in the middle of
    that gap, size of the gap)"""
    ordered: list[float] = sorted(scores)
    if len(ordered) < 2:
        return (ordered[0] if ordered else 0.0), 0.0
    gap, low = max((high - low, low) for low, high in pairwise(ordered))
    return low + gap / 2, gap
