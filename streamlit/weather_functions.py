import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from scipy.fft import dct, idct
from sklearn.neighbors import LocalOutlierFactor
import json
import time
from pathlib import Path

import requests




# Earlier Matplotlib helper retained for existing notebook calls.
# The Streamlit weather page uses plot_weather_spc below.
def plot_precipitation_spc(weather_hourly, cutoff=30, n_std=3):
    """Return the precipitation SPC plot, flagged hours, and summary."""
    series = weather_hourly["precipitation"].sort_index()
    values = series.to_numpy(dtype=float)

    if not 1 <= cutoff < len(values):
        raise ValueError("cutoff must be between 1 and the series length minus 1.")
    if n_std <= 0:
        raise ValueError("n_std must be positive.")

    # Remove the lowest-frequency DCT coefficients.
    coefficients = dct(values, type=1, norm="forward")
    coefficients[:cutoff] = 0
    variations = idct(coefficients, type=1, norm="forward")
    smooth_component = values - variations

    # Estimate the centre and spread from the supplied interval.
    # This is retrospective analysis, not a separate in-control training baseline.
    centre = stats.trim_mean(variations, proportiontocut=0.05)
    robust_sd = stats.median_abs_deviation(variations) * 1.4826
    half_width = n_std * robust_sd

    # Flag outliers and shift the limits onto the original precipitation scale.
    outlier_mask = np.abs(variations - centre) > half_width
    lower = smooth_component + centre - half_width
    upper = smooth_component + centre + half_width
    outliers = series.loc[outlier_mask].to_frame()

    fig, ax = plt.subplots(figsize=(12, 4))
    ax.plot(series.index, values, linewidth=0.7, label="Average precipitation")
    ax.plot(series.index, lower, "--", color="orange", label="Lower SPC limit")
    ax.plot(series.index, upper, "--", color="green", label="Upper SPC limit")
    ax.scatter(
        outliers.index, outliers["precipitation"],
        color="red", s=12, zorder=3, label="Outliers"
    )
    ax.set(
        title="Average hourly precipitation with robust SPC limits",
        xlabel="Date",
        ylabel="Precipitation (mm)"
    )
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()

    summary = {
        "Outlier hours": len(outliers),
        "Outlier percentage": round(100 * outlier_mask.mean(), 2),
        "Robust standard deviation": robust_sd,
    }
    return fig, outliers, summary


# Earlier Matplotlib helper retained for compatibility.
# The Streamlit weather page uses the selectable-property Plotly helper below.
def plot_temperature_lof(weather_hourly, outlier_fraction=0.01, n_neighbors=20):
    """Plot average temperature and highlight LOF anomalies."""
    series = weather_hourly["temperature_2m"].sort_index()
    values = series.to_numpy(dtype=float)

    # Validate the data and adjustable parameters.
    if len(values) < 3 or not np.isfinite(values).all():
        raise ValueError("Provide at least three finite temperature values.")

    if not 0 < outlier_fraction <= 0.5:
        raise ValueError("outlier_fraction must be between 0 and 0.5.")

    if not isinstance(n_neighbors, (int, np.integer)) or n_neighbors < 2:
        raise ValueError("n_neighbors must be an integer of at least 2.")

    # Scikit-learn expects rows of observations and columns of features.
    X = values.reshape(-1, 1)

    model = LocalOutlierFactor(
        n_neighbors=min(n_neighbors, len(values) - 1),
        contamination=outlier_fraction
    )

    # LOF returns -1 for anomalies and 1 for ordinary observations.
    labels = model.fit_predict(X)
    anomaly_mask = labels == -1

    results = pd.DataFrame({
        "temperature_2m": values,
        # Reverse the sign so larger scores indicate stronger anomalies.
        "lof_score": -model.negative_outlier_factor_,
        "is_anomaly": anomaly_mask
    }, index=series.index)

    anomalies = results.loc[anomaly_mask].copy()

    summary = {
        "observations": len(values),
        "anomaly_hours": int(anomaly_mask.sum()),
        "anomaly_percentage": float(anomaly_mask.mean() * 100),
        "requested_outlier_fraction": outlier_fraction,
        "n_neighbors": model.n_neighbors_
    }

    # Show anomalies on the original temperature time series.
    fig, ax = plt.subplots(figsize=(12, 4))
    ax.plot(
        series.index, values,
        linewidth=0.7, label="Average temperature"
    )
    ax.scatter(
        anomalies.index, anomalies["temperature_2m"],
        color="red", s=18, label="LOF anomalies", zorder=3
    )

    ax.set(
        title="Temperature — Local Outlier Factor",
        xlabel="Date",
        ylabel="Temperature (°C)"
    )
    ax.legend()
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()

    return fig, anomalies, summary



# Return hourly records for the stored sampling points in one region.
# Callers explicitly request 50 locations by default in the app; this helper
# retains its original default of two. None uses all stored coordinates.
def download_weather(region_id, start_date, end_date, max_locations=2):
    # Look up the sampled longitude–latitude pairs.
    

    coordinates_path = (
    Path(__file__).resolve().parents[1] / "data" / "weather_coordinates.json"
    )
    # The notebook generated these points inside the regional polygons and
    # exported them as longitude/latitude coordinates for API requests.
    coordinates_by_region = json.loads(coordinates_path.read_text(encoding="utf-8"))
    coordinates = coordinates_by_region[region_id]


    

    # Select a prefix of the stored sample, rather than resampling on each call.
    if max_locations is not None:
        coordinates = coordinates[:max_locations]

    url = "https://archive-api.open-meteo.com/v1/archive"
    tables = []

    # Persist individual downloads so interrupted multi-location requests can
    # resume. This relative cache folder depends on the launch directory.
    folder = Path("weather_downloads") / f"{region_id}_{start_date}_{end_date}"
    folder.mkdir(parents=True, exist_ok=True)

    for location_id, (longitude, latitude) in enumerate(coordinates):
        file_path = folder / f"location_{location_id}.csv"

        # Load an existing file and skip downloading this location.
        # Files are reused as stored; incomplete source files are not refreshed
        # automatically. Downstream helpers perform additional validation.
        if file_path.exists():
            weather_df = pd.read_csv(file_path)
            weather_df["time"] = pd.to_datetime(weather_df["time"], utc=True)
            tables.append(weather_df)
            print(f"Loaded saved location {location_id + 1}")
            continue

        # Request historical ERA5 reanalysis, not a future weather forecast.
        # UTC gives a uniform hourly calendar without daylight-saving shifts.
        params = {
            "longitude": longitude,
            "latitude": latitude,
            "start_date": start_date,
            "end_date": end_date,
            "hourly": "temperature_2m,precipitation",
            "models": "era5",
            "timezone": "UTC"
        }

        # Retry only HTTP 429 rate-limit responses, at most five attempts.
        # Waiting happens inside this call; print messages go to the terminal.
        for attempt in range(5):
            response = requests.get(url, params=params, timeout=120)

            # Other responses leave the retry loop.
            if response.status_code != 429:
                break

            # On the last attempt, raise the error instead of waiting again.
            if attempt == 4:
                response.raise_for_status()

            # Increase the wait after each rate-limit response.
            wait_seconds = 60 * (2 ** attempt)
            print(f"Rate limit reached. Waiting {wait_seconds} seconds.")
            time.sleep(wait_seconds)

        # Report HTTP errors and decode successful responses.
        response.raise_for_status()
        data = response.json()

        # Convert the response to a table.
        weather_df = pd.DataFrame(data["hourly"])
        weather_df["time"] = pd.to_datetime(weather_df["time"], utc=True)

        # Identify the region and requested location.
        weather_df["region"] = region_id
        weather_df["location_id"] = location_id
        weather_df["longitude"] = longitude
        weather_df["latitude"] = latitude

        # Save each completed download before moving to the next location.
        # Data retains one row per hour and location; callers aggregate it.
        weather_df.to_csv(file_path, index=False)
        tables.append(weather_df)
        print(f"Downloaded location {location_id + 1}/{len(coordinates)}")

    # Combine all location tables while preserving location_id and coordinates.
    return pd.concat(tables, ignore_index=True)


import numpy as np
import plotly.graph_objects as go
from scipy import stats
from scipy.fft import dct, idct
from sklearn.neighbors import LocalOutlierFactor


# Shared input checks for the interactive SPC and LOF analyses.
# Inputs should already be hourly regional averages with a UTC datetime index.
def _get_weather_series(weather_hourly, property_name):
    """Validate the selected property and return its series and axis label."""
    labels = {
        "temperature_2m": "Temperature (°C)",
        "precipitation": "Precipitation (mm)",
    }

    if property_name not in labels:
        raise ValueError("Select temperature or precipitation.")

    series = weather_hourly[property_name].sort_index().astype(float)

    if len(series) < 3:
        raise ValueError("At least three observations are required.")

    if not np.isfinite(series.to_numpy()).all():
        raise ValueError(
            "The selected weather data contains missing or infinite values."
        )

    return series, labels[property_name]


def plot_weather_spc(
    weather_hourly,
    property_name="temperature_2m",
    cutoff=30,
    n_std=3.0,
):
    """Create an interactive SPC plot for a selected weather property."""
    series, label = _get_weather_series(weather_hourly, property_name)
    values = series.to_numpy()

    if not 1 <= cutoff < len(values):
        raise ValueError("DCT cut-off must be smaller than the series length.")

    if n_std <= 0:
        raise ValueError("The standard deviation multiplier must be positive.")

    # Separate slow changes from faster variations using the DCT.
    # Zeroing the first coefficients removes the lowest-frequency components
    # from the reconstructed variations; subtracting them recovers the smooth part.
    coefficients = dct(values, type=1, norm="forward")
    coefficients[:cutoff] = 0
    variations = idct(coefficients, type=1, norm="forward")
    smooth_component = values - variations

    # Estimate centre and spread from the entire supplied interval.
    # Trim 5% from each tail for the centre; scale MAD by 1.4826 to obtain
    # a normal-consistent estimate of standard deviation. This remains
    # retrospective flagging rather than a calibrated online alarm system.
    centre = stats.trim_mean(variations, proportiontocut=0.05)
    robust_sd = float(
        stats.median_abs_deviation(variations) * 1.4826
    )

    if robust_sd <= np.finfo(float).eps:
        raise ValueError(
            "The robust spread is zero. SPC limits cannot be estimated "
            "reliably for this selection. Try a longer period."
        )

    # Shift residual limits back onto the original property scale so they
    # follow the smooth component over time.
    half_width = n_std * robust_sd
    lower = smooth_component + centre - half_width
    upper = smooth_component + centre + half_width

    outlier_mask = np.abs(variations - centre) > half_width

    outliers = series.loc[outlier_mask].to_frame()
    # Include the limits with each flagged value for inspection in the table.
    outliers["lower_limit"] = lower[outlier_mask]
    outliers["upper_limit"] = upper[outlier_mask]

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=series.index,
        y=values,
        mode="lines",
        name=label,
        line={"color": "#7AA6C2", "width": 1},
    ))

    fig.add_trace(go.Scatter(
        x=series.index,
        y=lower,
        mode="lines",
        name="Lower SPC limit",
        line={"color": "#D6A85F", "dash": "dash"},
    ))

    fig.add_trace(go.Scatter(
        x=series.index,
        y=upper,
        mode="lines",
        name="Upper SPC limit",
        line={"color": "#80AB98", "dash": "dash"},
    ))

    fig.add_trace(go.Scatter(
        x=outliers.index,
        y=outliers[property_name],
        mode="markers",
        name="Flagged observations",
        marker={"color": "#D97575", "size": 6},
    ))

    fig.update_layout(
        title=f"{label} — robust SPC limits",
        xaxis_title="Date (UTC)",
        yaxis_title=label,
        hovermode="x unified",
        height=450,
        legend={"orientation": "h", "y": -0.25},
        margin={"b": 110},
    )

    summary = {
        "Observations": len(series),
        "Outlier hours": int(outlier_mask.sum()),
        "Outlier percentage": round(100 * outlier_mask.mean(), 2),
        "Robust standard deviation": robust_sd,
    }

    return fig, outliers, summary


def plot_weather_lof(
    weather_hourly,
    property_name="temperature_2m",
    outlier_fraction=0.01,
    n_neighbors=20,
):
    """Create an interactive LOF plot using the selected property's values."""
    series, label = _get_weather_series(weather_hourly, property_name)
    values = series.to_numpy()

    if not 0 < outlier_fraction <= 0.5:
        raise ValueError("The outlier fraction must be between 0 and 0.5.")

    if not isinstance(n_neighbors, (int, np.integer)) or n_neighbors < 2:
        raise ValueError("The neighbour count must be an integer of at least 2.")

    # Each hour is one observation with one weather feature.
    # Neighbours are close in value, not necessarily close in time; date and
    # season are not model inputs. Cap neighbours below the observation count.
    # contamination sets the threshold; tied scores may alter the flagged share.
    model = LocalOutlierFactor(
        n_neighbors=min(n_neighbors, len(values) - 1),
        contamination=outlier_fraction,
    )

    # scikit-learn expects a two-dimensional samples-by-features array.
    # fit_predict returns -1 for flagged anomalies and +1 for other values.
    labels = model.fit_predict(values.reshape(-1, 1))
    anomaly_mask = labels == -1

    results = series.to_frame()
    # Reverse scikit-learn's negative score so larger means more anomalous.
    results["lof_score"] = -model.negative_outlier_factor_
    results["is_anomaly"] = anomaly_mask

    anomalies = results.loc[anomaly_mask].copy()

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=series.index,
        y=values,
        mode="lines",
        name=label,
        line={"color": "#7AA6C2", "width": 1},
    ))

    fig.add_trace(go.Scatter(
        x=anomalies.index,
        y=anomalies[property_name],
        mode="markers",
        name="LOF anomalies",
        marker={"color": "#D97575", "size": 7},
        # Attach the score to each flagged point's hover information.
        customdata=anomalies["lof_score"].to_numpy(),
        hovertemplate=(
            "%{x}<br>Value: %{y:.3f}"
            "<br>LOF score: %{customdata:.3f}<extra></extra>"
        ),
    ))

    fig.update_layout(
        title=f"{label} — Local Outlier Factor",
        xaxis_title="Date (UTC)",
        yaxis_title=label,
        hovermode="x unified",
        height=450,
        legend={"orientation": "h", "y": -0.25},
        margin={"b": 110},
    )

    summary = {
        "Observations": len(series),
        "Anomaly hours": int(anomaly_mask.sum()),
        "Anomaly percentage": round(100 * anomaly_mask.mean(), 2),
        "Requested anomaly percentage": outlier_fraction * 100,
        "Neighbours used": int(model.n_neighbors_),
    }

    return fig, anomalies, summary