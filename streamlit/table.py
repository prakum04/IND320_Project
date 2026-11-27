import streamlit as st
import pandas as pd
import requests

API_URL = "https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk/HentOffentligData"


# Cache the downloaded table for one hour to avoid repeating the API request
# when Streamlit reruns after a date or measurement selection changes.
@st.cache_data(ttl=3600)
def load_data():
    # Limit request waiting time and raise an exception for HTTP failures.
    response = requests.get(API_URL, timeout=60)
    response.raise_for_status()

    # Convert the JSON records to a table and use readable English names.
    df = pd.DataFrame(response.json()).rename(columns={
        "dato_Id": "date",
        "omrType": "area_type",
        "omrnr": "area_number",
        "iso_aar": "year",
        "iso_uke": "week",
        "fyllingsgrad": "fill_level",
        "kapasitet_TWh": "capacity_TWh",
        "fylling_TWh": "stored_energy_TWh",
        "fyllingsgrad_forrige_uke": "fill_level_previous_week",
        "endring_fyllingsgrad": "change_in_fill_level",
        "neste_Publiseringsdato": "next_publication_date"
    })

    # Unparseable dates become NaT and are removed before sorting.
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    return df.dropna(subset=["date"]).sort_values("date")


st.title("Reservoir Data — NVE API")

# Show request failures as readable feedback instead of continuing without data.
try:
    df = load_data()
except requests.RequestException as e:
    st.error(f"Could not download NVE data: {e}")
    st.stop()

if df.empty:
    st.warning("No reservoir data available.")
    st.stop()

# This page's local date slider filters the downloaded table; it does not
# change the shared map or forecast dates. Default to the latest available year.
min_date = df["date"].min().date()
max_date = df["date"].max().date()
default_start = max(min_date, max_date - pd.Timedelta(days=365))

start_date, end_date = st.slider(
    "Select date interval",
    min_value=min_date,
    max_value=max_date,
    value=(default_start, max_date),
    format="YYYY-MM-DD"
)

df = df[df["date"].dt.date.between(start_date, end_date)]

# Follow the global sidebar area type. This key must be initialised by app.py.
area = st.session_state["reservoir_area_type"]

df = df[df["area_type"].astype(str).str.upper() == area].copy()

measurements = [
    "fill_level",
    "capacity_TWh",
    "stored_energy_TWh",
    "fill_level_previous_week",
    "change_in_fill_level"
]

measurement = st.selectbox("Select measurement", measurements)

if df.empty:
    st.warning("No data available for this selection.")
    st.stop()

# Build one table row per region. Each list supplies the ordered values
# for a compact line chart (sparkline) inside a Streamlit dataframe cell.
rows = []

for number, group in df.groupby("area_number"):
    group = group.sort_values("date")
    values = pd.to_numeric(group[measurement], errors="coerce")

    # Convert filling fractions to percentages and their changes to percentage
    # points. Capacity and stored energy retain their original TWh units.
    if measurement in [
        "fill_level",
        "fill_level_previous_week",
        "change_in_fill_level"
    ]:
        values = values * 100

    # Only values are passed to the mini chart; dates are available below
    # in the source table rather than encoded as the mini chart's x-axis.
    rows.append({
        "Area number": number,
        "Development": values.tolist()
    })

# Configure the list-valued column to render as mini charts instead of text.
st.dataframe(
    pd.DataFrame(rows),
    column_config={
        "Development": st.column_config.LineChartColumn(
            "Development over selected period"
        )
    },
    hide_index=True,
    use_container_width=True
)

# The source table retains original units; conversions above affect only
# the values prepared for the mini charts.
with st.expander("View source data"):
    st.dataframe(df, hide_index=True, use_container_width=True)
