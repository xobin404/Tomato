"""
database.py
===========
专注数据持久化层。

表设计
------
sessions 表：
    id              INTEGER PRIMARY KEY
    started_at      INTEGER    -- Unix 时间戳（秒）
    ended_at        INTEGER    -- 结束时间戳
    duration_sec    INTEGER    -- 实际专注秒数（不含暂停）
    planned_sec     INTEGER    -- 计划秒数
    completed       INTEGER    -- 1=完整完成，0=中途放弃
    phase           TEXT       -- 'focus' / 'short_break' / 'long_break'
    label           TEXT       -- 用户可选备注（暂未暴露 UI）
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, List, Optional

from .paths import DB_PATH, ensure_dirs


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------
@dataclass
class SessionRow:
    id: int
    started_at: int
    ended_at: int
    duration_sec: int
    planned_sec: int
    completed: int
    phase: str
    label: Optional[str]


# ---------------------------------------------------------------------------
# 连接管理
# ---------------------------------------------------------------------------
def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    # 关键：开启外键 + WAL 模式（更安全 + 并发读友好）
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def get_conn():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 初始化
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    INTEGER NOT NULL,
    ended_at      INTEGER NOT NULL,
    duration_sec  INTEGER NOT NULL,
    planned_sec   INTEGER NOT NULL,
    completed     INTEGER NOT NULL DEFAULT 0,
    phase         TEXT    NOT NULL DEFAULT 'focus',
    label         TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_started_at ON sessions(started_at);
CREATE INDEX IF NOT EXISTS idx_sessions_phase      ON sessions(phase);

-- 待办
CREATE TABLE IF NOT EXISTS todos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    text          TEXT    NOT NULL,
    done          INTEGER NOT NULL DEFAULT 0,
    created_at    INTEGER NOT NULL,
    finished_at   INTEGER
);
CREATE INDEX IF NOT EXISTS idx_todos_done       ON todos(done);
CREATE INDEX IF NOT EXISTS idx_todos_created_at ON todos(created_at);

-- 休息板块条目（标题 + 目标软件路径或 URL）
CREATE TABLE IF NOT EXISTS break_items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT    NOT NULL,
    target        TEXT    NOT NULL,         -- 本地 .exe/.lnk 路径，或 http(s)://
    note          TEXT,
    sort_order    INTEGER NOT NULL DEFAULT 0,
    created_at    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_break_items_sort ON break_items(sort_order);

-- 日记元数据（正文存为独立 .md 文件）
CREATE TABLE IF NOT EXISTS diary_meta (
    date          TEXT    PRIMARY KEY,      -- 'YYYY-MM-DD'
    title         TEXT,
    file_path     TEXT    NOT NULL,         -- 相对 data/ 的路径
    created_at    INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL
);
"""


def init_db() -> None:
    """启动时调用：建表（如果不存在）。"""
    with get_conn() as conn:
        conn.executescript(SCHEMA)


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------
def insert_session(
    *,
    started_at: int,
    ended_at: int,
    duration_sec: int,
    planned_sec: int,
    completed: bool,
    phase: str,
    label: Optional[str] = None,
) -> int:
    """插入一条 session 记录，返回新行的 id。"""
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO sessions
                (started_at, ended_at, duration_sec, planned_sec, completed, phase, label)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                started_at,
                ended_at,
                duration_sec,
                planned_sec,
                1 if completed else 0,
                phase,
                label,
            ),
        )
        return int(cur.lastrowid)


def list_sessions(limit: int = 200) -> List[SessionRow]:
    """按时间倒序获取最近 N 条。"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [SessionRow(**dict(r)) for r in rows]


# ---------------------------------------------------------------------------
# 统计聚合
# ---------------------------------------------------------------------------
def _range_start(scope: str, now: Optional[datetime] = None) -> int:
    """返回统计范围的起始 Unix 时间戳（秒）。"""
    now = now or datetime.now()
    if scope == "today":
        start = datetime(now.year, now.month, now.day)
    elif scope == "week":
        # 周一为一周开始
        start = datetime(now.year, now.month, now.day) - timedelta(days=now.weekday())
    elif scope == "month":
        start = datetime(now.year, now.month, 1)
    else:
        raise ValueError(f"unknown scope: {scope}")
    return int(start.timestamp())


@dataclass
class Stats:
    total_focus_sec: int
    pomodoro_count: int       # 完成的番茄数（>= 1 分钟算一个）
    session_count: int        # 所有专注 session 条数


def aggregate(scope: str = "today", now: Optional[datetime] = None) -> Stats:
    """
    统计指定范围内的：
    - 累计专注秒数（completed=1 且 phase='focus'）
    - 番茄数（每条记录算一个）
    - 专注 session 总条数
    """
    since = _range_start(scope, now)
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(duration_sec), 0) AS total_sec,
                COALESCE(SUM(CASE WHEN completed = 1 AND phase = 'focus'
                                  THEN 1 ELSE 0 END), 0) AS pomos,
                COUNT(*) AS sessions
            FROM sessions
            WHERE started_at >= ? AND phase = 'focus'
            """,
            (since,),
        ).fetchone()
    return Stats(
        total_focus_sec=int(row["total_sec"] or 0),
        pomodoro_count=int(row["pomos"] or 0),
        session_count=int(row["sessions"] or 0),
    )


def daily_focus_seconds(days: int = 7, now: Optional[datetime] = None) -> List[tuple]:
    """
    返回最近 N 天（按日聚合）的 (date_str, focus_seconds)。
    用于统计页面的迷你柱状图。
    """
    now = now or datetime.now()
    start = datetime(now.year, now.month, now.day) - timedelta(days=days - 1)
    start_ts = int(start.timestamp())
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT started_at, duration_sec
            FROM sessions
            WHERE started_at >= ? AND phase = 'focus' AND completed = 1
            """,
            (start_ts,),
        ).fetchall()
    # 按日期聚合
    bucket: dict = {}
    for r in rows:
        d = datetime.fromtimestamp(int(r["started_at"])).strftime("%Y-%m-%d")
        bucket[d] = bucket.get(d, 0) + int(r["duration_sec"])
    out: List[tuple] = []
    for i in range(days):
        d = (start + timedelta(days=i)).strftime("%Y-%m-%d")
        out.append((d, bucket.get(d, 0)))
    return out


# ===========================================================================
# 待办 (todos)
# ===========================================================================
@dataclass
class TodoRow:
    id: int
    text: str
    done: int
    created_at: int
    finished_at: Optional[int]


def list_todos(include_done: bool = True) -> List[TodoRow]:
    """所有待办（默认含已完成）；按 未完成在前 + id 倒序 排序。"""
    with get_conn() as conn:
        if include_done:
            rows = conn.execute(
                "SELECT * FROM todos ORDER BY done ASC, id DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM todos WHERE done = 0 ORDER BY id DESC"
            ).fetchall()
    return [TodoRow(**dict(r)) for r in rows]


def add_todo(text: str) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO todos (text, done, created_at) VALUES (?, 0, ?)",
            (text.strip(), int(time.time())),
        )
        return int(cur.lastrowid)


def toggle_todo(todo_id: int, done: bool) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE todos SET done = ?, finished_at = ? WHERE id = ?",
            (1 if done else 0, int(time.time()) if done else None, todo_id),
        )


def delete_todo(todo_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))


def clear_done_todos() -> int:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM todos WHERE done = 1")
        return cur.rowcount


# ===========================================================================
# 休息板块 (break_items)
# ===========================================================================
@dataclass
class BreakItemRow:
    id: int
    title: str
    target: str
    note: Optional[str]
    sort_order: int
    created_at: int


def list_break_items() -> List[BreakItemRow]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM break_items ORDER BY sort_order ASC, id ASC"
        ).fetchall()
    return [BreakItemRow(**dict(r)) for r in rows]


def add_break_item(title: str, target: str, note: str = "") -> int:
    with get_conn() as conn:
        # sort_order 插到末尾
        cur = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM break_items")
        max_order = int(cur.fetchone()[0] or 0)
        cur = conn.execute(
            "INSERT INTO break_items (title, target, note, sort_order, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (title.strip(), target.strip(), note.strip() or None,
             max_order + 1, int(time.time())),
        )
        return int(cur.lastrowid)


def update_break_item(item_id: int, title: str, target: str,
                      note: str = "") -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE break_items SET title=?, target=?, note=? WHERE id=?",
            (title.strip(), target.strip(), note.strip() or None, item_id),
        )


def delete_break_item(item_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM break_items WHERE id = ?", (item_id,))


# ===========================================================================
# 日记 (diary)
# ===========================================================================
@dataclass
class DiaryMeta:
    date: str
    title: Optional[str]
    file_path: str
    created_at: int
    updated_at: int


def list_diaries(limit: int = 365) -> List[DiaryMeta]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM diary_meta ORDER BY date DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [DiaryMeta(**dict(r)) for r in rows]


def get_diary(date_str: str) -> Optional[DiaryMeta]:
    with get_conn() as conn:
        r = conn.execute(
            "SELECT * FROM diary_meta WHERE date = ?", (date_str,)
        ).fetchone()
    return DiaryMeta(**dict(r)) if r else None


def upsert_diary(date_str: str, title: Optional[str],
                 file_path: str, body: str = "") -> None:
    """
    保存日记：若不存在则插入，否则更新。`body` 会被写入文件。
    返回 (created_new, full_path)。
    """
    from .paths import DATA_DIR
    now = int(time.time())
    full_path = DATA_DIR / file_path
    full_path.parent.mkdir(parents=True, exist_ok=True)

    # 写入 Markdown 文件（不覆盖不存在的内容，仅当 body 非空时）
    if body:
        full_path.write_text(body, encoding="utf-8")

    with get_conn() as conn:
        # diary_meta 的主键是 date（不是 id）
        existing = conn.execute(
            "SELECT date FROM diary_meta WHERE date = ?", (date_str,)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE diary_meta SET title=?, file_path=?, updated_at=? WHERE date=?",
                (title, file_path, now, date_str),
            )
            created = False
        else:
            conn.execute(
                "INSERT INTO diary_meta (date, title, file_path, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (date_str, title, file_path, now, now),
            )
            created = True
            # 如果没 body 也写出空文件（用户能直接打开编辑）
            if not body:
                full_path.write_text(
                    f"# {title or date_str}\n\n", encoding="utf-8"
                )
    return created  # type: ignore[return-value]


def read_diary_body(file_path: str) -> str:
    from .paths import DATA_DIR
    p = DATA_DIR / file_path
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8")

