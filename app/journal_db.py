import sqlite3
from pathlib import Path

from flask import g, current_app


def get_db():
    if "journal_db" not in g:
        g.journal_db = sqlite3.connect(
            current_app.config["JOURNAL_DATABASE"],
            timeout=5
        )

        g.journal_db.row_factory = sqlite3.Row
        g.journal_db.execute("PRAGMA foreign_keys = ON")

    return g.journal_db


def close_db(error=None):
    db = g.pop("journal_db", None)

    if db is not None:
        db.close()


def init_db():
    db = get_db()

    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY NOT NULL,

            display_name TEXT NOT NULL
                CHECK(length(display_name) BETWEEN 1 AND 40),

            email TEXT NOT NULL COLLATE NOCASE UNIQUE,

            password_hash TEXT NOT NULL,

            created_at TEXT NOT NULL DEFAULT (
                strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
            )
        );
        CREATE TABLE IF NOT EXISTS journal_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            account_id TEXT NOT NULL DEFAULT 'demo',

            stock_code TEXT NOT NULL
                CHECK(length(stock_code) BETWEEN 4 AND 7),

            stock_name TEXT NOT NULL,

            trade_date TEXT NOT NULL
                CHECK(length(trade_date) = 10),

            side TEXT NOT NULL
                CHECK(side IN ('BUY', 'SELL')),

            unit_price_micros INTEGER NOT NULL
                CHECK(
                    unit_price_micros
                    BETWEEN 1 AND 999999999999999
                ),

            quantity INTEGER NOT NULL
                CHECK(quantity BETWEEN 1 AND 1000000000),

            strategy TEXT NOT NULL DEFAULT '',

            reason TEXT NOT NULL DEFAULT '',

            note TEXT NOT NULL DEFAULT '',

            created_at TEXT NOT NULL DEFAULT (
                strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
            ),

            updated_at TEXT NOT NULL DEFAULT (
                strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
            )
        );

        CREATE INDEX IF NOT EXISTS idx_journal_account_date
        ON journal_trades(account_id, trade_date, id);

        CREATE INDEX IF NOT EXISTS idx_journal_account_stock
        ON journal_trades(account_id, stock_code, trade_date, id);

        CREATE TABLE IF NOT EXISTS radar_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            account_id TEXT NOT NULL,

            stock_code TEXT NOT NULL
                CHECK(length(stock_code) BETWEEN 4 AND 7),

            stock_name TEXT NOT NULL,

            metric TEXT NOT NULL
                CHECK(metric IN (
                    'close_price',
                    'period_return_pct',
                    'ma20_gap_pct'
                )),

            operator TEXT NOT NULL
                CHECK(operator IN ('gt', 'gte', 'lt', 'lte')),

            threshold REAL NOT NULL
                CHECK(threshold BETWEEN -1000000000000 AND 1000000000000),

            period TEXT NOT NULL DEFAULT '3mo'
                CHECK(period IN ('1mo', '3mo', '6mo', '1y')),

            last_result TEXT NOT NULL DEFAULT 'pending'
                CHECK(last_result IN (
                    'pending',
                    'met',
                    'not_met',
                    'unavailable',
                    'error'
                )),

            last_actual_value REAL,

            last_data_date TEXT,

            last_source TEXT NOT NULL DEFAULT '',

            last_error TEXT NOT NULL DEFAULT '',

            last_checked_at TEXT,

            created_at TEXT NOT NULL DEFAULT (
                strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
            ),

            FOREIGN KEY(account_id)
                REFERENCES users(id) ON DELETE CASCADE,

            UNIQUE(
                account_id,
                stock_code,
                metric,
                operator,
                threshold,
                period
            )
        );

        CREATE INDEX IF NOT EXISTS idx_radar_account
        ON radar_rules(account_id, id);

        CREATE TABLE IF NOT EXISTS chat_conversations (
            id TEXT PRIMARY KEY NOT NULL,

            account_id TEXT NOT NULL,

            title TEXT NOT NULL DEFAULT '新研究對話',

            created_at TEXT NOT NULL DEFAULT (
                strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
            ),

            updated_at TEXT NOT NULL DEFAULT (
                strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
            ),

            FOREIGN KEY(account_id)
                REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_chat_account_updated
        ON chat_conversations(account_id, updated_at DESC);

        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            conversation_id TEXT NOT NULL,

            role TEXT NOT NULL
                CHECK(role IN ('user', 'assistant')),

            content TEXT NOT NULL,

            tool_calls TEXT NOT NULL DEFAULT '[]',

            status TEXT NOT NULL DEFAULT 'ok'
                CHECK(status IN ('ok', 'pending', 'error')),

            elapsed_ms INTEGER,

            created_at TEXT NOT NULL DEFAULT (
                strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
            ),

            FOREIGN KEY(conversation_id)
                REFERENCES chat_conversations(id)
                ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_chat_messages_conversation
        ON chat_messages(conversation_id, id);

    """)

    db.commit()


def init_app(app):
    Path(app.config["JOURNAL_DATABASE"]).parent.mkdir(
        parents=True,
        exist_ok=True
    )

    app.teardown_appcontext(close_db)

    with app.app_context():
        init_db()