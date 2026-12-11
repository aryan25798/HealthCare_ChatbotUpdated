"""MCP Server 1: Specialist SQL Service (Streamable HTTP on :8001/mcp).

Strictly owns and isolates `specialists.db`:
- Specialist_Doctor_Mapping(speciality_name, doctor_name)
- Specialist_Guidance(speciality_name, description)
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

CANONICAL_SPECIALITIES = (
    "Cardiology",
    "Neurology",
    "Orthopedics",
    "Gastroenterology",
)
_SPECIALITY_MAP = {s.lower(): s for s in CANONICAL_SPECIALITIES}

_DB_PATH: Path | None = None


def _resolve_db_path(data_dir: str | Path | None = None) -> Path:
    if data_dir is not None:
        base = Path(data_dir).resolve()
    else:
        raw = os.getenv("DATA_DIR", "./data").strip() or "./data"
        base = Path(raw)
        if not base.is_absolute():
            base = (Path(__file__).resolve().parent.parent / base).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base / "specialists.db"


def get_db_path() -> Path:
    global _DB_PATH
    if _DB_PATH is None:
        _DB_PATH = _resolve_db_path()
    return _DB_PATH


def set_db_path(db_path: Path) -> None:
    global _DB_PATH
    _DB_PATH = db_path


def _connect() -> sqlite3.Connection:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Specialist_Doctor_Mapping (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            speciality_name TEXT NOT NULL,
            doctor_name TEXT NOT NULL,
            UNIQUE(speciality_name, doctor_name)
        );
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_specialist_speciality
        ON Specialist_Doctor_Mapping(speciality_name);
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_specialist_speciality_lower
        ON Specialist_Doctor_Mapping(LOWER(speciality_name), id);
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_specialist_doctor_lower
        ON Specialist_Doctor_Mapping(LOWER(doctor_name));
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Specialist_Guidance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            speciality_name TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def _normalize_speciality(name: str) -> str | None:
    if not name:
        return None
    cleaned = name.strip().lower()
    if cleaned in _SPECIALITY_MAP:
        return _SPECIALITY_MAP[cleaned]
    aliases = {
        "cardiac": "Cardiology",
        "cardiologist": "Cardiology",
        "heart": "Cardiology",
        "neuro": "Neurology",
        "neurologist": "Neurology",
        "brain": "Neurology",
        "ortho": "Orthopedics",
        "orthopaedics": "Orthopedics",
        "orthopedic": "Orthopedics",
        "orthopedist": "Orthopedics",
        "bone": "Orthopedics",
        "gastro": "Gastroenterology",
        "gastroenterologist": "Gastroenterology",
        "gi": "Gastroenterology",
        "stomach": "Gastroenterology",
    }
    return aliases.get(cleaned)


def _parse_guidance_steps(description: str) -> list[str]:
    lines = [line.strip() for line in (description or "").splitlines() if line.strip()]
    steps: list[str] = []
    for line in lines:
        cleaned = re.sub(r"^\d+[\.\)]\s*", "", line).strip()
        if cleaned:
            steps.append(cleaned)
    return steps


def create_mcp_server(host: str = "127.0.0.1", port: int = 8001) -> FastMCP:
    """Create and configure the Specialist SQL FastMCP server."""
    mcp = FastMCP(
        "SpecialistSQLService",
        host=host,
        port=port,
        stateless_http=True,
        json_response=True,
    )

    @mcp.tool()
    def get_specialists_and_guidance(speciality_name: str) -> dict[str, Any]:
        """Return ALL specialist doctors and the 3-4 sequential consultation steps for a speciality."""
        canonical = _normalize_speciality(speciality_name)
        if not canonical:
            return {
                "found": False,
                "speciality_name": speciality_name,
                "doctors": [],
                "count": 0,
                "guidance_steps": [],
                "guidance_description": "",
                "error": f"Unknown speciality '{speciality_name}'. Supported: {', '.join(CANONICAL_SPECIALITIES)}",
            }

        conn = _connect()
        try:
            doc_rows = conn.execute(
                """
                SELECT id, speciality_name, doctor_name
                FROM Specialist_Doctor_Mapping
                WHERE LOWER(speciality_name) = LOWER(?)
                ORDER BY id ASC
                """,
                (canonical,),
            ).fetchall()

            guidance_row = conn.execute(
                """
                SELECT id, speciality_name, description
                FROM Specialist_Guidance
                WHERE LOWER(speciality_name) = LOWER(?)
                """,
                (canonical,),
            ).fetchone()

            doctors = [
                {
                    "id": row["id"],
                    "speciality_name": row["speciality_name"],
                    "doctor_name": row["doctor_name"],
                }
                for row in doc_rows
            ]
            guidance_desc = guidance_row["description"] if guidance_row else ""
            guidance_steps = _parse_guidance_steps(guidance_desc)

            return {
                "found": len(doctors) > 0,
                "speciality_name": canonical,
                "doctors": doctors,
                "count": len(doctors),
                "guidance_steps": guidance_steps,
                "guidance_description": guidance_desc,
            }
        finally:
            conn.close()

    @mcp.tool()
    def list_all_specialists(
        speciality_name: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """Paginated list of specialist doctors with speciality breakdown for Admin Portal."""
        page = max(1, int(page))
        page_size = max(1, min(200, int(page_size)))
        offset = (page - 1) * page_size

        canonical = (
            _normalize_speciality(speciality_name) or speciality_name.strip()
            if speciality_name and speciality_name.strip()
            else None
        )
        term = f"%{search.strip()}%" if search and search.strip() else None

        conn = _connect()
        try:
            if canonical and term:
                total = conn.execute(
                    """
                    SELECT COUNT(*) FROM Specialist_Doctor_Mapping
                    WHERE LOWER(speciality_name) = LOWER(?)
                      AND (LOWER(doctor_name) LIKE LOWER(?) OR LOWER(speciality_name) LIKE LOWER(?))
                    """,
                    (canonical, term, term),
                ).fetchone()[0]
                rows = conn.execute(
                    """
                    SELECT id, speciality_name, doctor_name
                    FROM Specialist_Doctor_Mapping
                    WHERE LOWER(speciality_name) = LOWER(?)
                      AND (LOWER(doctor_name) LIKE LOWER(?) OR LOWER(speciality_name) LIKE LOWER(?))
                    ORDER BY speciality_name ASC, id ASC
                    LIMIT ? OFFSET ?
                    """,
                    (canonical, term, term, page_size, offset),
                ).fetchall()
            elif canonical:
                total = conn.execute(
                    "SELECT COUNT(*) FROM Specialist_Doctor_Mapping WHERE LOWER(speciality_name) = LOWER(?)",
                    (canonical,),
                ).fetchone()[0]
                rows = conn.execute(
                    """
                    SELECT id, speciality_name, doctor_name
                    FROM Specialist_Doctor_Mapping
                    WHERE LOWER(speciality_name) = LOWER(?)
                    ORDER BY speciality_name ASC, id ASC
                    LIMIT ? OFFSET ?
                    """,
                    (canonical, page_size, offset),
                ).fetchall()
            elif term:
                total = conn.execute(
                    """
                    SELECT COUNT(*) FROM Specialist_Doctor_Mapping
                    WHERE LOWER(doctor_name) LIKE LOWER(?) OR LOWER(speciality_name) LIKE LOWER(?)
                    """,
                    (term, term),
                ).fetchone()[0]
                rows = conn.execute(
                    """
                    SELECT id, speciality_name, doctor_name
                    FROM Specialist_Doctor_Mapping
                    WHERE LOWER(doctor_name) LIKE LOWER(?) OR LOWER(speciality_name) LIKE LOWER(?)
                    ORDER BY speciality_name ASC, id ASC
                    LIMIT ? OFFSET ?
                    """,
                    (term, term, page_size, offset),
                ).fetchall()
            else:
                total = conn.execute(
                    "SELECT COUNT(*) FROM Specialist_Doctor_Mapping"
                ).fetchone()[0]
                rows = conn.execute(
                    """
                    SELECT id, speciality_name, doctor_name
                    FROM Specialist_Doctor_Mapping
                    ORDER BY speciality_name ASC, id ASC
                    LIMIT ? OFFSET ?
                    """,
                    (page_size, offset),
                ).fetchall()

            breakdown_rows = conn.execute(
                """
                SELECT speciality_name, COUNT(*) AS cnt
                FROM Specialist_Doctor_Mapping
                GROUP BY speciality_name
                ORDER BY speciality_name ASC
                """
            ).fetchall()

            return {
                "items": [
                    {
                        "id": r["id"],
                        "speciality_name": r["speciality_name"],
                        "doctor_name": r["doctor_name"],
                    }
                    for r in rows
                ],
                "total": total,
                "page": page,
                "page_size": page_size,
                "breakdown": {r["speciality_name"]: r["cnt"] for r in breakdown_rows},
            }
        finally:
            conn.close()

    @mcp.tool()
    def list_all_guidance() -> dict[str, Any]:
        """Return all Specialist_Guidance records."""
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT id, speciality_name, description FROM Specialist_Guidance ORDER BY id ASC"
            ).fetchall()
            return {
                "items": [
                    {
                        "id": r["id"],
                        "speciality_name": r["speciality_name"],
                        "description": r["description"],
                        "steps": _parse_guidance_steps(r["description"]),
                    }
                    for r in rows
                ]
            }
        finally:
            conn.close()

    @mcp.tool()
    def add_specialist_doctor(speciality_name: str, doctor_name: str) -> dict[str, Any]:
        """Add a new specialist doctor mapping to Specialist_Doctor_Mapping."""
        canonical = _normalize_speciality(speciality_name)
        if not canonical:
            return {
                "success": False,
                "error": f"Invalid speciality. Must be one of: {', '.join(CANONICAL_SPECIALITIES)}",
            }
        cleaned_doc = " ".join((doctor_name or "").split())
        if len(cleaned_doc) < 3:
            return {"success": False, "error": "Doctor name must be at least 3 characters."}

        conn = _connect()
        try:
            cursor = conn.execute(
                "INSERT INTO Specialist_Doctor_Mapping (speciality_name, doctor_name) VALUES (?, ?)",
                (canonical, cleaned_doc),
            )
            conn.commit()
            return {
                "success": True,
                "doctor": {
                    "id": cursor.lastrowid,
                    "speciality_name": canonical,
                    "doctor_name": cleaned_doc,
                },
            }
        except sqlite3.IntegrityError:
            return {
                "success": False,
                "error": f"'{cleaned_doc}' is already registered under {canonical}.",
            }
        finally:
            conn.close()

    @mcp.tool()
    def update_specialist_doctor(
        doctor_id: int, speciality_name: str, doctor_name: str
    ) -> dict[str, Any]:
        """Update an existing specialist doctor mapping by id."""
        canonical = _normalize_speciality(speciality_name)
        if not canonical:
            return {
                "success": False,
                "error": f"Invalid speciality. Must be one of: {', '.join(CANONICAL_SPECIALITIES)}",
            }
        cleaned_doc = " ".join((doctor_name or "").split())
        if len(cleaned_doc) < 3:
            return {"success": False, "error": "Doctor name must be at least 3 characters."}

        conn = _connect()
        try:
            existing = conn.execute(
                "SELECT id FROM Specialist_Doctor_Mapping WHERE id = ?",
                (int(doctor_id),),
            ).fetchone()
            if not existing:
                return {"success": False, "error": f"Specialist doctor id={doctor_id} not found."}
            conn.execute(
                """
                UPDATE Specialist_Doctor_Mapping
                SET speciality_name = ?, doctor_name = ?
                WHERE id = ?
                """,
                (canonical, cleaned_doc, int(doctor_id)),
            )
            conn.commit()
            return {
                "success": True,
                "doctor": {
                    "id": int(doctor_id),
                    "speciality_name": canonical,
                    "doctor_name": cleaned_doc,
                },
            }
        except sqlite3.IntegrityError:
            return {
                "success": False,
                "error": f"'{cleaned_doc}' already exists under {canonical}.",
            }
        finally:
            conn.close()

    @mcp.tool()
    def delete_specialist_doctor(doctor_id: int) -> dict[str, Any]:
        """Delete a specialist doctor mapping by id."""
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT id, speciality_name, doctor_name FROM Specialist_Doctor_Mapping WHERE id = ?",
                (int(doctor_id),),
            ).fetchone()
            if not row:
                return {"success": False, "error": f"Specialist doctor id={doctor_id} not found."}
            conn.execute(
                "DELETE FROM Specialist_Doctor_Mapping WHERE id = ?",
                (int(doctor_id),),
            )
            conn.commit()
            return {
                "success": True,
                "deleted": {
                    "id": row["id"],
                    "speciality_name": row["speciality_name"],
                    "doctor_name": row["doctor_name"],
                },
            }
        finally:
            conn.close()

    @mcp.tool()
    def update_specialist_guidance(
        speciality_name: str, description: str
    ) -> dict[str, Any]:
        """Update the 3-4 sequential consultation steps for a speciality."""
        canonical = _normalize_speciality(speciality_name)
        if not canonical:
            return {
                "success": False,
                "error": f"Invalid speciality. Must be one of: {', '.join(CANONICAL_SPECIALITIES)}",
            }
        steps = _parse_guidance_steps(description)
        if len(steps) < 3 or len(steps) > 4:
            return {
                "success": False,
                "error": "Guidance must contain 3 to 4 sequential steps (one step per line).",
            }
        normalized_desc = "\n".join(f"{idx}. {step}" for idx, step in enumerate(steps, start=1))

        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO Specialist_Guidance (speciality_name, description)
                VALUES (?, ?)
                ON CONFLICT(speciality_name) DO UPDATE SET description = excluded.description
                """,
                (canonical, normalized_desc),
            )
            conn.commit()
            return {
                "success": True,
                "guidance": {
                    "speciality_name": canonical,
                    "description": normalized_desc,
                    "steps": steps,
                },
            }
        finally:
            conn.close()

    @mcp.tool()
    def list_supported_specialties() -> dict[str, Any]:
        """Return all supported hospital specialties that currently have active doctors in SQL."""
        conn = _connect()
        try:
            rows = conn.execute(
                """
                SELECT speciality_name, COUNT(*) AS doctor_count
                FROM Specialist_Doctor_Mapping
                GROUP BY speciality_name
                HAVING COUNT(*) > 0
                ORDER BY speciality_name ASC
                """
            ).fetchall()
            counts = {r["speciality_name"]: int(r["doctor_count"]) for r in rows}
            return {
                "specialties": list(counts.keys()),
                "counts": counts,
            }
        finally:
            conn.close()

    @mcp.tool()
    def search_specialists_by_specialties(
        speciality_names: list[str],
        limit_per_specialty: int = 25,
    ) -> dict[str, Any]:
        """Retrieve bounded verified doctors & guidance across one or more specialties without fabricating."""
        limit = max(1, min(200, int(limit_per_specialty)))
        conn = _connect()
        try:
            results_by_specialty: list[dict[str, Any]] = []
            combined_doctors: list[dict[str, Any]] = []
            combined_guidance: list[str] = []
            seen_guidance: set[str] = set()
            seen_doctors: set[tuple[str, str]] = set()
            supported_matched: list[str] = []
            unsupported: list[str] = []
            unavailable: list[str] = []
            processed_canonicals: set[str] = set()

            for raw_name in speciality_names or []:
                cleaned = " ".join((raw_name or "").split())
                if not cleaned:
                    continue
                canonical = _normalize_speciality(cleaned)
                if not canonical:
                    if cleaned not in unsupported:
                        unsupported.append(cleaned)
                    continue
                if canonical in processed_canonicals:
                    continue
                processed_canonicals.add(canonical)

                doc_rows = conn.execute(
                    """
                    SELECT id, speciality_name, doctor_name
                    FROM Specialist_Doctor_Mapping
                    WHERE LOWER(speciality_name) = LOWER(?)
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (canonical, limit),
                ).fetchall()
                guidance_row = conn.execute(
                    """
                    SELECT description
                    FROM Specialist_Guidance
                    WHERE LOWER(speciality_name) = LOWER(?)
                    """,
                    (canonical,),
                ).fetchone()

                docs = [
                    {
                        "id": row["id"],
                        "speciality_name": row["speciality_name"],
                        "doctor_name": row["doctor_name"],
                    }
                    for row in doc_rows
                ]
                steps = _parse_guidance_steps(
                    guidance_row["description"] if guidance_row else ""
                )
                if not docs:
                    unavailable.append(canonical)
                    continue

                supported_matched.append(canonical)
                results_by_specialty.append(
                    {
                        "speciality_name": canonical,
                        "doctors": docs,
                        "count": len(docs),
                        "guidance_steps": steps,
                    }
                )
                for doc in docs:
                    key = (doc["speciality_name"], doc["doctor_name"])
                    if key not in seen_doctors:
                        seen_doctors.add(key)
                        combined_doctors.append(doc)
                for step in steps:
                    if step not in seen_guidance:
                        seen_guidance.add(step)
                        combined_guidance.append(step)

            return {
                "found": len(combined_doctors) > 0,
                "results_by_specialty": results_by_specialty,
                "doctors": combined_doctors,
                "count": len(combined_doctors),
                "guidance_steps": combined_guidance,
                "supported_matched": supported_matched,
                "unsupported_specialties": unsupported,
                "unavailable_specialties": unavailable,
            }
        finally:
            conn.close()

    @mcp.tool()
    def health_check() -> dict[str, Any]:
        """Check SQL connectivity and specialist dataset counts."""
        conn = _connect()
        try:
            total_docs = conn.execute(
                "SELECT COUNT(*) FROM Specialist_Doctor_Mapping"
            ).fetchone()[0]
            total_guidance = conn.execute(
                "SELECT COUNT(*) FROM Specialist_Guidance"
            ).fetchone()[0]
            return {
                "status": "healthy",
                "service": "SpecialistSQLService",
                "total_specialists": total_docs,
                "total_guidance": total_guidance,
            }
        finally:
            conn.close()

    return mcp


def main() -> None:
    load_dotenv(override=False)
    parser = argparse.ArgumentParser(description="MCP Server 1: Specialist SQL Service")
    parser.add_argument(
        "--host",
        default=os.getenv("MCP_SPECIALIST_HOST", "127.0.0.1"),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("MCP_SPECIALIST_PORT", "8001")),
    )
    parser.add_argument(
        "--data-dir",
        default=None,
    )
    args = parser.parse_args()
    if args.data_dir:
        set_db_path(_resolve_db_path(args.data_dir))
    else:
        set_db_path(_resolve_db_path())

    # Ensure schema exists before accepting connections
    conn = _connect()
    conn.close()

    server = create_mcp_server(host=args.host, port=args.port)
    server.run(transport="streamable-http")


if __name__ == "__main__":
    main()
