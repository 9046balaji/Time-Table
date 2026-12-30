import logging
from typing import Any, Dict, Optional, Union
from pydantic import BaseModel, Field, StrictInt, StrictStr

logger = logging.getLogger(__name__)


class MCPRequest(BaseModel):
    jsonrpc: StrictStr
    id: Optional[Union[StrictStr, StrictInt]] = None
    method: StrictStr  # "tools/list", "tools/call", "ping"
    params: Any = Field(default_factory=dict)


class MCPTimetableServer:
    """
    Custom JSON-RPC 2.0 HTTP dispatcher for bounded timetable tools.

    It exposes tools/list and tools/call-shaped methods, but does not implement
    the MCP initialization handshake or claim full MCP transport compliance.
    """

    AVAILABLE_TOOLS = [
        {
            "name": "detect_room_clashes",
            "description": "Runs a bounded ConflictChecker scan on a tenant-owned timetable version and reports room-clash count plus checked-rule validity. It does not certify curriculum demand, policy completeness, or accreditation readiness.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "version_id": {"type": "integer", "minimum": 1, "description": "Timetable version ID (defaults to the current tenant version)"}
                }
            }
        },
        {
            "name": "validate_candidate_conflicts",
            "description": "Checks room, faculty, and section coordinate conflicts and returns a SHA-256 content digest. This is not a formal proof, Merkle root, full hard-rule audit, or accreditation certificate.",
            "inputSchema": {
                "type": "object",
                "required": ["entries"],
                "additionalProperties": False,
                "properties": {"entries": {
                    "type": "array", "minItems": 1, "maxItems": 10000,
                    "items": {
                        "type": "object", "required": ["day", "period"],
                        "additionalProperties": False,
                        "properties": {
                            "day": {"type": "string", "minLength": 1, "maxLength": 20},
                            "period": {"type": "integer", "minimum": 1},
                            "room": {"type": "string"}, "section": {"type": "string"},
                            "faculty": {"type": "string"}, "faculty_name": {"type": "string"},
                        },
                    },
                }},
            }
        }
    ]
    # Dispatch from the same names exposed by tools/list. Contract tests assert
    # every advertised capability resolves to one of these real handlers.
    TOOL_HANDLERS = {
        "detect_room_clashes": "_handle_detect_room_clashes",
        "validate_candidate_conflicts": "_handle_validate_candidate_conflicts",
    }

    @staticmethod
    def _rpc_error(request_id: Union[str, int, None], code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    @classmethod
    def invalid_request(cls, request_id: Union[str, int, None] = None) -> Dict[str, Any]:
        return cls._rpc_error(request_id, -32600, "Invalid Request")

    @staticmethod
    def _validate_tool_arguments(tool_name: str, arguments: Any) -> Optional[str]:
        if not isinstance(arguments, dict):
            return "arguments must be an object"
        if tool_name == "detect_room_clashes":
            if set(arguments) - {"version_id"}:
                return "detect_room_clashes accepts only version_id"
            version_id = arguments.get("version_id")
            if version_id is not None and (type(version_id) is not int or version_id < 1):
                return "version_id must be a positive integer"
            return None
        if tool_name == "validate_candidate_conflicts":
            if set(arguments) != {"entries"}:
                return "validate_candidate_conflicts requires only entries"
            entries = arguments["entries"]
            if not isinstance(entries, list) or not 1 <= len(entries) <= 10000:
                return "entries must be a non-empty array containing at most 10000 records"
            allowed_fields = {"day", "period", "room", "section", "faculty", "faculty_name"}
            for index, entry in enumerate(entries):
                if not isinstance(entry, dict) or set(entry) - allowed_fields:
                    return f"entries[{index}] must be an object with supported timetable fields"
                day = entry.get("day")
                period = entry.get("period")
                if not isinstance(day, str) or not day.strip() or len(day) > 20:
                    return f"entries[{index}].day must be a non-empty string of at most 20 characters"
                if type(period) is not int or period < 1:
                    return f"entries[{index}].period must be a positive integer"
                for field in allowed_fields - {"day", "period"}:
                    if field in entry and not isinstance(entry[field], str):
                        return f"entries[{index}].{field} must be a string"
            return None
        return "tool is not executable"

    @classmethod
    async def process_rpc_request(cls, req: MCPRequest, db=None) -> Optional[Dict[str, Any]]:
        """Dispatch a request; valid JSON-RPC notifications execute without a response."""
        if req.jsonrpc != "2.0" or not isinstance(req.method, str) or not req.method.strip():
            request_id = req.id if type(req.id) in (str, int) else None
            return cls.invalid_request(request_id)
        if req.id is None:
            notification = req.model_copy(update={"id": "__notification__"})
            await cls._process_request(notification, db=db)
            return None
        return await cls._process_request(req, db=db)

    @classmethod
    async def _process_request(cls, req: MCPRequest, db=None) -> Dict[str, Any]:
        """Handles an incoming JSON-RPC 2.0 request."""
        if (req.jsonrpc != "2.0" or type(req.id) not in (str, int)
                or (isinstance(req.id, str) and not req.id.strip())
                or not isinstance(req.method, str) or not req.method.strip()):
            request_id = req.id if type(req.id) in (str, int) else None
            return cls.invalid_request(request_id)
        if req.method == "ping":
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                # Preserve the established response for clients of this
                # custom legacy JSON-RPC endpoint. The official SDK v2 route
                # implements its own protocol-native behavior.
                "result": {"status": "pong"}
            }

        elif req.method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "result": {
                    "tools": cls.AVAILABLE_TOOLS
                }
            }

        elif req.method == "tools/call":
            if not isinstance(req.params, dict):
                return cls._rpc_error(req.id, -32602, "params must be an object")
            tool_name = req.params.get("name")
            if not isinstance(tool_name, str) or not tool_name:
                return cls._rpc_error(req.id, -32602, "params.name must be a non-empty string")
            executable_tools = set(cls.TOOL_HANDLERS)
            if tool_name not in executable_tools:
                return cls._rpc_error(req.id, -32601, f"Method/Tool '{tool_name}' not found")
            arguments = req.params.get("arguments", {})
            validation_error = cls._validate_tool_arguments(tool_name, arguments)
            if validation_error:
                return cls._rpc_error(req.id, -32602, validation_error)

            handler_name = cls.TOOL_HANDLERS[tool_name]
            handler = getattr(cls, handler_name, None)
            if not callable(handler):
                return cls._rpc_error(req.id, -32601, f"Method/Tool '{tool_name}' not found")
            # Explicit fail-closed tenant policy scope for MCP execution outside HTTP middleware (NEW-55).
            from solver.legacy_compat import legacy_policy_scope
            with legacy_policy_scope({"enable_legacy_vfstr_room_aliases": False, "enable_legacy_vfstr_subject_aliases": False}):
                return await handler(req.id, arguments, db)
        else:
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "error": {
                    "code": -32600,
                    "message": f"Unsupported MCP method '{req.method}'"
                }
            }

    @classmethod
    async def _handle_detect_room_clashes(cls, request_id, arguments, db):
        from app.services.timetable_service import TimetableService
        from backend.solver.conflict_checker import ConflictChecker
        if not db:
            return cls._rpc_error(
                request_id, -32001,
                "DB_UNAVAILABLE: Cannot run conflict check without a database session.",
            )
        tt = await TimetableService.get_version_timetable(
            db, version_id=arguments.get("version_id"), section_name="ALL",
        )
        if tt.get("version_id") is None:
            return cls._rpc_error(
                request_id, -32004,
                "VERSION_NOT_FOUND: The requested timetable version is unavailable in this institution.",
            )
        report = ConflictChecker().detect(tt.get("entries", []))
        return {
            "jsonrpc": "2.0", "id": request_id,
            "result": {
                "evidence_type": "ROOM_CONFLICT_CHECK",
                "validation_scope": "bounded ConflictChecker.detect hard-rule checks; curriculum demand and policy completeness are not certified",
                "status": "SUCCESS",
                "room_clashes": report.room_clashes,
                "is_valid": report.is_valid,
            },
        }

    @classmethod
    async def _handle_validate_candidate_conflicts(cls, request_id, arguments, db):
        from app.services.enhanced_agent_blueprints import EnhancedValidatorAgent
        summary = EnhancedValidatorAgent().summarize_candidate_conflicts(arguments["entries"])
        return {"jsonrpc": "2.0", "id": request_id, "result": summary}
