import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from scipy.signal import spectrogram
from statsmodels.tsa.seasonal import STL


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

    if data["date"].duplicated().any():
        raise ValueError("Duplicate reservoir dates were found.")

    if not data["date"].dt.dayofweek.eq(6).all():
        raise ValueError("Expected weekly observations labelled on Sundays.")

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

    if len(series) < 104:
        raise ValueError(
            "Use at least two years of weekly data for this annual decomposition."
        )

    if seasonal_smoother < 3 or seasonal_smoother % 2 == 0:
        raise ValueError("Seasonal smoother must be odd and at least 3.")

    if trend_smoother <= 52 or trend_smoother % 2 == 0:
        raise ValueError("Trend smoother must be odd and greater than 52.")

    # Approximate annual seasonality with a 52-week cycle.
    result = STL(
        series,
        period=52,
        seasonal=int(seasonal_smoother),
        trend=int(trend_smoother),
        robust=robust,
    ).fit()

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

    for row in (3, 4):
        fig.add_hline(
            y=0,
            line_dash="dash",
            line_color="grey",
            row=row,
            col=1,
        )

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

    if maximum_power <= np.finfo(float).tiny:
        raise ValueError(
            "The selected series has no measurable spectral power."
        )

    # Each column represents a window centred on this date.
    dates = series.index[0] + pd.to_timedelta(times * 7, unit="D")

    relative_power = power / maximum_power
    power_db = 10 * np.log10(np.maximum(relative_power, 1e-12))

    # Express frequencies as cycles per 52 weeks.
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