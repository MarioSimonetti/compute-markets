r"""Linked slider + number-box controls.

Every parameter in the dashboard is exposed twice: a slider for exploration and
a number box for a specific value.  They are two views of one number, kept in
sync by a **clientside** callback -- the sync never touches the server, so
dragging a slider costs exactly one model evaluation rather than a sync
round-trip plus a model evaluation.

The sync callback uses ``MATCH`` on the control key, so one registration covers
every control in the app, however many tabs are added later.  It also guards
against the obvious feedback loop (slider writes box writes slider ...) by
returning early when the two already agree.

``live`` controls the update mode.  Cheap panels (closed-form cost stack,
single-scenario structural solve) run ``updatemode="drag"`` and redraw
continuously as the handle moves, which is what makes a parameter's effect
legible in real time.  Panels whose evaluation is tens to hundreds of
milliseconds -- the swing lattice, the nested Monte Carlo -- use
``updatemode="mouseup"`` instead, because a drag that enqueues a request per
pixel makes the whole app feel slower than one that redraws on release.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from dash import MATCH, Input, Output, State, dcc, html

#: Populated as controls are rendered; used by :func:`read` to round values.
REGISTRY: dict[str, "Ctl"] = {}


@dataclass(frozen=True, slots=True)
class Ctl:
    """One model parameter, exposed as a slider and a box."""

    key: str                  # unique, namespaced: "cost.gpu_capex"
    label: str
    lo: float
    hi: float
    step: float
    value: float
    unit: str = ""
    help: str = ""
    live: bool = True

    @property
    def decimals(self) -> int:
        """Decimal places implied by the step, used to stabilise cache keys."""
        s = f"{self.step:.10f}".rstrip("0")
        return max(len(s.split(".")[1]) if "." in s else 0, 0)


def render(c: Ctl) -> html.Div:
    """Render one control and register it.

    A control has exactly **one** home in the layout.  Rendering it twice would
    put two components with the same id on the page, which Dash rejects at page
    load with an error that points at the id rather than at the duplication, so
    the guard here fails earlier and says what actually happened.  Tabs that
    need a parameter they do not own simply *read* it -- every tab's children
    stay in the DOM, so any callback can take an input from any control.
    """
    prev = REGISTRY.get(c.key)
    if prev is not None and prev is not c:
        raise ValueError(
            f"control {c.key!r} rendered twice; each control has one home tab "
            f"and other tabs read it via controls.inputs()")
    REGISTRY[c.key] = c
    head = [html.Span(c.label, className="ctl-label")]
    if c.unit:
        head.append(html.Span(c.unit, className="ctl-unit"))
    body = [html.Div(head, className="ctl-head")]
    if c.help:
        body.append(html.Div(c.help, className="ctl-help"))
    body.append(html.Div([
        html.Div(
            dcc.Slider(
                id={"type": "ctl-slider", "key": c.key},
                min=c.lo, max=c.hi, step=c.step, value=c.value,
                marks=None, tooltip=None,
                updatemode="drag" if c.live else "mouseup",
            ),
            className="ctl-slider",
        ),
        html.Div(
            dcc.Input(
                id={"type": "ctl-input", "key": c.key},
                type="number", min=c.lo, max=c.hi, step=c.step, value=c.value,
                debounce=True,
            ),
            className="ctl-box",
        ),
    ], className="ctl-row"))
    return html.Div(body, className="ctl")


def panel(title: str, items: list, note: str | None = None,
          className: str = "card-x") -> html.Div:
    """A titled card of controls (``Ctl`` instances are rendered in place)."""
    kids: list = [html.Div(title, className="card-title")]
    for it in items:
        kids.append(render(it) if isinstance(it, Ctl) else it)
    if note:
        kids.append(html.Div(note, className="assume"))
    return html.Div(kids, className=className)


def inputs(keys: list[str]) -> list[Input]:
    """Callback ``Input`` list for the given control keys, in order."""
    return [Input({"type": "ctl-slider", "key": k}, "value") for k in keys]


def states(keys: list[str]) -> list[State]:
    """Callback ``State`` list for the given control keys, in order."""
    return [State({"type": "ctl-slider", "key": k}, "value") for k in keys]


def read(keys: list[str], values) -> dict[str, float]:
    """Zip callback values back to their full namespaced keys, rounded to step.

    Rounding matters for more than tidiness: the model cache is keyed on the
    parameter tuple, and un-rounded float noise from a slider would miss the
    cache on values that are visually identical.

    Keys stay namespaced (``"cost.gpu_capex"``) so a callback can safely read
    from several groups at once -- ``cost.utilisation`` and
    ``curve.buyer_utilisation`` are different parameters and must not collide.
    """
    out: dict[str, float] = {}
    for k, v in zip(keys, values):
        c = REGISTRY.get(k)
        if v is None:
            v = c.value if c else 0.0
        out[k] = round(float(v), c.decimals if c else 6)
    return out


def group(vals: dict[str, float], prefix: str) -> dict[str, float]:
    """Strip a namespace prefix, giving kwargs for the matching dataclass."""
    pre = prefix + "."
    return {k[len(pre):]: v for k, v in vals.items() if k.startswith(pre)}


_SYNC_JS = """
function(sliderVal, boxVal) {
    const nu = dash_clientside.no_update;
    // Already agree -- nothing to do, and this is what breaks the feedback loop.
    if (sliderVal === boxVal) { return [nu, nu]; }
    const trig = dash_clientside.callback_context.triggered;
    if (!trig || trig.length === 0) { return [nu, nu]; }
    if (trig[0].prop_id.indexOf('ctl-slider') !== -1) {
        return [nu, sliderVal];                 // slider moved -> update the box
    }
    if (boxVal === null || boxVal === undefined || boxVal === '') {
        return [nu, nu];                        // mid-edit, ignore
    }
    return [boxVal, nu];                        // box edited -> move the slider
}
"""


def register_sync(app) -> None:
    """Register the one clientside callback that keeps every pair in sync."""
    app.clientside_callback(
        _SYNC_JS,
        Output({"type": "ctl-slider", "key": MATCH}, "value"),
        Output({"type": "ctl-input", "key": MATCH}, "value"),
        Input({"type": "ctl-slider", "key": MATCH}, "value"),
        Input({"type": "ctl-input", "key": MATCH}, "value"),
    )
