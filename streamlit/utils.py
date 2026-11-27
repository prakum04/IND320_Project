import pandas as pd
import requests
import streamlit as st


@st.cache_data(ttl=3600, show_spinner=False)
def load_reservoir_data():
    """Download and prepare NVE reservoir data, cached for one hour."""
    url = (
        "https://biapi.nve.no/magasinstatistikk/api/"
        "Magasinstatistikk/HentOffentligData"
    )

    response = requests.get(url, timeout=60)
    response.raise_for_status()

    data = pd.DataFrame(response.json())

    # Check the expected columns before processing the response.
    required = {"dato_Id", "omrType", "omrnr", "fyllingsgrad"}
    if not required.issubset(data.columns):
        raise ValueError("NVE returned data without the expected columns.")

    data = data.rename(columns={
        "dato_Id": "date",
        "omrType": "area_type",
        "omrnr": "area_number",
        "fyllingsgrad": "fill_level",
        "kapasitet_TWh": "capacity_TWh",
        "fylling_TWh": "stored_energy_TWh",
    })

    data["date"] = pd.to_datetime(data["date"], errors="raise")
    data["area_number"] = pd.to_numeric(
        data["area_number"], errors="raise"
    )
    data["fill_level"] = pd.to_numeric(
        data["fill_level"], errors="raise"
    )

    if data.empty:
        raise ValueError("NVE returned no reservoir observations.")

    return data.sort_values(
        ["area_type", "area_number", "date"]
    ).reset_index(drop=True)


@st.cache_data(ttl=86400, max_entries=10, show_spinner=False)
def load_weekly_weather(region_id, start_date, end_date, n_locations):
    """Download weather and aggregate complete Monday–Sunday UTC weeks."""
    from weather_functions import download_weather

    raw = download_weather(
        region_id,
        start_date,
        end_date,
        max_locations=n_locations,
    )

    raw["time"] = pd.to_datetime(raw["time"], utc=True)
    properties = ["temperature_2m", "precipitation"]

    if raw["location_id"].nunique() != n_locations:
        raise ValueError("The download contains an unexpected location count.")

    if raw[properties].isna().any().any():
        raise ValueError("Weather observations contain missing values.")

    if raw.duplicated(["time", "location_id"]).any():
        raise ValueError("Duplicate weather observations were found.")

    counts = raw.groupby("time")["location_id"].nunique()
    if not counts.eq(n_locations).all():
        raise ValueError("Some hours are missing observations for locations.")

    # Average across locations first, then aggregate across time.
    hourly = raw.groupby("time")[properties].mean().sort_index()

    weekly = hourly.resample("W-SUN").agg({
        "temperature_2m": "mean",
        "precipitation": "sum",
    })

    # Retain only complete weeks containing 168 hourly observations.
    complete = hourly.resample("W-SUN").size().eq(168)
    weekly = weekly.loc[complete]
    weekly.index = weekly.index.tz_localize(None)

    return weekly



@st.cache_data(ttl=86400, max_entries=30, show_spinner=False)
def load_map_weather(region_id, start_date, end_date, n_locations):
    """Summarise complete hourly weather for one region and period."""
    from weather_functions import download_weather

    raw = download_weather(
        region_id,
        start_date,
        end_date,
        max_locations=n_locations,
    ).copy()

    raw["time"] = pd.to_datetime(raw["time"], utc=True)
    properties = ["temperature_2m", "precipitation"]

    if raw["location_id"].nunique() != n_locations:
        raise ValueError("Unexpected number of weather locations.")

    if raw.duplicated(["time", "location_id"]).any():
        raise ValueError("Duplicate weather observations.")

    if raw[properties].isna().any().any():
        raise ValueError(
            "Weather data contains missing values. "
            "Try an earlier end date."
        )

    counts = raw.groupby("time")["location_id"].nunique()
    if not counts.eq(n_locations).all():
        raise ValueError("Some hours are missing weather locations.")

    # Average across locations before aggregating over time.
    hourly = raw.groupby("time")[properties].mean().sort_index()

    expected = pd.date_range(
        start=pd.Timestamp(start_date, tz="UTC"),
        end=pd.Timestamp(end_date, tz="UTC") + pd.Timedelta(days=1),
        freq="h",
        inclusive="left",
    )

    if not hourly.index.equals(expected):
        raise ValueError("The requested period has missing weather hours.")

    return {
        "temperature_2m": float(hourly["temperature_2m"].mean()),
        "precipitation": float(hourly["precipitation"].sum()),
    }


@st.cache_data(ttl=3600, show_spinner=False)
def download_exchange_rates(start_date, end_date):
    """Download EUR and USD rates against NOK, cached for one hour."""
    from io import StringIO

    if pd.Timestamp(start_date) > pd.Timestamp(end_date):
        raise ValueError("Start date must be before the end date.")

    url = "https://data.norges-bank.no/api/data/EXR/B.EUR+USD.NOK.SP"

    response = requests.get(
        url,
        params={
            "startPeriod": start_date,
            "endPeriod": end_date,
            "format": "csv",
            "locale": "en",
        },
        timeout=60,
    )

    # No observations can occur for periods containing only non-business days.
    if response.status_code == 204 or not response.text.strip():
        return pd.DataFrame(
            columns=["TIME_PERIOD", "BASE_CUR", "OBS_VALUE"]
        )

    response.raise_for_status()

    data_bank = pd.read_csv(StringIO(response.text), sep=";")

    required = ["TIME_PERIOD", "BASE_CUR", "OBS_VALUE"]
    if not set(required).issubset(data_bank.columns):
        raise ValueError("Norges Bank returned unexpected columns.")

    data_bank = data_bank[required].copy()
    data_bank["TIME_PERIOD"] = pd.to_datetime(
        data_bank["TIME_PERIOD"], errors="raise"
    )
    data_bank["OBS_VALUE"] = pd.to_numeric(
        data_bank["OBS_VALUE"], errors="raise"
    )

    if data_bank[required].isna().any().any():
        raise ValueError("Exchange rate observations contain missing values.")

    return data_bank.sort_values(
        ["BASE_CUR", "TIME_PERIOD"]
    ).reset_index(drop=True)