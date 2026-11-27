import json
from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from branca.colormap import LinearColormap
from shapely.geometry import Point, shape
from streamlit_folium import st_folium

# The helper downloads and caches regional weather summaries.
from utils import load_map_weather

st.title("Regional Map")
st.write(
    "Explore regions and weather. Click inside a region to select it "
    "for the forecast page."
)


# Boundary files are local and change infrequently, so cache their parsed JSON.
@st.cache_data
def load_boundaries(area_type):
    """Load boundaries exported from the notebook."""
    filenames = {
        "EL": "electricity_areas.geojson",
        "VASS": "precipitation_areas.geojson",
        "NO": "national_area.geojson",
    }

    # Resolve paths relative to this file, independent of the launch directory.
    path = (
        Path(__file__).resolve().parents[1]
        / "data"
        / filenames[area_type]
    )
    return json.loads(path.read_text(encoding="utf-8"))


def save_map_dates():
    """Share the map's date range with the forecast page."""
    st.session_state["analysis_date_range"] = (
        st.session_state["_map_dates"]
    )


# Read the global sidebar selection and choose its matching polygon layer.
area_type = st.session_state.get("reservoir_area_type", "EL")
boundaries = load_boundaries(area_type)
features = boundaries["features"]

valid_numbers = [
    int(feature["properties"]["area_number"])
    for feature in features
]

# Reset an incompatible saved region when the area type changes.
if st.session_state.get("reservoir_area_number") not in valid_numbers:
    st.session_state["reservoir_area_number"] = (
        3 if area_type == "EL" else valid_numbers[0]
    )

selected_number = st.session_state["reservoir_area_number"]

# Use a separate widget key while keeping a shared date range.
# The callback copies edits into the persistent key used by other pages.
if "analysis_date_range" not in st.session_state:
    st.session_state["analysis_date_range"] = (
        pd.Timestamp("2024-01-01").date(),
        pd.Timestamp("2024-12-31").date(),
    )

st.session_state["_map_dates"] = st.session_state["analysis_date_range"]

dates = st.date_input(
    "Analysis date range",
    key="_map_dates",
    on_change=save_map_dates,
)

st.caption(
    "These dates are shared with the forecast training date range."
)

# Wait until the user has selected both endpoints before requesting weather.
if len(dates) != 2:
    st.info("Select both a start date and an end date.")
    st.stop()

start_date, end_date = (day.isoformat() for day in dates)

region_label = {
    "EL": "Price area",
    "VASS": "Water area",
    "NO": "National area",
}[area_type]

options = [region_label]

# Nationwide weather sampling is not available in the existing dataset.
if area_type != "NO":
    options += ["Average temperature", "Total precipitation"]

# A separate key per area type accommodates the different available options.
colour_by = st.selectbox(
    "Colour regions by",
    options,
    key=f"map_colour_{area_type}",
)

weather_mode = colour_by != region_label
weather_values = {}
weather_errors = {}

if weather_mode:
    n_locations = st.number_input(
        "Weather sampling locations per region",
        min_value=10,
        max_value=1000,
        value=50,
        step=10,
    )

    st.caption(
        f"Weather will be loaded for {len(features)} regions, "
        f"using {n_locations} locations in each region. "
        "Longer periods take more time."
    )

    # Identify the download settings so stale summaries are not displayed.
    # The weather property is omitted because each summary contains both.
    selection = (
        area_type,
        start_date,
        end_date,
        n_locations,
    )

    # Keep completed summaries when clicking or changing weather properties.
    # Downloading starts only when the user presses this button.
    if st.button("Load weather colours"):
        loaded = {}
        errors = {}
        progress = st.progress(0.0)

        for index, feature in enumerate(features):
            properties = feature["properties"]
            number = int(properties["area_number"])
            name = properties["area_name"]

            # Convert boundary labels into the weather loader's identifiers.
            region_id = (
                f"NO {number}" if area_type == "EL" else name
            )

            # A failed region does not prevent other regions from loading.
            try:
                with st.spinner(f"Loading weather for {name}..."):
                    loaded[number] = load_map_weather(
                        region_id,
                        start_date,
                        end_date,
                        n_locations,
                    )
            except Exception as exc:
                errors[number] = f"{name}: {exc}"

            # Report completed regions, including any that returned an error.
            progress.progress((index + 1) / len(features))

        progress.empty()

        st.session_state["map_weather_result"] = {
            "selection": selection,
            "values": loaded,
            "errors": errors,
        }

    saved = st.session_state.get("map_weather_result", {})

    if saved.get("selection") == selection:
        weather_values = saved["values"]
        weather_errors = saved["errors"]
    else:
        st.info("Press 'Load weather colours' for this selection.")

    for message in weather_errors.values():
        st.warning(message)

    if weather_values:
        st.caption(
            f"{start_date} to {end_date} · UTC · "
            f"{n_locations} sampled locations per region"
        )


# Distinct colours distinguish neighbouring regions in categorical mode.
palette = [
    "#4477AA",  # Blue
    "#228833",  # Green
    "#CCBB44",  # Mustard
    "#AA3377",  # Purple
    "#EE6677",  # Coral
]
# Sorting region numbers makes colour assignment independent of feature order.
region_colours = {
    number: palette[index % len(palette)]
    for index, number in enumerate(sorted(valid_numbers))
}

# Numeric weather colouring uses a continuous scale, unlike region identity.
# These variables affect the displayed map only when weather_mode is active.
property_name = (
    "temperature_2m"
    if colour_by == "Average temperature"
    else "precipitation"
)

unit = "°C" if property_name == "temperature_2m" else "mm"
colour_scale = None

if weather_mode and weather_values:
    values = [
        summary[property_name]
        for summary in weather_values.values()
    ]

    # Each loaded selection uses its own observed minimum and maximum.
    lower, upper = min(values), max(values)

    # A colour scale needs a non-zero range.
    if lower == upper:
        lower -= 0.5
        upper += 0.5

    colours = (
        ["#A9CCE3", "#F6E8C3", "#C96D59"]
        if property_name == "temperature_2m"
        else ["#EAF2F8", "#89B5C4", "#356859"]
    )

    colour_scale = LinearColormap(
        colors=colours,
        vmin=lower,
        vmax=upper,
        caption=f"{colour_by} ({unit})",
    )

# Add readable values to tooltips without changing polygon geometry.
for feature in features:
    properties = feature["properties"]
    number = int(properties["area_number"])

    if weather_mode:
        summary = weather_values.get(number)
        properties["display_value"] = (
            f"{summary[property_name]:.2f} {unit}"
            if summary is not None
            else "No weather data loaded"
        )
    else:
        properties["display_value"] = properties["area_name"]


def region_style(feature):
    """Colour the region while retaining its selection outline."""
    number = int(feature["properties"]["area_number"])
    selected = number == selected_number

    if weather_mode:
        summary = weather_values.get(number)
        # Grey marks unavailable data instead of suggesting a numeric value.
        fill_colour = (
            colour_scale(summary[property_name])
            if summary is not None and colour_scale is not None
            else "#BDBDBD"
        )
    else:
        fill_colour = region_colours[number]

    # Transparent fills retain basemap detail; a thicker, darker border
    # highlights the selected region in both colouring modes.
    return {
        "fillColor": fill_colour,
        "fillOpacity": 0.55,
        "color": "#243C48" if selected else "#52796F",
        "weight": 5 if selected else 2,
    }


region_map = folium.Map(
    location=[65, 13],
    zoom_start=4,
    tiles="OpenStreetMap",
)

# Render the notebook's longitude/latitude GeoJSON as an interactive overlay.
layer = folium.GeoJson(
    boundaries,
    name="Regions",
    style_function=region_style,
    tooltip=folium.GeoJsonTooltip(
        fields=["area_name", "area_number", "display_value"],
        aliases=["Region:", "Area number:", f"{colour_by}:"],
    ),
).add_to(region_map)

# Fit the viewport to the current area's boundaries rather than fixed bounds.
region_map.fit_bounds(layer.get_bounds())

if colour_scale is not None:
    colour_scale.add_to(region_map)

# Request click coordinates from the embedded Folium component.
map_data = st_folium(
    region_map,
    height=550,
    use_container_width=True,
    key=f"regional_map_{area_type}",
    returned_objects=["last_clicked"],
)

clicked = map_data.get("last_clicked")

if clicked:
    click_signature = (
        area_type,
        clicked["lat"],
        clicked["lng"],
    )

    # Folium may return the same last click on later reruns. Handle it once
    # to avoid repeatedly overwriting a selection made on another page.
    if st.session_state.get("last_processed_map_click") != click_signature:
        st.session_state["last_processed_map_click"] = click_signature

        # Shapely uses x/y (longitude/latitude), unlike Folium's lat/lng fields.
        point = Point(clicked["lng"], clicked["lat"])

        for feature in features:
            # covers includes polygon boundaries as well as their interiors.
            # If a shared border matches two areas, the first match is selected.
            if shape(feature["geometry"]).covers(point):
                clicked_number = int(
                    feature["properties"]["area_number"]
                )

                if clicked_number != selected_number:
                    st.session_state["reservoir_area_number"] = clicked_number
                    # Rebuild the map immediately with the updated outline.
                    st.rerun()

                break

# Identify the selected polygon for the confirmation shown below the map.
selected_feature = next(
    feature
    for feature in features
    if int(feature["properties"]["area_number"]) == selected_number
)

st.success(
    f"Selected region: "
    f"{selected_feature['properties']['area_name']} "
    f"({area_type} {selected_number})"
)

if weather_mode:
    st.caption(
        "Grey regions have no loaded weather data. "
        "Temperature is the period average. Precipitation is the "
        "period total after averaging hourly values across locations."
    )
else:
    # This string is retained from the earlier legend implementation;
    # no legend is rendered because it is not passed to a display function.
    legend = " · ".join(
        f"{feature['properties']['area_name']}: "
        f"{region_colours[int(feature['properties']['area_number'])]}"
        for feature in features
    )

# The forecast page reads the region and dates from shared session state.
st.page_link(
    "forecast.py",
    label="Open forecast for the selected region",
)
