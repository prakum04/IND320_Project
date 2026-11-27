import streamlit as st

st.title("Norwegian Reservoir & Energy Explorer")

st.write(
    "Explore Norway’s reservoirs, weather and energy flows "
    "through interactive maps, analysis and forecasts."
)

st.subheader("Explore the dashboard")

# Responsive cards using the project's pastel blue and sage colours.
st.markdown(
    """
    <style>
    .dashboard-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 18px;
        margin: 18px 0 26px;
    }

    .dashboard-card {
        border-radius: 18px;
        padding: 26px;
        color: #172126;
    }

    .dashboard-card.blue {
        background: #E7EFF7;
    }

    .dashboard-card.green {
        background: #E5EDE3;
    }

    .dashboard-icon {
        width: 38px;
        height: 38px;
        margin-bottom: 16px;
        fill: none;
        stroke: currentColor;
        stroke-width: 2;
        stroke-linecap: round;
        stroke-linejoin: round;
    }

    .blue .dashboard-icon {
        color: #5B7FA3;
    }

    .green .dashboard-icon {
        color: #708C70;
    }

    .dashboard-card h3 {
        color: #172126;
        font-size: 1.3rem;
        font-weight: 600;
        margin: 0 0 12px;
        padding: 0;
    }

    .dashboard-card p {
        font-size: 1rem;
        line-height: 1.6;
        margin: 0;
    }

    @media (max-width: 640px) {
        .dashboard-grid {
            grid-template-columns: 1fr;
        }
    }
    </style>

    <div class="dashboard-grid">

    <div class="dashboard-card blue">
        <svg class="dashboard-icon" viewBox="0 0 24 24"
             aria-hidden="true">
            <path d="M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2z"/>
            <path d="M9 3v16M15 5v16"/>
        </svg>
        <h3>Regional Map</h3>
        <p>Explore Norwegian regions and geographical weather patterns.</p>
    </div>

    <div class="dashboard-card green">
        <svg class="dashboard-icon" viewBox="0 0 24 24"
             aria-hidden="true">
            <path d="M4 20v-5M9 20v-9M14 20v-6M19 20V8"/>
            <path d="M3 11l6-6 5 4 7-7"/>
        </svg>
        <h3>Data Explorer</h3>
        <p>Explore reservoir levels, electricity transfers and exchange rates.</p>
    </div>

    <div class="dashboard-card green">
        <svg class="dashboard-icon" viewBox="0 0 24 24"
             aria-hidden="true">
            <rect x="3" y="3" width="18" height="18" rx="4"/>
            <path d="M3 13h4l3 4 5-10 3 6h3"/>
        </svg>
        <h3>Data Analysis</h3>
        <p>Discover seasonal patterns, weather anomalies and correlations.</p>
    </div>

    <div class="dashboard-card blue">
        <svg class="dashboard-icon" viewBox="0 0 24 24"
             aria-hidden="true">
            <path d="M3 18l6-6 4 4 8-10"/>
            <path d="M14 6h7v7"/>
        </svg>
        <h3>Reservoir Forecasting</h3>
        <p>Generate interactive reservoir forecasts with optional weather inputs.</p>
    </div>

    </div>
    """,
    unsafe_allow_html=True,
)

st.caption("Choose a page from the sidebar to get started.")

st.divider()

st.caption("Data: NVE · Open-Meteo · ENTSO-E · Norges Bank")

st.link_button(
    "GitHub & documentation",
    "https://github.com/prakum04/IND320_Project",
)

st.caption("IND320 · NMBU · Prachi Kumari")