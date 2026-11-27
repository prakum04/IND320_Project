import pandas as pd
import plotly.express as px
import streamlit as st

from utils import download_exchange_rates

st.title("Currency Exchange Rates")
st.write(
    "Explore how many Norwegian kroner are needed "
    "to buy one euro or one US dollar."
)

dates = st.date_input(
    "Exchange rate date range",
    value=(
        pd.Timestamp("2024-01-01").date(),
        pd.Timestamp("2024-12-31").date(),
    ),
    key="currency_dates",
)

if len(dates) != 2:
    st.info("Select both a start date and an end date.")
    st.stop()

start_date, end_date = (day.isoformat() for day in dates)

try:
    with st.spinner("Loading exchange rates from Norges Bank..."):
        data = download_exchange_rates(start_date, end_date)
except Exception as exc:
    st.error(f"Exchange rates could not be loaded: {exc}")
    st.stop()

if data.empty:
    st.info(
        "No exchange rates were returned. "
        "Try a period containing business days."
    )
    st.stop()

currencies = st.multiselect(
    "Currencies",
    options=["EUR", "USD"],
    default=["EUR", "USD"],
)

if not currencies:
    st.info("Select at least one currency.")
    st.stop()

selected = data.loc[
    data["BASE_CUR"].isin(currencies)
].copy()

if selected.empty:
    st.info("No observations are available for these currencies.")
    st.stop()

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

fig.update_layout(
    hovermode="x unified",
    height=450,
    legend={"orientation": "h", "y": -0.2},
    margin={"b": 100},
)

st.plotly_chart(fig, use_container_width=True)

st.caption(
    "An increasing rate means more NOK are needed to buy "
    "one EUR or USD. Dates are daily observation labels; "
    "no hourly timezone conversion is applied."
)

with st.expander("View exchange rate data"):
    st.dataframe(
        selected,
        hide_index=True,
        use_container_width=True,
    )

st.download_button(
    "Download selected rates as CSV",
    data=selected.to_csv(index=False).encode("utf-8"),
    file_name=f"exchange_rates_{start_date}_{end_date}.csv",
    mime="text/csv",
)

with st.expander("About the data"):
    st.write(
        "Source: Norges Bank's currency API. "
        "Rates are indicative middle rates published on business days. "
        "Non-business days are not filled with invented observations. "
        "Downloads are cached for one hour."
    )