from trace_app.domain.names import clean, fold, student_key


def test_clean_trims_and_collapses_whitespace() -> None:
    assert clean(text="  Müller \t  Anna ") == "Müller Anna"


def test_fold_ignores_case_and_accents() -> None:
    assert fold(text="Müller") == fold(text="MULLER") == "muller"
    assert fold(text="Zoë") == "zoe"


def test_umlauts_sort_with_their_base_letter() -> None:
    names: list[tuple[str, str]] = [("Zürcher", "Tim"), ("Ärni", "Lea"), ("Brunner", "Sara")]

    ordered: list[tuple[str, str]] = sorted(names, key=lambda n: student_key(*n))

    assert ordered == [("Ärni", "Lea"), ("Brunner", "Sara"), ("Zürcher", "Tim")]
