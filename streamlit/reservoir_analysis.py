import streamlit as st

from reservoir_functions import (
    plot_reservoir_spectrogram,
    plot_reservoir_stl,
)
from utils import load_reservoir_data

st.title("Reservoir Patterns")


def save_region():
    """Share this page's selected region with the map and forecast."""
    st.session_state["reservoir_area_number"] = (
        st.session_state["_patterns_region"]
    )


try:
    with st.spinner("Loading reservoir data..."):
        data = load_reservoir_data()
except Exception as exc:
    st.error(f"Reservoir data could not be loaded: {exc}")
    st.stop()

area_type = st.session_state.get("reservoir_area_type", "EL")

area_data = data.loc[
    data["area_type"].astype(str).str.upper() == area_type
]

area_numbers = sorted(
    area_data["area_number"].dropna().astype(int).unique()
)

if not area_numbers:
    st.warning(f"No reservoir data available for {area_type}.")
    st.stop()

selected_number = st.session_state.get("reservoir_area_number")

if selected_number not in area_numbers:
    selected_number = (
        3 if area_type == "EL" else area_numbers[0]
    )

st.session_state["reservoir_area_number"] = selected_number
st.session_state["_patterns_region"] = selected_number

st.caption(f"Reservoir area type: {area_type}")

area_number = st.selectbox(
    "Area number",
    area_numbers,
    key="_patterns_region",
    on_change=save_region,
)

# Use the selected area's full history for long-term pattern analysis.
series = area_data.loc[
    area_data["area_number"] == area_number,
    ["date", "fill_level"],
].copy()

# NVE returns fractions; the plotting functions expect percentages.
series["fill_level"] = series["fill_level"] * 100
series = series.sort_values("date")

st.caption(
    f"Full available history: "
    f"{series['date'].min():%d %b %Y}–"
    f"{series['date'].max():%d %b %Y}. "
    "The shared map date range does not filter these long-term analyses."
)

stl_tab, spectrogram_tab = st.tabs(["STL", "Spectrogram"])

with stl_tab:
    st.write(
        "Separate reservoir filling into its long-term trend, "
        "repeating annual pattern and remaining variation."
    )

    columns = st.columns(2)

    seasonal = columns[0].number_input(
        "Seasonal smoother",
        min_value=3,
        value=13,
        step=2,
    )

    trend = columns[1].number_input(
        "Trend smoother",
        min_value=53,
        value=83,
        step=2,
    )

    robust = st.checkbox("Robust STL", value=True)

    try:
        with st.spinner("Calculating STL decomposition..."):
            fig = plot_reservoir_stl(
                series,
                seasonal_smoother=int(seasonal),
                trend_smoother=int(trend),
                robust=robust,
            )

        st.plotly_chart(
            fig,
            use_container_width=True,
            key="reservoir_stl_chart",
        )

        st.caption(
            "Trend shows slower changes in filling. Seasonality shows "
            "the estimated repeating 52-week pattern. Residuals are "
            "what remains after subtracting trend and seasonality. "
            "'pp' means percentage points."
        )

    except ValueError as exc:
        st.warning(str(exc))

with spectrogram_tab:
    st.write(
        "Explore which repeating cycles are strongest "
        "during different parts of the reservoir history."
    )

    columns = st.columns(2)

    window = columns[0].number_input(
        "Window length (weeks)",
        min_value=2,
        value=156,
        step=1,
    )

    overlap = columns[1].number_input(
        "Window overlap (weeks)",
        min_value=0,
        value=104,
        step=1,
    )

    try:
        fig = plot_reservoir_spectrogram(
            series,
            window_length=int(window),
            window_overlap=int(overlap),
        )

        st.plotly_chart(
            fig,
            use_container_width=True,
            key="reservoir_spectrogram_chart",
        )

        st.caption(
            "One cycle per 52 weeks represents an approximately annual "
            "pattern. Pale yellow indicates stronger power, while dark "
            "colours indicate weaker power. Each column summarises "
            "a time window, rather than one observation. "
            "Colours are relative to the strongest power in this analysis."
        )

    except ValueError as exc:
        st.warning(str(exc))