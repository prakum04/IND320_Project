import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from scipy.signal import spectrogram
from statsmodels.tsa.seasonal import STL


# Both analyses expect one region at a time, already converted to percentages
# by the caller. This helper validates dates and values without changing units.
def _weekly_reservoir_series(reservoir_df):
    """Prepare a regular weekly series without filling missing values."""
    data = reservoir_df[["date", "fill_level"]].copy()
    data["date"] = pd.to_datetime(data["date"], errors="raise")
    data["fill_level"] = pd.to_numeric(
        data["fill_level"], errors="raise"
    )
    data = data.sort_values("date")

    if data.empty:
        raise ValueError("No reservoir observations are available.")

    # Duplicate dates could indicate multiple regions or repeated source rows.
    if data["date"].duplicated().any():
        raise ValueError("Duplicate reservoir dates were found.")

    if not data["date"].dt.dayofweek.eq(6).all():
        raise ValueError("Expected weekly observations labelled on Sundays.")

    # Expose any missing Sunday as NaN instead of compressing the timeline.
    series = data.set_index("date")["fill_level"].asfreq("W-SUN")

    if not np.isfinite(series.to_numpy()).all():
        raise ValueError(
            "The weekly series contains missing or infinite values."
        )

    return series


def plot_reservoir_stl(
    reservoir_df,
    seasonal_smoother=19,
    trend_smoother=83,
    robust=True,
):
    """Return an interactive STL decomposition of weekly filling percentages."""
    series = _weekly_reservoir_series(reservoir_df)

    # Require at least two approximate annual cycles for this analysis.
    if len(series) < 104:
        raise ValueError(
            "Use at least two years of weekly data for this annual decomposition."
        )

    # STL uses odd smoother lengths. These control smoothing, while period=52
    # below separately defines the length of the repeating seasonal cycle.
    if seasonal_smoother < 3 or seasonal_smoother % 2 == 0:
        raise ValueError("Seasonal smoother must be odd and at least 3.")

    if trend_smoother <= 52 or trend_smoother % 2 == 0:
        raise ValueError("Trend smoother must be odd and greater than 52.")

    # Approximate annual seasonality with a 52-week cycle.
    # Robust fitting reduces the influence of unusually large residuals.
    result = STL(
        series,
        period=52,
        seasonal=int(seasonal_smoother),
        trend=int(trend_smoother),
        robust=robust,
    ).fit()

    # Shared dates make it easier to compare observed filling with its
    # additive components: observed = trend + seasonal + residual.
    fig = make_subplots(
        rows=4,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.07,
        subplot_titles=[
            "Observed filling",
            "Trend",
            "Seasonal component",
            "Residuals",
        ],
    )

    components = [
        (series, "Observed filling", "#7AA6C2"),
        (result.trend, "Trend", "#80AB98"),
        (result.seasonal, "Seasonal component", "#B5A0CF"),
        (result.resid, "Residuals", "#D6A85F"),
    ]

    # Draw the first three components as lines and residuals as small markers.
    for row, (values, name, colour) in enumerate(components, start=1):
        fig.add_trace(
            go.Scatter(
                x=series.index,
                y=values,
                mode="markers" if row == 4 else "lines",
                name=name,
                line={"color": colour, "width": 1.5},
                marker={"color": colour, "size": 3},
                hovertemplate=(
                    "%{x|%d %b %Y}<br>"
                    "%{y:.2f}<extra>%{fullData.name}</extra>"
                ),
            ),
            row=row,
            col=1,
        )

    # Zero reference lines clarify positive and negative additive deviations.
    for row in (3, 4):
        fig.add_hline(
            y=0,
            line_dash="dash",
            line_color="grey",
            row=row,
            col=1,
        )

    # Observed and trend values are filling percentages; additive seasonal
    # and residual effects are measured in percentage points (pp).
    fig.update_yaxes(title_text="Filling (%)", row=1, col=1)
    fig.update_yaxes(title_text="Trend (%)", row=2, col=1)
    fig.update_yaxes(title_text="Seasonal (pp)", row=3, col=1)
    fig.update_yaxes(title_text="Residual (pp)", row=4, col=1)
    fig.update_xaxes(title_text="Date", row=4, col=1)

    fig.update_layout(
        title="Reservoir filling — STL decomposition",
        height=850,
        hovermode="x unified",
        showlegend=False,
    )

    # Return the figure so either a notebook or Streamlit can display it.
    return fig


def plot_reservoir_spectrogram(
    reservoir_df,
    window_length=156,
    window_overlap=104,
):
    """Return an interactive spectrogram of weekly filling percentages."""
    series = _weekly_reservoir_series(reservoir_df)

    if not 2 <= window_length <= len(series):
        raise ValueError(
            "Window length must be between 2 and the number of observations."
        )

    if not 0 <= window_overlap < window_length:
        raise ValueError(
            "Overlap must be non-negative and smaller than the window."
        )

    # One observation per week gives frequencies in cycles per week.
    # The Hann window tapers segment edges; constant detrending removes each
    # segment's mean. PSD mode estimates how power is distributed by frequency.
    # Adjacent segments advance by window_length - window_overlap weeks.
    frequencies, times, power = spectrogram(
        series.to_numpy(),
        fs=1.0,
        window="hann",
        nperseg=int(window_length),
        noverlap=int(window_overlap),
        detrend="constant",
        scaling="density",
        mode="psd",
    )

    maximum_power = float(power.max())

    # Avoid division by effectively zero power for a constant or tiny signal.
    if maximum_power <= np.finfo(float).tiny:
        raise ValueError(
            "The selected series has no measurable spectral power."
        )

    # SciPy returns segment-centre times in weeks because fs=1/week.
    # Convert elapsed weeks to days to construct calendar date labels.
    dates = series.index[0] + pd.to_timedelta(times * 7, unit="D")

    # Normalise across the entire analysis: the strongest bin becomes 0 dB.
    # Floor the ratio before log10 to prevent log(0); these are relative,
    # rather than absolute, power values.
    relative_power = power / maximum_power
    power_db = 10 * np.log10(np.maximum(relative_power, 1e-12))

    # Express frequencies as cycles per 52 weeks and show slower cycles.
    # One cycle on this scale corresponds to an approximately annual pattern.
    cycles = frequencies * 52
    visible = cycles <= 6

    fig = go.Figure(
        go.Heatmap(
            x=dates,
            y=cycles[visible],
            z=power_db[visible],
            colorscale=[
                [0.0, "#243C48"],
                [0.35, "#52796F"],
                [0.7, "#A9CCE3"],
                [1.0, "#F2DDA4"],
            ],
            # Values below -80 dB share the darkest displayed colour.
            zmin=-80,
            zmax=0,
            colorbar={
                "title": {"text": "Relative power<br>(dB)"}
            },
            hovertemplate=(
                "Window centre: %{x|%d %b %Y}<br>"
                "Cycles per 52 weeks: %{y:.2f}<br>"
                "Relative power: %{z:.1f} dB"
                "<extra></extra>"
            ),
        )
    )

    # Mark the annual frequency as a reference rather than an inferred peak.
    fig.add_hline(
        y=1,
        line_dash="dash",
        line_color="#FFFFFF",
        annotation_text="52-week cycle",
        annotation_position="top left",
    )

    fig.update_layout(
        title="Reservoir filling — Spectrogram",
        xaxis_title="Window centre date",
        yaxis_title="Cycles per 52 weeks",
        height=500,
    )

    fig.update_yaxes(range=[0, 6])
    fig.update_xaxes(type="date")

    return fig
