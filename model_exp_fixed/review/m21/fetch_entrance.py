from fetch import get

URL = "https://data.ny.gov/resource/i9wp-a4ja.csv?$limit=5000&$order=complex_id,gtfs_stop_id,entrance_longitude,entrance_latitude,entrance_type"
if __name__ == "__main__":
    get("entrances.csv", URL)
