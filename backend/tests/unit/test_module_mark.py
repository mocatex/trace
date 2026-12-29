from decimal import Decimal

import pytest

from trace_app.domain.marks import ModuleMark, module_mark


@pytest.mark.parametrize(
    argnames=("weighted", "average", "mark"),
    argvalues=[
        ([("4.13", "1"), ("5.06", "1")], "4.60", "4.5"),
        ([("4.13", "1"), ("5.06", "2")], "4.75", "5"),
        ([("4", "0.5"), ("6", "1.5")], "5.50", "5.5"),
        ([("4.25", "1")], "4.25", "4.5"),  # half up
        ([("4.24", "1")], "4.24", "4"),
        ([("4.74", "1"), ("4.75", "1")], "4.75", "5"),  # 4.745, shown as 4.75
        ([("1", "0"), ("6", "1")], "6.00", "6"),
    ],
)
def test_the_average_by_weight_in_half_marks(
    weighted: list[tuple[str, str]], average: str, mark: str
) -> None:
    found = module_mark([(Decimal(m), Decimal(w)) for m, w in weighted])
    assert found == ModuleMark(average=Decimal(average), mark=Decimal(mark))


def test_no_module_mark_while_nothing_counts() -> None:
    assert module_mark([]) is None
    assert module_mark([(Decimal(5), Decimal(0))]) is None
