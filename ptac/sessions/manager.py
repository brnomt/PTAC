"""
PTAC Session Manager — SQLite Persistence
==========================================

Stores session metadata, transfer logs, and metrics in a local SQLite
database so that transfers can be audited and resumed.
"""

from __future__ import annotations

import atexit
import os
import sqlite3
import threading
import time
from typing import List, Optional

from ptac.config import SessionInfo, TransferMetrics
from ptac.exceptions import SessionError, SessionNotFoundError

# ── Schema DDL ───────────────────────────────────────────────────────

_CREATE_SESSIONS = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id    TEXT PRIMARY KEY,
    peer_address  TEXT NOT NULL,
    started_at    REAL NOT NULL,
    ended_at      REAL,
    file_name     TEXT DEFAULT '',
    file_size     INTEGER DEFAULT 0,
    file_hash     TEXT DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'open'
);
"""

_CREATE_TRANSFER_LOGS = """
CREATE TABLE IF NOT EXISTS transfer_logs (
    log_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    frame_seq   INTEGER NOT NULL,
    frame_type  TEXT NOT NULL,
    direction   TEXT NOT NULL CHECK (direction IN ('TX', 'RX')),
    timestamp   REAL NOT NULL,
    notes       TEXT DEFAULT '',
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);
"""

_CREATE_METRICS = """
CREATE TABLE IF NOT EXISTS metrics (
    session_id          TEXT PRIMARY KEY,
    frames_sent         INTEGER NOT NULL DEFAULT 0,
    frames_acked        INTEGER NOT NULL DEFAULT 0,
    frames_retransmitted INTEGER NOT NULL DEFAULT 0,
    nacks_sent           INTEGER NOT NULL DEFAULT 0,
    nacks_received       INTEGER NOT NULL DEFAULT 0,
    frames_foreign_dropped INTEGER NOT NULL DEFAULT 0,
    bytes_sent           INTEGER NOT NULL DEFAULT 0,
    bytes_payload        INTEGER NOT NULL DEFAULT 0,
    start_time           REAL NOT NULL DEFAULT 0,
    end_time             REAL NOT NULL DEFAULT 0,
    fer                  REAL NOT NULL DEFAULT 0.0,
    pdr                  REAL NOT NULL DEFAULT 0.0,
    throughput_bps       REAL NOT NULL DEFAULT 0.0,
    latency_ms           REAL NOT NULL DEFAULT 0.0,
    rx_quality_frames    INTEGER NOT NULL DEFAULT 0,
    lqi_avg              REAL NOT NULL DEFAULT 0.0,
    lqi_max              INTEGER NOT NULL DEFAULT 0,
    rssi_avg_dbm         REAL NOT NULL DEFAULT 0.0,
    foff_avg_hz          REAL NOT NULL DEFAULT 0.0,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);
"""

_QUALITY_COLUMNS = (
    ("rx_quality_frames", "INTEGER"),
    ("lqi_avg", "REAL"),
    ("lqi_max", "INTEGER"),
    ("rssi_avg_dbm", "REAL"),
    ("foff_avg_hz", "REAL"),
)

_CREATE_INDICES = """
CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions(status);
CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);
CREATE INDEX IF NOT EXISTS idx_logs_session ON transfer_logs(session_id);
CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON transfer_logs(timestamp);
"""


# =====================================================================
#  Session Manager
# =====================================================================

class SessionManager:
    """SQLite-backed session and metrics store.

    Thread-safe: each method acquires its own connection or uses a
    thread-local connection.

    Parameters
    ----------
    db_path : str
        Path to the SQLite database file.  Defaults to ``ptac_sessions.db``
        in the current working directory.
    """

    def __init__(self, db_path: str = "ptac_sessions.db") -> None:
        self.db_path = db_path
        self._local = threading.local()
        # BUG-15: registry of every connection this manager opens, so
        # close() can release worker-thread connections too — not just the
        # calling thread's.
        self._all_conns: list[sqlite3.Connection] = []
        self._conns_lock = threading.Lock()
        # BUG-34: close() bumps this so every thread's cached connection is
        # treated as stale and _get_conn() reopens instead of returning a
        # closed handle.
        self._generation = 0
        self.initialize()
        atexit.register(self.close)  # safety net for crash/forget-to-close paths

    # ── Context manager (BUG-15) ─────────────────────────────────

    def __enter__(self) -> "SessionManager":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
        return None

    # ── Connection helpers ───────────────────────────────────────

    def _get_conn(self) -> sqlite3.Connection:
        """Return a thread-local connection (registered for later cleanup).

        Each cached connection is stamped with the manager generation it was
        opened in; close() bumps the generation, so every thread's cache goes
        stale at once and the next call here reopens a fresh connection
        instead of handing back one close() already closed (BUG-34).
        """
        with self._conns_lock:
            conn = getattr(self._local, "conn", None)
            if conn is not None and self._local.generation == self._generation:
                return conn
            # check_same_thread=False lets close() release connections created
            # by other threads; safe here because each thread only ever uses
            # its own thread-local connection (BUG-34).
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._all_conns.append(conn)
            self._local.conn = conn
            self._local.generation = self._generation
            return conn

    def _execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        """Execute SQL on a thread-local connection."""
        conn = self._get_conn()
        try:
            cur = conn.execute(sql, params)
            conn.commit()
            return cur
        except sqlite3.Error as exc:
            conn.rollback()
            raise SessionError(f"Database error: {exc}") from exc

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        """Run a SELECT query and return all rows."""
        conn = self._get_conn()
        try:
            cur = conn.execute(sql, params)
            return cur.fetchall()
        except sqlite3.Error as exc:
            raise SessionError(f"Database query error: {exc}") from exc

    # ── Schema ───────────────────────────────────────────────────

    def initialize(self) -> None:
        """Create tables and indices if they don't exist yet."""
        self._execute(_CREATE_SESSIONS)
        self._execute(_CREATE_TRANSFER_LOGS)
        self._execute(_CREATE_METRICS)
        # Each index needs its own execute call
        for idx_sql in _CREATE_INDICES.strip().split(";"):
            idx_sql = idx_sql.strip()
            if idx_sql:
                self._execute(idx_sql)
        self._migrate()

    def _migrate(self) -> None:
        """Best-effort schema migrations for databases created by older PTAC."""
        cols = {r["name"] for r in self._query("PRAGMA table_info(sessions)")}
        if "ended_at" not in cols:
            self._execute("ALTER TABLE sessions ADD COLUMN ended_at REAL")
        # card #72: reactive gap-NACK counters added to the metrics table.
        mcols = {r["name"] for r in self._query("PRAGMA table_info(metrics)")}
        if "nacks_sent" not in mcols:
            self._execute("ALTER TABLE metrics ADD COLUMN nacks_sent INTEGER NOT NULL DEFAULT 0")
        if "nacks_received" not in mcols:
            self._execute("ALTER TABLE metrics ADD COLUMN nacks_received INTEGER NOT NULL DEFAULT 0")
        # card #71: foreign-session drop counter.
        if "frames_foreign_dropped" not in mcols:
            self._execute("ALTER TABLE metrics ADD COLUMN frames_foreign_dropped INTEGER NOT NULL DEFAULT 0")
        # card #69: per-transfer radio quality (LQI/RSSI/FREQEST of frames heard).
        for col, decl in _QUALITY_COLUMNS:
            if col not in mcols:
                self._execute(f"ALTER TABLE metrics ADD COLUMN {col} {decl} NOT NULL DEFAULT 0")

    # ── Session CRUD ─────────────────────────────────────────────

    def create_session(self, session_id: str, peer_address: str) -> SessionInfo:
        """Insert a new session and return its :class:`SessionInfo`.

        Uses ``INSERT OR IGNORE`` so it is safe to call from both TX and RX
        sides when they share the same database (e.g. loopback testing).
        """
        now = time.time()
        self._execute(
            "INSERT OR IGNORE INTO sessions (session_id, peer_address, started_at, status) VALUES (?, ?, ?, 'open')",
            (session_id, peer_address, now),
        )
        return SessionInfo(
            session_id=session_id,
            peer_address=peer_address,
            started_at=now,
        )

    def get_session(self, session_id: str) -> SessionInfo:
        """Retrieve a session by ID.  Raises :class:`SessionNotFoundError`."""
        rows = self._query(
            "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
        )
        if not rows:
            raise SessionNotFoundError(f"Session '{session_id}' not found")
        r = rows[0]
        return SessionInfo(
            session_id=r["session_id"],
            peer_address=r["peer_address"],
            started_at=r["started_at"],
            file_name=r["file_name"],
            file_size=r["file_size"],
            file_hash=r["file_hash"],
            status=r["status"],
        )

    # Allowed columns for update_session() to prevent SQL injection
    _ALLOWED_SESSION_COLUMNS = frozenset({
        "peer_address", "file_name", "file_size", "file_hash", "status",
    })

    def update_session(self, session_id: str, **kwargs) -> None:
        """Update arbitrary session fields (file_name, file_size, status, etc.)."""
        if not kwargs:
            return
        # Validate column names against whitelist to prevent SQL injection
        invalid = set(kwargs.keys()) - self._ALLOWED_SESSION_COLUMNS
        if invalid:
            raise SessionError(f"Invalid column names: {invalid}")
        set_clause = ", ".join(f"{k} = ?" for k in kwargs)
        values = tuple(kwargs.values()) + (session_id,)
        self._execute(
            f"UPDATE sessions SET {set_clause} WHERE session_id = ?",
            values,
        )

    def close_session(self, session_id: str, status: str = "completed") -> None:
        """Mark a session as closed with the given *status* (BUG-08 / BUG-45).

        ``metrics.end_time`` is deliberately **not** touched: it is the end of
        the measured window, and ``throughput_bps`` / ``latency_ms`` were
        computed with it.  Rewriting it with the close timestamp shortened the
        stored window by the bookkeeping that runs in between (the per-frame
        log, ~1.4 s on an 800 KB transfer) and made any recomputation from
        ``end_time - start_time`` disagree with the stored throughput.  The
        session lifecycle time lives in ``sessions.ended_at``.
        """
        now = time.time()
        self._execute(
            "UPDATE sessions SET status = ?, ended_at = ? WHERE session_id = ?",
            (status, now, session_id),
        )

    def list_sessions(self, status: Optional[str] = None) -> List[SessionInfo]:
        """List all sessions, optionally filtered by *status*."""
        if status:
            rows = self._query(
                "SELECT * FROM sessions WHERE status = ? ORDER BY started_at DESC",
                (status,),
            )
        else:
            rows = self._query("SELECT * FROM sessions ORDER BY started_at DESC")
        return [
            SessionInfo(
                session_id=r["session_id"],
                peer_address=r["peer_address"],
                started_at=r["started_at"],
                file_name=r["file_name"],
                file_size=r["file_size"],
                file_hash=r["file_hash"],
                status=r["status"],
            )
            for r in rows
        ]

    # ── Transfer Logs ────────────────────────────────────────────

    def log_frame(
        self,
        session_id: str,
        frame_seq: int,
        frame_type: str,
        direction: str,
        notes: str = "",
    ) -> None:
        """Log a single frame event for auditing."""
        now = time.time()
        self._execute(
            "INSERT INTO transfer_logs (session_id, frame_seq, frame_type, direction, timestamp, notes) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, frame_seq, frame_type, direction, now, notes),
        )

    # ── Metrics ──────────────────────────────────────────────────

    def save_metrics(self, metrics: TransferMetrics) -> None:
        """Insert or replace a metrics record for a session."""
        self._execute(
            "INSERT OR REPLACE INTO metrics "
            "(session_id, frames_sent, frames_acked, frames_retransmitted, "
            "nacks_sent, nacks_received, frames_foreign_dropped, "
            "bytes_sent, bytes_payload, start_time, end_time, "
            "fer, pdr, throughput_bps, latency_ms, "
            "rx_quality_frames, lqi_avg, lqi_max, rssi_avg_dbm, foff_avg_hz) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                metrics.session_id,
                metrics.frames_sent,
                metrics.frames_acked,
                metrics.frames_retransmitted,
                metrics.nacks_sent,
                metrics.nacks_received,
                metrics.frames_foreign_dropped,
                metrics.bytes_sent,
                metrics.bytes_payload,
                metrics.start_time,
                metrics.end_time,
                metrics.fer,
                metrics.pdr,
                metrics.throughput_bps,
                metrics.latency_ms,
                metrics.rx_quality_frames,
                metrics.lqi_avg,
                metrics.lqi_max,
                metrics.rssi_avg_dbm,
                metrics.foff_avg_hz,
            ),
        )

    def get_metrics(self, session_id: str) -> TransferMetrics:
        """Retrieve metrics for a session.  Raises :class:`SessionNotFoundError`."""
        rows = self._query("SELECT * FROM metrics WHERE session_id = ?", (session_id,))
        if not rows:
            raise SessionNotFoundError(f"No metrics for session '{session_id}'")
        r = rows[0]
        return TransferMetrics(
            session_id=r["session_id"],
            frames_sent=r["frames_sent"],
            frames_acked=r["frames_acked"],
            frames_retransmitted=r["frames_retransmitted"],
            nacks_sent=r["nacks_sent"] if "nacks_sent" in r.keys() else 0,
            nacks_received=r["nacks_received"] if "nacks_received" in r.keys() else 0,
            frames_foreign_dropped=r["frames_foreign_dropped"] if "frames_foreign_dropped" in r.keys() else 0,
            bytes_sent=r["bytes_sent"],
            bytes_payload=r["bytes_payload"],
            start_time=r["start_time"],
            end_time=r["end_time"],
            fer=r["fer"],
            pdr=r["pdr"],
            throughput_bps=r["throughput_bps"],
            latency_ms=r["latency_ms"],
            **{col: r[col] for col, _ in _QUALITY_COLUMNS},
        )

    # ── Cleanup ──────────────────────────────────────────────────

    def close(self) -> None:
        """Close ALL database connections opened by this manager (BUG-15).

        Releases worker-thread connections as well as the calling thread's —
        check_same_thread=False plus the registry make the cross-thread
        close() actually work — and bumps the generation so every thread's
        cached connection goes stale (BUG-34): the next _get_conn() opens a
        fresh connection instead of returning a closed handle.
        Idempotent — safe to call multiple times (atexit safety net).
        """
        with self._conns_lock:
            self._generation += 1
            conns, self._all_conns = self._all_conns, []
        # The registry was drained above, so each connection is closed exactly
        # once here and a repeated close() has nothing left to do — idempotent
        # without swallowing errors, which is what used to hide the leak.
        for conn in conns:
            conn.close()


# =====================================================================
#  Session ID Generation
# =====================================================================

def generate_session_id() -> str:
    """Random hex session ID of ``config.SESSION_ID_BYTES`` bytes (``os.urandom``).

    The ID rides in every frame header, ACKs included, so its size comes
    straight out of the payload budget (PAYLOAD_MAX_SIZE is derived from it).
    It used to be hard-coded to 16 B regardless of the config knob.
    """
    from ptac import config
    return os.urandom(config.SESSION_ID_BYTES).hex()


# =====================================================================
#  Self-test
# =====================================================================

if __name__ == "__main__":
    import tempfile

    print("=" * 60)
    print("PTAC Session Manager — Self Test")
    print("=" * 60)

    # Use a temp database so we don't pollute the project dir
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    try:
        sm = SessionManager(db_path=db_path)

        # --- Create session ---
        sid = generate_session_id()
        info = sm.create_session(sid, peer_address="CC1101-LOCAL")
        print(f"\n[Session] Created: {sid[:16]}…")
        print(f"[Session] Info: {info}")

        # --- Update session ---
        sm.update_session(sid, file_name="test.bin", file_size=1024, file_hash="deadbeef" * 4)
        fetched = sm.get_session(sid)
        assert fetched.file_name == "test.bin"
        assert fetched.file_size == 1024
        print(f"[Session] ✓ Updated file_name={fetched.file_name}, size={fetched.file_size}")

        # --- List sessions ---
        sessions = sm.list_sessions()
        assert len(sessions) == 1
        print(f"[Session] ✓ Listed {len(sessions)} session(s)")

        # --- Log frames ---
        for i in range(5):
            sm.log_frame(sid, frame_seq=i, frame_type="DATA", direction="TX", notes=f"chunk {i}")
        print(f"[Session] ✓ Logged 5 TX frames")

        # --- Save metrics ---
        metrics = TransferMetrics(
            session_id=sid,
            frames_sent=5,
            frames_acked=5,
            frames_retransmitted=0,
            bytes_sent=1200,
            bytes_payload=1024,
            start_time=1000.0,
            end_time=1005.0,
            fer=0.0,
            pdr=1.0,
            throughput_bps=2048.0,
            latency_ms=50.0,
        )
        sm.save_metrics(metrics)
        fetched_m = sm.get_metrics(sid)
        assert fetched_m.frames_sent == 5
        print(f"[Metrics] ✓ Saved & retrieved: {fetched_m.to_dict()}")

        # --- Close session ---
        sm.close_session(sid, status="completed")
        closed = sm.get_session(sid)
        assert closed.status == "completed"
        print(f"[Session] ✓ Closed with status={closed.status}")

        sm.close()
        print("\n" + "=" * 60)
        print("All session-manager tests passed! ✓")
        print("=" * 60)

    finally:
        os.unlink(db_path)