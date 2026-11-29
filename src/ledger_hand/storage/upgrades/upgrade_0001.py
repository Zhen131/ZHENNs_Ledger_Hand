"""这个文件是第 1 号升级：把空文件变成版本 1 的小账。

建三张表：
- passages：存一段话的买卖时记一行，放这段话的指纹和存的时刻。
- trades：每笔存下的买卖一行。放记录的每个字段、编号，
  另放建立和最后修改的时刻、来自哪段话。导出的时刻没导出前是空的。
- confirmed_coins：用户确认过的每个币的符号，和第一次存的时刻。

数字和时间都照账本的写法存成文字，绝不用浮点数。
记账用的时刻一律存 UTC，精确到微秒。place 记行是按什么顺序存的。
表是严格的（STRICT），类型不对的值会被拒。

提交之后永不改。
"""

NUMBER = 1

STATEMENTS = (
    """CREATE TABLE passages (
    place INTEGER PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    saved_at TEXT NOT NULL
) STRICT""",
    "CREATE INDEX passages_by_fingerprint ON passages (fingerprint)",
    """CREATE TABLE trades (
    place INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    passage INTEGER NOT NULL REFERENCES passages (place),
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    coin TEXT NOT NULL,
    quantity TEXT NOT NULL,
    price TEXT NOT NULL,
    total TEXT NOT NULL,
    derived TEXT CHECK (derived IN ('quantity', 'price', 'total')),
    fee TEXT NOT NULL,
    fee_coin TEXT NOT NULL,
    occurred TEXT NOT NULL,
    time_precision TEXT NOT NULL CHECK (time_precision IN ('day', 'minute', 'second')),
    time_zone TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    platform TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    exported_at TEXT
) STRICT""",
    "CREATE INDEX trades_by_passage ON trades (passage)",
    """CREATE TABLE confirmed_coins (
    symbol TEXT PRIMARY KEY NOT NULL,
    confirmed_at TEXT NOT NULL
) STRICT""",
)
