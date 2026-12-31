"""Deterministic edits to a detached season. No writes or automatic make-up sessions."""

from __future__ import annotations

from copy import deepcopy
from datetime import date, timedelta

from .calendar_inputs import LABEL, Data, SeasonError, number, text
from .season_workouts import entry

KEY = ("quality", "long", "brick", "race")


def sessions(weeks: list[Data]) -> list[Data]:
    return [s for week in weeks for s in week["sessions"]]


def find(rows: list[Data], key: str) -> Data:
    matches = [row for row in rows if row["id"] == key]
    if len(matches) != 1:
        raise SeasonError("课程或调整已变化，请刷新")
    return matches[0]


def protect(plan: Data, today: str) -> set[str]:
    return {f["id"] for f in plan["feedback"]} | {
        row["id"] for row in sessions(plan["weeks"]) if row["date"] < today
    }


def place(weeks: list[Data], row: Data) -> None:
    for week in weeks:
        if 0 <= (date.fromisoformat(row["date"]) - date.fromisoformat(week["start"])).days < 7:
            week["sessions"].append(row)
            week["sessions"].sort(key=lambda x: (x["date"], x["id"]))
            return
    raise SeasonError("日期超出了当前周期，请先保留已有的锁定课和历史记录")


def complete_days(weeks: list[Data]) -> None:
    """A moved session keeps its identity. Its old day stays visible without cloning it."""
    for week in weeks:
        rows = week["sessions"]
        occupied = {s["date"] for s in rows if not s["id"].startswith("empty-")}
        rows[:] = [s for s in rows if not s["id"].startswith("empty-")]
        for offset in range(7):
            day = date.fromisoformat(week["start"]) + timedelta(days=offset)
            if str(day) not in occupied:
                rows.append({**entry(day, "原课已移动，留空不补。"), "id": f"empty-{day}"})
        rows.sort(key=lambda x: (x["date"], x["id"]))


def refresh(
    plan: Data, generated: Data, today: str, index: int | None, *, recorded_today: bool
) -> None:
    weeks = generated["weeks"]
    if index is not None and (type(index) is not int or index not in range(1, len(weeks) + 1)):
        raise SeasonError("请选择要重排的周")
    frozen = protect(plan, today)
    keep = [
        s
        for w in plan["weeks"]
        for s in w["sessions"]
        if (
            s["locked"]
            or s["id"] in frozen
            or (recorded_today and s["date"] == today)
            or index
            and w["index"] != index
        )
    ]
    ids = {s["id"] for s in keep}
    for w in weeks:
        if index and w["index"] != index:
            w.update({**plan["weeks"][w["index"] - 1], "sessions": []})
        else:
            w["sessions"] = [s for s in w["sessions"] if s["id"] not in ids]
    for row in keep:
        place(weeks, row)
    complete_days(weeks)
    if not plan["initial"]:
        plan["initial"] = deepcopy(weeks)
    plan["weeks"] = weeks
    plan["warnings"] = generated.get("warnings", [])
    # A proposal refers only to the exact previously reviewed course and evidence.
    plan["suggestions"] = []
    for change in plan["changes"]:
        change["undoable"] = False


def invalidate(plan: Data, key: str) -> None:
    plan["suggestions"] = [c for c in plan["suggestions"] if c["before"]["id"] != key]
    for c in plan["changes"]:
        if c.get("before", {}).get("id") == key:
            c["undoable"] = False


def manual(plan: Data, request: Data, today: str) -> str:
    patch = request["patch"]
    adding = request["action"] == "add"
    allowed = {"date", "sport", "distance_m", "duration_min", "detail", "title"}
    if not adding:
        allowed.update(("locked", "skip"))
    if not isinstance(patch, dict) or not patch or set(patch) - allowed:
        raise SeasonError("请检查改课字段")
    if any(type(patch.get(k, False)) is not bool for k in ("locked", "skip")):
        raise SeasonError("锁定与取消只接受布尔值")
    if adding:
        old = entry(date.fromisoformat(patch["date"]), "手动新增")
        old["id"] = f"extra-{plan['version']}"
        if not all(patch.get(k) for k in ("sport", "detail", "title")):
            raise SeasonError("请填写项目、课名与内容")
    else:
        old = find(sessions(plan["weeks"]), request["id"])
        if old["id"] in protect(plan, today):
            raise SeasonError("请保留已完成或过去的课")
    if adding and patch["sport"] not in LABEL:
        raise SeasonError("请选择训练项目")
    new = dict(old)
    if patch.get("skip"):
        if set(patch) - {"skip", "locked"}:
            raise SeasonError("请单独取消课程")
        new = {
            **entry(date.fromisoformat(old["date"]), "主动取消，不补课"),
            "locked": True,
            "id": old["id"],
        }
    else:
        new.update(patch)
        new["date"] = date.fromisoformat(new["date"]).isoformat()
        if new["sport"] not in (*LABEL, "rest") or new["date"] < today:
            raise SeasonError("请检查改课日期与项目")
        new["locked"] = patch.get("locked", True)
        for k, cap in (("distance_m", 1000000), ("duration_min", 1440)):
            if k in patch and patch[k] is not None:
                new[k] = number(patch[k], cap)
        for k in ("title", "detail"):
            new[k] = text(new[k], 120 if k == "title" else 1500)
        changed = any(new[k] != old[k] for k in ("duration_min", "distance_m", "sport"))
        expired = new["date"] > old.get("calibration", {}).get("valid_until", "9999-12-31")
        if (changed or expired) and new["detail"] == old["detail"] and new["sport"] != "rest":
            raise SeasonError("项目、训练量或校准有效期已变化，请同步修改课程内容。")
        if new["sport"] == "rest":
            new = {
                **entry(date.fromisoformat(new["date"]), old["reason"]),
                "locked": new["locked"],
                "title": new["title"],
                "id": old["id"],
            }
        elif new["sport"] != old["sport"] or new["detail"] != old["detail"]:
            new = {
                k: new[k]
                for k in (
                    "date",
                    "id",
                    "title",
                    "detail",
                    "sport",
                    "locked",
                    "distance_m",
                    "duration_min",
                )
            }
            new.update(
                kind="aerobic" if adding or old["kind"] == "rest" else old["kind"],
                reason="个人手动安排，需自行核对强度和总量。",
                effort="按当天体感调整。",
            )
    if not adding:
        for w in plan["weeks"]:
            if old in w["sessions"]:
                w["sessions"].remove(old)
                break
    invalidate(plan, old["id"])
    if new["id"].startswith("empty-"):
        new["id"] = f"extra-{plan['version']}"
    place(plan["weeks"], new)
    complete_days(plan["weeks"])
    return f"{new['date']} · {new['title']}。请核对相邻课程与总量。"


def feedback(plan: Data, req: Data, today: str, actual: list[Data]) -> str:
    row = find(sessions(plan["weeks"]), req["id"])
    earlier = next((f for f in plan["feedback"] if f["id"] == row["id"]), {})
    req = {**earlier, **req}
    effort, reason = req.get("effort", "unknown"), req.get("reason", "")
    completed, rid = req.get("completed"), req.get("activity_id")
    if row["date"] > today or row["kind"] == "rest":
        raise SeasonError("只能记录今天或过去的训练课")
    if effort not in ("easy", "controlled", "hard", "max", "stopped", "unknown") or reason not in (
        "time",
        "fatigue",
        "intensity",
        "pain",
        "choice",
        "other",
        "",
    ):
        raise SeasonError("训练反馈无效")
    if completed is not None and (
        type(completed) is not int or not row.get("reps") or not 0 <= completed <= 100
    ):
        raise SeasonError("请检查实际完成组数")
    prior = [f for f in plan["feedback"] if f["id"] != row["id"]]
    if rid is not None:
        activity = find(actual, rid)
        gap = (date.fromisoformat(row["date"]) - date.fromisoformat(activity["date"])).days
        if (
            abs(gap) > 1
            or row["sport"] != activity["sport"]
            or any(f.get("activity_id") == rid for f in prior)
        ):
            raise SeasonError("请核对活动项目、日期及重复关联")
    if effort == "unknown" and not reason and completed is None and rid is None:
        raise SeasonError("没有反馈时可直接跳过")
    item = {k: row[k] for k in ("id", "date", "sport", "kind")}
    item.update(
        effort=effort, reason=reason, completed=completed, planned=row.get("reps"), activity_id=rid
    )
    plan["feedback"] = sorted([item, *prior], key=lambda f: f["date"], reverse=True)
    invalidate(plan, row["id"])
    plan["suggestions"] = []
    if earlier.get("reason") == "pain" and reason != "pain":
        return "本次将更正原有的疼痛反馈。若仍有疼痛，请保留原记录并先核对身体状况。"
    return (
        "已标记疼痛，暂停调整。请先核对身体状况。"
        if reason == "pain"
        else "按实际情况记录，不补未完成的组数，也不凭少跑几组推断原因。"
    )


def ease(plan: Data, today: str, trigger: Data) -> str:
    if trigger["date"] != today or trigger["reason"] not in ("fatigue", "intensity"):
        return ""
    if any(c.get("trigger") == trigger["id"] for c in plan["changes"]):
        return ""
    end = str(date.fromisoformat(today) + timedelta(days=3))
    row = next(
        (
            s
            for s in sessions(plan["weeks"])
            if today < s["date"] <= end and not s["locked"] and s["kind"] not in ("rest", "race")
        ),
        None,
    )
    if not row or row["id"] in {s["id"] for s in plan["feedback"]}:
        return ""
    major = (
        row["kind"] in KEY
        or bool(row.get("pending_kind"))
        or trigger["effort"] in ("max", "stopped")
    )
    factor = 0.75 if major else 0.9
    after = {k: row[k] for k in ("id", "date", "sport", "distance_m", "duration_min", "locked")}
    for k in ("duration_min", "distance_m"):
        if row.get(k):
            after[k] = max(1, round(row[k] * factor))
    if not after["distance_m"] and not after["duration_min"]:
        return ""
    after.update(
        title="轻松恢复",
        kind="recovery",
        reason="上次反馈疲劳或强度过高，不补课。",
        detail="全程放松，前后段轻缓，体感不佳可缩短或休息。",
        effort="可以完整交谈，不追配速或功率。",
    )

    def volume(s: Data) -> str:
        return "、".join(
            f"{s[k]:g}{unit}"
            for k, unit in (("distance_m", "米"), ("duration_min", "分钟"))
            if s.get(k)
        )

    description = (
        f"根据课后反馈，{row['date']} {row['title']}（{volume(row)}）"
        f"改为轻松恢复（{volume(after)}）。"
    )
    change = dict(
        id=f"ease-{plan['version']}",
        trigger=trigger["id"],
        description=description,
        before=deepcopy(row),
        after=after,
        undoable=False,
    )
    if major or not plan["settings"]["auto_ease"]:
        plan["suggestions"] = [change]
        return "有一条减量建议待单独确认。" + description
    change["undoable"] = True
    plan["changes"].insert(0, change)
    row.clear()
    row.update(after)
    return "按你的授权随本次反馈一起减量，可撤销。" + description


def decide(plan: Data, req: Data, today: str) -> str:
    undo = req["action"] == "undo"
    item = find(plan["changes"] if undo else plan["suggestions"], req["id"])
    row = find(sessions(plan["weeks"]), item["before"]["id"])
    if (
        (undo and not item["undoable"])
        or row != item["after" if undo else "before"]
        or row["id"] in protect(plan, today)
        or row["locked"]
    ):
        raise SeasonError("调整已过期，请重新复盘")
    row.clear()
    row.update(item["before" if undo else "after"])
    invalidate(plan, row["id"])
    if undo:
        item["undone"] = True
    else:
        plan["changes"].insert(0, {**item, "undoable": True})
    return ("恢复调整前的课程。" if undo else "采纳建议。") + item["description"]
