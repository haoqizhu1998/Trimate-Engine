"""Gradual, non-diagnostic return-to-training workflow."""

from __future__ import annotations

from athlete_growth.domain.recovery import (
    InjuryStatus,
    ReturnStage,
    ReturnToTrainingPlan,
)
from athlete_growth.domain.safety import DISCLAIMER


class ReturnToTrainingService:
    def assess(
        self,
        *,
        injury: InjuryStatus,
        pain: int,
        swelling: bool,
        normal_daily_function: bool,
        stable_days: int,
        worsened_during_or_after: bool | None = None,
        pain_next_day: int | None = None,
    ) -> ReturnToTrainingPlan:
        if type(pain) is not int or not 0 <= pain <= 10:
            raise ValueError("pain must be an integer between 0 and 10")
        if type(stable_days) is not int or stable_days < 0:
            raise ValueError("stable days must be nonnegative")
        if pain_next_day is not None and (
            type(pain_next_day) is not int or not 0 <= pain_next_day <= 10
        ):
            raise ValueError("next-day pain must be an integer between 0 and 10")
        if worsened_during_or_after is not None and type(worsened_during_or_after) is not bool:
            raise ValueError("worsening response must be a boolean")
        red_flags: list[str] = []
        if pain >= 7:
            red_flags.append("high pain")
        if swelling:
            red_flags.append("swelling")
        if not normal_daily_function:
            red_flags.append("daily function is limited")
        if worsened_during_or_after is True:
            red_flags.append("symptoms worsened during or after activity")
        if pain_next_day is not None and pain_next_day >= 4:
            red_flags.append("next-day pain remains elevated")
        gaps = []
        if worsened_during_or_after is None:
            gaps.append("response during and immediately after activity")
        if pain_next_day is None:
            gaps.append("next-day symptom response")
        gaps.append("sport-specific function and clinical assessment")
        if red_flags:
            return ReturnToTrainingPlan(
                ReturnStage.PROTECT,
                0,
                (
                    "Pause training progression.",
                    "Seek appropriate healthcare professional review before resuming load.",
                ),
                tuple(red_flags),
                True,
                DISCLAIMER,
                tuple(gaps),
            )
        response_known_stable = (
            worsened_during_or_after is False
            and pain_next_day is not None and pain_next_day <= 2
        )
        if (
            injury.status == "cleared" and injury.professional_clearance
            and response_known_stable and pain <= 2 and stable_days >= 7
        ):
            stage = ReturnStage.RETURN
        elif stable_days >= 7 and pain <= 2 and response_known_stable:
            stage = ReturnStage.RELOAD
        else:
            stage = ReturnStage.RESTORE
        actions = {
            ReturnStage.RESTORE: (
                "Do not resume quality or long sessions from this symptom screen alone.",
                "Record symptoms during, after and the next day before considering progression.",
            ),
            ReturnStage.RELOAD: (
                "Discuss a sport-specific graded return using tolerable easy activity.",
                "Check symptoms during, after and the next day; defer intensity and long sessions.",
            ),
            ReturnStage.RETURN: (
                "Use the reported professional clearance and sport-specific function "
                "review to plan progression.",
                "Monitor each increase and do not assume unrestricted performance is restored.",
            ),
        }[stage]
        return ReturnToTrainingPlan(
            stage,
            None,
            actions,
            (),
            False,
            DISCLAIMER,
            tuple(gaps),
        )

    def progress(
        self,
        *,
        current_stage: ReturnStage,
        pain: int,
        swelling: bool,
        normal_daily_function: bool,
        stable_days: int,
        worsened_during_or_after: bool | None = None,
        pain_next_day: int | None = None,
        professional_clearance: bool = False,
    ) -> ReturnStage:
        if type(pain) is not int or not 0 <= pain <= 10 or stable_days < 0:
            raise ValueError("pain or stable days are invalid")
        if pain_next_day is not None and (
            type(pain_next_day) is not int or not 0 <= pain_next_day <= 10
        ):
            raise ValueError("next-day pain is invalid")
        if (
            pain >= 4 or swelling or not normal_daily_function
            or worsened_during_or_after is True
            or (pain_next_day is not None and pain_next_day >= 4)
        ):
            return ReturnStage(max(ReturnStage.PROTECT, current_stage - 1))
        if (
            pain <= 2 and stable_days >= 7 and worsened_during_or_after is False
            and pain_next_day is not None and pain_next_day <= 2
        ):
            ceiling = ReturnStage.RETURN if professional_clearance else ReturnStage.RELOAD
            return ReturnStage(min(ceiling, current_stage + 1))
        return current_stage
