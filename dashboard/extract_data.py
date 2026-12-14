from pathlib import Path
import clickhouse_connect

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

QUERIES = {
    "weather_hours.csv": """
        SELECT
            toInt32(floor(temperature_2m / 5) * 5) AS temp_bucket,
            is_wet,
            count() AS hours_observed
        FROM analytics.dim_weather
        WHERE temperature_2m IS NOT NULL
        GROUP BY temp_bucket, is_wet
        ORDER BY temp_bucket, is_wet
    """,
    "weather_trips.csv": """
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
    """,
    "station_rush_trips.csv": """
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
    """,
    "kpi_summary.csv": """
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
    """,
}


def export_all():
    client = clickhouse_connect.get_client(
        host="localhost",
        port=8123,
        username="pipeline",
        password="",
    )
    for filename, sql in QUERIES.items():
        df = client.query_df(sql)
        out_path = DATA_DIR / filename
        df.to_csv(out_path, index=False)
        print(f"Saved {len(df)} rows to {out_path}")


if __name__ == "__main__":
    export_all()