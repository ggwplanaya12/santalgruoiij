from __future__ import annotations

import secrets
import string
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import aiosqlite


_CODE_ALPHABET = string.ascii_lowercase + string.digits


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _generate_game_code(length: int = 8) -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(length))


@dataclass(frozen=True)
class UserRecord:
    telegram_id: int
    username: str | None
    first_name: str
    last_name: str
    has_started: bool
    created_at: str
    updated_at: str

    @property
    def full_name(self) -> str:
        parts = [p for p in (self.first_name, self.last_name) if p]
        if parts:
            return " ".join(parts)
        if self.username:
            return f"@{self.username}"
        return f"Пользователь {self.telegram_id}"


@dataclass(frozen=True)
class GameRecord:
    id: int
    game_code: str
    creator_id: int
    title: str
    budget_text: str
    budget_min: int
    budget_max: int
    gift_date: str  # YYYY-MM-DD
    description: str
    status: str  # open | drawn | finished | cancelled
    is_registration_open: bool
    reminder_3d_sent: bool
    reminder_0d_sent: bool
    created_at: str
    drawn_at: str | None
    finished_at: str | None


@dataclass(frozen=True)
class ParticipantRecord:
    id: int
    game_id: int
    telegram_id: int
    display_name: str
    wishlist: str
    status: str  # confirmed
    joined_at: str
    username: str | None = None


@dataclass(frozen=True)
class InvitationRecord:
    id: int
    game_id: int
    invited_by: int
    target_telegram_id: int | None
    target_username: str | None
    status: str  # pending | accepted | declined | cancelled
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AssignmentDetail:
    game_id: int
    giver_telegram_id: int
    giver_name: str
    giver_username: str | None
    receiver_telegram_id: int
    receiver_name: str
    receiver_wishlist: str
    receiver_username: str | None


class Database:
    """Асинхронный слой работы с SQLite через aiosqlite."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("База данных не инициализирована. Вызовите await db.init().")
        return self._conn

    async def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON;")
        await self._conn.execute("PRAGMA journal_mode = WAL;")
        await self._conn.execute("PRAGMA synchronous = NORMAL;")
        await self._create_schema()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def _create_schema(self) -> None:
        await self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT NOT NULL DEFAULT '',
                last_name TEXT NOT NULL DEFAULT '',
                has_started INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);

            CREATE TABLE IF NOT EXISTS games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_code TEXT NOT NULL UNIQUE,
                creator_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                budget_text TEXT NOT NULL,
                budget_min INTEGER NOT NULL,
                budget_max INTEGER NOT NULL,
                gift_date TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK(status IN ('open', 'drawn', 'finished', 'cancelled')),
                is_registration_open INTEGER NOT NULL DEFAULT 1,
                reminder_3d_sent INTEGER NOT NULL DEFAULT 0,
                reminder_0d_sent INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                drawn_at TEXT,
                finished_at TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_games_creator ON games(creator_id);
            CREATE INDEX IF NOT EXISTS idx_games_status ON games(status);

            CREATE TABLE IF NOT EXISTS participants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                telegram_id INTEGER NOT NULL,
                display_name TEXT NOT NULL,
                wishlist TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'confirmed'
                    CHECK(status IN ('confirmed')),
                joined_at TEXT NOT NULL,
                UNIQUE(game_id, telegram_id)
            );

            CREATE INDEX IF NOT EXISTS idx_participants_game ON participants(game_id);
            CREATE INDEX IF NOT EXISTS idx_participants_user ON participants(telegram_id);

            CREATE TABLE IF NOT EXISTS invitations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                invited_by INTEGER NOT NULL,
                target_telegram_id INTEGER,
                target_username TEXT,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'accepted', 'declined', 'cancelled')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_invitations_game ON invitations(game_id);
            CREATE INDEX IF NOT EXISTS idx_invitations_tid ON invitations(target_telegram_id);
            CREATE INDEX IF NOT EXISTS idx_invitations_uname ON invitations(target_username);

            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                giver_telegram_id INTEGER NOT NULL,
                receiver_telegram_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                CHECK(giver_telegram_id != receiver_telegram_id),
                UNIQUE(game_id, giver_telegram_id),
                UNIQUE(game_id, receiver_telegram_id)
            );

            CREATE INDEX IF NOT EXISTS idx_assignments_game ON assignments(game_id);
            CREATE INDEX IF NOT EXISTS idx_assignments_pair
                ON assignments(giver_telegram_id, receiver_telegram_id);
            """
        )
        await self.conn.commit()

    @staticmethod
    def _row_to_user(row: aiosqlite.Row) -> UserRecord:
        return UserRecord(
            telegram_id=row["telegram_id"],
            username=row["username"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            has_started=bool(row["has_started"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_game(row: aiosqlite.Row) -> GameRecord:
        return GameRecord(
            id=row["id"],
            game_code=row["game_code"],
            creator_id=row["creator_id"],
            title=row["title"],
            budget_text=row["budget_text"],
            budget_min=row["budget_min"],
            budget_max=row["budget_max"],
            gift_date=row["gift_date"],
            description=row["description"],
            status=row["status"],
            is_registration_open=bool(row["is_registration_open"]),
            reminder_3d_sent=bool(row["reminder_3d_sent"]),
            reminder_0d_sent=bool(row["reminder_0d_sent"]),
            created_at=row["created_at"],
            drawn_at=row["drawn_at"],
            finished_at=row["finished_at"],
        )

    @staticmethod
    def _row_to_participant(row: aiosqlite.Row) -> ParticipantRecord:
        keys = row.keys()
        return ParticipantRecord(
            id=row["id"],
            game_id=row["game_id"],
            telegram_id=row["telegram_id"],
            display_name=row["display_name"],
            wishlist=row["wishlist"],
            status=row["status"],
            joined_at=row["joined_at"],
            username=row["username"] if "username" in keys else None,
        )

    @staticmethod
    def _row_to_invitation(row: aiosqlite.Row) -> InvitationRecord:
        return InvitationRecord(
            id=row["id"],
            game_id=row["game_id"],
            invited_by=row["invited_by"],
            target_telegram_id=row["target_telegram_id"],
            target_username=row["target_username"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # ---------- USERS ----------

    async def upsert_user(
        self,
        telegram_id: int,
        username: str | None,
        first_name: str,
        last_name: str = "",
        has_started: bool = True,
    ) -> UserRecord:
        now = _utc_now_iso()
        norm_username = username.lower().lstrip("@") if username else None

        # Если другой пользователь ранее имел такой же username, очистим устаревший username
        if norm_username:
            await self.conn.execute(
                "UPDATE users SET username = NULL WHERE username = ? AND telegram_id != ?",
                (norm_username, telegram_id),
            )

        await self.conn.execute(
            """
            INSERT INTO users (telegram_id, username, first_name, last_name, has_started, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                last_name = excluded.last_name,
                has_started = CASE WHEN users.has_started = 1 THEN 1 ELSE excluded.has_started END,
                updated_at = excluded.updated_at
            """,
            (telegram_id, norm_username, first_name or "", last_name or "", int(has_started), now, now),
        )
        await self.conn.commit()
        user = await self.get_user_by_id(telegram_id)
        assert user is not None
        return user

    async def get_user_by_id(self, telegram_id: int) -> UserRecord | None:
        async with self.conn.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_user(row) if row else None

    async def get_user_by_username(self, username: str) -> UserRecord | None:
        norm = username.lower().lstrip("@")
        async with self.conn.execute(
            "SELECT * FROM users WHERE username = ?", (norm,)
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_user(row) if row else None

    # ---------- GAMES ----------

    async def create_game(
        self,
        *,
        creator_id: int,
        title: str,
        budget_text: str,
        budget_min: int,
        budget_max: int,
        gift_date: str,
        description: str,
        creator_display_name: str,
    ) -> GameRecord:
        now = _utc_now_iso()
        game_code = _generate_game_code()
        for _ in range(10):
            existing = await self.get_game_by_code(game_code)
            if existing is None:
                break
            game_code = _generate_game_code()

        await self.conn.execute("BEGIN")
        try:
            cur = await self.conn.execute(
                """
                INSERT INTO games (
                    game_code, creator_id, title, budget_text, budget_min, budget_max,
                    gift_date, description, status, is_registration_open, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', 1, ?)
                """,
                (
                    game_code,
                    creator_id,
                    title,
                    budget_text,
                    budget_min,
                    budget_max,
                    gift_date,
                    description,
                    now,
                ),
            )
            game_id = cur.lastrowid
            assert game_id is not None

            await self.conn.execute(
                """
                INSERT INTO participants (game_id, telegram_id, display_name, wishlist, status, joined_at)
                VALUES (?, ?, ?, '', 'confirmed', ?)
                """,
                (game_id, creator_id, creator_display_name, now),
            )
            await self.conn.commit()
        except Exception:
            await self.conn.rollback()
            raise

        game = await self.get_game_by_id(game_id)
        assert game is not None
        return game

    async def get_game_by_id(self, game_id: int) -> GameRecord | None:
        async with self.conn.execute("SELECT * FROM games WHERE id = ?", (game_id,)) as cur:
            row = await cur.fetchone()
        return self._row_to_game(row) if row else None

    async def get_game_by_code(self, game_code: str) -> GameRecord | None:
        async with self.conn.execute(
            "SELECT * FROM games WHERE game_code = ?", (game_code.strip().lower(),)
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_game(row) if row else None

    async def get_user_games(self, telegram_id: int) -> list[GameRecord]:
        async with self.conn.execute(
            """
            SELECT DISTINCT g.*
            FROM games g
            LEFT JOIN participants p ON p.game_id = g.id
            WHERE g.creator_id = ? OR p.telegram_id = ?
            ORDER BY
                CASE g.status
                    WHEN 'open' THEN 1
                    WHEN 'drawn' THEN 2
                    WHEN 'finished' THEN 3
                    ELSE 4
                END,
                g.created_at DESC
            """,
            (telegram_id, telegram_id),
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_game(r) for r in rows]

    async def update_game_budget(
        self, game_id: int, budget_text: str, budget_min: int, budget_max: int
    ) -> bool:
        cur = await self.conn.execute(
            """
            UPDATE games
            SET budget_text = ?, budget_min = ?, budget_max = ?
            WHERE id = ? AND status = 'open'
            """,
            (budget_text, budget_min, budget_max, game_id),
        )
        await self.conn.commit()
        return cur.rowcount > 0

    async def update_game_date(self, game_id: int, gift_date: str) -> bool:
        cur = await self.conn.execute(
            """
            UPDATE games
            SET gift_date = ?, reminder_3d_sent = 0, reminder_0d_sent = 0
            WHERE id = ? AND status = 'open'
            """,
            (gift_date, game_id),
        )
        await self.conn.commit()
        return cur.rowcount > 0

    async def update_game_title(self, game_id: int, title: str) -> bool:
        cur = await self.conn.execute(
            "UPDATE games SET title = ? WHERE id = ? AND status = 'open'",
            (title, game_id),
        )
        await self.conn.commit()
        return cur.rowcount > 0

    async def update_game_description(self, game_id: int, description: str) -> bool:
        cur = await self.conn.execute(
            "UPDATE games SET description = ? WHERE id = ? AND status = 'open'",
            (description, game_id),
        )
        await self.conn.commit()
        return cur.rowcount > 0

    async def set_game_registration_open(self, game_id: int, is_open: bool) -> bool:
        cur = await self.conn.execute(
            "UPDATE games SET is_registration_open = ? WHERE id = ? AND status = 'open'",
            (int(is_open), game_id),
        )
        await self.conn.commit()
        return cur.rowcount > 0

    async def cancel_game(self, game_id: int) -> bool:
        now = _utc_now_iso()
        await self.conn.execute("BEGIN")
        try:
            cur = await self.conn.execute(
                """
                UPDATE games
                SET status = 'cancelled', is_registration_open = 0, finished_at = ?
                WHERE id = ? AND status = 'open'
                """,
                (now, game_id),
            )
            if cur.rowcount == 0:
                await self.conn.rollback()
                return False
            await self.conn.execute(
                """
                UPDATE invitations
                SET status = 'cancelled', updated_at = ?
                WHERE game_id = ? AND status = 'pending'
                """,
                (now, game_id),
            )
            await self.conn.commit()
            return True
        except Exception:
            await self.conn.rollback()
            raise

    async def finish_game(self, game_id: int) -> bool:
        now = _utc_now_iso()
        cur = await self.conn.execute(
            """
            UPDATE games
            SET status = 'finished', finished_at = ?
            WHERE id = ? AND status = 'drawn'
            """,
            (now, game_id),
        )
        await self.conn.commit()
        return cur.rowcount > 0

    # ---------- PARTICIPANTS ----------

    async def add_participant(
        self,
        game_id: int,
        telegram_id: int,
        display_name: str,
        wishlist: str = "",
        username: str | None = None,
    ) -> ParticipantRecord:
        now = _utc_now_iso()
        norm_username = username.lower().lstrip("@") if username else None

        await self.conn.execute("BEGIN")
        try:
            async with self.conn.execute(
                "SELECT status, is_registration_open FROM games WHERE id = ?", (game_id,)
            ) as cur:
                game_row = await cur.fetchone()
            if game_row is None:
                raise ValueError("Игра не найдена.")
            if game_row["status"] != "open":
                raise ValueError("Нельзя присоединиться: жеребьёвка уже проведена или игра завершена.")

            # Разрешаем принять уже высланное вручную приглашение, даже если публичный набор закрыт,
            # иначе проверяем is_registration_open
            has_invite = False
            if norm_username:
                async with self.conn.execute(
                    """
                    SELECT id FROM invitations
                    WHERE game_id = ? AND status = 'pending'
                      AND (target_telegram_id = ? OR target_username = ?)
                    LIMIT 1
                    """,
                    (game_id, telegram_id, norm_username),
                ) as icur:
                    has_invite = (await icur.fetchone()) is not None
            else:
                async with self.conn.execute(
                    """
                    SELECT id FROM invitations
                    WHERE game_id = ? AND status = 'pending' AND target_telegram_id = ?
                    LIMIT 1
                    """,
                    (game_id, telegram_id),
                ) as icur:
                    has_invite = (await icur.fetchone()) is not None

            if not bool(game_row["is_registration_open"]) and not has_invite:
                raise ValueError("Набор участников в эту игру закрыт организатором.")

            try:
                await self.conn.execute(
                    """
                    INSERT INTO participants (game_id, telegram_id, display_name, wishlist, status, joined_at)
                    VALUES (?, ?, ?, ?, 'confirmed', ?)
                    """,
                    (game_id, telegram_id, display_name, wishlist, now),
                )
            except aiosqlite.IntegrityError as exc:
                raise ValueError("Вы уже участвуете в этой игре.") from exc

            if norm_username:
                await self.conn.execute(
                    """
                    UPDATE invitations
                    SET status = 'accepted', target_telegram_id = ?, updated_at = ?
                    WHERE game_id = ? AND status = 'pending'
                      AND (target_telegram_id = ? OR target_username = ?)
                    """,
                    (telegram_id, now, game_id, telegram_id, norm_username),
                )
            else:
                await self.conn.execute(
                    """
                    UPDATE invitations
                    SET status = 'accepted', target_telegram_id = ?, updated_at = ?
                    WHERE game_id = ? AND status = 'pending' AND target_telegram_id = ?
                    """,
                    (telegram_id, now, game_id, telegram_id),
                )

            await self.conn.commit()
        except Exception:
            await self.conn.rollback()
            raise

        participant = await self.get_participant(game_id, telegram_id)
        assert participant is not None
        return participant

    async def get_participant(self, game_id: int, telegram_id: int) -> ParticipantRecord | None:
        async with self.conn.execute(
            """
            SELECT p.*, u.username
            FROM participants p
            LEFT JOIN users u ON u.telegram_id = p.telegram_id
            WHERE p.game_id = ? AND p.telegram_id = ?
            """,
            (game_id, telegram_id),
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_participant(row) if row else None

    async def get_participants(self, game_id: int) -> list[ParticipantRecord]:
        async with self.conn.execute(
            """
            SELECT p.*, u.username
            FROM participants p
            LEFT JOIN users u ON u.telegram_id = p.telegram_id
            WHERE p.game_id = ?
            ORDER BY p.joined_at ASC, p.id ASC
            """,
            (game_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_participant(r) for r in rows]

    async def count_participants(self, game_id: int) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM participants WHERE game_id = ?", (game_id,)
        ) as cur:
            row = await cur.fetchone()
        return int(row["cnt"]) if row else 0

    async def update_participant_profile(
        self,
        game_id: int,
        telegram_id: int,
        *,
        display_name: str | None = None,
        wishlist: str | None = None,
    ) -> bool:
        fields: list[str] = []
        values: list[object] = []
        if display_name is not None:
            fields.append("display_name = ?")
            values.append(display_name)
        if wishlist is not None:
            fields.append("wishlist = ?")
            values.append(wishlist)
        if not fields:
            return False

        values.extend([game_id, telegram_id, game_id])
        cur = await self.conn.execute(
            f"""
            UPDATE participants
            SET {', '.join(fields)}
            WHERE game_id = ? AND telegram_id = ?
              AND EXISTS (SELECT 1 FROM games WHERE id = ? AND status = 'open')
            """,
            values,
        )
        await self.conn.commit()
        return cur.rowcount > 0

    async def remove_participant(self, game_id: int, telegram_id: int) -> bool:
        """Удаляет участника до жеребьёвки (организатора удалить нельзя)."""
        cur = await self.conn.execute(
            """
            DELETE FROM participants
            WHERE game_id = ? AND telegram_id = ?
              AND EXISTS (
                  SELECT 1 FROM games
                  WHERE id = ? AND status = 'open' AND creator_id != ?
              )
            """,
            (game_id, telegram_id, game_id, telegram_id),
        )
        await self.conn.commit()
        return cur.rowcount > 0

    # ---------- INVITATIONS ----------

    async def create_invitation(
        self,
        *,
        game_id: int,
        invited_by: int,
        target_telegram_id: int | None = None,
        target_username: str | None = None,
    ) -> InvitationRecord:
        now = _utc_now_iso()
        norm_username = target_username.lower().lstrip("@") if target_username else None
        cur = await self.conn.execute(
            """
            INSERT INTO invitations (
                game_id, invited_by, target_telegram_id, target_username, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 'pending', ?, ?)
            """,
            (game_id, invited_by, target_telegram_id, norm_username, now, now),
        )
        await self.conn.commit()
        inv_id = cur.lastrowid
        assert inv_id is not None
        inv = await self.get_invitation_by_id(inv_id)
        assert inv is not None
        return inv

    async def get_invitation_by_id(self, invitation_id: int) -> InvitationRecord | None:
        async with self.conn.execute(
            "SELECT * FROM invitations WHERE id = ?", (invitation_id,)
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_invitation(row) if row else None

    async def has_pending_invitation(
        self,
        game_id: int,
        *,
        target_telegram_id: int | None = None,
        target_username: str | None = None,
    ) -> bool:
        conditions: list[str] = []
        params: list[object] = [game_id]
        if target_telegram_id is not None:
            conditions.append("target_telegram_id = ?")
            params.append(target_telegram_id)
        if target_username:
            conditions.append("target_username = ?")
            params.append(target_username.lower().lstrip("@"))
        if not conditions:
            return False
        query = (
            f"SELECT 1 FROM invitations WHERE game_id = ? AND status = 'pending' "
            f"AND ({' OR '.join(conditions)}) LIMIT 1"
        )
        async with self.conn.execute(query, params) as cur:
            return (await cur.fetchone()) is not None

    async def get_pending_invitations_for_game(self, game_id: int) -> list[InvitationRecord]:
        async with self.conn.execute(
            """
            SELECT * FROM invitations
            WHERE game_id = ? AND status = 'pending'
            ORDER BY created_at ASC, id ASC
            """,
            (game_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_invitation(r) for r in rows]

    async def get_pending_invitations_for_user(
        self, telegram_id: int, username: str | None = None
    ) -> list[InvitationRecord]:
        norm = username.lower().lstrip("@") if username else None
        if norm:
            query = """
                SELECT i.* FROM invitations i
                JOIN games g ON g.id = i.game_id
                WHERE i.status = 'pending' AND g.status = 'open'
                  AND (i.target_telegram_id = ? OR i.target_username = ?)
                ORDER BY i.created_at DESC
            """
            params: tuple[object, ...] = (telegram_id, norm)
        else:
            query = """
                SELECT i.* FROM invitations i
                JOIN games g ON g.id = i.game_id
                WHERE i.status = 'pending' AND g.status = 'open'
                  AND i.target_telegram_id = ?
                ORDER BY i.created_at DESC
            """
            params = (telegram_id,)

        async with self.conn.execute(query, params) as cur:
            rows = await cur.fetchall()
        return [self._row_to_invitation(r) for r in rows]

    async def update_invitation_status(
        self,
        invitation_id: int,
        status: Literal["pending", "accepted", "declined", "cancelled"],
        target_telegram_id: int | None = None,
    ) -> bool:
        now = _utc_now_iso()
        if target_telegram_id is not None:
            cur = await self.conn.execute(
                """
                UPDATE invitations
                SET status = ?, target_telegram_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, target_telegram_id, now, invitation_id),
            )
        else:
            cur = await self.conn.execute(
                "UPDATE invitations SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, invitation_id),
            )
        await self.conn.commit()
        return cur.rowcount > 0

    async def cancel_invitation(self, invitation_id: int, game_id: int) -> bool:
        now = _utc_now_iso()
        cur = await self.conn.execute(
            """
            UPDATE invitations
            SET status = 'cancelled', updated_at = ?
            WHERE id = ? AND game_id = ? AND status = 'pending'
            """,
            (now, invitation_id, game_id),
        )
        await self.conn.commit()
        return cur.rowcount > 0

    # ---------- ASSIGNMENTS & DRAW ----------

    async def get_historical_pairs(
        self, telegram_ids: list[int], exclude_game_id: int | None = None
    ) -> set[tuple[int, int]]:
        if not telegram_ids:
            return set()
        placeholders = ",".join("?" for _ in telegram_ids)
        params: list[object] = [*telegram_ids, *telegram_ids]
        extra = ""
        if exclude_game_id is not None:
            extra = " AND game_id != ?"
            params.append(exclude_game_id)

        query = (
            f"SELECT DISTINCT giver_telegram_id, receiver_telegram_id "
            f"FROM assignments "
            f"WHERE giver_telegram_id IN ({placeholders}) "
            f"AND receiver_telegram_id IN ({placeholders}){extra}"
        )
        async with self.conn.execute(query, params) as cur:
            rows = await cur.fetchall()
        return {(int(r["giver_telegram_id"]), int(r["receiver_telegram_id"])) for r in rows}

    async def save_draw_assignments(
        self, game_id: int, pairs: list[tuple[int, int]]
    ) -> bool:
        """
        Атомарно сохраняет результаты жеребьёвки и переводит игру в статус 'drawn'.
        Гарантирует защиту от повторного запуска.
        """
        now = _utc_now_iso()
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            async with self.conn.execute(
                "SELECT status FROM games WHERE id = ?", (game_id,)
            ) as cur:
                row = await cur.fetchone()
            if row is None:
                raise ValueError("Игра не найдена.")
            if row["status"] != "open":
                raise ValueError("Жеребьёвка уже была проведена или игра закрыта.")

            async with self.conn.execute(
                "SELECT telegram_id FROM participants WHERE game_id = ?", (game_id,)
            ) as pcur:
                current_ids = {int(r["telegram_id"]) for r in await pcur.fetchall()}

            if len(current_ids) < 3:
                raise ValueError("Для жеребьёвки необходимо минимум 3 подтверждённых участника.")

            givers = {g for g, _ in pairs}
            receivers = {r for _, r in pairs}
            if givers != current_ids or receivers != current_ids or len(pairs) != len(current_ids):
                raise ValueError("Состав участников изменился. Повторите запуск жеребьёвки.")
            if any(g == r for g, r in pairs):
                raise ValueError("Обнаружено недопустимое назначение участника самому себе.")

            await self.conn.executemany(
                """
                INSERT INTO assignments (game_id, giver_telegram_id, receiver_telegram_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                [(game_id, g, r, now) for g, r in pairs],
            )
            cur = await self.conn.execute(
                """
                UPDATE games
                SET status = 'drawn', is_registration_open = 0, drawn_at = ?
                WHERE id = ? AND status = 'open'
                """,
                (now, game_id),
            )
            if cur.rowcount != 1:
                raise ValueError("Жеребьёвка уже была запущена.")

            await self.conn.execute(
                """
                UPDATE invitations
                SET status = 'cancelled', updated_at = ?
                WHERE game_id = ? AND status = 'pending'
                """,
                (now, game_id),
            )
            await self.conn.commit()
            return True
        except Exception:
            await self.conn.rollback()
            raise

    async def get_assignment_for_giver(
        self, game_id: int, giver_telegram_id: int
    ) -> AssignmentDetail | None:
        async with self.conn.execute(
            """
            SELECT
                a.game_id,
                a.giver_telegram_id,
                pg.display_name AS giver_name,
                ug.username AS giver_username,
                a.receiver_telegram_id,
                pr.display_name AS receiver_name,
                pr.wishlist AS receiver_wishlist,
                ur.username AS receiver_username
            FROM assignments a
            JOIN participants pg ON pg.game_id = a.game_id AND pg.telegram_id = a.giver_telegram_id
            JOIN participants pr ON pr.game_id = a.game_id AND pr.telegram_id = a.receiver_telegram_id
            LEFT JOIN users ug ON ug.telegram_id = a.giver_telegram_id
            LEFT JOIN users ur ON ur.telegram_id = a.receiver_telegram_id
            WHERE a.game_id = ? AND a.giver_telegram_id = ?
            """,
            (game_id, giver_telegram_id),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return AssignmentDetail(
            game_id=row["game_id"],
            giver_telegram_id=row["giver_telegram_id"],
            giver_name=row["giver_name"],
            giver_username=row["giver_username"],
            receiver_telegram_id=row["receiver_telegram_id"],
            receiver_name=row["receiver_name"],
            receiver_wishlist=row["receiver_wishlist"],
            receiver_username=row["receiver_username"],
        )

    async def get_all_assignments(self, game_id: int) -> list[AssignmentDetail]:
        async with self.conn.execute(
            """
            SELECT
                a.game_id,
                a.giver_telegram_id,
                pg.display_name AS giver_name,
                ug.username AS giver_username,
                a.receiver_telegram_id,
                pr.display_name AS receiver_name,
                pr.wishlist AS receiver_wishlist,
                ur.username AS receiver_username
            FROM assignments a
            JOIN participants pg ON pg.game_id = a.game_id AND pg.telegram_id = a.giver_telegram_id
            JOIN participants pr ON pr.game_id = a.game_id AND pr.telegram_id = a.receiver_telegram_id
            LEFT JOIN users ug ON ug.telegram_id = a.giver_telegram_id
            LEFT JOIN users ur ON ur.telegram_id = a.receiver_telegram_id
            WHERE a.game_id = ?
            ORDER BY pg.joined_at ASC, pg.id ASC
            """,
            (game_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            AssignmentDetail(
                game_id=row["game_id"],
                giver_telegram_id=row["giver_telegram_id"],
                giver_name=row["giver_name"],
                giver_username=row["giver_username"],
                receiver_telegram_id=row["receiver_telegram_id"],
                receiver_name=row["receiver_name"],
                receiver_wishlist=row["receiver_wishlist"],
                receiver_username=row["receiver_username"],
            )
            for row in rows
        ]

    # ---------- REMINDERS ----------

    async def get_games_pending_reminders(self) -> list[GameRecord]:
        async with self.conn.execute(
            """
            SELECT * FROM games
            WHERE status = 'drawn'
              AND (reminder_3d_sent = 0 OR reminder_0d_sent = 0)
            ORDER BY gift_date ASC
            """
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_game(r) for r in rows]

    async def mark_reminder_sent(
        self, game_id: int, reminder_kind: Literal["3d", "0d"]
    ) -> None:
        col = "reminder_3d_sent" if reminder_kind == "3d" else "reminder_0d_sent"
        await self.conn.execute(f"UPDATE games SET {col} = 1 WHERE id = ?", (game_id,))
        await self.conn.commit()
