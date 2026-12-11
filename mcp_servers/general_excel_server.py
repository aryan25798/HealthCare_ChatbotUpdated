"""MCP Server 2: General Physician Excel Service (Streamable HTTP on :8002/mcp).

Strictly owns and isolates `general_physicians.xlsx`:
- Sheet: `General_Issue_Doctor_Mapping`
- Columns: `issue_name`, `doctor_name`
- Watches the `.xlsx` file via both `watchdog` and `mtime_ns` verification so any
  external Excel edits or admin mutations hot-reload live without restart.
"""

from __future__ import annotations

import argparse
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from openpyxl import Workbook, load_workbook
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

SHEET_NAME = "General_Issue_Doctor_Mapping"

_SYMPTOM_SYNONYMS: dict[str, str] = {
    "fever": "Fever",
    "high temperature": "Fever",
    "mild fever": "Fever",
    "feverish": "Fever",
    "pyrexia": "Fever",
    "chills": "Fever",
    "headache": "Headache",
    "head pain": "Headache",
    "tension headache": "Headache",
    "common cold": "Common Cold",
    "cold": "Common Cold",
    "runny nose": "Common Cold",
    "stuffy nose": "Common Cold",
    "nasal congestion": "Common Cold",
    "blocked nose": "Common Cold",
    "cough": "Cough",
    "dry cough": "Cough",
    "wet cough": "Cough",
    "coughing": "Cough",
    "sore throat": "Sore Throat",
    "throat pain": "Sore Throat",
    "scratchy throat": "Sore Throat",
    "throat irritation": "Sore Throat",
    "body ache": "Body Ache",
    "body pain": "Body Ache",
    "muscle ache": "Body Ache",
    "myalgia": "Body Ache",
    "malaise": "Body Ache",
    "seasonal flu": "Seasonal Flu",
    "flu": "Seasonal Flu",
    "influenza": "Seasonal Flu",
    "viral flu": "Seasonal Flu",
    "mild gastritis / acidity": "Mild Gastritis / Acidity",
    "mild gastritis": "Mild Gastritis / Acidity",
    "gastritis": "Mild Gastritis / Acidity",
    "acidity": "Mild Gastritis / Acidity",
    "heartburn": "Mild Gastritis / Acidity",
    "acid reflux": "Mild Gastritis / Acidity",
    "indigestion": "Mild Gastritis / Acidity",
    "fatigue": "Fatigue",
    "tiredness": "Fatigue",
    "weakness": "Fatigue",
    "exhaustion": "Fatigue",
    "lethargy": "Fatigue",
    "allergic rhinitis": "Allergic Rhinitis",
    "allergy": "Allergic Rhinitis",
    "allergies": "Allergic Rhinitis",
    "sneezing": "Allergic Rhinitis",
    "hay fever": "Allergic Rhinitis",
}


class ExcelRosterStore:
    """Thread-safe, live-reloading in-memory store backed by general_physicians.xlsx."""

    def __init__(self, excel_path: Path) -> None:
        self.excel_path = excel_path.resolve()
        self._lock = threading.RLock()
        self._rows: list[dict[str, Any]] = []
        self._last_sig: tuple[int, int] | None = None
        self._reload_count: int = 0
        self._degraded: bool = False
        self._last_error: str | None = None
        self._observer: Any = None
        self._ensure_file_exists()
        self.reload(force=True)

    def _ensure_file_exists(self) -> None:
        if self.excel_path.exists():
            return
        self.excel_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_rows_atomic([])

    def _get_file_signature(self) -> tuple[int, int] | None:
        try:
            st = self.excel_path.stat()
            return (st.st_mtime_ns, st.st_size)
        except FileNotFoundError:
            return None

    def _load_from_disk(self) -> list[dict[str, Any]]:
        if not self.excel_path.exists():
            return []
        wb = load_workbook(self.excel_path, read_only=True, data_only=True)
        try:
            if SHEET_NAME not in wb.sheetnames:
                return []
            ws = wb[SHEET_NAME]
            rows: list[dict[str, Any]] = []
            headers: list[str] = []
            for idx, raw_row in enumerate(ws.iter_rows(values_only=True)):
                if idx == 0:
                    headers = [str(c).strip() if c is not None else "" for c in raw_row]
                    continue
                if not raw_row or len(raw_row) < 2:
                    continue
                if "issue_name" in headers and "doctor_name" in headers:
                    i_idx = headers.index("issue_name")
                    d_idx = headers.index("doctor_name")
                else:
                    i_idx, d_idx = 0, 1
                issue_val = raw_row[i_idx] if i_idx < len(raw_row) else None
                doc_val = raw_row[d_idx] if d_idx < len(raw_row) else None
                issue_str = " ".join(str(issue_val or "").split())
                doc_str = " ".join(str(doc_val or "").split())
                if issue_str and doc_str:
                    rows.append(
                        {
                            "id": len(rows) + 1,
                            "issue_name": issue_str,
                            "doctor_name": doc_str,
                        }
                    )
            return rows
        finally:
            wb.close()

    def _write_rows_atomic(self, rows: list[tuple[str, str]]) -> None:
        self.excel_path.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        ws = wb.active
        ws.title = SHEET_NAME
        ws.append(["issue_name", "doctor_name"])
        for issue_name, doctor_name in rows:
            ws.append([issue_name, doctor_name])

        fd, tmp_name = tempfile.mkstemp(
            prefix=".tmp_gp_", suffix=".xlsx", dir=str(self.excel_path.parent)
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            wb.save(tmp_path)
            wb.close()
            os.replace(tmp_path, self.excel_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def reload(self, force: bool = False) -> bool:
        """Reload rows from disk if mtime_ns/size changed or force=True.

        If the workbook is corrupted mid-edit on disk, preserve the last-known-good
        in-memory roster and mark health degraded instead of crashing live lookups.
        """
        with self._lock:
            sig = self._get_file_signature()
            if not force and sig == self._last_sig:
                return False
            try:
                loaded = self._load_from_disk()
            except Exception as exc:
                self._degraded = True
                self._last_error = f"{type(exc).__name__}: {exc}"
                self._last_sig = sig
                if self._rows:
                    return False
                raise
            self._rows = loaded
            self._last_sig = self._get_file_signature()
            self._reload_count += 1
            self._degraded = False
            self._last_error = None
            return True

    def start_watcher(self) -> None:
        """Start watchdog Observer on parent directory for immediate hot-reload."""
        if self._observer is not None:
            return
        store = self
        target_name = self.excel_path.name

        class _Handler(FileSystemEventHandler):
            def _handle(self, event: FileSystemEvent) -> None:
                src_name = Path(str(event.src_path)).name
                dest_name = Path(str(getattr(event, "dest_path", "") or "")).name
                if src_name == target_name or dest_name == target_name:
                    store.reload(force=True)

            def on_modified(self, event: FileSystemEvent) -> None:
                self._handle(event)

            def on_created(self, event: FileSystemEvent) -> None:
                self._handle(event)

            def on_moved(self, event: FileSystemEvent) -> None:
                self._handle(event)

        observer = Observer()
        observer.schedule(_Handler(), str(self.excel_path.parent), recursive=False)
        observer.daemon = True
        observer.start()
        self._observer = observer

    def stop_watcher(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=2.0)
            self._observer = None

    def _match_issue(self, query: str, available_issues: list[str]) -> str | None:
        cleaned = " ".join((query or "").strip().lower().split())
        if not cleaned:
            return None

        # 1. Exact case-insensitive match against live Excel issues
        issue_by_lower = {issue.lower(): issue for issue in available_issues}
        if cleaned in issue_by_lower:
            return issue_by_lower[cleaned]

        # 2. Exact synonym match
        if cleaned in _SYMPTOM_SYNONYMS:
            candidate = _SYMPTOM_SYNONYMS[cleaned]
            if candidate.lower() in issue_by_lower:
                return issue_by_lower[candidate.lower()]

        # 3. Substring match on live Excel issues (longest match first)
        for issue_lower in sorted(issue_by_lower.keys(), key=len, reverse=True):
            if issue_lower in cleaned or (len(cleaned) >= 4 and cleaned in issue_lower):
                return issue_by_lower[issue_lower]

        # 4. Phrase match from synonym dictionary
        for phrase in sorted(_SYMPTOM_SYNONYMS.keys(), key=len, reverse=True):
            if phrase in cleaned:
                candidate = _SYMPTOM_SYNONYMS[phrase]
                if candidate.lower() in issue_by_lower:
                    return issue_by_lower[candidate.lower()]

        return None

    def get_by_issue(self, issue_or_symptom: str) -> dict[str, Any]:
        with self._lock:
            self.reload(force=False)
            available_issues = sorted({r["issue_name"] for r in self._rows})
            matched_issue = self._match_issue(issue_or_symptom, available_issues)
            if not matched_issue:
                return {
                    "matched": False,
                    "query": issue_or_symptom,
                    "issue_name": None,
                    "doctors": [],
                    "count": 0,
                    "available_issues": available_issues,
                }
            doctors = [
                dict(r)
                for r in self._rows
                if r["issue_name"].lower() == matched_issue.lower()
            ]
            return {
                "matched": len(doctors) > 0,
                "query": issue_or_symptom,
                "issue_name": matched_issue,
                "doctors": doctors,
                "count": len(doctors),
                "available_issues": available_issues,
            }

    def list_all(
        self,
        issue_name: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        with self._lock:
            self.reload(force=False)
            filtered = self._rows
            if issue_name and issue_name.strip():
                target = issue_name.strip().lower()
                filtered = [r for r in filtered if r["issue_name"].lower() == target]
            if search and search.strip():
                term = search.strip().lower()
                filtered = [
                    r
                    for r in filtered
                    if term in r["doctor_name"].lower() or term in r["issue_name"].lower()
                ]
            total = len(filtered)
            page = max(1, int(page))
            page_size = max(1, min(200, int(page_size)))
            start = (page - 1) * page_size
            items = [dict(r) for r in filtered[start : start + page_size]]

            breakdown: dict[str, int] = {}
            for r in self._rows:
                breakdown[r["issue_name"]] = breakdown.get(r["issue_name"], 0) + 1

            return {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
                "breakdown": dict(sorted(breakdown.items())),
                "issues": sorted(breakdown.keys()),
            }

    def add_physician(self, issue_name: str, doctor_name: str) -> dict[str, Any]:
        clean_issue = " ".join((issue_name or "").split())
        clean_doc = " ".join((doctor_name or "").split())
        if len(clean_issue) < 2:
            return {"success": False, "error": "Issue name must be at least 2 characters."}
        if len(clean_doc) < 3:
            return {"success": False, "error": "Doctor name must be at least 3 characters."}

        with self._lock:
            self.reload(force=False)
            for r in self._rows:
                if (
                    r["issue_name"].lower() == clean_issue.lower()
                    and r["doctor_name"].lower() == clean_doc.lower()
                ):
                    return {
                        "success": False,
                        "error": f"'{clean_doc}' is already mapped to '{r['issue_name']}'.",
                    }
            new_rows = [(r["issue_name"], r["doctor_name"]) for r in self._rows]
            new_rows.append((clean_issue, clean_doc))
            self._write_rows_atomic(new_rows)
            self.reload(force=True)
            created = self._rows[-1]
            return {"success": True, "doctor": dict(created)}

    def update_physician(
        self, row_id: int, issue_name: str, doctor_name: str
    ) -> dict[str, Any]:
        clean_issue = " ".join((issue_name or "").split())
        clean_doc = " ".join((doctor_name or "").split())
        if len(clean_issue) < 2:
            return {"success": False, "error": "Issue name must be at least 2 characters."}
        if len(clean_doc) < 3:
            return {"success": False, "error": "Doctor name must be at least 3 characters."}

        with self._lock:
            self.reload(force=False)
            idx = int(row_id) - 1
            if idx < 0 or idx >= len(self._rows):
                return {"success": False, "error": f"General physician id={row_id} not found."}
            for i, r in enumerate(self._rows):
                if (
                    i != idx
                    and r["issue_name"].lower() == clean_issue.lower()
                    and r["doctor_name"].lower() == clean_doc.lower()
                ):
                    return {
                        "success": False,
                        "error": f"'{clean_doc}' is already mapped to '{r['issue_name']}'.",
                    }
            new_rows = [(r["issue_name"], r["doctor_name"]) for r in self._rows]
            new_rows[idx] = (clean_issue, clean_doc)
            self._write_rows_atomic(new_rows)
            self.reload(force=True)
            return {"success": True, "doctor": dict(self._rows[idx])}

    def delete_physician(self, row_id: int) -> dict[str, Any]:
        with self._lock:
            self.reload(force=False)
            idx = int(row_id) - 1
            if idx < 0 or idx >= len(self._rows):
                return {"success": False, "error": f"General physician id={row_id} not found."}
            removed = dict(self._rows[idx])
            new_rows = [
                (r["issue_name"], r["doctor_name"])
                for i, r in enumerate(self._rows)
                if i != idx
            ]
            self._write_rows_atomic(new_rows)
            self.reload(force=True)
            return {"success": True, "deleted": removed}

    def health(self) -> dict[str, Any]:
        with self._lock:
            self.reload(force=False)
            issues = sorted({r["issue_name"] for r in self._rows})
            return {
                "status": "degraded" if self._degraded else "healthy",
                "degraded": self._degraded,
                "last_error": self._last_error,
                "service": "GeneralExcelService",
                "excel_path": str(self.excel_path),
                "total_general_physicians": len(self._rows),
                "total_issues": len(issues),
                "reload_count": self._reload_count,
                "last_mtime_ns": self._last_sig[0] if self._last_sig else None,
            }


_STORE: ExcelRosterStore | None = None


def _resolve_excel_path(data_dir: str | Path | None = None) -> Path:
    if data_dir is not None:
        base = Path(data_dir).resolve()
    else:
        raw = os.getenv("DATA_DIR", "./data").strip() or "./data"
        base = Path(raw)
        if not base.is_absolute():
            base = (Path(__file__).resolve().parent.parent / base).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base / "general_physicians.xlsx"


def get_store() -> ExcelRosterStore:
    global _STORE
    if _STORE is None:
        _STORE = ExcelRosterStore(_resolve_excel_path())
    return _STORE


def set_store(store: ExcelRosterStore) -> None:
    global _STORE
    _STORE = store


def create_mcp_server(
    host: str = "127.0.0.1",
    port: int = 8002,
    store: ExcelRosterStore | None = None,
) -> FastMCP:
    """Create and configure the General Excel FastMCP server."""
    if store is not None:
        set_store(store)

    mcp = FastMCP(
        "GeneralExcelService",
        host=host,
        port=port,
        stateless_http=True,
        json_response=True,
    )

    @mcp.tool()
    def get_general_physicians(issue_or_symptom: str) -> dict[str, Any]:
        """Query general_physicians.xlsx and return ALL general physicians matching the issue/symptom."""
        return get_store().get_by_issue(issue_or_symptom)

    @mcp.tool()
    def list_all_general_physicians(
        issue_name: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """Paginated list of general physicians from general_physicians.xlsx for Admin Portal."""
        return get_store().list_all(
            issue_name=issue_name, search=search, page=page, page_size=page_size
        )

    @mcp.tool()
    def add_general_physician(issue_name: str, doctor_name: str) -> dict[str, Any]:
        """Append a general physician to general_physicians.xlsx and reload live."""
        return get_store().add_physician(issue_name=issue_name, doctor_name=doctor_name)

    @mcp.tool()
    def update_general_physician(
        row_id: int, issue_name: str, doctor_name: str
    ) -> dict[str, Any]:
        """Update a general physician entry in general_physicians.xlsx and reload live."""
        return get_store().update_physician(
            row_id=row_id, issue_name=issue_name, doctor_name=doctor_name
        )

    @mcp.tool()
    def delete_general_physician(row_id: int) -> dict[str, Any]:
        """Delete a general physician entry from general_physicians.xlsx and reload live."""
        return get_store().delete_physician(row_id=row_id)

    @mcp.tool()
    def list_supported_issues() -> dict[str, Any]:
        """Return live unique general primary-care issue categories and doctor counts from Excel."""
        res = get_store().list_all(page=1, page_size=1)
        return {
            "issues": res.get("issues", []),
            "counts": res.get("breakdown", {}),
        }

    @mcp.tool()
    def health_check() -> dict[str, Any]:
        """Check Excel file accessibility, doctor count, and hot-reload state."""
        return get_store().health()

    return mcp


def main() -> None:
    load_dotenv(override=False)
    parser = argparse.ArgumentParser(description="MCP Server 2: General Excel Service")
    parser.add_argument(
        "--host",
        default=os.getenv("MCP_GENERAL_HOST", "127.0.0.1"),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("MCP_GENERAL_PORT", "8002")),
    )
    parser.add_argument(
        "--data-dir",
        default=None,
    )
    args = parser.parse_args()

    store = ExcelRosterStore(_resolve_excel_path(args.data_dir))
    store.start_watcher()
    set_store(store)

    server = create_mcp_server(host=args.host, port=args.port, store=store)
    try:
        server.run(transport="streamable-http")
    finally:
        store.stop_watcher()


if __name__ == "__main__":
    main()
