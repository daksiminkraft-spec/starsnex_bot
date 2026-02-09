import aiosqlite
from datetime import datetime, date, timedelta
from typing import Optional
import json

DB_PATH = "starsnex.db"

def _iso(d: date) -> str:
    return d.isoformat()

def _utc_now() -> datetime:
    return datetime.utcnow()

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            stars INTEGER NOT NULL DEFAULT 0,
            banned_until TEXT DEFAULT NULL,
            last_submit_at TEXT DEFAULT NULL
        );
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS daily_task(
            day TEXT PRIMARY KEY,
            task_text TEXT NOT NULL
        );
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS user_day(
            user_id INTEGER NOT NULL,
            day TEXT NOT NULL,
            task_text TEXT NOT NULL,
            rerolled INTEGER NOT NULL DEFAULT 0,
            submitted INTEGER NOT NULL DEFAULT 0,
            awarded INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, day)
        );
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS submissions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            day TEXT NOT NULL,
            task_text TEXT NOT NULL,
            photo_file_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
        );
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        );
        """)

        # --- партнёры дня (4 ссылки) ---
        await db.execute("""
        CREATE TABLE IF NOT EXISTS daily_partners(
            day TEXT PRIMARY KEY,
            partners_json TEXT NOT NULL
        );
        """)

        # --- прогресс gate пользователя: [p1,p2,p3,p4] ---
        await db.execute("""
        CREATE TABLE IF NOT EXISTS gate_progress(
            user_id INTEGER NOT NULL,
            day TEXT NOT NULL,
            progress_json TEXT NOT NULL,
            passed INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(user_id, day)
        );
        """)

        await db.commit()

async def upsert_user(user_id: int, username: str | None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        INSERT INTO users(user_id, username) VALUES(?, ?)
        ON CONFLICT(user_id) DO UPDATE SET username=excluded.username;
        """, (user_id, username))
        await db.commit()

async def get_stars(user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT stars FROM users WHERE user_id=?", (user_id,))
        row = await cur.fetchone()
        return int(row[0]) if row else 0

async def add_stars(user_id: int, delta: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET stars=MAX(0, stars + ?) WHERE user_id=?", (delta, user_id))
        await db.commit()

async def set_ban(user_id: int, days: int):
    until = (_utc_now() + timedelta(days=days)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET banned_until=? WHERE user_id=?", (until, user_id))
        await db.commit()

async def is_banned(user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT banned_until FROM users WHERE user_id=?", (user_id,))
        row = await cur.fetchone()
        if not row or not row[0]:
            return False
        try:
            until = datetime.fromisoformat(row[0])
        except Exception:
            return False
        return _utc_now() < until

async def set_daily_task(day: date, task_text: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        INSERT INTO daily_task(day, task_text) VALUES(?, ?)
        ON CONFLICT(day) DO UPDATE SET task_text=excluded.task_text;
        """, (_iso(day), task_text))
        await db.commit()

async def get_daily_task(day: date) -> Optional[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT task_text FROM daily_task WHERE day=?", (_iso(day),))
        row = await cur.fetchone()
        return row[0] if row else None

async def ensure_user_day(user_id: int, day: date, task_text: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        INSERT INTO user_day(user_id, day, task_text) VALUES(?, ?, ?)
        ON CONFLICT(user_id, day) DO NOTHING;
        """, (user_id, _iso(day), task_text))
        await db.commit()

async def get_user_day(user_id: int, day: date):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
        SELECT user_id, day, task_text, rerolled, submitted, awarded
        FROM user_day WHERE user_id=? AND day=?
        """, (user_id, _iso(day)))
        return await cur.fetchone()

async def set_user_task(user_id: int, day: date, task_text: str, rerolled: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        INSERT INTO user_day(user_id, day, task_text, rerolled) VALUES(?, ?, ?, ?)
        ON CONFLICT(user_id, day) DO UPDATE SET task_text=excluded.task_text, rerolled=excluded.rerolled;
        """, (user_id, _iso(day), task_text, rerolled))
        await db.commit()

async def mark_submitted(user_id: int, day: date):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE user_day SET submitted=1 WHERE user_id=? AND day=?", (user_id, _iso(day)))
        await db.commit()

async def mark_awarded(user_id: int, day: date):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE user_day SET awarded=1 WHERE user_id=? AND day=?", (user_id, _iso(day)))
        await db.commit()

async def add_submission(user_id: int, day: date, task_text: str, photo_file_id: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
        INSERT INTO submissions(user_id, day, task_text, photo_file_id) VALUES(?, ?, ?, ?)
        """, (user_id, _iso(day), task_text, photo_file_id))
        await db.commit()
        return cur.lastrowid

async def get_submission(sub_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
        SELECT id, user_id, day, task_text, photo_file_id, status
        FROM submissions WHERE id=?
        """, (sub_id,))
        return await cur.fetchone()

async def set_submission_status(sub_id: int, status: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE submissions SET status=? WHERE id=?", (status, sub_id))
        await db.commit()

async def get_last_submission_for_day(user_id: int, day: date):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
        SELECT id, status FROM submissions
        WHERE user_id=? AND day=?
        ORDER BY id DESC LIMIT 1
        """, (user_id, _iso(day)))
        return await cur.fetchone()

async def set_last_submit_at(user_id: int, dt: datetime):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET last_submit_at=? WHERE user_id=?", (dt.isoformat(), user_id))
        await db.commit()

async def get_last_submit_at(user_id: int) -> Optional[datetime]:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT last_submit_at FROM users WHERE user_id=?", (user_id,))
        row = await cur.fetchone()
        if not row or not row[0]:
            return None
        try:
            return datetime.fromisoformat(row[0])
        except Exception:
            return None

async def all_user_ids() -> list[int]:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT user_id FROM users")
        rows = await cur.fetchall()
        return [int(r[0]) for r in rows]

async def create_withdrawal(user_id: int, amount: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
        INSERT INTO withdrawals(user_id, amount, status, created_at)
        VALUES(?, ?, 'pending', ?)
        """, (user_id, amount, _utc_now().isoformat()))
        await db.commit()
        return cur.lastrowid

async def get_withdrawal(w_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
        SELECT id, user_id, amount, status, created_at
        FROM withdrawals WHERE id=?
        """, (w_id,))
        return await cur.fetchone()

async def set_withdrawal_status(w_id: int, status: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE withdrawals SET status=? WHERE id=?", (status, w_id))
        await db.commit()

# ---- партнёры дня ----

async def set_daily_partners(day: date, partners: list[str]):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        INSERT INTO daily_partners(day, partners_json) VALUES(?, ?)
        ON CONFLICT(day) DO UPDATE SET partners_json=excluded.partners_json
        """, (_iso(day), json.dumps(partners, ensure_ascii=False)))
        await db.commit()

async def get_daily_partners(day: date) -> Optional[list[str]]:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT partners_json FROM daily_partners WHERE day=?", (_iso(day),))
        row = await cur.fetchone()
        if not row:
            return None
        try:
            arr = json.loads(row[0])
            return arr if isinstance(arr, list) else None
        except Exception:
            return None

# ---- gate прогресс ----

async def gate_get(user_id: int, day: date) -> tuple[list[int], int]:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
        SELECT progress_json, passed FROM gate_progress
        WHERE user_id=? AND day=?
        """, (user_id, _iso(day)))
        row = await cur.fetchone()
        if not row:
            return [0,0,0,0], 0
        try:
            prog = json.loads(row[0])
            if not (isinstance(prog, list) and len(prog) == 4):
                prog = [0,0,0,0]
        except Exception:
            prog = [0,0,0,0]
        return [int(x) for x in prog], int(row[1])

async def gate_set(user_id: int, day: date, progress: list[int], passed: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        INSERT INTO gate_progress(user_id, day, progress_json, passed)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(user_id, day) DO UPDATE SET
            progress_json=excluded.progress_json,
            passed=excluded.passed
        """, (user_id, _iso(day), json.dumps(progress), int(passed)))
        await db.commit()
