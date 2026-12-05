"""Interactive dashboard charts and a printable spending breakdown."""

from io import BytesIO

import matplotlib

matplotlib.use("Agg")
from matplotlib.figure import Figure
import pandas as pd
import plotly.graph_objects as go

from analytics import category_totals, history
from data_utils import inr

COLORS = {
    "Food": "#399D85",
    "Travel": "#72A8EF",
    "Shopping": "#9B83DA",
    "Bills": "#536CE1",
    "Entertainment": "#E99A76",
    "Education": "#53ACC0",
    "Health": "#B6AB54",
    "Other": "#9A9FB2",
}


def _style(fig, height):
    fig.update_layout(
        height=height,
        margin=dict(l=5, r=8, t=12, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, system-ui, sans-serif", size=12),
        hoverlabel=dict(namelength=-1),
    )
    return fig


def category_chart(frame):
    values = category_totals(frame).sort_values(ascending=False)
    values = values[values > 0]
    fig = go.Figure(
        go.Pie(
            labels=values.index,
            values=values / 100,
            hole=0.73,
            sort=False,
            direction="clockwise",
            marker=dict(colors=[COLORS[c] for c in values.index]),
            textinfo="none",
            customdata=[inr(v) for v in values],
            hovertemplate="%{label}<br>%{customdata} · %{percent}<extra></extra>",
        )
    )
    fig.update_layout(showlegend=False)
    if len(values):
        fig.add_annotation(
            text=f"Spent<br><b>{inr(values.sum())}</b>",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=15),
        )
    return _style(fig, 172)


def daily_chart(frame, month):
    expenses = frame[frame.kind == "Expense"]
    days = (
        expenses.groupby(expenses.date.dt.day)
        .amount_paise.sum()
        .reindex(range(1, month.days_in_month + 1), fill_value=0)
    )
    fig = go.Figure(
        go.Bar(
            x=days.index,
            y=days / 100,
            marker_color=["#3F57D2" if value == days.max() else "#8499F7" for value in days],
            customdata=[inr(v) for v in days],
            hovertemplate="Day %{x} · %{customdata}<extra></extra>",
        )
    )
    fig.update_xaxes(title=None, tickmode="array", tickvals=[1, 5, 10, 15, 20, 25, month.days_in_month])
    fig.update_yaxes(tickprefix="₹", rangemode="tozero", gridcolor="rgba(130,145,150,.22)")
    fig.update_layout(bargap=0.26)
    return _style(fig, 235)


def trend_chart(frame, month):
    months = pd.period_range(end=month, periods=6, freq="M")
    data = history(frame, months)
    fig = go.Figure()
    for name, color in [("spending", "#536CE1"), ("income", "#399D85")]:
        values = [v / 100 if exists else None for v, exists in zip(data[name], data.recorded)]
        fig.add_scatter(
            x=[m.strftime("%b %y") for m in months],
            y=values,
            mode="lines+markers",
            name=name.title(),
            line=dict(color=color, width=3),
            customdata=[inr(v) for v in data[name]],
            hovertemplate="%{x} · %{customdata}<extra>%{fullData.name}</extra>",
        )
    fig.update_layout(legend=dict(orientation="h", y=1.02, x=0), hovermode="x unified")
    fig.update_yaxes(tickprefix="₹", rangemode="tozero", gridcolor="rgba(130,145,150,.22)")
    return _style(fig, 235)


def printable_chart(values):
    values = values[values > 0].sort_values()
    if values.empty:
        return None
    fig = Figure(figsize=(7.3, 2.55), layout="constrained")
    ax = fig.subplots()
    bars = ax.barh(values.index, values / 100, color=[COLORS[c] for c in values.index], height=0.62)
    ax.bar_label(bars, labels=[inr(v) for v in values], padding=4, fontsize=8)
    ax.set_xlim(0, max(values) / 100 * 1.32)
    ax.spines[:].set_visible(False)
    ax.tick_params(left=False, bottom=False, labelbottom=False, labelsize=8)
    output = BytesIO()
    fig.savefig(output, format="png", dpi=140, transparent=False)
    output.seek(0)
    return output
