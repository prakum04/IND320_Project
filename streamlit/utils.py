import pandas as pd
import requests
import streamlit as st


# Share one prepared NVE table across pages for an hour. Pages provide their
# own loading spinners, so the cache decorator's automatic spinner is disabled.
@st.cache_data(ttl=3600, show_spinner=False)
def load_reservoir_data():
    """Download and prepare NVE reservoir data, cached for one hour."""
    url = (
        "https://biapi.nve.no/magasinstatistikk/api/"
        "Magasinstatistikk/HentOffentligData"
    )

    # Bound the request wait and raise HTTP failures for the caller to handle.
    response = requests.get(url, timeout=60)
    response.raise_for_status()

    data = pd.DataFrame(response.json())

    # Check the expected columns before processing the response.
    required = {"dato_Id", "omrType", "omrnr", "fyllingsgrad"}
    if not required.issubset(data.columns):
        raise ValueError("NVE returned data without the expected columns.")

    # Standardise the main field names while retaining other source columns.
    data = data.rename(columns={
        "dato_Id": "date",
        "omrType": "area_type",
        "omrnr": "area_number",
        "fyllingsgrad": "fill_level",
        "kapasitet_TWh": "capacity_TWh",
        "fylling_TWh": "stored_energy_TWh",
    })

    # Keep NVE's date labels without assigning an hourly timezone.
    # Filling stays in source fraction units; plotting pages convert to percent.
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


# Historical weather is expensive to download, so reuse each argument-specific
# result for a day. Limit cache entries because regional hourly tables are large.
@st.cache_data(ttl=86400, max_entries=10, show_spinner=False)
def load_weekly_weather(region_id, start_date, end_date, n_locations):
    """Download weather and aggregate complete Monday–Sunday UTC weeks."""
    # Import on demand when a weather feature is used.
    from weather_functions import download_weather

    raw = download_weather(
        region_id,
        start_date,
        end_date,
        max_locations=n_locations,
    )

    # The downloader supplies UTC observations; keep UTC during aggregation.
    raw["time"] = pd.to_datetime(raw["time"], utc=True)
    properties = ["temperature_2m", "precipitation"]

    # Require the requested spatial sample and a value for both properties.
    if raw["location_id"].nunique() != n_locations:
        raise ValueError("The download contains an unexpected location count.")

    if raw[properties].isna().any().any():
        raise ValueError("Weather observations contain missing values.")

    # Each location should contribute at most one record per hour.
    if raw.duplicated(["time", "location_id"]).any():
        raise ValueError("Duplicate weather observations were found.")

    # Require the same number of locations at every represented hour so
    # regional averages do not change their spatial sample unexpectedly.
    counts = raw.groupby("time")["location_id"].nunique()
    if not counts.eq(n_locations).all():
        raise ValueError("Some hours are missing observations for locations.")

    # Average across locations first, then aggregate across time.
    # This estimates regional mean precipitation, not a sum across locations.
    hourly = raw.groupby("time")[properties].mean().sort_index()

    # W-SUN groups Monday through Sunday and labels the result by Sunday.
    # Temperature is a weekly mean; precipitation is a weekly total in mm.
    weekly = hourly.resample("W-SUN").agg({
        "temperature_2m": "mean",
        "precipitation": "sum",
    })

    # Retain only complete weeks containing 168 hourly observations.
    # UTC avoids daylight-saving weeks of 167 or 169 local-clock hours.
    # Partial boundary weeks and weeks with absent hours are excluded.
    complete = hourly.resample("W-SUN").size().eq(168)
    weekly = weekly.loc[complete]

    # Remove timezone information only after aggregation. These are weekly
    # date labels for joining to NVE, rather than hourly measurement instants.
    weekly.index = weekly.index.tz_localize(None)

    return weekly


# Cache period summaries separately from weekly training tables. Function
# arguments distinguish region, dates and requested location count.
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

    # Validate the spatial sample before calculating the region summary.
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

    # Include all hours of both requested dates. The exclusive upper endpoint
    # is midnight following end_date, avoiding an extra next-day observation.
    expected = pd.date_range(
        start=pd.Timestamp(start_date, tz="UTC"),
        end=pd.Timestamp(end_date, tz="UTC") + pd.Timedelta(days=1),
        freq="h",
        inclusive="left",
    )

    # Unlike the weekly helper, require coverage of the entire requested period.
    if not hourly.index.equals(expected):
        raise ValueError("The requested period has missing weather hours.")

    # Return small numeric summaries for the map's colour scale and tooltips.
    return {
        "temperature_2m": float(hourly["temperature_2m"].mean()),
        "precipitation": float(hourly["precipitation"].sum()),
    }


# Reuse currency requests for the same dates for one hour.
@st.cache_data(ttl=3600, show_spinner=False)
def download_exchange_rates(start_date, end_date):
    """Download EUR and USD rates against NOK, cached for one hour."""
    from io import StringIO

    if pd.Timestamp(start_date) > pd.Timestamp(end_date):
        raise ValueError("Start date must be before the end date.")

    # Request business-frequency EUR and USD spot rates quoted in NOK.
    url = "https://data.norges-bank.no/api/data/EXR/B.EUR+USD.NOK.SP"

    # Let requests encode the date and format parameters instead of manually
    # inserting them into a URL. The caller handles any raised exceptions.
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
    # Return the expected columns so callers can handle an empty result.
    if response.status_code == 204 or not response.text.strip():
        return pd.DataFrame(
            columns=["TIME_PERIOD", "BASE_CUR", "OBS_VALUE"]
        )

    response.raise_for_status()

    # Parse downloaded text in memory. This CSV uses semicolons as separators.
    data_bank = pd.read_csv(StringIO(response.text), sep=";")

    # Keep the observation date, foreign currency code and rate value.
    required = ["TIME_PERIOD", "BASE_CUR", "OBS_VALUE"]
    if not set(required).issubset(data_bank.columns):
        raise ValueError("Norges Bank returned unexpected columns.")

    data_bank = data_bank[required].copy()

    # Dates are daily labels; no hourly timezone conversion is applied.
    # OBS_VALUE represents NOK needed for one EUR or one USD.
    data_bank["TIME_PERIOD"] = pd.to_datetime(
        data_bank["TIME_PERIOD"], errors="raise"
    )
    data_bank["OBS_VALUE"] = pd.to_numeric(
        data_bank["OBS_VALUE"], errors="raise"
    )

    if data_bank[required].isna().any().any():
        raise ValueError("Exchange rate observations contain missing values.")

    # Preserve reported business-day observations without filling missing dates.
    return data_bank.sort_values(
        ["BASE_CUR", "TIME_PERIOD"]
    ).reset_index(drop=True)
