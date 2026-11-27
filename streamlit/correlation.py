import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from utils import load_reservoir_data, load_weekly_weather

st.title("Weather and Reservoir Correlation")
st.write(
    "Explore whether earlier weather is associated with reservoir "
    "filling or changes in filling."
)


def save_region():
    """Share the selected region with the map and forecast."""
    st.session_state["reservoir_area_number"] = (
        st.session_state["_correlation_region"]
    )


def save_dates():
    """Share the date range with the map and forecast."""
    st.session_state["analysis_date_range"] = (
        st.session_state["_correlation_dates"]
    )


area_type = st.session_state.get("reservoir_area_type", "EL")

if area_type == "NO":
    st.info("Select EL or VASS in the sidebar to use regional weather.")
    st.stop()

try:
    with st.spinner("Loading reservoir data..."):
        reservoir_data = load_reservoir_data()
except Exception as exc:
    st.error(f"Reservoir data could not be loaded: {exc}")
    st.stop()

numbers = sorted(
    reservoir_data.loc[
        reservoir_data["area_type"] == area_type,
        "area_number",
    ].astype(int).unique()
)

selected_number = st.session_state.get("reservoir_area_number", 3)

if selected_number not in numbers:
    selected_number = numbers[0]

st.session_state["reservoir_area_number"] = selected_number
st.session_state["_correlation_region"] = selected_number

area_number = st.selectbox(
    f"Area number ({area_type})",
    numbers,
    key="_correlation_region",
    on_change=save_region,
)

region_id = (
    f"NO {area_number}"
    if area_type == "EL"
    else {1: "East", 2: "West", 3: "North"}[area_number]
)

if "analysis_date_range" not in st.session_state:
    st.session_state["analysis_date_range"] = (
        pd.Timestamp("2024-01-01").date(),
        pd.Timestamp("2024-12-31").date(),
    )

st.session_state["_correlation_dates"] = (
    st.session_state["analysis_date_range"]
)

dates = st.date_input(
    "Analysis date range",
    key="_correlation_dates",
    on_change=save_dates,
)

if len(dates) != 2:
    st.info("Select both a start date and an end date.")
    st.stop()

start_date, end_date = dates

st.caption(
    "Dates are shared with the map and forecast. "
    "Use at least several months for a useful comparison."
)

n_locations = st.number_input(
    "Weather sampling locations",
    min_value=10,
    max_value=1000,
    value=50,
    step=10,
)

selection = (
    area_type,
    int(area_number),
    start_date.isoformat(),
    end_date.isoformat(),
    n_locations,
)

if st.button("Load correlation data"):
    try:
        # Retain a regular weekly index so lag means calendar weeks.
        region = reservoir_data.loc[
            (reservoir_data["area_type"] == area_type)
            & (reservoir_data["area_number"] == area_number)
        ].sort_values("date")

        if region["date"].duplicated().any():
            raise ValueError("Duplicate reservoir dates were found.")

        filling = (
            region.set_index("date")["fill_level"]
            .asfreq("W-SUN")
            .astype(float)
        )

        # Calculate changes before slicing, preserving the first difference.
        weekly = pd.DataFrame({
            "filling_percent": filling * 100,
            "filling_change_pp": filling.diff() * 100,
        }).loc[pd.Timestamp(start_date):pd.Timestamp(end_date)]

        if len(weekly) < 4:
            raise ValueError(
                "Select a longer period, such as January–December 2024."
            )

        with st.spinner(f"Loading weekly weather for {region_id}..."):
            weather = load_weekly_weather(
                region_id,
                start_date.isoformat(),
                end_date.isoformat(),
                n_locations,
            )

        # Missing weeks remain missing; they are not filled or interpolated.
        combined = weekly.join(weather, how="left")

        st.session_state["correlation_data"] = {
            "selection": selection,
            "data": combined,
        }

    except Exception as exc:
        st.error(f"Correlation data could not be loaded: {exc}")
        st.stop()

saved = st.session_state.get("correlation_data", {})

if saved.get("selection") != selection:
    st.info("Press 'Load correlation data' for the selected region and dates.")
    st.stop()

data = saved["data"].copy()

st.caption(
    "Weekly data: Monday–Sunday UTC weather; temperature is averaged "
    "and precipitation is summed after averaging across locations. "
    "Weeks are matched to NVE's Sunday date labels."
)

# These controls reuse the loaded data without another download.
columns = st.columns(2)

weather_property = columns[0].selectbox(
    "Weather property",
    ["temperature_2m", "precipitation"],
    format_func=lambda name: {
        "temperature_2m": "Average temperature",
        "precipitation": "Total precipitation",
    }[name],
)

target_property = columns[1].selectbox(
    "Reservoir variable",
    ["filling_change_pp", "filling_percent"],
    format_func=lambda name: {
        "filling_change_pp": "Weekly change in filling",
        "filling_percent": "Filling level",
    }[name],
)

columns = st.columns(2)

window = columns[0].slider(
    "Window length (weeks)",
    min_value=4,
    max_value=52,
    value=12,
)

lag = columns[1].slider(
    "Weather lag (weeks)",
    min_value=0,
    max_value=12,
    value=0,
)

st.caption(
    f"Lag {lag}: compare reservoir values in week t with weather "
    f"from {lag} week(s) earlier. Each correlation uses {window} weeks."
)

# Shift values, keeping the regular weekly calendar unchanged.
data["lagged_weather"] = data[weather_property].shift(lag)

data["correlation"] = (
    data[target_property]
    .rolling(window=window, min_periods=window)
    .corr(data["lagged_weather"])
)

# Constant windows have undefined correlation.
data["correlation"] = data["correlation"].replace(
    [np.inf, -np.inf], np.nan
)

valid_correlations = data["correlation"].dropna()

if valid_correlations.empty:
    st.info(
        "No correlation can be calculated with these settings. "
        "Use a longer date range, a shorter window, or a smaller lag. "
        "Constant values and missing observations can also prevent calculation."
    )
    st.stop()

weather_label = {
    "temperature_2m": "Temperature (°C)",
    "precipitation": "Precipitation (mm/week)",
}[weather_property]

target_label = {
    "filling_change_pp": "Weekly filling change (pp)",
    "filling_percent": "Filling level (%)",
}[target_property]

fig = make_subplots(
    rows=2,
    cols=1,
    shared_xaxes=True,
    vertical_spacing=0.12,
    specs=[[{"secondary_y": True}], [{}]],
    subplot_titles=(
        "Reservoir and lagged weather",
        "Sliding-window Pearson correlation",
    ),
)

fig.add_trace(
    go.Scatter(
        x=data.index,
        y=data[target_property],
        name=target_label,
        line={"color": "#52796F"},
    ),
    row=1,
    col=1,
    secondary_y=False,
)

fig.add_trace(
    go.Scatter(
        x=data.index,
        y=data["lagged_weather"],
        name=f"{weather_label} · lag {lag}",
        line={"color": "#7AA6C2"},
    ),
    row=1,
    col=1,
    secondary_y=True,
)

fig.add_trace(
    go.Scatter(
        x=data.index,
        y=data["correlation"],
        name="Rolling correlation",
        line={"color": "#52796F", "width": 2},
    ),
    row=2,
    col=1,
)

fig.add_hline(
    y=0,
    line_dash="dash",
    line_color="grey",
    row=2,
    col=1,
)

fig.update_yaxes(
    title_text=target_label, row=1, col=1, secondary_y=False
)
fig.update_yaxes(
    title_text=weather_label, row=1, col=1, secondary_y=True
)
fig.update_yaxes(
    title_text="Correlation",
    range=[-1.05, 1.05],
    row=2,
    col=1,
)
fig.update_xaxes(title_text="Date", row=2, col=1)

fig.update_layout(
    height=700,
    hovermode="x unified",
    legend={"orientation": "h", "y": -0.15},
    margin={"b": 100},
)

st.plotly_chart(fig, use_container_width=True)

st.write(
    "**Reading the lower graph:** values near +1 mean the two variables "
    "tend to increase together within that window. Values near −1 mean "
    "they tend to move in opposite directions. Values near 0 indicate "
    "little linear association."
)

st.caption(
    "Correlation does not establish causation or forecast accuracy. "
    "Seasonal patterns can influence the results, especially when using "
    "filling level. Small windows can give unstable correlations."
)

with st.expander("Show weekly values"):
    st.dataframe(data, use_container_width=True)