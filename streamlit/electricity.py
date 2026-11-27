import os
import pandas as pd
import streamlit as st
from pymongo import MongoClient
from dotenv import load_dotenv

# Load local environment variables, including the MongoDB connection string.
# Keep the .env file out of Git so credentials are not published.
load_dotenv()

st.title("Electricity Prices in Norway")
st.write("Daily electricity price statistics from ENTSO-E.")


# Reuse the returned table for ten minutes to avoid querying MongoDB
# every time a widget or page interaction causes Streamlit to rerun.
@st.cache_data(ttl=600)
def load_data():
    # Read credentials from the environment rather than hard-coding them.
    uri = os.getenv("MONGODB_URI")
    if not uri:
        raise ValueError("MONGODB_URI is not configured")

    # Limit the time spent selecting a database server if it is unavailable.
    client = MongoClient(uri, serverSelectionTimeoutMS=10000)
    try:
        # Retrieve the prepared daily price statistics in chronological order.
        # Exclude MongoDB's internal document identifier from the displayed table.
        collection = client["ind320"]["daily_electricity_prices"]
        records = list(collection.find({}, {"_id": 0}).sort("date", 1))
    finally:
        # Close the connection even if querying or reading records fails.
        client.close()

    return pd.DataFrame(records)


# Convert connection, query or display failures into readable page feedback.
try:
    df = load_data()

    # An empty collection cannot provide the columns required by the charts.
    if df.empty:
        st.warning("No electricity price data found.")
    else:
        st.subheader("Daily Electricity Prices")
        st.dataframe(df, use_container_width=True)

        # Use dates as the chart index and show the prepared daily mean.
        st.subheader("Average Price (EUR/MWh)")
        st.line_chart(df.set_index("date")["avg_price"])

        # Compare daily minimum and maximum prices using Streamlit's
        # interactive chart, with the same date index as the mean-price chart.
        st.subheader("Minimum and Maximum Prices")
        st.bar_chart(df.set_index("date")[["min_price", "max_price"]])

except Exception as e:
    st.error(f"Could not load electricity price data: {e}")
