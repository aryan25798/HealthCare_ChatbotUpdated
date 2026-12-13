"""Async Streamable HTTP MCP Client Manager.

STRICT ISOLATION RULE:
This module communicates ONLY with MCP Server 1 and MCP Server 2 over Streamable HTTP.
It NEVER imports sqlite3, pandas, or openpyxl.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


class MCPServiceError(RuntimeError):
    """Raised when an MCP server is unreachable, times out, or returns an invalid payload."""


def _extract_tool_json(result: Any) -> dict[str, Any]:
    """Decode JSON payload from an MCP CallToolResult cleanly."""
    if getattr(result, "isError", False):
        text_parts = [
            getattr(c, "text", str(c)) for c in (getattr(result, "content", None) or [])
        ]
        raise MCPServiceError("; ".join(text_parts) or "MCP tool returned an error.")

    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        return structured

    content = getattr(result, "content", None) or []
    for item in content:
        text = getattr(item, "text", None)
        if text is None:
            continue
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
            return {"data": parsed}
        except json.JSONDecodeError:
            return {"text": text}
    return {}


class MCPClientManager:
    """Stateless Streamable HTTP client facade for MCP Server 1 & MCP Server 2."""

    def __init__(
        self,
        specialist_url: str,
        general_url: str,
        call_timeout: float = 10.0,
    ) -> None:
        self.specialist_url = specialist_url
        self.general_url = general_url
        self.call_timeout = call_timeout
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._cache_ttl = 30.0
        self._call_semaphore = asyncio.Semaphore(6)
        self._cache_locks: dict[str, asyncio.Lock] = {
            "specialties": asyncio.Lock(),
            "general_issues": asyncio.Lock(),
        }

    async def _get_cached_meta(
        self,
        cache_key: str,
        server_url: str,
        tool_name: str,
        *,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """Single-flight TTL cache lookup avoiding cold-start MCP stampedes."""
        now = time.monotonic()
        cached = self._cache.get(cache_key)
        if use_cache and cached and (now - cached[0]) < self._cache_ttl:
            return cached[1]
        lock = self._cache_locks.setdefault(cache_key, asyncio.Lock())
        async with lock:
            now_locked = time.monotonic()
            cached = self._cache.get(cache_key)
            if use_cache and cached and (now_locked - cached[0]) < self._cache_ttl:
                return cached[1]
            res = await self._call_tool(server_url, tool_name, {})
            self._cache[cache_key] = (time.monotonic(), res)
            return res

    async def _call_tool(
        self, server_url: str, tool_name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        async def _invoke() -> dict[str, Any]:
            async with streamablehttp_client(
                server_url,
                timeout=self.call_timeout,
                sse_read_timeout=self.call_timeout,
            ) as (read_stream, write_stream, _):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(tool_name, arguments or {})
                    return _extract_tool_json(result)

        async def _run_once() -> dict[str, Any]:
            async with self._call_semaphore:
                return await asyncio.wait_for(_invoke(), timeout=self.call_timeout)

        for attempt in range(2):
            try:
                return await _run_once()
            except MCPServiceError:
                raise
            except TimeoutError as exc:
                if attempt == 0:
                    await asyncio.sleep(0.05)
                    continue
                raise MCPServiceError(
                    f"MCP call '{tool_name}' to {server_url} failed: {type(exc).__name__}"
                ) from exc
            except Exception as exc:
                msg_low = str(exc).lower()
                is_transient = attempt == 0 and (
                    "timeout" in msg_low
                    or "reset" in msg_low
                    or "closed" in msg_low
                ) and "refused" not in msg_low
                if is_transient:
                    await asyncio.sleep(0.05)
                    continue
                raise MCPServiceError(
                    f"MCP call '{tool_name}' to {server_url} failed: {type(exc).__name__}"
                ) from exc
        raise MCPServiceError(f"MCP call '{tool_name}' to {server_url} failed.")

    # --- MCP Server 1 (Specialist SQL Service) ---

    async def get_specialists_and_guidance(self, speciality_name: str) -> dict[str, Any]:
        return await self._call_tool(
            self.specialist_url,
            "get_specialists_and_guidance",
            {"speciality_name": speciality_name},
        )

    async def list_supported_specialties(self, use_cache: bool = True) -> dict[str, Any]:
        return await self._get_cached_meta(
            "specialties",
            self.specialist_url,
            "list_supported_specialties",
            use_cache=use_cache,
        )

    async def search_specialists_by_specialties(
        self, speciality_names: list[str], limit_per_specialty: int = 25
    ) -> dict[str, Any]:
        return await self._call_tool(
            self.specialist_url,
            "search_specialists_by_specialties",
            {
                "speciality_names": speciality_names,
                "limit_per_specialty": limit_per_specialty,
            },
        )

    async def list_all_specialists(
        self,
        speciality_name: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        return await self._call_tool(
            self.specialist_url,
            "list_all_specialists",
            {
                "speciality_name": speciality_name,
                "search": search,
                "page": page,
                "page_size": page_size,
            },
        )

    async def list_all_guidance(self) -> dict[str, Any]:
        return await self._call_tool(self.specialist_url, "list_all_guidance", {})

    async def add_specialist_doctor(
        self, speciality_name: str, doctor_name: str
    ) -> dict[str, Any]:
        return await self._call_tool(
            self.specialist_url,
            "add_specialist_doctor",
            {"speciality_name": speciality_name, "doctor_name": doctor_name},
        )

    async def update_specialist_doctor(
        self, doctor_id: int, speciality_name: str, doctor_name: str
    ) -> dict[str, Any]:
        return await self._call_tool(
            self.specialist_url,
            "update_specialist_doctor",
            {
                "doctor_id": doctor_id,
                "speciality_name": speciality_name,
                "doctor_name": doctor_name,
            },
        )

    async def delete_specialist_doctor(self, doctor_id: int) -> dict[str, Any]:
        return await self._call_tool(
            self.specialist_url,
            "delete_specialist_doctor",
            {"doctor_id": doctor_id},
        )

    async def update_specialist_guidance(
        self, speciality_name: str, description: str
    ) -> dict[str, Any]:
        return await self._call_tool(
            self.specialist_url,
            "update_specialist_guidance",
            {"speciality_name": speciality_name, "description": description},
        )

    async def specialist_health(self) -> dict[str, Any]:
        return await self._call_tool(self.specialist_url, "health_check", {})

    # --- MCP Server 2 (General Excel Service) ---

    async def get_general_physicians(self, issue_or_symptom: str) -> dict[str, Any]:
        return await self._call_tool(
            self.general_url,
            "get_general_physicians",
            {"issue_or_symptom": issue_or_symptom},
        )

    async def list_supported_issues(self, use_cache: bool = True) -> dict[str, Any]:
        return await self._get_cached_meta(
            "general_issues",
            self.general_url,
            "list_supported_issues",
            use_cache=use_cache,
        )

    async def list_all_general_physicians(
        self,
        issue_name: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        return await self._call_tool(
            self.general_url,
            "list_all_general_physicians",
            {
                "issue_name": issue_name,
                "search": search,
                "page": page,
                "page_size": page_size,
            },
        )

    async def add_general_physician(
        self, issue_name: str, doctor_name: str
    ) -> dict[str, Any]:
        return await self._call_tool(
            self.general_url,
            "add_general_physician",
            {"issue_name": issue_name, "doctor_name": doctor_name},
        )

    async def update_general_physician(
        self, row_id: int, issue_name: str, doctor_name: str
    ) -> dict[str, Any]:
        return await self._call_tool(
            self.general_url,
            "update_general_physician",
            {"row_id": row_id, "issue_name": issue_name, "doctor_name": doctor_name},
        )

    async def delete_general_physician(self, row_id: int) -> dict[str, Any]:
        return await self._call_tool(
            self.general_url,
            "delete_general_physician",
            {"row_id": row_id},
        )

    async def general_health(self) -> dict[str, Any]:
        return await self._call_tool(self.general_url, "health_check", {})

    # --- Verification Helper ---

    async def verify_doctor_exists(
        self, doctor_name: str, care_type: str | None = None
    ) -> dict[str, Any] | None:
        """Verify via MCP servers that a doctor exists in either Specialist SQL or General Excel."""
        target = " ".join((doctor_name or "").split()).lower()
        if not target:
            return None

        if care_type in (None, "Specialised"):
            res = await self.list_all_specialists(search=doctor_name, page=1, page_size=50)
            for item in res.get("items", []):
                if item.get("doctor_name", "").strip().lower() == target:
                    return {
                        "doctor_name": item["doctor_name"],
                        "speciality_or_issue": item["speciality_name"],
                        "care_type": "Specialised",
                    }

        if care_type in (None, "General"):
            res = await self.list_all_general_physicians(
                search=doctor_name, page=1, page_size=50
            )
            for item in res.get("items", []):
                if item.get("doctor_name", "").strip().lower() == target:
                    return {
                        "doctor_name": item["doctor_name"],
                        "speciality_or_issue": item["issue_name"],
                        "care_type": "General",
                    }
        return None
