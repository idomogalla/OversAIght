"""Historial por emisor en SQLite (stdlib, sin servidor).

Sigue el modelo lógico de la sección 6 del documento de arquitectura
(report_version → extraction_run → observaciones append-only + JSON crudo),
en SQLite, sin un servidor de base de datos. Migrar a
PostgreSQL es cambiar el driver: las tablas usan tipos portables y los
decimales se guardan como TEXT para no perder precisión.

Toda consulta de historial recibe `before` (fecha del informe nuevo) para que
la recuperación de contexto no use informes posteriores (fuga temporal).
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from oversaight_experimentos.numbers import SCALE_MULTIPLIER, fold, parse_value
from oversaight_experimentos.schema import ReportExtraction

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS report (
    id            TEXT PRIMARY KEY,
    sha256        TEXT UNIQUE NOT NULL,
    file_name     TEXT,
    issuer_key    TEXT,
    issuer_name   TEXT,
    agency        TEXT,
    report_date   TEXT,
    report_type   TEXT,
    ingested_at   TEXT
);
CREATE TABLE IF NOT EXISTS extraction_run (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id       TEXT REFERENCES report(id),
    system          TEXT,
    model           TEXT,
    prompt_version  TEXT,
    schema_version  TEXT,
    raw_output      TEXT NOT NULL,
    issues          TEXT,
    usage           TEXT,
    created_at      TEXT
);
CREATE TABLE IF NOT EXISTS rating_obs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES extraction_run(id), report_id TEXT, issuer_key TEXT,
    agency TEXT, report_date TEXT, instrument TEXT, instrument_type TEXT, currency_scope TEXT,
    rating TEXT, outlook TEXT, rating_watch TEXT, action TEXT, previous_rating TEXT, previous_outlook TEXT,
    evidence TEXT, status TEXT, issues TEXT
);
CREATE TABLE IF NOT EXISTS metric_obs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES extraction_run(id), report_id TEXT, issuer_key TEXT,
    agency TEXT, report_date TEXT, metric TEXT, label_original TEXT, value_raw TEXT,
    value TEXT, qualifier TEXT, kind TEXT, currency TEXT, scale TEXT, value_units TEXT,
    currency_basis TEXT, period_end TEXT, period_months INTEGER, period_type TEXT,
    origin TEXT, evidence TEXT, status TEXT, issues TEXT
);
CREATE TABLE IF NOT EXISTS factor_obs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES extraction_run(id), report_id TEXT, issuer_key TEXT,
    agency TEXT, report_date TEXT, kind TEXT, category TEXT, polarity TEXT, statement TEXT,
    evidence TEXT, status TEXT, issues TEXT
);
CREATE TABLE IF NOT EXISTS alert (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id TEXT, issuer_key TEXT, alert_type TEXT, severity TEXT,
    payload TEXT, narrative TEXT, created_at TEXT
);
CREATE VIEW IF NOT EXISTS v_latest_run AS
    SELECT report_id, MAX(id) AS run_id FROM extraction_run GROUP BY report_id;
"""


def issuer_key_for(file_name: str | None, issuer_name: str) -> str:
    """CUIT del nombre de archivo CNV («<CUIT>_<fecha>_...pdf») o nombre normalizado."""

    if file_name:
        m = re.match(r"(\d{11})_", Path(file_name).name)
        if m:
            return f"cuit:{m.group(1)}"
    name = fold(issuer_name)
    name = re.sub(r"\b(s\.?a\.?|s\.?r\.?l\.?|s\.?a\.?c\.?i\.?)\b", "", name)
    return "name:" + re.sub(r"[^a-z0-9]+", "_", name).strip("_")


@dataclass
class StoredReport:
    id: str
    issuer_key: str
    agency: str | None
    report_date: str | None
    file_name: str | None


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)
        columnas = {fila["name"] for fila in self.conn.execute("PRAGMA table_info(rating_obs)")}
        if "rating_watch" not in columnas:
            self.conn.execute("ALTER TABLE rating_obs ADD COLUMN rating_watch TEXT")
            self.conn.commit()

    # ------------------------------------------------------------------ writes

    def find_by_hash(self, sha256: str) -> StoredReport | None:
        row = self.conn.execute("SELECT * FROM report WHERE sha256=?", (sha256,)).fetchone()
        return self._report(row) if row else None

    def save(
        self,
        *,
        sha256: str,
        file_name: str,
        extraction: ReportExtraction,
        statuses: dict[str, list[str]],
        issues_by_item: dict[str, list[list[str]]],
        system: str,
        model: str,
        prompt_version: str,
        usage: dict[str, Any] | None,
        run_issues: list[str],
    ) -> tuple[str, int]:
        """Persist report, raw run and typed observations. Returns (report_id, run_id)."""

        now = datetime.now(timezone.utc).isoformat()
        info = extraction.report
        issuer_key = issuer_key_for(file_name, info.issuer_name)
        report_id = sha256[:16]
        self.conn.execute(
            """INSERT INTO report (id, sha256, file_name, issuer_key, issuer_name, agency,
                                   report_date, report_type, ingested_at)
               VALUES (?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET issuer_name=excluded.issuer_name,
                 agency=excluded.agency, report_date=excluded.report_date,
                 report_type=excluded.report_type""",
            (report_id, sha256, file_name, issuer_key, info.issuer_name, info.agency,
             info.report_date, info.report_type, now),
        )
        cur = self.conn.execute(
            """INSERT INTO extraction_run (report_id, system, model, prompt_version,
                 schema_version, raw_output, issues, usage, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (report_id, system, model, prompt_version, extraction.schema_version,
             extraction.model_dump_json(), json.dumps(run_issues, ensure_ascii=False),
             json.dumps(usage or {}, ensure_ascii=False), now),
        )
        run_id = int(cur.lastrowid)
        common = (run_id, report_id, issuer_key, info.agency, info.report_date)

        def ev(items: Iterable[Any]) -> str:
            return json.dumps([e.model_dump() for e in items], ensure_ascii=False)

        for i, r in enumerate(extraction.ratings):
            self.conn.execute(
                """INSERT INTO rating_obs (run_id, report_id, issuer_key, agency, report_date,
                     instrument, instrument_type, currency_scope, rating, outlook, rating_watch, action,
                     previous_rating, previous_outlook, evidence, status, issues)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*common, r.instrument, r.instrument_type, r.currency_scope, r.rating,
                 r.outlook, r.rating_watch, r.action, r.previous_rating, r.previous_outlook, ev(r.evidence),
                 statuses["ratings"][i], json.dumps(issues_by_item["ratings"][i], ensure_ascii=False)),
            )
        for i, m in enumerate(extraction.metrics):
            pv = parse_value(m.value_raw)
            units = (
                str(m.value * SCALE_MULTIPLIER[m.scale])
                if m.value is not None and m.scale else (str(m.value) if m.value is not None else None)
            )
            self.conn.execute(
                """INSERT INTO metric_obs (run_id, report_id, issuer_key, agency, report_date,
                     metric, label_original, value_raw, value, qualifier, kind, currency, scale,
                     value_units, currency_basis, period_end, period_months, period_type, origin,
                     evidence, status, issues)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*common, m.metric, m.label_original, m.value_raw,
                 str(m.value) if m.value is not None else None, pv.qualifier, m.kind,
                 m.currency, m.scale, units, m.currency_basis, m.period_end, m.period_months,
                 m.period_type, m.origin, ev(m.evidence), statuses["metrics"][i],
                 json.dumps(issues_by_item["metrics"][i], ensure_ascii=False)),
            )
        for i, f in enumerate(extraction.factors):
            self.conn.execute(
                """INSERT INTO factor_obs (run_id, report_id, issuer_key, agency, report_date,
                     kind, category, polarity, statement, evidence, status, issues)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*common, f.kind, f.category, f.polarity, f.statement, ev(f.evidence),
                 statuses["factors"][i], json.dumps(issues_by_item["factors"][i], ensure_ascii=False)),
            )
        self.conn.commit()
        return report_id, run_id

    def save_alerts(self, report_id: str, issuer_key: str, alerts: list[dict[str, Any]]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute("DELETE FROM alert WHERE report_id=?", (report_id,))
        for a in alerts:
            self.conn.execute(
                """INSERT INTO alert (report_id, issuer_key, alert_type, severity, payload,
                     narrative, created_at) VALUES (?,?,?,?,?,?,?)""",
                (report_id, issuer_key, a["type"], a["severity"],
                 json.dumps(a, ensure_ascii=False), a.get("narrative"), now),
            )
        self.conn.commit()

    # ------------------------------------------------------------------ reads

    def _report(self, row: sqlite3.Row) -> StoredReport:
        return StoredReport(row["id"], row["issuer_key"], row["agency"], row["report_date"],
                            row["file_name"])

    def get_report(self, report_id: str) -> StoredReport | None:
        row = self.conn.execute("SELECT * FROM report WHERE id=?", (report_id,)).fetchone()
        return self._report(row) if row else None

    def previous_reports(self, issuer_key: str, before: str | None,
                         agency: str | None = None) -> list[StoredReport]:
        sql = "SELECT * FROM report WHERE issuer_key=?"
        args: list[Any] = [issuer_key]
        if before:
            sql += " AND report_date < ?"
            args.append(before)
        if agency:
            sql += " AND agency = ?"
            args.append(agency)
        sql += " ORDER BY report_date DESC"
        return [self._report(r) for r in self.conn.execute(sql, args)]

    def _latest(self, table: str, report_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            f"""SELECT t.* FROM {table} t JOIN v_latest_run v
                  ON v.report_id = t.report_id AND v.run_id = t.run_id
                WHERE t.report_id = ? ORDER BY t.id""",
            (report_id,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("evidence", "issues"):
                if d.get(k):
                    d[k] = json.loads(d[k])
            out.append(d)
        return out

    def ratings(self, report_id: str) -> list[dict[str, Any]]:
        return self._latest("rating_obs", report_id)

    def metrics(self, report_id: str) -> list[dict[str, Any]]:
        return self._latest("metric_obs", report_id)

    def factors(self, report_id: str) -> list[dict[str, Any]]:
        return self._latest("factor_obs", report_id)

    def alerts(self, report_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT payload FROM alert WHERE report_id=? ORDER BY id",
                                 (report_id,)).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def history_summary(self, issuer_key: str, before: str | None, limit: int = 3) -> dict[str, Any]:
        """Compact context for the agent: previous ratings and period labels."""

        reports = self.previous_reports(issuer_key, before)[:limit]
        out = []
        for rep in reports:
            out.append({
                "report_date": rep.report_date,
                "agency": rep.agency,
                "ratings": [
                    {k: r[k] for k in ("instrument", "instrument_type", "currency_scope",
                                       "rating", "outlook", "rating_watch", "status")}
                    for r in self.ratings(rep.id)
                ],
                "metric_columns": sorted({
                    f"{m['period_end']}/{m['period_months']}m/{m['period_type']}/{m['currency']}"
                    for m in self.metrics(rep.id)
                }),
                "currency_basis": sorted({m["currency_basis"] for m in self.metrics(rep.id)
                                          if m["currency_basis"]}),
            })
        return {"issuer_key": issuer_key, "previous_reports": out}
