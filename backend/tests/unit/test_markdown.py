"""The Markdown renderer shared by the editor's preview and the reports."""

from trace_app.domain.markdown import (
    FigureImage,
    code_styles_css,
    figure_names,
    plain_start,
    to_html,
)


def test_code_blocks_with_a_language_are_colored() -> None:
    html: str = to_html(text="```java\nint x = 1;\n```")
    assert html.startswith('<pre><code class="language-java"><span class="tok-kt">int</span>')


def test_code_blocks_without_a_known_language_stay_plain() -> None:
    assert to_html(text="```\na < b\n```") == "<pre><code>a &lt; b\n</code></pre>\n"
    assert to_html(text="```klingonisch\nx\n```") == (
        '<pre><code class="language-klingonisch">x\n</code></pre>\n'
    )


def test_tables_and_strikethrough_work() -> None:
    html: str = to_html(text="| a | b |\n| - | - |\n| 1 | ~~2~~ |")
    assert "<th>a</th>" in html
    assert "<td><s>2</s></td>" in html


def test_formulas_are_left_for_katex() -> None:
    assert to_html(text="$x_1 < 2$") == '<p><span class="math inline">x_1 &lt; 2</span></p>\n'
    assert to_html(text="Also $$\\frac{a}{b}$$ here") == (
        '<p>Also <span class="math display">\\frac{a}{b}</span> here</p>\n'
    )
    assert to_html(text="$$\na^2\n$$") == '<div class="math block">\na^2\n</div>\n'


def test_dollar_amounts_stay_text() -> None:
    assert to_html(text="Kostet 5 $ oder 10 $.") == "<p>Kostet 5 $ oder 10 $.</p>\n"


def test_raw_html_and_script_links_stay_text() -> None:
    html: str = to_html(text="<script>alert(1)</script> [x](javascript:alert(1))")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "href" not in html


def test_checkboxes_are_shown_but_not_clickable() -> None:
    html: str = to_html(text="- [ ] Java\n- [x] Python\n- [X] C\n- normal")
    assert html.count('type="checkbox"') == 3
    assert html.count('checked="checked"') == 2
    assert html.count('disabled="disabled"') == 3
    assert "<li>normal</li>" in html


def test_checkboxes_only_in_lists_and_raw_inputs_stay_text() -> None:
    html: str = to_html(text="[ ] Ja [ ] Nein\n\n<input type=checkbox>")
    assert "<p>[ ] Ja [ ] Nein</p>" in html
    assert "&lt;input type=checkbox&gt;" in html
    assert "<input" not in html


def test_the_plain_start_drops_formatting_and_code() -> None:
    text: str = "## Aufgabe\n\nSchreibe **eine**\nMethode `f`.\n\n```java\nint x;\n```"
    assert plain_start(text=text) == "Aufgabe Schreibe eine Methode f."


def test_the_plain_start_leaves_out_tables_and_shows_formulas_as_dots() -> None:
    text: str = "Berechne $\\sum i$ so:\n\n| a | b |\n| - | - |\n| 1 | 2 |\n\n- erstens"
    assert plain_start(text=text) == "Berechne … so: erstens"


def test_the_plain_start_keeps_the_options_without_checkboxes() -> None:
    text: str = "Was stimmt?\n\n- [ ] Java\n- [x] Python"
    assert plain_start(text=text) == "Was stimmt? Java Python"


def test_the_plain_start_is_cut_at_a_word() -> None:
    start: str = plain_start(text="Zahl " * 40, length=22)
    assert start == "Zahl Zahl Zahl Zahl …"


def test_the_code_colors_cover_light_and_dark() -> None:
    css: str = code_styles_css()
    assert ".markdown pre .tok-kt {" in css
    assert ".dark .markdown pre .tok-kt {" in css


FIGURES: dict[str, FigureImage] = {
    "erd": FigureImage(src="/api/figure-files/abc.png", width=300, height=200)
}


def test_figures_are_shown_by_name_in_any_case() -> None:
    html: str = to_html(text='Sieh ![Das *ERD* "1"](figure:ERD) an.', figures=FIGURES)
    assert html == (
        '<p>Sieh <img class="figure" src="/api/figure-files/abc.png" '
        'alt="Das ERD &quot;1&quot;" width="300" height="200" loading="lazy"> an.</p>\n'
    )


def test_unknown_figures_and_other_pictures_become_a_note() -> None:
    html: str = to_html(
        text="![](figure:fehlt)\n\n![x](https://example.com/a.png)\n\n![x](data:image/png;base64,AA==)",
        figures=FIGURES,
    )
    assert "<img" not in html
    assert html.count('class="figure-missing"') == 3
    assert '<span class="figure-missing">figure:fehlt</span>' in html


def test_figure_names_lists_what_a_text_places() -> None:
    text: str = "![](figure:ERD) und\n\n| a |\n|---|\n| ![](figure:tab) |\n\n- [![x](figure:link)](https://x)\n\n![](https://x/y.png)"
    assert figure_names(text) == {"erd", "tab", "link"}
