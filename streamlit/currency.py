import pandas as pd
import plotly.express as px
import streamlit as st

# Reuse the API helper so downloading, preparation and caching stay in utils.py.
from utils import download_exchange_rates

st.title("Currency Exchange Rates")
st.write(
    "Explore how many Norwegian kroner are needed "
    "to buy one euro or one US dollar."
)

# Currency dates are local to this page, separate from the shared map and
# reservoir training dates. Start with a full historical year.
dates = st.date_input(
    "Exchange rate date range",
    value=(
        pd.Timestamp("2024-01-01").date(),
        pd.Timestamp("2024-12-31").date(),
    ),
    key="currency_dates",
)

# A date-range selector may temporarily contain only the start date.
if len(dates) != 2:
    st.info("Select both a start date and an end date.")
    st.stop()

# Format both dates as YYYY-MM-DD strings for the API helper.
start_date, end_date = (day.isoformat() for day in dates)

# Show feedback while requesting data. The helper's cache lets repeated
# requests for the same dates reuse a previous successful download.
try:
    with st.spinner("Loading exchange rates from Norges Bank..."):
        data = download_exchange_rates(start_date, end_date)
except Exception as exc:
    st.error(f"Exchange rates could not be loaded: {exc}")
    st.stop()

# A short period containing only non-business days may have no observations.
if data.empty:
    st.info(
        "No exchange rates were returned. "
        "Try a period containing business days."
    )
    st.stop()

# Filter the downloaded table locally; changing the selection does not
# require a different API request because the helper downloads both currencies.
currencies = st.multiselect(
    "Currencies",
    options=["EUR", "USD"],
    default=["EUR", "USD"],
)

if not currencies:
    st.info("Select at least one currency.")
    st.stop()

# BASE_CUR identifies the foreign currency; OBS_VALUE is its rate against NOK.
# Copy the filtered rows so the downloaded table is left unchanged.
selected = data.loc[
    data["BASE_CUR"].isin(currencies)
].copy()

if selected.empty:
    st.info("No observations are available for these currencies.")
    st.stop()

# Sort by observation date so each currency line follows chronological order.
# Fixed currency colours stay consistent when one currency is deselected.
fig = px.line(
    selected.sort_values("TIME_PERIOD"),
    x="TIME_PERIOD",
    y="OBS_VALUE",
    color="BASE_CUR",
    color_discrete_map={
        "EUR": "#7AA6C2",
        "USD": "#80AB98",
    },
    labels={
        "TIME_PERIOD": "Date",
        "OBS_VALUE": "NOK per 1 unit of foreign currency",
        "BASE_CUR": "Currency",
    },
    title="EUR and USD against NOK",
)

# Unified hovering supports comparing the displayed rates at the same date.
# Extra bottom space leaves room for the horizontal legend.
fig.update_layout(
    hovermode="x unified",
    height=450,
    legend={"orientation": "h", "y": -0.2},
    margin={"b": 100},
)

st.plotly_chart(fig, use_container_width=True)

# Explain the direction and units of the exchange rates next to the chart.
st.caption(
    "An increasing rate means more NOK are needed to buy "
    "one EUR or USD. Dates are daily observation labels; "
    "no hourly timezone conversion is applied."
)

# Let users inspect the source rows behind the selected currency lines.
with st.expander("View exchange rate data"):
    st.dataframe(
        selected,
        hide_index=True,
        use_container_width=True,
    )

# Export only the selected currencies and omit the pandas row index.
# Include the requested dates in the filename to identify the download.
st.download_button(
    "Download selected rates as CSV",
    data=selected.to_csv(index=False).encode("utf-8"),
    file_name=f"exchange_rates_{start_date}_{end_date}.csv",
    mime="text/csv",
)

# Keep source details available without crowding the main chart.
with st.expander("About the data"):
    st.write(
        "Source: Norges Bank's currency API. "
        "Rates are indicative middle rates published on business days. "
        "Non-business days are not filled with invented observations. "
        "Downloads are cached for one hour."
    )
