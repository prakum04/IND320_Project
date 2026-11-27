from pathlib import Path

import pandas as pd
import streamlit as st

# Reuse the downloader and analysis helpers rather than duplicating their
# calculations in the Streamlit page. Plotting helpers return Plotly figures.
from weather_functions import (
    download_weather,
    plot_weather_spc,
    plot_weather_lof,
)

st.title("Weather Analysis")

# Follow the sidebar area type. The area number and dates on this page
# are local controls rather than the shared map/forecast selections.
area_type = st.session_state.get("reservoir_area_type", "EL")

area_numbers = {"EL": [1, 2, 3, 4, 5], "NO": [0], "VASS": [1, 2, 3]}
numbers = area_numbers[area_type]
area_number = st.selectbox(
    f"Area number ({area_type})",
    numbers,
    index=numbers.index(3) if area_type == "EL" else 0,
)

# Translate the selected area into the weather downloader's region identifier.
if area_type == "EL":
    region_id = f"NO {area_number}"
elif area_type == "VASS":
    region_id = {1: "East", 2: "West", 3: "North"}[area_number]
else:
    st.info("Nationwide weather data is unavailable. Select EL or VASS.")
    st.stop()

# Start with the historical year used in the notebook's weather analysis.
dates = st.date_input(
    "Weather date range",
    value=(pd.Timestamp("2024-01-01").date(), pd.Timestamp("2024-12-31").date()),
)

if len(dates) != 2:
    st.info("Select both a start date and an end date.")
    st.stop()

start_date, end_date = (day.isoformat() for day in dates)

# Resolve the prepared dataset relative to this file, independent of the
# directory from which the app was launched.
csv_path = Path(__file__).resolve().parents[1] / "data" / "no3_weather_hourly_2024.csv"

# Use the saved spatial averages only for their exact region and date range.
# Other selections require downloading their own observations.
use_saved_no3 = (
    region_id == "NO 3"
    and start_date == "2024-01-01"
    and end_date == "2024-12-31"
    and csv_path.is_file()
)

if use_saved_no3:
    # The CSV already contains hourly averages across the sampled locations.
    # Restore its UTC time index for the analysis helpers.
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

    # Remember a separate prepared result for each region, interval and sample
    # size in this user's session. Changing analysis controls can reuse it.
    selection = (region_id, start_date, end_date, n_locations)
    downloaded = st.session_state.setdefault("downloaded_weather", {})

    if selection not in downloaded:
        # Avoid starting an expensive new download on every page rerun.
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

                # Check the received spatial sample before preparing averages.
                actual_locations = raw["location_id"].nunique()
                if actual_locations != n_locations:
                    raise ValueError(
                        f"Requested {n_locations} locations, "
                        f"but received {actual_locations}."
                    )

                # Average across locations separately for each hour.
                # Precipitation remains an hourly regional mean, not a total
                # across locations. Analysis uses these hourly values.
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

# Dictionary order places temperature first, making it the default in both tabs.
property_labels = {
    "temperature_2m": "Temperature",
    "precipitation": "Precipitation",
}

spc_tab, lof_tab = st.tabs(["Outlier / SPC", "Anomaly / LOF"])

with spc_tab:
    # Distinct widget keys let the two tabs choose properties independently.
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
        # Keep the DCT cut-off within the available signal length.
        # The helper uses it when separating smooth variation from residuals.
        max_cutoff = len(weather_hourly) - 1

        cutoff = st.number_input(
            "DCT cut-off",
            min_value=1,
            max_value=max_cutoff,
            value=min(30, max_cutoff),
        )

        # This multiplier controls the distance of the estimated SPC limits.
        n_std = st.number_input(
            "Standard deviation multiplier",
            min_value=0.1,
            value=3.0,
        )

        try:
            # Return the interactive figure, flagged rows and summary together
            # so the chart and tables describe the same analysis settings.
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

    # Express the detection threshold as a percentage in the UI and convert
    # it to the fraction expected by the helper when calling the model.
    percentage = st.number_input(
        "Requested anomaly percentage",
        min_value=0.1,
        max_value=50.0,
        value=1.0,
    )

    # LOF compares each property's value with neighbours in value space;
    # these are not necessarily observations from neighbouring hours.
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

        # State the model's feature limitations to avoid interpreting this as
        # a detector of unusual timing or seasonal behaviour.
        st.caption(
            "LOF compares weather values with nearby values in the "
            "selected property's distribution. It does not use time "
            "or season as features. The requested percentage sets "
            "the detection threshold; tied scores can affect the "
            "actual percentage flagged."
        )

        # Rank the flagged observations by the helper's anomaly score.
        with st.expander("Show anomalies ranked by LOF score"):
            st.dataframe(
                anomalies.sort_values("lof_score", ascending=False)
            )

    except ValueError as exc:
        st.error(str(exc))
