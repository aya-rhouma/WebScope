import sqlite3

from history_db import HistoryDatabase


def test_history_schema_and_transaction_round_trip(tmp_path):
    database = HistoryDatabase(tmp_path / "history.sqlite3")
    transaction_id = database.record_transaction(
        {
            "method": "GET",
            "url": "http://127.0.0.1:8000/api/products",
            "request_http_version": "HTTP/1.1",
            "headers": {"Accept": "application/json"},
            "body": "",
            "status": 200,
            "status_label": "OK",
            "response_http_version": "HTTP/1.1",
            "response_headers": {"Content-Type": "application/json"},
            "response_body": '{"products":[]}',
            "response_body_size": 16,
            "duration_ms": 3.2,
            "origin": "serveur",
            "cache_status": "MISS",
            "cache_key": "myhttp:test",
            "proxy": "127.0.0.1:8888",
        }
    )

    transactions = database.recent_transactions()
    assert transaction_id > 0
    assert len(transactions) == 1
    assert transactions[0]["method"] == "GET"
    assert transactions[0]["status"] == 200
    assert transactions[0]["response_headers"] == {"Content-Type": "application/json"}
    assert transactions[0]["cache_status"] == "MISS"

    with sqlite3.connect(tmp_path / "history.sqlite3") as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {"requests", "responses", "transactions", "cache_events"} <= tables


def test_history_persists_after_database_reopen(tmp_path):
    database_path = tmp_path / "history.sqlite3"
    first_database = HistoryDatabase(database_path)
    transaction_id = first_database.record_transaction({
        "method": "GET",
        "url": "http://127.0.0.1:8000/api/products",
        "headers": {},
        "body": "",
        "status": 200,
        "status_label": "OK",
        "response_headers": {"Cache-Control": "public, max-age=30"},
        "response_body": '{"products":[]}',
        "duration_ms": 4.5,
        "cache_status": "MISS",
    })

    reopened_database = HistoryDatabase(database_path)
    transactions = reopened_database.recent_transactions()
    assert len(transactions) == 1
    assert transactions[0]["id"] == transaction_id
    assert transactions[0]["response_headers"]["Cache-Control"] == "public, max-age=30"
