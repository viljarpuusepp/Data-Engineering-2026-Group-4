from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="CitiBike Analytics", layout="wide")

st.title("NYC CitiBike & Weather Analytics")
st.caption("Gold-layer dashboard analyzing weather sensitivity and morning rush station demand (August 2026).")

DATA_DIR = Path(__file__).parent / "data"


@st.cache_data
def load_datasets():
    try:
        import clickhouse_connect

        client = clickhouse_connect.get_client(
            host="localhost",
            port=8123,
            username="pipeline",
            password="",
        )
        weather_hours = client.query_df(
            """
            SELECT
                toInt32(floor(temperature_2m / 5) * 5) AS temp_bucket,
                is_wet,
                count() AS hours_observed
            FROM analytics.dim_weather
            WHERE temperature_2m IS NOT NULL
            GROUP BY temp_bucket, is_wet
            ORDER BY temp_bucket, is_wet
            """
        )
        weather_trips = client.query_df(
            """
            SELECT
                toInt32(floor(w.temperature_2m / 5) * 5) AS temp_bucket,
                w.is_wet AS is_wet,
                r.member_casual AS member_casual,
                count() AS trip_count
            FROM analytics.fact_trip AS t
            INNER JOIN analytics.dim_weather AS w ON t.weather_key = w.weather_key
            INNER JOIN analytics.dim_rider AS r ON t.rider_key = r.rider_key
            WHERE w.temperature_2m IS NOT NULL
            GROUP BY temp_bucket, is_wet, member_casual
            ORDER BY temp_bucket, is_wet, member_casual
            """
        )
        rush_stations = client.query_df(
            """
            SELECT
                s.station_name AS station_name,
                r.member_casual AS member_casual,
                count() AS trip_count
            FROM analytics.fact_trip AS t
            INNER JOIN analytics.dim_station AS s ON t.start_station_key = s.station_key
            INNER JOIN analytics.dim_rider AS r ON t.rider_key = r.rider_key
            WHERE t.trip_start_hour IN (7, 8)
            GROUP BY station_name, member_casual
            ORDER BY trip_count DESC
            """
        )
        kpis = client.query_df(
            """
            SELECT
                r.member_casual AS member_casual,
                count() AS total_trips,
                sum(t.trip_duration_sec) AS total_duration_sec,
                countIf(coalesce(w.is_wet, 0) = 1) AS wet_trips,
                countIf(r.rideable_type = 'electric_bike') AS ebike_trips
            FROM analytics.fact_trip AS t
            INNER JOIN analytics.dim_rider AS r ON t.rider_key = r.rider_key
            LEFT JOIN analytics.dim_weather AS w ON t.weather_key = w.weather_key
            GROUP BY member_casual
            ORDER BY member_casual
            """
        )
        source_mode = "Live ClickHouse (analytics schema)"
    except Exception:
        weather_hours = pd.read_csv(DATA_DIR / "weather_hours.csv")
        weather_trips = pd.read_csv(DATA_DIR / "weather_trips.csv")
        rush_stations = pd.read_csv(DATA_DIR / "station_rush_trips.csv")
        kpis = pd.read_csv(DATA_DIR / "kpi_summary.csv")
        source_mode = "Documented Gold-layer CSV extracts"

    return weather_hours, weather_trips, rush_stations, kpis, source_mode


weather_hours, weather_trips, rush_stations, kpis, source_mode = load_datasets()

st.sidebar.header("Filters")
rider_filter = st.sidebar.selectbox(
    "Rider Type",
    options=["All", "member", "casual"],
    index=0,
    help="Applies to KPI metrics, weather impact rates, and top rush-hour stations.",
)
st.sidebar.caption(f"Data source: {source_mode}")

if rider_filter != "All":
    kpi_filtered = kpis[kpis["member_casual"] == rider_filter]
    weather_filtered = weather_trips[weather_trips["member_casual"] == rider_filter]
    rush_filtered = rush_stations[rush_stations["member_casual"] == rider_filter]
else:
    kpi_filtered = kpis
    weather_filtered = weather_trips
    rush_filtered = rush_stations

total_trips = int(kpi_filtered["total_trips"].sum())
total_duration_sec = float(kpi_filtered["total_duration_sec"].sum())
avg_duration_min = round((total_duration_sec / total_trips) / 60, 1) if total_trips > 0 else 0.0
ebike_pct = round((kpi_filtered["ebike_trips"].sum() / total_trips) * 100, 1) if total_trips > 0 else 0.0

c1, c2, c3 = st.columns(3)
c1.metric("Total Trips", f"{total_trips:,}")
c2.metric("Average Trip Duration", f"{avg_duration_min} min")
c3.metric("E-Bike Share", f"{ebike_pct}%")

st.divider()

# Chart 1: Average Rides per Hour by Temperature Band & Weather
st.subheader("Hourly Ridership Rate by Temperature Band and Precipitation")

trips_agg = weather_filtered.groupby(["temp_bucket", "is_wet"])["trip_count"].sum().reset_index()
merged_weather = pd.merge(weather_hours, trips_agg, on=["temp_bucket", "is_wet"], how="left").fillna(0)
merged_weather["rides_per_hour"] = (merged_weather["trip_count"] / merged_weather["hours_observed"]).round(1)
merged_weather["Condition"] = merged_weather["is_wet"].map({0: "Dry", 1: "Wet / Rain"})

fig_weather = px.bar(
    merged_weather,
    x="temp_bucket",
    y="rides_per_hour",
    color="Condition",
    barmode="group",
    labels={
        "temp_bucket": "Temperature Band (°C)",
        "rides_per_hour": "Average Rides per Hour",
    },
    title=f"Average Hourly Rides vs. Temperature & Rain ({rider_filter})",
    color_discrete_map={"Dry": "#1f77b4", "Wet / Rain": "#d62728"},
)
fig_weather.update_layout(xaxis_ticksuffix="°C")
st.plotly_chart(fig_weather, use_container_width=True)

# Chart 2: Top 5 Morning Rush Starting Stations
st.subheader("Top 5 Starting Stations During Morning Rush (7:00 - 9:00)")

station_agg = rush_filtered.groupby("station_name")["trip_count"].sum().reset_index()
top_stations = station_agg.sort_values(by="trip_count", ascending=True).tail(5)

fig_stations = px.bar(
    top_stations,
    x="trip_count",
    y="station_name",
    orientation="h",
    labels={"trip_count": "Total Rush-Hour Trips", "station_name": "Start Station"},
    title=f"Most Popular Morning Rush Origin Stations ({rider_filter})",
    color="trip_count",
    color_continuous_scale="Blues",
)
st.plotly_chart(fig_stations, use_container_width=True)

with st.expander("Analytical Validation & Data Lineage"):
    st.markdown(
        f"""
        - **Source tables:** `analytics.fact_trip`, `analytics.dim_station`, `analytics.dim_weather`, `analytics.dim_rider`.
        - **Filter behaviour:** Selecting `{rider_filter}` filters `member_casual` upstream before aggregating KPI metrics, hourly weather rates, and rush-hour station counts.
        - **Rate denominator:** Hourly ride rates divide total filtered trips by total observed hours from `dim_weather` in each temperature/precipitation bucket, preserving zero-ride hours.
        - **Reconciliation script:** Run `python verify_reconciliation.py` to validate exact parity between ClickHouse Gold tables and CSV extracts.
        """
    )