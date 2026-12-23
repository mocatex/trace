"""Markdown of tasks and sample solutions, turned into HTML in one place: for the app's
preview and for the student reports, so both always look the same.

CommonMark plus tables, strikethrough and checkboxes (list items starting with `[ ]` or
`[x]`, e.g. the options of a multiple-choice task; shown ticked but never clickable). Raw HTML
is shown as text, never run, since exam files may come from other people. Code blocks with a
language (```java) are colored by Pygments: classes `tok-…`, their colors from
`code_styles_css()`. Formulas in LaTeX notation are passed on unchanged for KaTeX to draw in
the browser: `$...$` as `<span class="math inline">`, `$$...$$` within a line as `<span
class="math display">` (centered on a line of its own), and on lines of their own as `<div
class="math block">`.

Pictures come only from the exercise's figures: `![ER diagram](figure:erd)` becomes an
`<img class="figure">` with the figure's address; any other picture (a web address, an
unknown name) becomes a visible `figure-missing` note, so nothing is loaded from elsewhere.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml
from markdown_it.renderer import RendererHTML
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from pygments import highlight
from pygments.formatters.html import HtmlFormatter
from pygments.lexer import Lexer
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

CODE_STYLE_LIGHT = "xcode"
CODE_STYLE_DARK = "github-dark"
_TOKEN_CLASS_PREFIX = "tok-"
FIGURE_PREFIX = "figure:"


@dataclass(frozen=True)
class FigureImage:
    """How a figure is shown: its address and its size on screen (CSS pixels)."""

    src: str
    width: int
    height: int


@dataclass(frozen=True)
class _Figures:
    """The figures a text may show, by lowercase name; passed to the renderer in `env`."""

    by_name: Mapping[str, FigureImage]


def _color_code(code: str, language: str, _attributes: str) -> str:
    """Colored code for a ```java block; "" leaves it uncolored (no or unknown language)."""
    if not language:
        return ""
    try:
        lexer: Lexer = get_lexer_by_name(_alias=language)
    except ClassNotFound:
        return ""
    return highlight(code, lexer, HtmlFormatter(nowrap=True, classprefix=_TOKEN_CLASS_PREFIX))


def _display_math_in_line(
    _renderer: RendererHTML,
    tokens: Sequence[Token],
    index: int,
    _options: OptionsDict,
    _env: EnvType,
) -> str:
    """A span, not the plugin's div: a div can't stand inside a paragraph."""
    return f'<span class="math display">{escapeHtml(tokens[index].content)}</span>'


def _picture(
    renderer: RendererHTML,
    tokens: Sequence[Token],
    index: int,
    options: OptionsDict,
    env: EnvType,
) -> str:
    """A figure of the exercise, or a note where a picture can't be shown."""
    token: Token = tokens[index]
    src: str = str(token.attrGet(name="src") or "")
    alt: str = renderer.renderInlineAsText(tokens=token.children or [], options=options, env=env)
    figures: object = env.get("figures")
    figure: FigureImage | None = (
        figures.by_name.get(src[len(FIGURE_PREFIX) :].lower())
        if isinstance(figures, _Figures) and _is_figure(src)
        else None
    )
    if figure is None:
        return f'<span class="figure-missing">{escapeHtml(src)}</span>'
    return (
        f'<img class="figure" src="{escapeHtml(figure.src)}" alt="{escapeHtml(alt)}" '
        f'width="{figure.width}" height="{figure.height}" loading="lazy">'
    )


def _is_figure(src: str) -> bool:
    return src[: len(FIGURE_PREFIX)].lower() == FIGURE_PREFIX


@cache
def _parser() -> MarkdownIt:
    md = MarkdownIt(config="commonmark", options_update={"html": False, "highlight": _color_code})
    md.enable(names=["table", "strikethrough"])
    # Like pandoc: no space right after the opening $ or before the closing one, so
    # "costs 5 $ or 10 $" stays text.
    md.use(dollarmath_plugin, allow_space=False, double_inline=True)
    md.add_render_rule(name="math_inline_double", function=_display_math_in_line)
    # Checkboxes come as `<input disabled>` (html_inline tokens): the only HTML, since raw
    # HTML is off.
    md.use(tasklists_plugin)
    md.add_render_rule(name="image", function=_picture)
    return md


def to_html(text: str, figures: Mapping[str, FigureImage] | None = None) -> str:
    """The Markdown as HTML, for the preview and the reports. `figures`: by lowercase name."""
    env: EnvType = {"figures": _Figures(by_name=figures or {})}
    return str(_parser().render(src=text, env=env))  # render() is typed as returning Any


def figure_names(text: str) -> set[str]:
    """The (lowercase) names of the figures the text places."""
    names: set[str] = set()
    for block in _parser().parse(src=text):
        for token in block.children or []:
            src: str = str(token.attrGet(name="src") or "") if token.type == "image" else ""
            if _is_figure(src):
                names.add(src[len(FIGURE_PREFIX) :].lower())
    return names


_LIST_TEXT: frozenset[str] = frozenset({"paragraph_open", "heading_open"})
"""Blocks whose text a list shows; code blocks and tables are left out."""


def plain_start(text: str, length: int = 120) -> str:
    """The start of the text without formatting, as one line for a list: "Schreibe eine
    Methode, die …". Only paragraphs and headings (list items included, without their
    checkboxes); a formula becomes "…"."""
    paragraphs: list[str] = []
    previous: str = ""
    for token in _parser().parse(src=text):
        if token.type == "inline" and previous in _LIST_TEXT and token.children is not None:
            paragraphs.append("".join(_plain(child) for child in token.children))
        previous = token.type
    plain: str = " ".join(" ".join(paragraphs).split())
    if len(plain) <= length:
        return plain
    return plain[:length].rsplit(sep=" ", maxsplit=1)[0] + " …"


def _plain(token: Token) -> str:
    if token.type in ("softbreak", "hardbreak"):
        return " "
    if token.type.startswith("math"):
        return "…"
    if token.type == "html_inline":  # a checkbox
        return ""
    return token.content


@cache
def code_styles_css() -> str:
    """The colors of code blocks, for `.markdown` in light mode and `.dark .markdown`."""
    rules: list[str] = [
        f"/* Code colors (Pygments): {CODE_STYLE_LIGHT}, dark: {CODE_STYLE_DARK} */"
    ]
    for style, scope in (
        (CODE_STYLE_LIGHT, ".markdown pre"),
        (CODE_STYLE_DARK, ".dark .markdown pre"),
    ):
        formatter = HtmlFormatter(style=style, classprefix=_TOKEN_CLASS_PREFIX)
        rules += formatter.get_token_style_defs(arg=scope)
    return "\n".join(rules) + "\n"
