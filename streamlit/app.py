import streamlit as st


# Preserve shared selections when navigating between pages.
for key in ("reservoir_area_number", "analysis_date_range"):
    if key in st.session_state:
        st.session_state[key] = st.session_state[key]

# Share the selected area type across all pages.
st.sidebar.radio(
    "Reservoir area type",
    ["EL", "NO", "VASS"],
    key="reservoir_area_type",
)

# Organise the existing pages into exploration and analysis.
pages = {
    "Overview": [
        st.Page("home.py", title="Home"),
    ],
    "Explore data": [
        st.Page("table.py", title="Reservoir Data"),
        st.Page("plot.py", title="Reservoir Plots"),
        st.Page("entsoe.py", title="Electricity Transfers"),
        st.Page("currency.py", title="Currency Exchange Rates"),
    ],
    "Analysis": [
        st.Page("reservoir_analysis.py", title="Reservoir Patterns"),
        st.Page("weather_analysis.py", title="Weather Outliers"),
    ],
        "Forecasting": [
        st.Page("forecast.py", title="Reservoir Forecast"),
    ],
    "Overview": [
    st.Page("home.py", title="Home"),
    st.Page("map_page.py", title="Regional Map"),
    ],
    "Analysis": [
    st.Page("reservoir_analysis.py", title="Reservoir Patterns"),
    st.Page("weather_analysis.py", title="Weather Outliers"),
    st.Page("correlation.py", title="Weather–Reservoir Correlation"),
    ],
    

}

pg = st.navigation(pages, position="sidebar")
pg.run()