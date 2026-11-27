import time
import numpy as np
import pandas as pd
from river import time_series
from utils import load_reservoir_data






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
    Forecast weekly reservoir filling for one selected region.

    reservoir_df:
        Table containing date, area_type, area_number and fill_level.
        Filling levels must be fractions, such as 0.75 for 75%.

    history_weeks:
        Number of training weeks. None uses all available history.

    train_end:
        Last permitted training date. None uses the latest observation.

    data_sources:
        Names of external datasets to include.

    weekly_sources:
        Dictionary of weekly numeric DataFrames indexed by Sunday dates.
        Region-specific sources must match the selected reservoir region.

    future_external:
        Optional DataFrame containing future external values, indexed by
        forecast dates, with the same prefixed columns as the training inputs.
        If omitted, the final training values are held constant.
    """
    started = time.perf_counter()

    # Validate the adjustable settings.
    if not isinstance(horizon, int) or horizon < 1:
        raise ValueError("horizon must be a positive integer.")

    if history_weeks is not None:
        if not isinstance(history_weeks, int) or history_weeks < 1:
            raise ValueError("history_weeks must be positive or None.")

    orders = (p, d, q, sp, sd, sq)
    if any(not isinstance(value, int) or value < 0 for value in orders):
        raise ValueError("Model orders must be nonnegative integers.")

    if not isinstance(m, int) or m < 1:
        raise ValueError("m must be a positive integer.")

    # Select exactly one reservoir region.
    selected = reservoir_df.loc[
        (reservoir_df["area_type"] == area_type)
        & (reservoir_df["area_number"] == area_number),
        ["date", "fill_level"],
    ].copy()

    selected["date"] = pd.to_datetime(selected["date"])
    selected = selected.sort_values("date")

    if selected.empty:
        raise ValueError("No observations found for this region.")

    if selected["date"].duplicated().any():
        raise ValueError("Duplicate reservoir observation dates.")

    # Select the training period before constructing the model.
    y = selected.set_index("date")["fill_level"]

    if train_end is not None:
        y = y.loc[:pd.Timestamp(train_end)]

    if y.empty:
        raise ValueError("No observations before the training end date.")

    if not (y.index.dayofweek == 6).all():
        raise ValueError("Expected reservoir observations on Sundays.")

    y = y.asfreq("W-SUN")

    if history_weeks is not None:
        if len(y) < history_weeks:
            raise ValueError("Not enough observations for this history.")
        y = y.iloc[-history_weeks:]

    if not np.isfinite(y.to_numpy(dtype=float)).all():
        raise ValueError("Training history contains missing or invalid values.")

    if not y.between(0, 1).all():
        raise ValueError("fill_level must contain fractions between 0 and 1.")

    # Require enough history to initialise the selected lag structure.
    required_history = max(
        p, q, m * sp, m * sq, d + m * sd, 1
    ) + 2

    if len(y) < required_history:
        raise ValueError(
            f"These settings require at least {required_history} weeks."
        )

    # Align selected external sources with the training weeks.
    sources = weekly_sources or {}
    external = pd.DataFrame(index=y.index)

    for name in data_sources:
        if name not in sources:
            raise ValueError(f"External source '{name}' was not supplied.")

        source = sources[name].copy()
        source.index = pd.to_datetime(source.index)

        if source.index.tz is not None:
            raise ValueError(
                "Use timezone-free weekly date labels for external tables."
            )

        if source.index.has_duplicates:
            raise ValueError(f"Duplicate weeks in source '{name}'.")

        # Prefix names so columns from different sources cannot collide.
        source = source.add_prefix(f"{name}__")
        external = external.join(source.reindex(y.index))

    if external.shape[1]:
        external = external.apply(pd.to_numeric, errors="raise")

        if not np.isfinite(external.to_numpy(dtype=float)).all():
            raise ValueError(
                "External data is missing for some training weeks. "
                "Choose a history covered by every selected source."
            )

    # Create a fresh model for every call.
    model = time_series.SNARIMAX(
        p=p, d=d, q=q,
        m=m, sp=sp, sd=sd, sq=sq,
    )

    # Learn chronologically, without seeing the forecast period.
    for date, value in y.items():
        features = external.loc[date].to_dict()
        model.learn_one(y=float(value), x=features)

    forecast_dates = pd.date_range(
        start=y.index[-1] + pd.Timedelta(weeks=1),
        periods=horizon,
        freq="W-SUN",
    )

    # Future external inputs must be supplied or explicitly assumed.
    if external.shape[1]:
        if future_external is None:
            future_inputs = pd.DataFrame(
                [external.iloc[-1].to_dict() for _ in forecast_dates],
                index=forecast_dates,
            )
            assumption = "External inputs held at final training values."
        else:
            future_inputs = future_external.reindex(
                index=forecast_dates,
                columns=external.columns,
            ).apply(pd.to_numeric, errors="raise")
            assumption = "User-supplied future external inputs."

        if not np.isfinite(future_inputs.to_numpy(dtype=float)).all():
            raise ValueError("Future external inputs are missing or invalid.")

        xs = future_inputs.to_dict("records")
    else:
        xs = None
        assumption = "Reservoir history only."

    predictions = np.asarray(
        model.forecast(horizon=horizon, xs=xs),
        dtype=float,
    )

    if not np.isfinite(predictions).all():
        raise ValueError("Model produced invalid forecasts.")

    # Preserve raw forecasts so evaluation does not hide model problems.
    result = pd.DataFrame(
        {"predicted_fill": predictions},
        index=forecast_dates,
    )
    result.index.name = "date"

    details = {
        "region": f"{area_type} {area_number}",
        "training_start": y.index[0],
        "training_end": y.index[-1],
        "training_weeks": len(y),
        "horizon_weeks": horizon,
        "data_sources": list(data_sources),
        "external_assumption": assumption,
        "outside_0_1": bool(((predictions < 0) | (predictions > 1)).any()),
        "seconds": time.perf_counter() - started,
    }

    return result, details