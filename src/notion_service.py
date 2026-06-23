"""Centralized Notion API access (data_sources): read, write, retry, property extraction."""
import time

from notion_client import Client
from notion_client.errors import APIResponseError

from src.config import NOTION_API_TOKEN

# Single Notion client for the whole application
_client = Client(auth=NOTION_API_TOKEN)

# Cache database_id -> data_source_id (avoids an API call on each query)
_data_source_cache: dict[str, str] = {}

# Retry/backoff: Notion limits to ~3 req/s per integration (HTTP 429).
_MAX_RETRIES = 3
_BACKOFF_BASE = 1.0


def _retryable_status(status: int | None) -> bool:
    """429 (rate limit) and 5xx (server errors) are retryable."""
    return status == 429 or (status is not None and status >= 500)


def _call(fn):
    """Run a Notion call with exponential backoff on 429/5xx."""
    for attempt in range(_MAX_RETRIES):
        try:
            return fn()
        except APIResponseError as e:
            if attempt < _MAX_RETRIES - 1 and _retryable_status(getattr(e, "status", None)):
                time.sleep(_BACKOFF_BASE * 2**attempt)
            else:
                raise


def get_data_source_id(database_id: str) -> str:
    """Resolve a database's data source id (cached)."""
    if database_id not in _data_source_cache:
        db = _call(lambda: _client.databases.retrieve(database_id=database_id))
        _data_source_cache[database_id] = db["data_sources"][0]["id"]
    return _data_source_cache[database_id]


def to_number(val) -> float | None:
    """Coerce a Notion value to a number. Handles numbers stored as text ("6", "6.5",
    "6 kg"): without this an isinstance check would drop them and the row would be
    silently ignored."""
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return val
    if isinstance(val, str):
        try:
            return float(val.strip().replace(",", ".").split()[0])
        except (ValueError, IndexError):
            return None
    return None


def extract_value(prop: dict):
    """Extract the Python value of a Notion property, whatever its type."""
    t = prop["type"]
    if t == "title":
        return "".join(rt["plain_text"] for rt in prop["title"])
    if t == "rich_text":
        return "".join(rt["plain_text"] for rt in prop["rich_text"])
    if t == "number":
        return prop["number"]
    if t == "select":
        return prop["select"]["name"] if prop["select"] else None
    if t == "multi_select":
        return [s["name"] for s in prop["multi_select"]]
    if t == "date":
        return prop["date"]["start"] if prop["date"] else None
    if t == "email":
        return prop["email"]
    if t == "formula":
        f = prop["formula"]
        return f.get(f["type"])
    if t == "rollup":
        r = prop["rollup"]
        if r["type"] == "array":
            return [extract_value(item) for item in r["array"]]
        return r.get(r["type"])
    if t == "relation":
        return [rel["id"] for rel in prop["relation"]]
    return str(prop.get(t))


def page_to_dict(page: dict) -> dict:
    """Convert a Notion page into a dict {property_name: value}."""
    return {key: extract_value(val) for key, val in page["properties"].items()}


def query_database(database_id: str) -> list[dict]:
    """Read all pages of a database and return a list of extracted dicts.

    Handles pagination automatically.
    """
    ds_id = get_data_source_id(database_id)
    rows: list[dict] = []
    start_cursor = None
    while True:
        kwargs = {"data_source_id": ds_id}
        if start_cursor:
            kwargs["start_cursor"] = start_cursor
        response = _call(lambda: _client.data_sources.query(**kwargs))
        rows.extend(page_to_dict(p) for p in response["results"])
        if not response.get("has_more"):
            break
        start_cursor = response.get("next_cursor")
    return rows


def create_page(database_id: str, properties: dict) -> dict:
    """Create a page in a Notion database. Returns the created page."""
    ds_id = get_data_source_id(database_id)
    return _call(lambda: _client.pages.create(
        parent={"data_source_id": ds_id},
        properties=properties,
    ))
