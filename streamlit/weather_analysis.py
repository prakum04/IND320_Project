from pathlib import Path

import pandas as pd
import streamlit as st

from weather_functions import (
    download_weather,
    plot_weather_spc,
    plot_weather_lof,
)

st.title("Weather Analysis")


area_type = st.session_state.get("reservoir_area_type", "EL")

area_numbers = {"EL": [1, 2, 3, 4, 5], "NO": [0], "VASS": [1, 2, 3]}
numbers = area_numbers[area_type]
area_number = st.selectbox(
    f"Area number ({area_type})",
    numbers,
    index=numbers.index(3) if area_type == "EL" else 0,
)

# Match the saved weather dataset to the selected area.
if area_type == "EL":
    region_id = f"NO {area_number}"
elif area_type == "VASS":
    region_id = {1: "East", 2: "West", 3: "North"}[area_number]
else:
    st.info("Nationwide weather data is unavailable. Select EL or VASS.")
    st.stop()


dates = st.date_input(
    "Weather date range",
    value=(pd.Timestamp("2024-01-01").date(), pd.Timestamp("2024-12-31").date()),
)

if len(dates) != 2:
    st.info("Select both a start date and an end date.")
    st.stop()

start_date, end_date = (day.isoformat() for day in dates)

csv_path = Path(__file__).resolve().parents[1] / "data" / "no3_weather_hourly_2024.csv"

use_saved_no3 = (
    region_id == "NO 3"
    and start_date == "2024-01-01"
    and end_date == "2024-12-31"
    and csv_path.is_file()
)

if use_saved_no3:
    weather_hourly = pd.read_csv(csv_path)
    weather_hourly["time"] = pd.to_datetime(weather_hourly["time"], utc=True)
    weather_hourly = weather_hourly.set_index("time").sort_index()
    st.caption("NO3 · Hourly ERA5 averages across 1,000 locations · 2024")
else:
    # Choose how many locations contribute to the hourly averages.
    n_locations = st.number_input(
        "Number of weather locations",
        min_value=10,
        max_value=1000,
        value=50,
        step=10,
    )

    st.caption("More locations provide broader coverage and take longer to download.")

    # Remember a separate result for each region, interval, and location count.
    selection = (region_id, start_date, end_date, n_locations)
    downloaded = st.session_state.setdefault("downloaded_weather", {})

    if selection not in downloaded:
        if not st.button("Download weather data"):
            st.stop()

        try:
            with st.spinner(
                f"Loading weather for {n_locations} locations in {region_id}..."
            ):
                raw = download_weather(
                    region_id,
                    start_date,
                    end_date,
                    max_locations=n_locations,
                )
                raw["time"] = pd.to_datetime(raw["time"], utc=True)

                actual_locations = raw["location_id"].nunique()
                if actual_locations != n_locations:
                    raise ValueError(
                        f"Requested {n_locations} locations, "
                        f"but received {actual_locations}."
                    )

                # Average across locations separately for each hour.
                downloaded[selection] = (
                    raw.groupby("time")[["temperature_2m", "precipitation"]]
                    .mean()
                    .sort_index()
                )
        except Exception as exc:
            st.error(f"Weather download failed: {exc}")
            st.stop()

    weather_hourly = downloaded[selection]
    st.caption(
        f"{region_id} · {start_date} to {end_date} · "
        f"{n_locations} sampled locations"
    )





property_labels = {
    "temperature_2m": "Temperature",
    "precipitation": "Precipitation",
}

spc_tab, lof_tab = st.tabs(["Outlier / SPC", "Anomaly / LOF"])

with spc_tab:
    spc_property = st.selectbox(
        "Weather property",
        options=list(property_labels),
        index=0,
        format_func=lambda name: property_labels[name],
        key="spc_weather_property",
    )

    if len(weather_hourly) < 3:
        st.info("Select a period containing at least three observations.")
    else:
        max_cutoff = len(weather_hourly) - 1

        cutoff = st.number_input(
            "DCT cut-off",
            min_value=1,
            max_value=max_cutoff,
            value=min(30, max_cutoff),
        )

        n_std = st.number_input(
            "Standard deviation multiplier",
            min_value=0.1,
            value=3.0,
        )

        try:
            fig, outliers, summary = plot_weather_spc(
                weather_hourly,
                property_name=spc_property,
                cutoff=int(cutoff),
                n_std=n_std,
            )

            st.plotly_chart(
                fig,
                use_container_width=True,
                key="weather_spc_chart",
            )

            st.dataframe(
                pd.Series(summary, name="Value").to_frame()
            )

            st.caption(
                "Red points exceed the estimated SPC limits. "
                "They are unusual under this method, "
                "but are not necessarily measurement errors."
            )

            with st.expander("Show flagged observations"):
                st.dataframe(outliers)

        except ValueError as exc:
            st.error(str(exc))

with lof_tab:
    lof_property = st.selectbox(
        "Weather property",
        options=list(property_labels),
        index=0,
        format_func=lambda name: property_labels[name],
        key="lof_weather_property",
    )

    percentage = st.number_input(
        "Requested anomaly percentage",
        min_value=0.1,
        max_value=50.0,
        value=1.0,
    )

    n_neighbors = st.number_input(
        "Number of neighbours",
        min_value=2,
        max_value=100,
        value=20,
        step=1,
    )

    try:
        fig, anomalies, summary = plot_weather_lof(
            weather_hourly,
            property_name=lof_property,
            outlier_fraction=percentage / 100,
            n_neighbors=int(n_neighbors),
        )

        st.plotly_chart(
            fig,
            use_container_width=True,
            key="weather_lof_chart",
        )

        st.dataframe(
            pd.Series(summary, name="Value").to_frame()
        )

        st.caption(
            "LOF compares weather values with nearby values in the "
            "selected property's distribution. It does not use time "
            "or season as features. The requested percentage sets "
            "the detection threshold; tied scores can affect the "
            "actual percentage flagged."
        )

        with st.expander("Show anomalies ranked by LOF score"):
            st.dataframe(
                anomalies.sort_values("lof_score", ascending=False)
            )

    except ValueError as exc:
        st.error(str(exc))