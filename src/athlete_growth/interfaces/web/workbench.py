"""Profile-bound Web gateway for the product's MCP catalog and explicit confirmations."""

from __future__ import annotations

import json
import secrets
import threading
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from athlete_growth.adapters.storage import ProfileRegistry
from athlete_growth.interfaces.mcp.server import handle_message, tool_catalog
from athlete_growth.interfaces.web.records import _snapshot

_TTL = 300
_STALE = "确认已过期或记录有变化，请重新预览。"
_DRAFTS = {
    "propose_goal": "confirm_goal",
    "preview_goal_change": "confirm_goal_change",
    "preview_plan": "confirm_plan",
    "preview_plan_blocks": "confirm_plan",
    "preview_plan_adjustment": "confirm_plan",
    "preview_plan_update": "confirm_plan",
}
_HASHED = {
    "preview_season",
    "preview_sport_calibration", "preview_training_memory", "preview_training_preferences",
    "preview_plan_execution", "preview_check_in", "preview_training_decision",
}


class WorkbenchError(ValueError):
    """A user-facing error, never a raw exception from a device or a database."""


@dataclass(frozen=True)
class _Ticket:
    until: float
    name: str
    arguments: dict[str, Any]
    preview: dict[str, Any]


def _key(name: str, arguments: dict[str, Any]) -> str:
    # In Python True == 1. Compare JSON values so booleans never match scores.
    try:
        return json.dumps([name, arguments], sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise WorkbenchError("参数格式无效，请检查输入。") from None


def _next_step(
    name: str, arguments: dict[str, Any], result: dict[str, Any],
) -> dict[str, Any] | None:
    if result.get("blocked") or result.get("missing_fields") or result.get("confirmed"):
        return None
    if name in _DRAFTS:
        field = "proposal_id" if name == "propose_goal" else "preview_id"
        key, revision = result.get(field), result.get("revision")
        if isinstance(key, str) and key and type(revision) is int:
            return {"name": _DRAFTS[name], "arguments": {field: key, "revision": revision}}
    if name in _HASHED:
        digest = result.get("preview_hash")
        if isinstance(digest, str) and digest:
            return {
                "name": name.replace("preview_", "confirm_", 1),
                "arguments": {**arguments, "preview_hash": digest},
            }
    if name == "get_growth_profile":
        candidate = result.get("candidate_adaptation")
        if isinstance(candidate, dict) and candidate.get("adaptation_id"):
            return {
                "name": "confirm_growth_adaptation",
                "arguments": {"adaptation_id": candidate["adaptation_id"]},
            }
    return None


class Workbench:
    def __init__(self, home: Path):
        self.home = home.expanduser().resolve()
        self.registry = ProfileRegistry(self.home / "config.toml")
        self.subject = self.registry.default_profile_id()
        if not self.subject:
            raise WorkbenchError("请先初始化本机训练档案。")
        self._lock = threading.Lock()
        self._tools: dict[str, Any] = {str(t["name"]): t for t in tool_catalog()}
        self._previews: dict[str, _Ticket] = {}
        self._pending: dict[str, _Ticket] = {}

    def catalog(self) -> list[dict[str, object]]:
        return tool_catalog()

    def _check(self) -> None:
        if self.registry.default_profile_id() != self.subject:
            self._previews.clear()
            self._pending.clear()
            raise WorkbenchError("当前档案已切换，请重新启动网页服务。")

    def _call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self._check()
        frame = handle_message({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }, self.home)
        self._check()
        data = frame.get("result") if frame else None
        if not isinstance(data, dict):
            raise WorkbenchError("工具未返回有效结果，请先核对当前记录。")
        result = data.get("structuredContent")
        if data.get("isError") or not isinstance(result, dict):
            # handle_message only puts approved, fixed product errors in this field.
            detail = result.get("error") if isinstance(result, dict) else None
            if detail:
                raise WorkbenchError(f"请检查输入和最新记录。{detail}")
            raise WorkbenchError("暂时无法执行，请检查输入、设备连接及本机数据状态。")
        response: dict[str, Any] = {"name": name, "result": result}
        for item in data.get("content", []):
            if item.get("type") == "image" and item.get("mimeType") == "image/png":
                response["image"] = item["data"]
        return response

    def _finish(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        response = self._call(name, arguments)
        return self._attach_preview(name, arguments, response)

    def _resume(self, body: dict[str, Any]) -> dict[str, Any]:
        """Re-read a saved draft without creating a draft or trusting client-side fields."""
        item = body.get("resume")
        if (set(body) != {"resume"} or not isinstance(item, dict)
                or set(item) != {"draft_id", "revision"}
                or not isinstance(item["draft_id"], str) or type(item["revision"]) is not int):
            raise WorkbenchError("请选择待确认的草案和版本。")
        open_drafts = self._call("list_open_planning_drafts", {})["result"]["drafts"]
        for draft in open_drafts:
            if (draft.get("proposal_id") or draft.get("preview_id")) != item["draft_id"]:
                continue
            if draft.get("revision") != item["revision"]:
                break
            if "proposed_goal" in draft:
                name = "propose_goal"
            elif draft.get("action") in ("replace", "delete"):
                name = "preview_goal_change"
            elif isinstance(draft.get("plan"), dict):
                name = "preview_plan"
            else:
                break
            return self._attach_preview(name, {}, {"name": name, "result": draft})
        raise WorkbenchError(_STALE)

    def _plan_choices(self) -> dict[str, Any]:
        """The MCP list is bounded. A picker must include earlier versions too."""
        with _snapshot(self.home) as store:
            if store.owner != self.subject:
                raise WorkbenchError(_STALE)
            source = store.list_current(store.owner, kind="training-plan")
            plans = []
            for row in sorted(source, key=lambda r: r.created_at, reverse=True):
                data = row.data
                sessions = data.get("sessions")
                if not isinstance(data.get("plan_id"), str) or not isinstance(sessions, list):
                    continue
                plans.append({
                    **{k: data.get(k) for k in (
                        "plan_id", "start_date", "goal_id", "status", "version",
                    )},
                    "sessions": [
                        {k: s.get(k) for k in (
                            "session_id", "session_date", "sport", "session_type",
                            "duration_min", "distance_m", "session_order", "intensity", "status",
                        )}
                        for s in sessions if isinstance(s, dict) and s.get("session_id")
                    ],
                })
        self._check()
        return {"plans": plans}

    def _attach_preview(
        self, name: str, arguments: dict[str, Any], response: dict[str, Any],
    ) -> dict[str, Any]:
        step = _next_step(name, arguments, response["result"])
        if step:
            proof = _Ticket(time.monotonic() + _TTL, step["name"], step["arguments"],
                            response["result"])
            key = _key(proof.name, proof.arguments)
            self._previews[key] = deepcopy(proof)
            response["next"] = step
        return response

    def _context(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Show the affected record when the product uses a single write command."""
        if name == "record_decision_outcome":
            result = self._call("list_training_decisions", {"limit": 20})["result"]
            for decision in result["decisions"]:
                if decision["decision_id"] != args["decision_id"] or not decision["is_current"]:
                    continue
                revision = (decision.get("feedback") or {}).get("revision", 0)
                if args["expected_revision"] != revision:
                    raise WorkbenchError(_STALE)
                return {"decision": decision, "proposed_feedback": args}
            raise WorkbenchError("未找到这项当前决策，请从最近的决策记录中选择。")
        if name == "revoke_growth_adaptation":
            current = self._call("get_growth_profile", {})["result"].get("active_adaptation")
            if not current:
                raise WorkbenchError("目前没有已启用的适应建议。")
            return {"active_adaptation": current, "action": "停用此建议，保留决策历史"}
        if name == "mark_notification_read":
            items = self._call("list_notifications", {})["result"]["notifications"]
            for item in items:
                if item["notification_id"] == args["notification_id"]:
                    return {"notification": item}
            raise WorkbenchError("没有找到这条未读通知，请重新查看通知。")
        if name == "start_running_form_analysis":
            job = self._call("get_running_form_job", args)["result"]
            return {"job": job, "action": "分析暂存视频，处理结束后清理暂存的原视频"}
        if name == "run_sync_now":
            policies = self._call("get_sync_status", {})["result"]["policies"]
            return {
                "action": "立即执行一次设备同步、入库和分析，按现有策略发送本机通知",
                "policies": [
                    {k: v for k, v in p.items() if k not in ("last_run", "next_run_at")}
                    for p in policies
                ],
            }
        if name == "query_device_source":
            return {"action": "读取已授权设备的数据并去重入库", **args}
        if name in _DRAFTS:
            return {"action": "保存本机草案，正式变更需另行确认", "fields": args}
        raise WorkbenchError("此操作暂不支持网页确认。")

    def _prepare(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name.startswith("confirm_"):
            match = dict(args)
            if name == "confirm_training_decision":
                match.pop("selected_option", None)
            key = _key(name, match)
            proof = self._previews.get(key)
            if not proof:
                raise WorkbenchError("请先在本页完成对应预览，并核对原始参数。")
            if name == "confirm_training_decision" and args.get("selected_option") not in [
                option["id"] for option in proof.preview["options"]
            ]:
                raise WorkbenchError("请从本次预览允许的训练选项中选择。")
            # A single preview cannot arm two different writes, even across tabs.
            del self._previews[key]
            ticket = _Ticket(proof.until, name, args, proof.preview)
        else:
            context = self._context(name, args)
            ticket = _Ticket(time.monotonic() + _TTL, name, args, context)
        token = secrets.token_urlsafe(24)
        self._pending[token] = deepcopy(ticket)
        return {
            "pending": True, "token": token, "name": name,
            "arguments": args, "preview": ticket.preview,
        }

    def _execute(self, body: dict[str, Any]) -> dict[str, Any]:
        token = body.get("token")
        if not isinstance(token, str) or set(body) != {"token", "consent"}:
            raise WorkbenchError("请只确认当前展示的内容，修改后需重新预览。")
        ticket = self._pending.pop(token, None)
        if not ticket or body["consent"] is not True:
            raise WorkbenchError(_STALE)
        # Hash/version-based confirmations revalidate evidence inside the product.
        # Single commands must recheck the exact object shown in the browser.
        if (not ticket.name.startswith("confirm_")
                and self._context(ticket.name, ticket.arguments) != ticket.preview):
            raise WorkbenchError(_STALE)
        if ticket.until <= time.monotonic():
            raise WorkbenchError(_STALE)
        return self._finish(ticket.name, ticket.arguments)

    def run(self, body: dict[str, Any]) -> dict[str, Any]:
        if not self._lock.acquire(blocking=False):
            raise WorkbenchError("正在处理另一项操作，请勿重复提交。")
        try:
            self._check()
            now = time.monotonic()
            for cache in (self._previews, self._pending):
                for key in list(cache):
                    if cache[key].until <= now:
                        del cache[key]
                while len(cache) > 24:
                    del cache[next(iter(cache))]
            if "token" in body:
                return self._execute(body)
            if "resume" in body:
                return self._resume(body)
            if body == {"choices": "training-plans"}:
                return self._plan_choices()
            name, args = body.get("name"), body.get("arguments", {})
            if (set(body) - {"name", "arguments"} or not isinstance(name, str)
                    or name not in self._tools or not isinstance(args, dict)):
                raise WorkbenchError("请选择有效工具并核对输入。")
            spec = self._tools[name]
            schema = spec["inputSchema"]
            if set(args) - set(schema["properties"]) or set(schema.get("required", [])) - set(args):
                raise WorkbenchError("请填写必填项并移除多余参数。")
            _key(name, args)
            if spec["annotations"]["readOnlyHint"] is True:
                return self._finish(name, args)
            return self._prepare(name, args)
        finally:
            self._lock.release()
