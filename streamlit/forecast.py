import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# Keep API downloads and caching in shared helpers; this page handles the UI.
from utils import load_reservoir_data, load_weekly_weather
from forecast_functions import forecast_reservoir


st.title("Reservoir Filling Forecast")
st.write(
    "Predict weekly reservoir filling using River SNARIMAX. "
    "Optionally include temperature and precipitation."
)


# Load NVE data using the cached function in utils.py.
try:
    with st.spinner("Loading reservoir data..."):
        reservoir_data = load_reservoir_data()
except Exception as exc:
    st.error(f"Could not load reservoir data: {exc}")
    st.stop()


# Reuse the global area type.
area_type = st.session_state.get("reservoir_area_type", "EL")

# Derive available regions from NVE data instead of assuming every type has five.
numbers = sorted(
    reservoir_data.loc[
        reservoir_data["area_type"] == area_type,
        "area_number",
    ].unique().tolist()
)

if not numbers:
    st.info("No reservoir data is available for this area type.")
    st.stop()


# Keep a shared area number that is valid for the selected area type.
if st.session_state.get("reservoir_area_number") not in numbers:
    st.session_state["reservoir_area_number"] = (
        3 if area_type == "EL" and 3 in numbers else numbers[0]
    )

area_number = st.selectbox(
    f"Area number ({area_type})",
    numbers,
    key="reservoir_area_number",
)

# Copy this region so later preparation does not modify the shared data table.
region = (
    reservoir_data.loc[
        (reservoir_data["area_type"] == area_type)
        & (reservoir_data["area_number"] == area_number)
    ]
    .sort_values("date")
    .copy()
)


# Store the timeframe so it can also be used by the map page.
earliest = region["date"].min().date()
latest = region["date"].max().date()

# Reuse map/correlation dates when they fit this region; otherwise reset them.
saved_dates = st.session_state.get("analysis_date_range")

if (
    saved_dates is None
    or len(saved_dates) != 2
    or not earliest <= saved_dates[0] <= saved_dates[1] <= latest
):
    st.session_state["analysis_date_range"] = (earliest, latest)

dates = st.date_input(
    "Training date range",
    min_value=earliest,
    max_value=latest,
    key="analysis_date_range",
)

if len(dates) != 2:
    st.info("Select both a start date and an end date.")
    st.stop()


# A form batches parameter changes into one submission, avoiding repeated downloads.
# Region and date selectors remain outside the form to update shared state immediately.
with st.form("forecast_settings"):
    left, right = st.columns(2)

    with left:
        history = st.number_input(
            "Maximum training history (weeks)",
            min_value=12,
            max_value=2000,
            value=260,
            step=52,
        )

    with right:
        horizon = st.number_input(
            "Forecast horizon (weeks)",
            min_value=1,
            max_value=52,
            value=12,
        )

    st.caption(
        "The model uses the final requested number of observations "
        "within the selected training dates. Initial defaults come "
        "from the NO3 notebook experiments."
    )

    # Defaults match the simple seasonal configuration tested in the notebook.
    # For weekly data, m=52 approximates an annual cycle.
    with st.expander("Model parameters"):
        columns = st.columns(3)

        p = columns[0].number_input(
            "p: autoregressive order", 0, 20, 1
        )
        d = columns[1].number_input(
            "d: differencing order", 0, 2, 0
        )
        q = columns[2].number_input(
            "q: moving-average order", 0, 20, 0
        )

        columns = st.columns(4)

        m = columns[0].number_input(
            "m: seasonal period", 1, 104, 52
        )
        sp = columns[1].number_input(
            "sp: seasonal AR", 0, 5, 1
        )
        sd = columns[2].number_input(
            "sd: seasonal differences", 0, 2, 0
        )
        sq = columns[3].number_input(
            "sq: seasonal MA", 0, 5, 0
        )

    # Empty selection uses reservoir history only; selected properties become
    # external regressors aligned with the weekly reservoir observations.
    weather_properties = st.multiselect(
        "Additional weather inputs",
        options=["temperature_2m", "precipitation"],
        default=[],
        format_func=lambda name: {
            "temperature_2m": "Temperature",
            "precipitation": "Precipitation",
        }[name],
    )

    n_locations = st.number_input(
        "Weather sampling locations",
        min_value=10,
        max_value=1000,
        value=50,
        step=10,
    )

    st.caption(
        "Weather inputs require data covering the training history. "
        "Long histories and more locations take longer to download. "
        "Future weather is held at the final training week's values."
    )

    submitted = st.form_submit_button("Generate forecast")


# Run the expensive preparation and forecasting only after the form is submitted.
# Results are not persisted by this page across later Streamlit reruns.
if not submitted:
    st.stop()


# Restrict the training data before fitting or downloading weather.
start, end = map(pd.Timestamp, dates)

training_data = region.loc[
    region["date"].between(start, end)
].copy()

if len(training_data) < history:
    st.error(
        f"The selected period contains {len(training_data)} observations, "
        f"but {history} were requested. Reduce the history or widen the dates."
    )
    st.stop()


try:
    # Validate the actual training history before making weather requests.
    training_series = (
        training_data
        .set_index("date")["fill_level"]
        .asfreq("W-SUN")
        .tail(int(history))
    )

    if training_series.isna().any():
        raise ValueError(
            "The selected training history contains missing weeks "
            "or missing filling values."
        )

    # Mirror the helper's lag-history check before requesting weather data.
    # Seasonal orders require observations spanning their seasonal lags.
    required_history = max(
        int(p),
        int(q),
        int(m) * int(sp),
        int(m) * int(sq),
        int(d) + int(m) * int(sd),
        1,
    ) + 2

    if len(training_series) < required_history:
        raise ValueError(
            f"These model settings need at least {required_history} "
            "training weeks."
        )

    weekly_sources = {}
    selected_sources = ()

    # Load regional weather only if additional inputs were selected.
    if weather_properties:
        if area_type == "EL":
            region_id = f"NO {area_number}"

        elif area_type == "VASS":
            region_id = {
                1: "East",
                2: "West",
                3: "North",
            }[area_number]

        else:
            st.info(
                "Weather inputs currently support EL and VASS. "
                "Deselect weather inputs to forecast the national aggregate."
            )
            st.stop()

        # Include the full Monday–Sunday week for the first observation.
        weather_start = (
            training_series.index[0] - pd.Timedelta(days=6)
        )
        weather_end = training_series.index[-1]

        with st.spinner(
            f"Loading weather for {n_locations} locations in {region_id}..."
        ):
            weekly_weather = load_weekly_weather(
                region_id,
                weather_start.date().isoformat(),
                weather_end.date().isoformat(),
                int(n_locations),
            )

        # Pass only the requested columns; the helper aligns them by Sunday date.
        weekly_sources["weather"] = weekly_weather[
            weather_properties
        ]
        selected_sources = ("weather",)

    # Train a fresh River model and forecast without seeing future filling.
    with st.spinner("Training the model and generating the forecast..."):
        prediction, details = forecast_reservoir(
            training_data,
            area_type=area_type,
            area_number=area_number,
            # The helper keeps only the final requested weeks within training_data.
            history_weeks=int(history),
            horizon=int(horizon),
            p=int(p),
            d=int(d),
            q=int(q),
            m=int(m),
            sp=int(sp),
            sd=int(sd),
            sq=int(sq),
            data_sources=selected_sources,
            weekly_sources=weekly_sources,
        )

# Turn validation, download and model failures into readable page feedback.
except Exception as exc:
    st.error(f"Forecast could not be generated: {exc}")
    st.stop()


# Convert fractions to percentages only for display; model inputs stay unchanged.
# Show up to one year of the history actually used for training.
observed = training_series.tail(52) * 100
predicted = prediction["predicted_fill"] * 100

# Connect the forecast line to the final observed filling level.
forecast_dates = [observed.index[-1]] + predicted.index.tolist()
forecast_values = [observed.iloc[-1]] + predicted.tolist()

fig = go.Figure([
    go.Scatter(
        x=observed.index,
        y=observed.values,
        name="Observed",
        line=dict(color="#658AA6", width=2),
    ),
    go.Scatter(
        x=forecast_dates,
        y=forecast_values,
        name="Forecast",
        mode="lines+markers",
        line=dict(
            color="#52796F",
            width=3,
            dash="dash",
        ),
    ),
])


# Reveal the forecast progressively while keeping observations fixed.
fig.frames = [
    go.Frame(
        name=str(step),
        data=[
            go.Scatter(
                x=forecast_dates[:step + 1],
                y=forecast_values[:step + 1],
            )
        ],
        # Update only the second trace (forecast); leave observed data fixed.
        traces=[1],
    )
    for step in range(len(forecast_dates))
]

fig.update_layout(
    title=f"Reservoir filling forecast — {area_type} {area_number}",
    template="plotly_white",
    paper_bgcolor="#FFFFFF",
    plot_bgcolor="#FFFFFF",
    font=dict(color="#243C48"),
    xaxis_title="Date",
    yaxis_title="Filling (%)",
    hovermode="x unified",
    # Fixed axes prevent the chart from rescaling during each animation frame.
    xaxis=dict(
        range=[observed.index[0], predicted.index[-1]],
        autorange=False,
    ),
    yaxis=dict(
        range=[
            min(0, min(forecast_values) - 5),
            max(100, max(forecast_values) + 5),
        ],
        autorange=False,
    ),
    updatemenus=[
        dict(
            type="buttons",
            direction="left",
            x=0,
            y=1.18,
            buttons=[
                dict(
                    label="Play forecast",
                    method="animate",
                    args=[
                        [frame.name for frame in fig.frames],
                        {
                            "mode": "immediate",
                            "frame": {
                                "duration": 250,
                                "redraw": False,
                            },
                            "transition": {"duration": 0},
                        },
                    ],
                ),
                dict(
                    label="Pause",
                    method="animate",
                    args=[
                        [None],
                        {
                            "mode": "immediate",
                            "frame": {
                                "duration": 0,
                                "redraw": False,
                            },
                        },
                    ],
                ),
            ],
        )
    ],
    margin=dict(t=110),
)

st.plotly_chart(fig, use_container_width=True)


# Summarise the fitted training period and forecast.
left, middle, right = st.columns(3)

left.metric("Training observations", details["training_weeks"])
middle.metric("Forecast horizon", f"{horizon} weeks")
right.metric("Final forecast", f"{predicted.iloc[-1]:.1f}%")

st.caption(
    f"Training: {details['training_start']:%d %b %Y} to "
    f"{details['training_end']:%d %b %Y}. "
    "Notebook accuracy measurements apply to the tested NO3 periods."
)

if weather_properties:
    names = {
        "temperature_2m": "Temperature",
        "precipitation": "Precipitation",
    }

    st.write(
        "Additional inputs: "
        + ", ".join(names[name] for name in weather_properties)
        + f" · {n_locations} sampled locations."
    )

    st.info(
        "Future weather is held at the final training week's values. "
        "This is a scenario assumption, not a weather forecast."
    )

else:
    st.caption("Inputs: reservoir history only.")

# This is a forecast review flag, not a rejection of source observations.
# NVE can report filling above 100%; predictions are preserved for inspection.
if details["outside_0_1"]:
    st.warning(
        "This model produced filling estimates outside 0–100%. "
        "They are displayed unchanged; try different settings."
    )


# Provide a readable table and downloadable forecast.
table = predicted.rename("Predicted filling (%)").to_frame()

st.dataframe(table.round(2), use_container_width=True)

# Export the same percentage units shown in the table, including forecast dates.
st.download_button(
    "Download forecast CSV",
    data=table.to_csv().encode("utf-8"),
    file_name=f"forecast_{area_type}_{area_number}.csv",
    mime="text/csv",
)