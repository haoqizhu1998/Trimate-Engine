"""Single tool-schema registry shared by all Trimate entry points."""

from __future__ import annotations

from copy import deepcopy

from athlete_growth.application.performance.aerobic_inputs import aerobic_context_schema

_READ_TOOLS: dict[str, tuple[str, dict[str, object]]] = {
    "get_sync_status": (
        "Check device-source sync health, last run and pending analysis. "
        "Use this when the user asks whether their data is current.",
        {},
    ),
    "get_today_report": (
        "Read the athlete's evidence-backed daily training and wellness report. "
        "Includes descriptive overnight HRV context when available; never use HRV "
        "alone as training clearance. Explain uncertainty and safety flags.",
        {
            "date": {
                "type": "string",
                "format": "date",
                "description": "Local calendar date (YYYY-MM-DD); omit for today.",
            }
        },
    ),
    "get_weekly_report": (
        "Read a seven-day wellness report plus bounded workout types, execution trends "
        "and confirmed plan coverage. Unconfirmed links never count as completion.",
        {
            "end_date": {
                "type": "string",
                "format": "date",
                "description": "Last local calendar date (YYYY-MM-DD); omit for today.",
            }
        },
    ),
    "list_goals": (
        "List saved sport, body and race goals with conflicts. "
        "Use this before recommending a plan.",
        {},
    ),
    "list_notifications": (
        "Read unread local training-analysis notifications. "
        "Use this when the user asks what changed since their last conversation.",
        {},
    ),
}

_PLANNING_TOOLS: dict[str, tuple[str, dict[str, object], tuple[str, ...]]] = {
    "list_open_planning_drafts": (
        "Resume unfinished goal proposals and plan previews from this private profile.",
        {},
        (),
    ),
    "propose_goal": (
        "Create or revise a goal draft from the user's own idea. Review missing fields "
        "and assumptions with the user before calling confirm_goal.",
        {
            "idea": {"type": "string"},
            "proposal_id": {"type": "string"},
            "expected_revision": {"type": "integer"},
            "goal_type": {"type": "string", "enum": ["sport", "body", "race"]},
            "title": {"type": "string"},
            "priority": {"type": "integer", "minimum": 1, "maximum": 5},
            "deadline": {"type": "string", "format": "date"},
            "target_metric": {"type": "string"},
            "target_value": {"type": "number"},
        },
        (),
    ),
    "confirm_goal": (
        "Save the latest goal draft as an active goal only after the user explicitly "
        "approves its displayed fields and assumptions.",
        {"proposal_id": {"type": "string"}, "revision": {"type": "integer"}},
        ("proposal_id", "revision"),
    ),
    "preview_goal_change": (
        "Preview replacing or deleting an active goal and show affected plans. "
        "No goal changes yet.",
        {
            "action": {"type": "string", "enum": ["replace", "delete"]},
            "goal_id": {"type": "string"},
            "reason": {"type": "string"},
            "goal_type": {"type": "string", "enum": ["sport", "body", "race"]},
            "title": {"type": "string"},
            "priority": {"type": "integer", "minimum": 1, "maximum": 5},
            "deadline": {"type": "string", "format": "date"},
            "target_metric": {"type": "string"},
            "target_value": {"type": "number"},
        },
        ("action", "goal_id", "reason"),
    ),
    "confirm_goal_change": (
        "Apply a displayed goal replacement or deletion only after explicit user approval. "
        "Related plans require review.",
        {"preview_id": {"type": "string"}, "revision": {"type": "integer"}},
        ("preview_id", "revision"),
    ),
    "preview_plan": (
        "Create a private seven-day plan preview for a confirmed goal. Explain safety "
        "and data gaps; this does not approve the plan.",
        {
            "goal_id": {"type": "string"},
            "start_date": {"type": "string", "format": "date"},
            "available_minutes_by_weekday": {
                "type": "object",
                "additionalProperties": {"type": "integer", "minimum": 0},
                "description": (
                    "Optional for requested_sessions; weekday 0=Monday through 6=Sunday. "
                    "Missing days have unknown time capacity, not unlimited verified capacity."
                ),
            },
            "max_weekly_minutes": {
                "type": "integer", "minimum": 1,
                "description": (
                    "Optional for requested_sessions; required for automatic generation. "
                    "When absent, weekly time capacity cannot be verified."
                ),
            },
            "sport": {"type": "string", "enum": ["running", "cycling", "swimming"]},
            "sports": {
                "type": "array",
                "minItems": 2,
                "maxItems": 3,
                "uniqueItems": True,
                "items": {"type": "string", "enum": ["running", "cycling", "swimming"]},
            },
            "unavailable_weekdays": {
                "type": "array",
                "items": {"type": "integer", "minimum": 0, "maximum": 6},
            },
            "preferred_quality_weekday": {"type": "integer", "minimum": 0, "maximum": 6},
            "preferred_long_weekday": {"type": "integer", "minimum": 0, "maximum": 6},
            "focus_sport": {"type": "string", "enum": ["running", "cycling", "swimming"]},
            "aerobic_mixing": {"type": "boolean"},
            "use_saved_preferences": {"type": "boolean"},
            "requested_sessions": {
                "type": "array",
                "description": (
                    "Complete user-specified seven-day schedule. Each item is one sport leg; "
                    "list order is the default order within a day. A bike-run brick uses two "
                    "consecutive items with the same brick_id, cycling then running. "
                    "Each leg needs duration_min or distance_m; both are optional relative "
                    "to each other. Distances are meters. Never infer the missing target."
                ),
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "session_date": {"type": "string", "format": "date"},
                        "sport": {"type": "string", "enum": ["running", "cycling", "swimming"]},
                        "duration_min": {"type": "integer", "minimum": 1},
                        "distance_m": {"type": "integer", "minimum": 1},
                        "session_order": {"type": "integer", "minimum": 1},
                        "session_type": {
                            "type": "string",
                            "enum": ["aerobic", "recovery", "quality", "long", "brick"],
                        },
                        "intensity": {"type": "string", "enum": ["easy", "quality"]},
                        "objective": {"type": "string"},
                        "brick_id": {"type": "string"},
                    },
                    "required": ["session_date", "sport"],
                    "anyOf": [
                        {"required": ["duration_min"]},
                        {"required": ["distance_m"]},
                    ],
                },
            },
        },
        ("goal_id", "start_date"),
    ),
    "confirm_plan": (
        "Save a previously displayed plan preview only after the user explicitly "
        "approves it. Stale previews are rejected.",
        {"preview_id": {"type": "string"}, "revision": {"type": "integer"}},
        ("preview_id", "revision"),
    ),
    "review_plan": (
        "Check a plan for goal changes, new data, workout execution evidence and deadline; "
        "return reasons and bounded weekly evidence without modifying it.",
        {"plan_id": {"type": "string"}},
        ("plan_id",),
    ),
    "preview_plan_update": (
        "Create a revised seven-day plan draft from an approved plan's saved constraints and "
        "current evidence, including weekly execution review. Show changes before confirmation.",
        {
            "plan_id": {"type": "string"},
            "goal_id": {"type": "string"},
            "start_date": {"type": "string", "format": "date"},
        },
        ("plan_id",),
    ),
}

_PLANNING_TOOLS["preview_plan_update"][1]["requested_sessions"] = (
    _PLANNING_TOOLS["preview_plan"][1]["requested_sessions"]
)

_PAGE = {"type": "integer", "minimum": 1, "maximum": 52}
_SEASON_REQUEST = {
    "type": "object",
    "required": ["revision", "action"],
    "properties": {
        "revision": {"type": "string"},
        "action": {"type": "string", "enum": [
            "generate", "replan", "review", "edit", "add", "feedback", "accept", "dismiss", "undo",
        ]},
        "settings": {"type": "object", "description": "Updated get_season.settings"},
        "patch": {"type": "object"},
        "id": {"type": "string"}, "week": _PAGE,
        "completed": {"type": "integer"}, "effort": {"type": "string"},
        "reason": {"type": "string"}, "activity_id": {"type": "string"},
    },
    "additionalProperties": False,
}
_PLANNING_TOOLS["get_season"] = (
    "Read weekly pages of the athlete's season, evidence, event budgets and revision. "
    "Future sessions are forecasts. No sync or write.",
    {"week": _PAGE}, (),
)
_PLANNING_TOOLS["preview_season"] = (
    "Preview a season action using the current revision. Pass the same request with week "
    "to inspect other pages. No write. Show changes and warnings before asking for approval.",
    {"request": _SEASON_REQUEST, "week": _PAGE}, ("request",),
)
_PLANNING_TOOLS["confirm_season"] = (
    "Save exactly the approved season request and preview_hash after explicit consent. "
    "Never overwrites an approved seven-day plan.",
    {"request": _SEASON_REQUEST, "preview_hash": {"type": "string"}, "week": _PAGE},
    ("request", "preview_hash"),
)

_PLANNING_TOOLS["preview_plan_blocks"] = (
    "Preview a configurable multiweek sport-focus rotation. Only the first seven days "
    "become a confirmable plan draft; later weeks are structural forecasts.",
    {
        **_PLANNING_TOOLS["preview_plan"][1],
        "weeks": {"type": "integer", "minimum": 2, "maximum": 12},
        "focus_sequence": {
            "type": "array",
            "minItems": 1,
            "maxItems": 12,
            "items": {"type": "string", "enum": ["running", "cycling", "swimming"]},
        },
    },
    (*_PLANNING_TOOLS["preview_plan"][2], "weeks"),
)

_PLANNING_TOOLS["preview_plan_adjustment"] = (
    "Preview a user-requested skip, shorter session, easy sport substitution or move "
    "within the current week. Never changes an approved plan until confirm_plan.",
    {
        "plan_id": {"type": "string"},
        "session_id": {"type": "string"},
        "action": {"type": "string", "enum": ["skip", "shorten", "substitute", "move"]},
        "reason": {"type": "string", "maxLength": 300},
        "new_date": {"type": "string", "format": "date"},
        "new_sport": {"type": "string", "enum": ["running", "cycling", "swimming"]},
        "new_duration_min": {"type": "integer", "minimum": 1},
    },
    ("plan_id", "session_id", "action", "reason"),
)


_CHECK_IN_FIELDS = {
    "occurred_at": {"type": "string", "format": "date-time"},
    "fatigue": {"type": "integer", "minimum": 0, "maximum": 10},
    "soreness": {"type": "integer", "minimum": 0, "maximum": 10},
    "pain": {"type": "integer", "minimum": 0, "maximum": 10},
    "mood": {"type": "integer", "minimum": 0, "maximum": 10},
    "motivation": {"type": "integer", "minimum": 0, "maximum": 10},
    "illness": {"type": "boolean"},
    "rpe": {"type": "integer", "minimum": 0, "maximum": 10},
    "work_stress": {"type": "integer", "minimum": 0, "maximum": 10},
    "travel": {"type": "boolean"},
    "alcohol": {"type": "boolean"},
}
_CHECK_IN_REQUIRED = ("occurred_at", "fatigue", "soreness", "pain", "mood", "motivation", "illness")

_PREFERENCE_CHANGES = {
    "type": "object",
    "minProperties": 1,
    "maxProperties": 5,
    "properties": {
        "key_session_pattern": {
            "type": ["string", "null"],
            "enum": ["focus_blocks", "mixed", None],
        },
        "aerobic_mixing": {"type": ["boolean", "null"]},
        "preferred_quality_weekday": {
            "type": ["integer", "null"],
            "minimum": 0,
            "maximum": 6,
        },
        "preferred_long_weekday": {
            "type": ["integer", "null"],
            "minimum": 0,
            "maximum": 6,
        },
        "focus_sport": {
            "type": ["string", "null"],
            "enum": ["running", "cycling", "swimming", None],
        },
    },
    "additionalProperties": False,
}

# name -> (description, JSON Schema properties, required fields, read-only)
TOOL_SPECS: dict[str, tuple[str, dict[str, object], tuple[str, ...], bool]] = {
    "get_method_context": (
        "Retrieve bounded product METHOD REFERENCES with source lines and hashes. "
        "No profile, private vault, calculation, clearance or write. Use current report "
        "tools separately for personal facts; references never override safety or confirmation. "
        "Keep the original question and optionally supply up to three neutral related queries.",
        {
            "query": {"type": "string", "minLength": 1, "maxLength": 600},
            "related_queries": {"type": "array", "maxItems": 3,
                                "items": {"type": "string", "minLength": 1, "maxLength": 200}},
            "topic": {
                "type": "string", "enum": ["analysis", "load", "recovery", "planning",
                                          "nutrition", "race", "running_form", "execution"],
            },
            "max_chars": {"type": "integer", "minimum": 256, "maximum": 32000},
            "limit": {"type": "integer", "minimum": 1, "maximum": 8},
        },
        ("query",), True,
    ),
    "get_runtime_status": (
        "Read this running server's engine, Agent and capability versions and exact "
        "tool names. Compare with the expected release before using new tools. "
        "Does not verify the host's installed instructions or device authorization.",
        {}, (), True,
    ),
    "get_device_connection_status": (
        "Read per-source last on-demand query and background policy separately. "
        "Cached success is not live authorization; this does not contact device services.",
        {}, (), True,
    ),
    "get_capability_catalog": (
        "List supported conversational capabilities and operations intentionally kept local-only.",
        {},
        (),
        True,
    ),
    "get_onboarding_status": (
        "Find the next safe step for a new or returning athlete without exposing credentials.",
        {},
        (),
        True,
    ),
    "get_profile_summary": (
        "Read display name, timezone, units and profile age; never returns the private vault path.",
        {},
        (),
        True,
    ),
    "list_activities": (
        "Read bounded activity summaries. Filter by an athlete-local date or today/yesterday "
        "when reviewing a day; never returns raw routes or credentials.",
        {
            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            "date": {"type": "string", "format": "date"},
            "day": {"type": "string", "enum": ["today", "yesterday"]},
        },
        (),
        True,
    ),
    "get_data_quality": (
        "Inspect canonical record quality and bounded findings before interpreting trends.",
        {},
        (),
        True,
    ),
    "list_training_plans": (
        "Read saved training plan versions for review or comparison.",
        {"limit": {"type": "integer", "minimum": 1, "maximum": 10}},
        (),
        True,
    ),
    "list_growth_history": (
        "Read bounded saved feedback and milestones; association is not causation.",
        {"limit": {"type": "integer", "minimum": 1, "maximum": 50}},
        (),
        True,
    ),
    "get_activity_detail": (
        "Read one athlete-owned activity, bounded laps and available time-aligned FIT "
        "terrain/device-temperature context without raw routes.",
        {"record_id": {"type": "string"}},
        ("record_id",),
        True,
    ),
    "analyze_session": (
        "Return six-section workout report, automatic type-specific execution card, "
        "sport-specific metrics, "
        "plus external output, internal response, recorded laps, time-aligned terrain "
        "and device-temperature context, comparable history and "
        "data quality. Missing advanced metrics are not calculated; "
        "triathlon has no combined pace.",
        {"record_id": {"type": "string"}, "aerobic_context": aerobic_context_schema()},
        ("record_id",),
        True,
    ),
    "get_activity_segment_page": (
        "Read and descriptively compare every recorded device lap through bounded "
        "pages. Follow next_offset until has_more is false; no lap is selected away.",
        {
            "record_id": {"type": "string"},
            "offset": {"type": "integer", "minimum": 0},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100},
        },
        ("record_id",),
        True,
    ),
    "get_sport_baseline": (
        "Summarize observed sport history; never treats a median as a threshold "
        "or race prediction.",
        {
            "sport": {"type": "string", "enum": ["running", "cycling", "swimming", "triathlon"]},
            "days": {"type": "integer", "minimum": 7, "maximum": 365},
        },
        ("sport",),
        True,
    ),
    "get_sport_calibration": (
        "Read the user's confirmed sport test reference and its age, provenance and broad bands.",
        {"sport": {"type": "string", "enum": ["running", "cycling", "swimming"]}},
        ("sport",),
        True,
    ),
    "preview_sport_calibration": (
        "Preview a user-declared sport test reference; broad bands are not prescriptions.",
        {
            "sport": {"type": "string", "enum": ["running", "cycling", "swimming"]},
            "value": {"type": "number", "exclusiveMinimum": 0},
            "tested_on": {"type": "string", "format": "date"},
            "protocol": {"type": "string", "enum": [
                "field_test", "lab_test", "race_result", "user_estimate",
            ]},
            "source_activity_id": {"type": "string"},
        },
        ("sport", "value", "tested_on", "protocol"),
        True,
    ),
    "confirm_sport_calibration": (
        "Save only the sport test reference that the user reviewed and approved.",
        {
            "sport": {"type": "string", "enum": ["running", "cycling", "swimming"]},
            "value": {"type": "number", "exclusiveMinimum": 0},
            "tested_on": {"type": "string", "format": "date"},
            "protocol": {"type": "string", "enum": [
                "field_test", "lab_test", "race_result", "user_estimate",
            ]},
            "source_activity_id": {"type": "string"},
            "preview_hash": {"type": "string"},
        },
        ("sport", "value", "tested_on", "protocol", "preview_hash"),
        False,
    ),
    "get_training_load_context": (
        "Compare recent training by sport and by score method; load ratios are contextual, "
        "never injury predictions.",
        {
            "sport": {"type": "string", "enum": ["running", "cycling", "swimming", "triathlon"]},
            "end_date": {"type": "string", "format": "date"},
        },
        (),
        True,
    ),
    "get_sport_progress_context": (
        "Read six sport-specific seven-day windows of observed training exposure. "
        "Does not infer fitness gains or clearance to add training.",
        {
            "sport": {"type": "string", "enum": ["running", "cycling", "swimming", "triathlon"]},
            "end_date": {"type": "string", "format": "date"},
        },
        (),
        True,
    ),
    "get_recent_check_ins": (
        "Read bounded recent subjective fatigue, soreness, pain and recovery reports; "
        "missing entries remain unknown.",
        {"days": {"type": "integer", "minimum": 7, "maximum": 90}},
        (),
        True,
    ),
    "get_periodic_training_summary": (
        "Summarize one calendar period from the current athlete's observed records; "
        "never invents plan completion or personal records.",
        {
            "cycle_type": {
                "type": "string",
                "enum": ["week", "4weeks", "month", "quarter", "year"],
            },
            "anchor_date": {"type": "string", "format": "date"},
        },
        ("cycle_type",),
        True,
    ),
    "render_periodic_training_poster": (
        "Render the Trimate training summary poster from the current athlete's observed period; "
        "returns image pixels without a private file path.",
        {
            "cycle_type": {
                "type": "string",
                "enum": ["week", "4weeks", "month", "quarter", "year"],
            },
            "anchor_date": {"type": "string", "format": "date"},
        },
        ("cycle_type",),
        True,
    ),
    "preview_training_memory": (
        "Validate and display a manual activity, body status, goal note or preference "
        "before saving.",
        {
            "kind": {
                "type": "string",
                "enum": ["activity", "body_status", "goal_note", "preference"],
            },
            "occurred_at": {"type": "string", "format": "date-time"},
            "fields": {"type": "object", "maxProperties": 10},
        },
        ("kind", "occurred_at", "fields"),
        True,
    ),
    "confirm_training_memory": (
        "Save only the exact manual training memory the user reviewed and approved.",
        {
            "kind": {
                "type": "string",
                "enum": ["activity", "body_status", "goal_note", "preference"],
            },
            "occurred_at": {"type": "string", "format": "date-time"},
            "fields": {"type": "object", "maxProperties": 10},
            "preview_hash": {"type": "string"},
        },
        ("kind", "occurred_at", "fields", "preview_hash"),
        False,
    ),
    "list_training_memory": (
        "Read bounded recent manual training and body observations for the current profile.",
        {
            "days": {"type": "integer", "minimum": 1, "maximum": 365},
            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
        },
        (),
        True,
    ),
    "get_training_preferences": (
        "Read the athlete's confirmed structured planning preferences and their provenance.",
        {},
        (),
        True,
    ),
    "preview_training_preferences": (
        "Preview a private structured preference change. Null clears a field; "
        "no profile state changes until confirmation.",
        {"changes": _PREFERENCE_CHANGES},
        ("changes",),
        True,
    ),
    "confirm_training_preferences": (
        "Save exactly the displayed preference change after explicit user approval.",
        {"changes": _PREFERENCE_CHANGES, "preview_hash": {"type": "string"}},
        ("changes", "preview_hash"),
        False,
    ),
    "get_running_form_runtime": (
        "Check whether local video analysis dependencies and the pose model are installed.",
        {},
        (),
        True,
    ),
    "start_running_form_analysis": (
        "Start asynchronous analysis of a locally staged video; accepts only an opaque job ID.",
        {"job_id": {"type": "string", "pattern": "^rfj_[0-9a-f]{32}$"}},
        ("job_id",),
        False,
    ),
    "get_running_form_job": (
        "Read this profile's video analysis status and evidence-based result, if completed.",
        {"job_id": {"type": "string", "pattern": "^rfj_[0-9a-f]{32}$"}},
        ("job_id",),
        True,
    ),
    "get_running_form_contact_sheet": (
        "Return annotated evidence frames for a completed running-form analysis, if available.",
        {"job_id": {"type": "string", "pattern": "^rfj_[0-9a-f]{32}$"}},
        ("job_id",),
        True,
    ),
    "compare_plan_actual": (
        "Compare specified planned and actual sport, date, time and distance when known; "
        "does not infer completion or user effort.",
        {
            "plan_id": {"type": "string"},
            "session_id": {"type": "string"},
            "activity_id": {"type": "string"},
        },
        ("plan_id", "session_id", "activity_id"),
        True,
    ),
    "list_plan_execution": (
        "Read confirmed feedback and same-day or adjacent-day activity-to-session suggestions "
        "for one plan; "
        "matching never confirms completion.",
        {"plan_id": {"type": "string"}},
        ("plan_id",),
        True,
    ),
    "preview_plan_execution": (
        "Preview a planned-session outcome and optional activity link for athlete confirmation.",
        {
            "plan_id": {"type": "string"},
            "session_id": {"type": "string"},
            "status": {"type": "string", "enum": [
                "completed", "partial", "skipped", "substituted",
            ]},
            "activity_id": {"type": "string"},
            "rpe": {"type": "integer", "minimum": 0, "maximum": 10},
            "pain_after": {"type": "integer", "minimum": 0, "maximum": 10},
            "reason": {"type": "string", "maxLength": 500},
        },
        ("plan_id", "session_id", "status"),
        True,
    ),
    "confirm_plan_execution": (
        "Save the exact execution feedback after the athlete has reviewed and approved it.",
        {
            "plan_id": {"type": "string"},
            "session_id": {"type": "string"},
            "status": {"type": "string", "enum": [
                "completed", "partial", "skipped", "substituted",
            ]},
            "activity_id": {"type": "string"},
            "rpe": {"type": "integer", "minimum": 0, "maximum": 10},
            "pain_after": {"type": "integer", "minimum": 0, "maximum": 10},
            "reason": {"type": "string", "maxLength": 500},
            "preview_hash": {"type": "string"},
        },
        ("plan_id", "session_id", "status", "preview_hash"),
        False,
    ),
    "preview_check_in": (
        "Validate and display a subjective check-in before saving it. Does not write data.",
        _CHECK_IN_FIELDS,
        _CHECK_IN_REQUIRED,
        True,
    ),
    "confirm_check_in": (
        "Save only the exact check-in the user reviewed and explicitly approved. "
        "Requires the preview hash and all original fields.",
        {**_CHECK_IN_FIELDS, "preview_hash": {"type": "string"}},
        (*_CHECK_IN_REQUIRED, "preview_hash"),
        False,
    ),
    "assess_return_to_training": (
        "Non-diagnostic return-to-training assessment using user-reported symptoms. "
        "Check during/after and next-day response; no fixed return-to-training "
        "load percentage. Stop progression and recommend professional review on red flags.",
        {
            "body_area": {"type": "string"},
            "started_on": {"type": "string", "format": "date"},
            "pain": {"type": "integer", "minimum": 0, "maximum": 10},
            "swelling": {"type": "boolean"},
            "normal_daily_function": {"type": "boolean"},
            "stable_days": {"type": "integer", "minimum": 0},
            "worsened_during_or_after": {"type": "boolean"},
            "pain_next_day": {"type": "integer", "minimum": 0, "maximum": 10},
        },
        ("body_area", "started_on", "pain", "swelling", "normal_daily_function", "stable_days"),
        True,
    ),
    "preview_fueling_plan": (
        "Create a general carbohydrate practice reference; fluid and sodium amounts "
        "appear only when user-declared as rehearsed. Does not save or provide medical care.",
        {
            "weight_kg": {"type": "number", "exclusiveMinimum": 0},
            "duration_min": {"type": "integer", "minimum": 1},
            "intensity": {"type": "string", "enum": ["easy", "moderate", "hard"]},
            "is_race": {"type": "boolean"},
            "temperature_c": {"type": "number"},
            "sweat_rate_ml_per_hour": {"type": "integer", "minimum": 1},
            "rehearsed_fluid_ml_per_hour": {"type": "integer", "minimum": 1},
            "rehearsed_sodium_mg_per_hour": {"type": "integer", "minimum": 0},
            "preferences": {"type": "array", "items": {"type": "string"}},
            "allergies": {"type": "array", "items": {"type": "string"}},
        },
        ("weight_kg", "duration_min", "intensity", "is_race"),
        True,
    ),
    "preview_planned_fueling": (
        "Preview fueling for one approved plan session or its complete brick group. "
        "Reads only this athlete's latest approved plan and recent body weight; never saves.",
        {
            "plan_id": {"type": "string"},
            "session_id": {"type": "string"},
            "weight_kg": {"type": "number"},
            "temperature_c": {"type": "number"},
            "rehearsed_fluid_ml_per_hour": {"type": "integer", "minimum": 1},
            "rehearsed_sodium_mg_per_hour": {"type": "integer", "minimum": 0},
        },
        ("plan_id", "session_id"),
        True,
    ),
    "preview_fueling_logistics": (
        "Check whether user-declared rehearsed carbohydrate rate, servings and "
        "access opportunities fit together; arithmetic only, not a prescription.",
        {
            "duration_min": {"type": "integer", "minimum": 1, "maximum": 1440},
            "declared_tested_carbs_g_per_hour": {
                "type": "number",
                "exclusiveMinimum": 0,
                "maximum": 180,
            },
            "carbs_per_serving_g": {"type": "number", "exclusiveMinimum": 0, "maximum": 200},
            "available_servings": {"type": "integer", "minimum": 0, "maximum": 60},
            "opportunity_times_min": {
                "type": "array",
                "maxItems": 60,
                "items": {"type": "integer", "minimum": 1},
            },
        },
        (
            "duration_min",
            "declared_tested_carbs_g_per_hour",
            "carbs_per_serving_g",
            "available_servings",
            "opportunity_times_min",
        ),
        True,
    ),
    "preview_race_strategy": (
        "Preview a running-race pace strategy from user-provided, unverified event details. "
        "Cycling, swimming and triathlon strategies are not yet supported; "
        "never fetches a file path.",
        {
            "sport": {"type": "string", "enum": ["running", "cycling", "swimming", "triathlon"]},
            "event_name": {"type": "string"},
            "event_date": {"type": "string", "format": "date"},
            "distance_km": {"type": "number", "exclusiveMinimum": 0},
            "target_finish_min": {"type": "number", "exclusiveMinimum": 0},
            "elevation_gain_m": {"type": "number", "minimum": 0},
            "location": {"type": "string"},
            "temperature_c": {"type": "number"},
            "wind_kph": {"type": "number", "minimum": 0},
            "timezone_shift_hours": {"type": "number"},
        },
        ("sport", "event_name", "event_date", "distance_km", "target_finish_min"),
        True,
    ),
    "preview_race_segments": (
        "Preview user-supplied discipline targets, execution checkpoints and optional "
        "rehearsed-fueling access. Triathlon includes transitions; no prediction or save.",
        {
            "event_name": {"type": "string", "maxLength": 200},
            "event_date": {"type": "string", "format": "date"},
            "sport": {"type": "string", "enum": ["running", "cycling", "swimming", "triathlon"]},
            "segments": {
                "type": "array",
                "minItems": 1,
                "maxItems": 5,
                "items": {
                    "type": "object",
                    "properties": {
                        "sport": {
                            "type": "string",
                            "enum": ["running", "cycling", "swimming", "transition"],
                        },
                        "distance_km": {"type": "number", "exclusiveMinimum": 0},
                        "target_duration_min": {"type": "number", "exclusiveMinimum": 0},
                    },
                    "required": ["sport", "target_duration_min"],
                    "additionalProperties": False,
                },
            },
            "course_context": {
                "type": "object",
                "properties": {
                    "temperature_c": {"type": "number"},
                    "water_temperature_c": {"type": "number"},
                    "wind_kph": {"type": "number", "minimum": 0},
                    "bike_elevation_gain_m": {"type": "number", "minimum": 0},
                    "run_elevation_gain_m": {"type": "number", "minimum": 0},
                },
                "additionalProperties": False,
            },
            "fueling": {
                "type": "object",
                "properties": {
                    "declared_tested_carbs_g_per_hour": {"type": "number", "exclusiveMinimum": 0},
                    "carbs_per_serving_g": {"type": "number", "exclusiveMinimum": 0},
                    "available_servings": {"type": "integer", "minimum": 0},
                    "opportunity_times_min": {
                        "type": "array", "items": {"type": "integer", "minimum": 1},
                    },
                },
                "required": [
                    "declared_tested_carbs_g_per_hour", "carbs_per_serving_g",
                    "available_servings", "opportunity_times_min",
                ],
                "additionalProperties": False,
            },
        },
        ("event_name", "event_date", "sport", "segments"),
        True,
    ),
    "analyze_response_samples": (
        "Calculate a descriptive correlation from 3–100 user-provided sample pairs; "
        "never infer causation.",
        {
            "stimulus_name": {"type": "string"},
            "outcome_name": {"type": "string"},
            "samples": {
                "type": "array",
                "minItems": 3,
                "maxItems": 100,
                "items": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {"type": "number"},
                },
            },
        },
        ("stimulus_name", "outcome_name", "samples"),
        True,
    ),
    "get_growth_profile": (
        "Read the private, evidence-bounded 90-day decision response profile and any "
        "adaptation candidate. A candidate is not active until explicitly confirmed.",
        {},
        (),
        True,
    ),
    "preview_training_decision": (
        "Preview today's safety-bounded training choices using the current report and "
        "approved adaptation, with today's approved plan sessions and per-option "
        "plan action paths. Does not save or change a plan.",
        {},
        (),
        True,
    ),
    "confirm_training_decision": (
        "Save only a displayed, current decision preview after the user explicitly "
        "chooses an allowed option. Does not change a confirmed training plan.",
        {
            "preview_hash": {"type": "string"},
            "selected_option": {"type": "string", "enum": ["usual", "easy", "pause"]},
        },
        ("preview_hash", "selected_option"),
        False,
    ),
    "list_training_decisions": (
        "Read the recent decision journal and user-reported outcomes.",
        {"limit": {"type": "integer", "minimum": 1, "maximum": 20}},
        (),
        True,
    ),
    "record_decision_outcome": (
        "Record user-reported completion and response for a confirmed current decision "
        "only when the user supplies the feedback. Revision 0 creates; later edits "
        "require the returned revision.",
        {
            "decision_id": {"type": "string"},
            "expected_revision": {"type": "integer", "minimum": 0},
            "completed": {"type": "boolean"},
            "effect": {"type": "string", "enum": ["better", "same", "worse"]},
            "pain_after": {"type": "integer", "minimum": 0, "maximum": 10},
            "note": {"type": "string", "maxLength": 300},
        },
        ("decision_id", "expected_revision", "completed", "effect"),
        False,
    ),
    "confirm_growth_adaptation": (
        "Activate only the displayed, evidence-backed low-risk recommendation adaptation "
        "after the user explicitly approves it. Never changes safety rules or plans.",
        {"adaptation_id": {"type": "string"}},
        ("adaptation_id",),
        False,
    ),
    "revoke_growth_adaptation": (
        "Turn off the current recommendation adaptation at the user's request; "
        "preserve the decision history.",
        {},
        (),
        False,
    ),
    "mark_notification_read": (
        "Mark one local Inbox item read only after the user asks to dismiss it.",
        {"notification_id": {"type": "string"}},
        ("notification_id",),
        False,
    ),
    "run_sync_now": (
        "Run one idempotent device-source sync/analyze pass now, only at the user's request.",
        {},
        (),
        False,
    ),
    "query_device_source": (
        "At the user's request, query their locally authorized Suunto, Zepp, Huawei "
        "or Apple Health bridge for up to 31 days, validate source records, and "
        "deduplicate them into this athlete's private database. Credentials and "
        "bridge paths are configured outside chat. A missing bridge returns setup status.",
        {
            "source": {"type": "string", "enum": [
                "suunto", "zepp", "huawei-health", "apple-health",
            ]},
            "start_date": {"type": "string", "format": "date"},
            "end_date": {"type": "string", "format": "date"},
        },
        ("source", "start_date", "end_date"),
        False,
    ),
}


def capability_tool_catalog() -> list[dict[str, object]]:
    return [
        {
            "name": name,
            "description": description,
            "inputSchema": {
                "type": "object",
                "properties": properties,
                "required": list(required),
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": read_only, "destructiveHint": False},
        }
        for name, (description, properties, required, read_only) in TOOL_SPECS.items()
    ]



def tool_catalog() -> list[dict[str, object]]:
    reads = [
        {"name": name, "description": description,
         "inputSchema": {"type": "object", "properties": properties,
                         "additionalProperties": False},
         "annotations": {"readOnlyHint": True, "destructiveHint": False}}
        for name, (description, properties) in _READ_TOOLS.items()
    ]
    planning = [
        {"name": name, "description": description,
         "inputSchema": {"type": "object", "properties": properties,
                         "required": list(required), "additionalProperties": False},
         "annotations": {"readOnlyHint": name in {
             "list_open_planning_drafts", "review_plan", "get_season", "preview_season",
         },
                         "destructiveHint": False}}
        for name, (description, properties, required) in _PLANNING_TOOLS.items()
    ]
    tools = reads + planning + capability_tool_catalog()
    names = [tool["name"] for tool in tools]
    if len(names) != len(set(names)):
        raise ValueError("duplicate product tool name")
    for tool in tools:
        schema = tool["inputSchema"]
        if not set(schema.get("required", [])) <= set(schema["properties"]):
            raise ValueError("required tool argument has no schema")
    return deepcopy(tools)
