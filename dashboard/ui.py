"""Small presentational primitives shared by every tab.

Kept deliberately thin: each returns plain Dash components with a class name,
and all the visual decisions live in ``assets/style.css``.
"""

from __future__ import annotations

from dash import dcc, html


def card(title: str | None, children, className: str = "card-x") -> html.Div:
    kids = ([html.Div(title, className="card-title")] if title else [])
    kids += children if isinstance(children, list) else [children]
    return html.Div(kids, className=className)


def eq(latex: str) -> html.Div:
    r"""A display equation.

    Rendered through MathJax so the model on screen is the model in the
    docstrings -- the point being that a parameter on a slider can be pointed
    at in the formula while its effect is visible in the chart beside it.
    """
    return html.Div(dcc.Markdown(f"$$\n{latex}\n$$", mathjax=True),
                    className="eq")


def inline_eq(latex: str) -> dcc.Markdown:
    return dcc.Markdown(f"${latex}$", mathjax=True, style={"display": "inline"})


def note(children, className: str = "card-note") -> html.Div:
    return html.Div(children, className=className)


def md(text: str) -> dcc.Markdown:
    """Markdown with inline/display maths enabled."""
    return dcc.Markdown(text, mathjax=True, className="card-note")


def stat(label: str, value: str, sub: str | None = None,
         color: str | None = None) -> html.Div:
    kids = [html.Div(label, className="stat-label"),
            html.Div(value, className="stat-value",
                     style={"color": color} if color else None)]
    if sub:
        kids.append(html.Div(sub, className="stat-sub"))
    return html.Div(kids, className="stat")


def stat_row(items: list) -> html.Div:
    return html.Div(items, className="stat-row")


def pill(text: str, kind: str = "good") -> html.Span:
    return html.Span(text, className=f"pill {kind}")


def table(headers: list[str], rows: list[list], total: list | None = None
          ) -> html.Table:
    """A compact numeric table; the last row can be styled as a total."""
    body = [html.Tr([html.Td(c, className="lbl" if i == 0 else None)
                     for i, c in enumerate(r)]) for r in rows]
    if total:
        body.append(html.Tr([html.Td(c, className="lbl" if i == 0 else None)
                             for i, c in enumerate(total)], className="total"))
    return html.Table([
        html.Thead(html.Tr([html.Th(h) for h in headers])),
        html.Tbody(body),
    ], className="tbl")


def assumptions(items: list[str]) -> html.Div:
    """The 'what I am assuming and where it breaks' block each tab carries."""
    return html.Div([
        html.Div("Assumptions and where they bite", className="card-title"),
        html.Ul([html.Li(dcc.Markdown(i, mathjax=True)) for i in items]),
    ], className="card-x sunk assume")


def two_col(left, right) -> html.Div:
    return html.Div([left, right], className="row2")


def grid(children: list, cols: int = 2) -> html.Div:
    return html.Div(children, className=f"grid{cols}")
