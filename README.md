# Norwegian Reservoir and Energy Explorer

An interactive Streamlit app developed for IND320 at NMBU. The project
combines Norwegian reservoir statistics, weather observations, electricity
transfers and currency exchange rates to explore historical patterns and
generate experimental reservoir forecasts.

## Links

- [Streamlit app](https://ind320project-6dme9afld5jprddxdm8ds6.streamlit.app/)
- [GitHub repository](https://github.com/prakum04/IND320_Project)
- [Assignment notebooks](notebooks/)

The deployed app reflects its configured GitHub branch. Features under
development may be available locally before they appear online.

## Features

- **Regional map:** GeoJSON region boundaries, click selection and
  colouring by region, average temperature or total precipitation.
- **Reservoir data:** tables and interactive comparisons of filling,
  capacity and stored energy.
- **Reservoir patterns:** STL decomposition and a spectrogram showing
  how repeating cycles vary over time.
- **Weather outliers:** selectable temperature or precipitation analysis
  using robust SPC limits and Local Outlier Factor.
- **Weather–reservoir correlation:** weekly sliding-window correlations
  with adjustable weather lag and window length.
- **Electricity transfers:** imports and exports for selected connections,
  years and months.
- **Currency rates:** EUR and USD against NOK, with interactive charts
  and CSV download.
- **Reservoir forecasting:** River SNARIMAX with adjustable training
  history, forecast horizon, model parameters and optional weather inputs.
  Results include an animated Plotly chart.

## Data sources and processing

| Source | Data | How it is used |
| --- | --- | --- |
| NVE Magasinstatistikk | Weekly reservoir statistics | Downloaded through the API and cached |
| NVE Atlas | Region shapefiles | Converted to GeoJSON for the map |
| Open-Meteo | ERA5 hourly temperature and precipitation | Downloaded for sampled locations and aggregated |
| ENTSO-E | Physical cross-border electricity flows | Processed with Spark and Cassandra; daily totals read from MongoDB Atlas |
| Norges Bank | EUR and USD exchange rates against NOK | Downloaded through the currency API and cached |

Weather is averaged across sampled locations for each hour. Weekly
temperature is then averaged, while weekly precipitation is summed.
Weekly weather uses Monday–Sunday UTC intervals matched to NVE's Sunday
date labels.

New weather downloads default to 50 sampled locations per region, with
an adjustable count. The saved NO3 dataset for the full year 2024
contains hourly averages across 1,000 locations.

## Project structure

| Location | Contents |
| --- | --- |
| `streamlit/app.py` | App entry point, navigation and shared controls |
| `streamlit/` | Pages, analysis functions and shared data loaders |
| `streamlit/utils.py` | Cached data-loading functions |
| `data/` | Prepared datasets, weather coordinates and region boundaries |
| `notebooks/` | Assignment development, experiments and documentation |
| `.streamlit/config.toml` | App theme |
| `requirements.txt` | Python dependencies |

## Run locally

Python 3.11 was used during development.

Clone the repository and open a terminal in its root folder:

```powershell
git clone https://github.com/prakum04/IND320_Project.git
cd IND320_Project
```

Create and activate a virtual environment, then install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If you already have a suitable environment, activate that environment
instead of creating another one.

Start the complete app from the repository root:

```powershell
python -m streamlit run streamlit/app.py
```

Use `app.py` as the entry point so navigation and shared controls are
available.

## MongoDB configuration

The Electricity Transfers page requires access to the prepared MongoDB
dataset.

For local development, create a `.env` file in the repository root:

```text
MONGODB_URI=your_mongodb_connection_string
```

Alternatively, configure `MONGODB_URI` through Streamlit secrets.
On Streamlit Community Cloud, add it in the app's secrets settings.

The existing page reads the `electricity_transfers` collection in the
`ind320` database.

Keep `.env` and `.streamlit/secrets.toml` excluded from Git. Credentials
must not be committed to the repository.

Spark and Cassandra were used to prepare the electricity data. They do
not need to run when the app reads the prepared records from MongoDB.

## Using the app

Choose EL, VASS or NO in the sidebar:

- **EL:** electricity bidding areas.
- **VASS:** precipitation regions.
- **NO:** national reservoir aggregate.

Regional weather features support EL and VASS. The map, correlation and
forecast pages share region and analysis date selections. Other pages
use local controls where appropriate.

Weather downloads can take time, particularly for long periods and many
locations. Completed location downloads are saved locally, and cached
or session-stored results are reused where implemented. Local download
files on a hosted deployment are temporary and may disappear after a
restart.

## Forecasting and interpretation

Forecasts use weekly data. The initial defaults were selected from NO3
notebook experiments, including a 260-week training history and a
12-week horizon.

When weather is included, future weather inputs are held at the final
training week's values. These forecasts therefore represent a constant
weather scenario.

Forecast accuracy can vary between regions and periods. Correlation
does not establish causation, and flagged weather observations are not
necessarily errors. LOF analyses weather values without using time or
season as features.

## Troubleshooting

- **Missing Python package:** activate the intended virtual environment
  and install `requirements.txt` using that environment's Python.
- **Import error after editing a helper:** save all files, stop Streamlit
  and restart the app.
- **Missing weather observations:** try an earlier historical end date;
  recent ERA5 data may not yet be available.
- **Windows access error for the user `.streamlit` folder:** use a
  writable temporary profile for the terminal session:

```powershell
$env:USERPROFILE = "$env:TEMP\ind320-streamlit-profile"
New-Item -ItemType Directory -Force "$env:USERPROFILE\.streamlit" | Out-Null
python -m streamlit run streamlit/app.py
```

## Documentation and AI usage

The assignment notebooks document methods, model comparisons, findings,
worklogs and AI usage. AI assistance contributed to code development,
debugging, refactoring and explanations; the notebooks describe its use
in more detail.