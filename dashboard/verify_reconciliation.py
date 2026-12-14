from pathlib import Path
import clickhouse_connect
import pandas as pd

DATA_DIR = Path(__file__).parent / "data"


def verify():
    client = clickhouse_connect.get_client(
        host="localhost",
        port=8123,
        username="pipeline",
        password="",
    )

    # 1. Reconcile total trip count directly from fact_trip
    db_total = int(client.command("SELECT count() FROM analytics.fact_trip"))
    kpi_df = pd.read_csv(DATA_DIR / "kpi_summary.csv")
    extract_total = int(kpi_df["total_trips"].sum())
    assert db_total == extract_total, f"Mismatch: DB={db_total}, Extract={extract_total}"
    print(f"[PASS] Total trips match Gold fact_trip: {db_total:,}")

    # 2. Reconcile top morning rush station (all riders combined vs DB)
    db_top_station, db_top_count = client.query(
        """
        SELECT s.station_name, count() AS trips
        FROM analytics.fact_trip AS t
        JOIN analytics.dim_station AS s ON t.start_station_key = s.station_key
        WHERE t.trip_start_hour IN (7, 8)
        GROUP BY s.station_name
        ORDER BY trips DESC
        LIMIT 1
        """
    ).result_rows[0]

    rush_df = pd.read_csv(DATA_DIR / "station_rush_trips.csv")
    extract_top = rush_df.groupby("station_name")["trip_count"].sum().sort_values(ascending=False)
    assert extract_top.index[0] == db_top_station
    assert int(extract_top.iloc[0]) == int(db_top_count)
    print(f"[PASS] Top rush station matches: {db_top_station} ({db_top_count} trips)")

    # 3. Verify filter partition completeness (member + casual == total)
    member_trips = int(kpi_df.loc[kpi_df["member_casual"] == "member", "total_trips"].sum())
    casual_trips = int(kpi_df.loc[kpi_df["member_casual"] == "casual", "total_trips"].sum())
    assert member_trips + casual_trips == db_total
    print(f"[PASS] Rider filter sums cleanly: {member_trips:,} (member) + {casual_trips:,} (casual) = {db_total:,}")


if __name__ == "__main__":
    verify()