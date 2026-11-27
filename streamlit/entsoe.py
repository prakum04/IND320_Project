import streamlit as st
import pandas as pd
import plotly.express as px
from pymongo import MongoClient
from dotenv import load_dotenv
import os
from pathlib import Path

st.title("Cross-Border Electricity Transfers")

# Resolve the local .env relative to this file so the path does not depend
# on the terminal's current directory. Credentials stay outside the source code.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# Prefer Streamlit secrets for deployment, falling back to the environment
# for local development when the secrets entry or file is unavailable.
try:
    mongo_uri = st.secrets["MONGODB_URI"]
except (KeyError, FileNotFoundError):
    mongo_uri = os.getenv("MONGODB_URI")

if not mongo_uri:
    st.error("MongoDB connection string is missing.")
    st.stop()


# Cache the prepared table for one hour to avoid querying MongoDB on each
# Streamlit rerun. The URI argument is included in the cache key.
@st.cache_data(ttl=3600)
def load_data(uri):
    # Retrieve daily transfer totals rather than processing raw flows here.
    # MongoDB's internal document IDs are excluded from the returned rows.
    client = MongoClient(uri)
    documents = list(
        client["ind320"]["electricity_transfers"].find({}, {"_id": 0})
    )
    client.close()
    return pd.DataFrame(documents)


df = load_data(mongo_uri)

# Stop before accessing columns if the collection has no records.
if df.empty:
    st.warning("No electricity transfer data found in MongoDB.")
    st.stop()

# Derive calendar fields once so both chart panels can filter the same table.
df["date"] = pd.to_datetime(df["date"])
df["year"] = df["date"].dt.year
df["month"] = df["date"].dt.month

# Give the monthly time-series panel more horizontal space than the pie chart.
left, right = st.columns([1, 1.5], gap="large")

with left:
    st.subheader("Annual Imports and Exports")

    # Build connection and year options from the stored data.
    # These selections also control the monthly panel on the right.
    connection = st.radio(
        "Select connection",
        sorted(df["connection"].unique())
    )

    available_years = sorted(df["year"].unique(), reverse=True)

    year = st.selectbox("Select year", available_years)

    df_year = df[
        (df["connection"] == connection) &
        (df["year"] == year)
    ]

    # Sum the available daily MWh totals separately for each direction.
    # If the stored year is incomplete, this covers only its available days.
    pie_data = (
        df_year.groupby("direction", as_index=False)["total_mwh"]
        .sum()
    )

    # Assign colours by direction so IN and OUT match across both charts.
    fig_pie = px.pie(
        pie_data,
        names="direction",
        values="total_mwh",
        color="direction",
        title=f"{connection} — {year}",
        color_discrete_map={
            "IN": "#7AA6C2",
            "OUT": "#80AB98",
        },
    )

    st.plotly_chart(fig_pie, use_container_width=True)

with right:
    st.subheader("Monthly Electricity Transfers")

    # Keep numeric month values for filtering while showing readable labels.
    months = {
        1: "Jan", 2: "Feb", 3: "Mar",
        4: "Apr", 5: "May", 6: "Jun",
        7: "Jul", 8: "Aug", 9: "Sep",
        10: "Oct", 11: "Nov", 12: "Dec"
    }

    selected_months = st.pills(
        "Select months",
        options=list(months.keys()),
        format_func=lambda month: months[month],
        selection_mode="multi",
        default=[1]
    )

    # Month choices affect this panel only. An empty selection matches no rows.
    df_month = df[
        (df["connection"] == connection) &
        (df["year"] == year) &
        (df["month"].isin(selected_months or []))
    ]

    if df_month.empty:
        st.info("No data for the selected months.")
    else:
        # Plot daily energy totals within the chosen months, sorted by date.
        # MWh measures transferred energy; it is not instantaneous power in MW.
        fig_line = px.line(
            df_month.sort_values("date"),
            x="date",
            y="total_mwh",
            color="direction",
            markers=True,
            title=f"{connection} — {year}",
            labels={
                "date": "Date",
                "total_mwh": "Electricity transferred (MWh)",
                "direction": "Direction",
            },
            color_discrete_map={
                "IN": "#7AA6C2",
                "OUT": "#80AB98",
            },
        )

        st.plotly_chart(fig_line, use_container_width=True)

# Explain the upstream storage and preparation workflow separately from
# the interactive controls. This page reads the already prepared daily totals.
with st.expander("About the data"):
    st.write(
        "Source: ENTSO-E Transparency Platform. "
        "The data represents physical electricity flows between "
        "Norway and neighboring countries. "
        "Raw observations were stored in Cassandra using Spark, "
        "then aggregated into daily energy totals and uploaded "
        "to MongoDB Atlas."
    )
