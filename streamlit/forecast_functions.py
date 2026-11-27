import time

import numpy as np
import pandas as pd
from river import time_series


# Keep forecasting separate from Streamlit so the notebook and app can
# reuse the same preparation, validation and model-fitting steps.
def forecast_reservoir(
    reservoir_df,
    area_type="EL",
    area_number=3,
    history_weeks=260,
    horizon=12,
    p=3,
    d=1,
    q=3,
    m=52,
    sp=0,
    sd=0,
    sq=0,
    train_end=None,
    data_sources=(),
    weekly_sources=None,
    future_external=None,
):
    """
    Forecast weekly reservoir filling for one region.

    fill_level uses fractions: 0.75 represents 75%.
    External inputs use timezone-free Sunday date labels.
    When future external values are omitted, the final training
    values are held constant throughout the forecast.
    """
    # Measure this function's runtime; downloads performed by the caller
    # before this function starts are not included.
    started = time.perf_counter()

    # Validate the adjustable settings.
    # history_weeks=None uses all available weeks up to train_end.
    if not isinstance(horizon, int) or horizon < 1:
        raise ValueError("horizon must be a positive integer.")

    if history_weeks is not None:
        if not isinstance(history_weeks, int) or history_weeks < 1:
            raise ValueError("history_weeks must be positive or None.")

    # p/d/q control nonseasonal AR, differencing and MA terms.
    # sp/sd/sq are their seasonal counterparts; m is the seasonal period.
    # With weekly observations, m=52 approximates an annual cycle.
    orders = (p, d, q, sp, sd, sq)
    if any(not isinstance(value, int) or value < 0 for value in orders):
        raise ValueError("Model orders must be nonnegative integers.")

    if not isinstance(m, int) or m < 1:
        raise ValueError("m must be a positive integer.")

    # Check the input table before selecting one region.
    required_columns = {
        "date", "area_type", "area_number", "fill_level"
    }
    missing_columns = required_columns.difference(reservoir_df.columns)

    if missing_columns:
        raise ValueError(
            f"Missing reservoir columns: {sorted(missing_columns)}"
        )

    # Copy the selected rows to avoid modifying the caller's reservoir table.
    selected = reservoir_df.loc[
        (reservoir_df["area_type"] == area_type)
        & (reservoir_df["area_number"] == area_number),
        ["date", "fill_level"],
    ].copy()

    if selected.empty:
        raise ValueError("No observations found for this region.")

    selected["date"] = pd.to_datetime(
        selected["date"], errors="raise"
    )
    selected["fill_level"] = pd.to_numeric(
        selected["fill_level"], errors="raise"
    )
    selected = selected.sort_values("date")

    if selected["date"].isna().any():
        raise ValueError("Reservoir observations contain missing dates.")

    if selected["date"].duplicated().any():
        raise ValueError("Duplicate reservoir observation dates.")

    # Apply the training cutoff before selecting the most recent history.
    # There is no start-date parameter here: callers can prefilter their table.
    y = selected.set_index("date")["fill_level"]

    if train_end is not None:
        y = y.loc[:pd.Timestamp(train_end)]

    if y.empty:
        raise ValueError("No observations before the training end date.")

    if not (y.index.dayofweek == 6).all():
        raise ValueError("Expected reservoir observations on Sundays.")

    # Missing Sunday observations become NaN and are checked below.
    # Keeping a regular index ensures model lags represent calendar weeks.
    y = y.asfreq("W-SUN")

    if history_weeks is not None:
        if len(y) < history_weeks:
            raise ValueError(
                f"Requested {history_weeks} training weeks, "
                f"but only {len(y)} are available."
            )
        y = y.iloc[-history_weeks:]

    # Reject missing or infinite training values rather than silently filling them.
    if not np.isfinite(y.to_numpy(dtype=float)).all():
        raise ValueError(
            "Training history contains missing or invalid values."
        )

    # NVE filling levels can exceed 100% during exceptional conditions.
    # Keep these reported values unchanged; reject negative filling levels.
    if (y < 0).any():
        raise ValueError(
            "Training history contains negative filling levels."
        )

    # Require enough observations to initialise the lag structure.
    # Seasonal lags grow with m; the extra two weeks form a small buffer.
    required_history = max(
        p, q, m * sp, m * sq, d + m * sd, 1
    ) + 2

    if len(y) < required_history:
        raise ValueError(
            f"These settings require at least "
            f"{required_history} weeks."
        )

    # External tables must already represent the chosen region and weekly
    # aggregation. Align by date labels instead of assuming identical row order.
    sources = weekly_sources or {}
    external = pd.DataFrame(index=y.index)

    for name in data_sources:
        if name not in sources:
            raise ValueError(
                f"External source '{name}' was not supplied."
            )

        source = sources[name].copy()
        source.index = pd.to_datetime(source.index)

        if source.index.tz is not None:
            raise ValueError(
                "Use timezone-free weekly date labels "
                "for external tables."
            )

        if source.index.has_duplicates:
            raise ValueError(
                f"Duplicate weeks in source '{name}'."
            )

        # Prefix columns to avoid collisions between data sources.
        # Reindex exposes missing training weeks as NaN for validation below.
        source = source.add_prefix(f"{name}__")
        external = external.join(source.reindex(y.index))

    if external.shape[1]:
        external = external.apply(
            pd.to_numeric, errors="raise"
        )

        if not np.isfinite(
            external.to_numpy(dtype=float)
        ).all():
            raise ValueError(
                "External data is missing for some training weeks. "
                "Choose a history covered by every selected source."
            )

    # Create a fresh model for every call so experiments do not inherit
    # learned state from earlier calls with different settings or regions.
    model = time_series.SNARIMAX(
        p=p,
        d=d,
        q=q,
        m=m,
        sp=sp,
        sd=sd,
        sq=sq,
    )

    # River learns one weekly observation at a time in chronological order.
    # Each x dictionary contains that week's selected external measurements.
    # Without external columns, the dictionary is empty.
    for date, value in y.items():
        features = external.loc[date].to_dict()
        model.learn_one(y=float(value), x=features)

    # Forecast dates start one week after the last training observation.
    forecast_dates = pd.date_range(
        start=y.index[-1] + pd.Timedelta(weeks=1),
        periods=horizon,
        freq="W-SUN",
    )

    # A multiweek forecast requires external inputs for every future week.
    # The default repeats the last known values and records that assumption.
    if external.shape[1]:
        if future_external is None:
            future_inputs = pd.DataFrame(
                [
                    external.iloc[-1].to_dict()
                    for _ in forecast_dates
                ],
                index=forecast_dates,
            )
            assumption = (
                "External inputs held at final training values."
            )
        else:
            # Supplied columns must use the same source prefixes as training.
            # For honest historical evaluation, use only inputs available at
            # the forecast origin, or clearly label an oracle/scenario experiment.
            future_inputs = future_external.reindex(
                index=forecast_dates,
                columns=external.columns,
            ).apply(pd.to_numeric, errors="raise")

            assumption = (
                "User-supplied future external inputs."
            )

        if not np.isfinite(
            future_inputs.to_numpy(dtype=float)
        ).all():
            raise ValueError(
                "Future external inputs are missing or invalid."
            )

        # River expects one feature dictionary per future observation.
        xs = future_inputs.to_dict("records")
    else:
        xs = None
        assumption = "Reservoir history only."

    # Produce the full horizon without learning from future reservoir values.
    predictions = np.asarray(
        model.forecast(horizon=horizon, xs=xs),
        dtype=float,
    )

    if not np.isfinite(predictions).all():
        raise ValueError("Model produced invalid forecasts.")

    # Preserve raw fraction-scale predictions for evaluation and later display.
    # Do not clip model output, as that would hide extrapolation problems.
    result = pd.DataFrame(
        {"predicted_fill": predictions},
        index=forecast_dates,
    )
    result.index.name = "date"

    # Return metadata alongside the forecast so the UI and notebook can report
    # the actual training period, external-input assumption and function runtime.
    # outside_0_1 is a review flag, not proof that every value above 1 is invalid.
    details = {
        "region": f"{area_type} {area_number}",
        "training_start": y.index[0],
        "training_end": y.index[-1],
        "training_weeks": len(y),
        "horizon_weeks": horizon,
        "data_sources": list(data_sources),
        "external_assumption": assumption,
        "outside_0_1": bool(
            ((predictions < 0) | (predictions > 1)).any()
        ),
        "seconds": time.perf_counter() - started,
    }

    return result, details
