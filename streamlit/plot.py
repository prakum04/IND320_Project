from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils import load_reservoir_data

st.title("Reservoir Statistics — NVE")

try:
    with st.spinner("Loading reservoir data..."):
        df = load_reservoir_data()
except Exception as exc:
    st.error(f"Could not load NVE data: {exc}")
    st.stop()

if df.empty:
    st.warning("No reservoir data available.")
    st.stop()

# Rename additional fields retained by the shared loader.
df = df.rename(columns={
    "fyllingsgrad_forrige_uke": "fill_level_previous_week",
    "endring_fyllingsgrad": "change_in_fill_level",
})

area = st.session_state.get("reservoir_area_type", "EL")

df = df.loc[
    df["area_type"].astype(str).str.upper() == area
].copy()

if df.empty:
    st.warning(f"No reservoir data available for {area}.")
    st.stop()

# This overview has a local date control for comparing regions.
min_date = df["date"].min().date()
max_date = df["date"].max().date()

start_date, end_date = st.slider(
    "Select date interval",
    min_value=min_date,
    max_value=max_date,
    value=(
        max(min_date, max_date - timedelta(days=365)),
        max_date,
    ),
    format="YYYY-MM-DD",
    key=f"reservoir_plot_dates_{area}",
)

df = df.loc[
    df["date"].dt.date.between(start_date, end_date)
].copy()

if df.empty:
    st.warning("No data available for this selection.")
    st.stop()

labels = {
    "fill_level": "Filling level (%)",
    "capacity_TWh": "Capacity (TWh)",
    "stored_energy_TWh": "Stored energy (TWh)",
    "fill_level_previous_week": "Previous week (%)",
    "change_in_fill_level": "Change (percentage points)",
}

# Only offer measurements present in the downloaded dataset.
available = [
    name
    for name in labels
    if name in df.columns
    and pd.to_numeric(df[name], errors="coerce").notna().any()
]

if not available:
    st.warning("No supported measurements are available.")
    st.stop()

column = st.selectbox(
    "Select measurement",
    available,
    format_func=lambda name: labels[name],
)

# Convert fractions to percentages for display.
plot_data = df.copy()
plot_data[column] = pd.to_numeric(
    plot_data[column], errors="coerce"
)

if column in {
    "fill_level",
    "fill_level_previous_week",
    "change_in_fill_level",
}:
    plot_data[column] *= 100

plot_data = plot_data.dropna(subset=[column])

if plot_data.empty:
    st.warning("No valid values are available for this measurement.")
    st.stop()

colours = [
    "#7AA6C2",
    "#80AB98",
    "#B5A0CF",
    "#D6A85F",
    "#D97575",
]

fig = go.Figure()

for index, (number, group) in enumerate(
    plot_data.groupby("area_number", sort=True)
):
    group = group.sort_values("date")

    fig.add_trace(go.Scatter(
        x=group["date"],
        y=group[column],
        mode="lines",
        name=f"Area {int(number)}",
        line={
            "color": colours[index % len(colours)],
            "width": 2,
        },
        hovertemplate=(
            "%{x|%d %b %Y}<br>"
            "%{y:.2f}<extra>%{fullData.name}</extra>"
        ),
    ))

unit = (
    "Percentage points"
    if column == "change_in_fill_level"
    else "%"
    if column in {"fill_level", "fill_level_previous_week"}
    else "TWh"
)

fig.update_layout(
    title=f"{labels[column]} — {area}",
    xaxis_title="Date",
    yaxis_title=unit,
    hovermode="x unified",
    height=500,
    legend={
        "title": {"text": "Area number"},
        "orientation": "h",
        "y": -0.2,
    },
    margin={"b": 100},
)

if column == "change_in_fill_level":
    fig.add_hline(
        y=0,
        line_dash="dash",
        line_color="grey",
    )

st.plotly_chart(
    fig,
    use_container_width=True,
    key="reservoir_overview_chart",
)

st.caption(
    "Hover to compare regions. Drag to zoom, double-click to reset, "
    "and click a legend entry to hide or show a region."
)

with st.expander("View filtered data"):
    st.caption(
        "The table contains source values; filling fractions are "
        "converted to percentages in the chart."
    )
    st.dataframe(
        df,
        hide_index=True,
        use_container_width=True,
    )

with st.expander("About the data"):
    st.write(
        "Source: NVE Magasinstatistikk API. "
        "The shared loader downloads and caches the full dataset "
        "for one hour. This page then filters by area type and dates."
    )