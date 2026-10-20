import json
import logging
import math
import inspect
import time
from dataclasses import dataclass
from anki.decks import DeckManager
from aqt.utils import askUser
from typing import List
from anki.stats_pb2 import CardStatsResponse
from anki.cards import Card
from anki.stats import (
    REVLOG_LRN,
    REVLOG_REV,
    REVLOG_RELRN,
    REVLOG_CRAM,
)
from aqt import mw
from datetime import date, datetime, timedelta

try:
    from . import fsrs_math
except ImportError:
    import importlib.util
    from pathlib import Path

    fsrs_math_path = Path(__file__).with_name("fsrs_math.py")
    spec = importlib.util.spec_from_file_location("fsrs_math", fsrs_math_path)
    if spec is None or spec.loader is None:
        raise
    fsrs_math = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fsrs_math)

try:
    from . import fsrs_adr
except ImportError:
    import importlib.util
    from pathlib import Path

    fsrs_adr_path = Path(__file__).with_name("fsrs_adr.py")
    spec = importlib.util.spec_from_file_location("fsrs_adr", fsrs_adr_path)
    if spec is None or spec.loader is None:
        raise
    fsrs_adr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fsrs_adr)

logger = logging.getLogger(__name__)
_dynamic_dr_warning_logged = False
_fsrs_source_warning_logged = False
_adr_warning_logged = False
_GRADE_BY_BUTTON_CHOSEN = {
    1: "again",
    2: "hard",
    3: "good",
    4: "easy",
}
_FSRS_VERSION_TO_CONFIG_VALUE = {
    "seven": 0,
    "six": 1,
    "five": 2,
    "four": 3,
}
_FSRS_VERSION_PARAM_KEYS = {
    "seven": "fsrsParams7",
    "six": "fsrsParams6",
    "five": "fsrsParams5",
    "four": "fsrsParams4",
}


@dataclass(frozen=True)
class EffectiveDesiredRetention:
    desired_retention: float
    minimum_interval: int | None = None
    maximum_interval: int | None = None


def RepresentsInt(s):
    try:
        return int(s)
    except ValueError:
        return None


def reset_ivl_and_due(cid: int, revlogs: List[CardStatsResponse.StatsRevlogEntry]):
    card = mw.col.get_card(cid)
    card.ivl = int(revlogs[0].interval / 86400)
    due = (
        math.ceil(
            (revlogs[0].time + revlogs[0].interval - mw.col.sched.day_cutoff) / 86400
        )
        + mw.col.sched.today
    )
    if card.odid:
        card.odue = due if due != 0 else 1
    else:
        card.due = due
    mw.col.update_card(card)


def get_revlogs(cid: int):
    return mw.col.get_review_logs(cid)


def filter_revlogs(
    revlogs: List[CardStatsResponse.StatsRevlogEntry],
) -> List[CardStatsResponse.StatsRevlogEntry]:
    return list(
        filter(
            lambda x: (
                x.button_chosen >= 1 and (x.review_kind != REVLOG_CRAM or x.ease != 0)
            ),
            revlogs,
        )
    )


def get_last_review_date_and_interval(card: Card):
    revlogs = filter_revlogs(get_revlogs(card.id))
    last_interval_seconds = 0  # set default value

    if revlogs:
        last_revlog = revlogs[0]
        last_review_date = (
            math.ceil((last_revlog.time - mw.col.sched.day_cutoff) / 86400)
            + mw.col.sched.today
        )
        # Calculate last_interval
        if hasattr(last_revlog, "last_interval"):
            # prefer 'last_interval' attribute if present
            last_interval_seconds = last_revlog.last_interval
        elif len(revlogs) >= 2:
            # otherwise, fallback to the time difference between the two most recent revlogs
            last_interval_seconds = revlogs[0].time - revlogs[1].time
    else:
        due = card.odue if card.odid else card.due
        last_review_date = due - card.ivl

    last_interval = int(round(last_interval_seconds / 86400))
    return last_review_date, last_interval


def update_card_due_ivl(card: Card, new_ivl: int):
    new_ivl = max(new_ivl, 1)
    card.ivl = new_ivl
    last_review_date, _ = get_last_review_date_and_interval(card)
    new_due = last_review_date + new_ivl
    if card.odid:
        card.odue = new_due if new_due != 0 else 1
    else:
        card.due = new_due
    return card


def has_again(revlogs: List[CardStatsResponse.StatsRevlogEntry]):
    for r in revlogs:
        if r.button_chosen == 1:
            return True
    return False


def has_manual_reset(revlogs: List[CardStatsResponse.StatsRevlogEntry]):
    last_kind = None
    for r in revlogs:
        if r.button_chosen == 0:
            return True
        if (
            last_kind is not None
            and last_kind in (REVLOG_REV, REVLOG_RELRN)
            and r.review_kind == REVLOG_LRN
        ):
            return True
        last_kind = r.review_kind
    return False


FUZZ_RANGES = [
    {
        "start": 2.5,
        "end": 7.0,
        "factor": 0.15,
    },
    {
        "start": 7.0,
        "end": 20.0,
        "factor": 0.1,
    },
    {
        "start": 20.0,
        "end": math.inf,
        "factor": 0.05,
    },
]


def get_fuzz_range(interval, last_interval, maximum_interval):
    delta = 1.0
    for range in FUZZ_RANGES:
        delta += range["factor"] * max(
            min(interval, range["end"]) - range["start"], 0.0
        )
    interval = min(interval, maximum_interval)
    min_ivl = int(round(interval - delta))
    max_ivl = int(round(interval + delta))
    min_ivl = max(2, min_ivl)
    max_ivl = min(max_ivl, maximum_interval)
    if interval > last_interval:
        min_ivl = max(min_ivl, last_interval + 1)
    min_ivl = min(min_ivl, max_ivl)
    return min_ivl, max_ivl


def due_to_date_str(due: int) -> str:
    offset = due - mw.col.sched.today
    today_date = sched_current_date()
    return (today_date + timedelta(days=offset)).strftime("%Y-%m-%d")


def sched_current_date() -> date:
    now = datetime.now()
    next_day_start_at = mw.col.get_config("rollover")
    return (now - timedelta(hours=next_day_start_at)).date()


DECAY = fsrs_math.DEFAULT_DECAY


def power_forgetting_curve(t, s, decay=DECAY):
    return fsrs_math.power_forgetting_curve(t, s, decay)


def next_interval(s, r, decay=DECAY):
    return fsrs_math.next_interval(s, r, decay)


def fsrs_stability(memory_state) -> float | None:
    if memory_state is None:
        return None
    stability = getattr(memory_state, "stability", None)
    if not isinstance(stability, (int, float)):
        return None
    return float(stability)


def fsrs_stability_internal(memory_state) -> float | None:
    if memory_state is None:
        return None
    stability = getattr(memory_state, "stability_internal", None)
    if not isinstance(stability, (int, float)):
        return fsrs_stability(memory_state)
    return float(stability)


def fsrs_sql_stability_internal() -> str:
    return "COALESCE(json_extract(data, '$.s_int'), json_extract(data, '$.s'))"


def fsrs_current_retrievability(card_id: int, stability: float, elapsed_days: float) -> float:
    elapsed_days = max(elapsed_days, 0.0)
    if hasattr(mw.col, "fsrs_current_retrievability"):
        return mw.col.fsrs_current_retrievability(
            card_id=card_id,
            stability=stability,
            elapsed_days=elapsed_days,
        )

    # Fallback for Anki builds that don't expose backend FSRS math APIs.
    card = mw.col.get_card(card_id)
    params = fsrs_params_for_card(card)
    if len(params) in (34, 35):
        return fsrs_math.fsrs7_forgetting_curve(elapsed_days, stability, params)
    decay = fsrs_scalar_decay_for_params(params, card)
    return fsrs_math.power_forgetting_curve(elapsed_days, stability, decay)


def fsrs_next_interval(card_id: int, stability: float, desired_retention: float) -> int:
    # Callers pass internal stability. fsrs_next_interval() in the S90 fork
    # instead interprets its stability argument as the displayed S90 value.
    if hasattr(mw.col, "fsrs_interval_at_retrievability"):
        interval = mw.col.fsrs_interval_at_retrievability(
            card_id=card_id,
            stability=stability,
            target_retrievability=desired_retention,
        )
        return max(1, int(round(interval)))

    # Fallback for Anki builds that don't expose backend FSRS math APIs.
    card = mw.col.get_card(card_id)
    params = fsrs_params_for_card(card)
    decay = fsrs_scalar_decay_for_params(params, card)
    return fsrs_math.interval_for_target_retrievability(
        stability=stability,
        desired_retention=desired_retention,
        params=params,
        decay=decay,
    )


def fsrs_s90(card_id: int, stability: float) -> int:
    return fsrs_next_interval(card_id, stability, 0.9)


def fsrs_params_for_card(card: Card):
    config = fsrs_config_for_card(card)
    fsrs_version = config.get("fsrsVersion", 0)
    if fsrs_version == 1:
        selected = config.get("fsrsParams6", [])
    elif fsrs_version == 2:
        selected = config.get("fsrsParams5", [])
    elif fsrs_version == 3:
        selected = config.get("fsrsParams4", [])
    else:
        selected = config.get("fsrsParams7", [])
    if fsrs_params_usable(selected):
        return selected
    for key in ("fsrsParams7", "fsrsParams6", "fsrsParams5", "fsrsParams4"):
        params = config.get(key, [])
        if fsrs_params_usable(params):
            return params
    return []


def fsrs_params_usable(params) -> bool:
    return (
        isinstance(params, list)
        and len(params) in (17, 19, 21, 34, 35)
        and all(isinstance(value, (float, int)) and math.isfinite(value) for value in params)
    )


def fsrs_scalar_decay_for_params(params, card: Card) -> float:
    if len(params) >= 21:
        return -max(float(params[20]), 0.001)
    return -get_decay(card)


def fsrs7_forgetting_curve(t: float, s: float, params) -> float:
    return fsrs_math.fsrs7_forgetting_curve(t, s, params)


def fsrs7_next_interval(stability: float, desired_retention: float, params) -> int:
    return fsrs_math.fsrs7_next_interval(stability, desired_retention, params)


def write_custom_data(card: Card, key, value):
    if card.custom_data != "":
        custom_data = json.loads(card.custom_data)
        custom_data[key] = value
    else:
        custom_data = {key: value}
    card.custom_data = json.dumps(custom_data)


def rotate_number_by_k(N, K):
    num = str(N)
    length = len(num)
    K = K % length
    rotated = num[K:] + num[:K]
    return int(rotated)


def p_obey_easy_days(num_of_easy_days, easy_days_review_ratio):
    """
    Calculate the probability of obeying easy days to ensure the review ratio.
    Parameters:
    - num_of_easy_days: the number of easy days
    - easy_days_review_ratio: the ratio of reviews on easy days
    Math:
    - A week has 7 days, n easy days, 7 - n non-easy days
    - Assume we have y reviews per non-easy day, the number of reviews per easy day is a * y
    - The total number of reviews in a week is y * (7 - n) + a * y * n
    - The probability of a review on an easy day is the number of reviews on easy days divided by the total number of reviews
    - (a * y * n) / (y * (7 - n) + a * y * n) = (a * n) / (a * n + 7 - n)
    - The probability of skipping a review on an easy day is 1 - (a * n) / (a * n + 7 - n) = (7 - n) / (a * n + 7 - n)
    """
    return (7 - num_of_easy_days) / (
        easy_days_review_ratio * num_of_easy_days + 7 - num_of_easy_days
    )


def p_obey_specific_due_dates(num_of_specific_due_dates, easy_days_review_ratio):
    """
    Calculate the probability of obeying specific due dates to ensure the review ratio.
    Parameters:
    - num_of_specific_due_dates: the number of specific due dates
    - easy_days_review_ratio: the ratio of reviews on easy days
    Math:
    - When we have n specific due dates, the number of days to reschedule is 8 + n
    - Assume we have y reviews per non-easy day, the number of reviews per easy day is a * y
    - The total number of reviews in the days to reschedule is y * 8 + a * y * n
    - The probability of a review on a specific due date is the number of reviews on specific due dates divided by the total number of reviews
    - (a * y * n) / (y * 8 + a * y * n) = (a * n) / (a * n + 8)
    - The probability of skipping a review on a specific due date is 1 - (a * n) / (a * n + 8) = 8 / (a * n + 8)
    """
    return 8 / (easy_days_review_ratio * num_of_specific_due_dates + 8)


def col_set_modified():
    mw.col.db.execute(f"UPDATE col set mod = {int(time.time() * 1000)}")


def ask_one_way_sync():
    return askUser(
        "The requested change will require a one-way sync. If you have made changes on another device, "
        + "and not synced them to this device yet, please do so before you proceed.\n"
        + "Do you want to proceed?"
    )


def format_time(x, pos=None):
    if x < 60:
        return f"{x:.0f}s"
    elif x < 3600:
        return f"{x / 60:.2f}m"
    elif x < 86400:
        return f"{x / 3600:.2f}h"
    else:
        return f"{x / 86400:.2f}d"


def get_decay(card: Card):
    return getattr(card, "decay", 0.5) or 0.5


def get_dr(deck_manager: DeckManager, did: int):
    return (
        deck_manager.get(did).get("desiredRetention") / 100
        if deck_manager.get(did).get("desiredRetention") is not None
        else deck_manager.config_dict_for_deck_id(did)["desiredRetention"]
    )


def fsrs_base_desired_retention_for_card(card: Card, fallback: float) -> float:
    compute_memory_state = getattr(mw.col, "compute_memory_state", None)
    if not callable(compute_memory_state):
        return fallback

    try:
        memory_state = compute_memory_state(card.id)
    except Exception:
        _log_fsrs_source_warning_once(
            "failed to resolve FSRS base desired retention for card %s; using deck fallback",
            getattr(card, "id", None),
            exc_info=True,
        )
        return fallback

    desired_retention = getattr(memory_state, "desired_retention", None)
    if isinstance(desired_retention, (int, float)) and 0 < desired_retention <= 1:
        return float(desired_retention)
    return fallback


def get_card_effective_dr(card: Card, fallback_desired_retention: float) -> float:
    return get_effective_desired_retention(
        card,
        fsrs_base_desired_retention_for_card(card, fallback_desired_retention),
    ).desired_retention


def get_effective_desired_retention(
    card: Card, base_desired_retention: float
) -> EffectiveDesiredRetention:
    return _get_effective_desired_retention(
        card,
        base_desired_retention,
        include_interval_bounds=True,
    )


def get_effective_desired_retentions(
    cards: list[Card],
    base_desired_retentions: dict[int, float],
) -> dict[int, EffectiveDesiredRetention]:
    if not cards:
        return {}

    try:
        import dynamic_desired_retention

        bulk_resolver = getattr(
            dynamic_desired_retention,
            "effective_desired_retention_info_for_cards",
            None,
        )
    except ModuleNotFoundError as exc:
        if exc.name == "dynamic_desired_retention":
            logger.debug("dynamic desired retention resolver is not installed")
        else:
            _log_dynamic_dr_warning_once(
                "dynamic desired retention resolver import failed: %s", exc
            )
        return {
            card.id: EffectiveDesiredRetention(base_desired_retentions[card.id])
            for card in cards
        }
    except (ImportError, AttributeError) as exc:
        _log_dynamic_dr_warning_once(
            "dynamic desired retention resolver is unavailable: %s", exc
        )
        return {
            card.id: EffectiveDesiredRetention(base_desired_retentions[card.id])
            for card in cards
        }
    except Exception:
        _log_dynamic_dr_warning_once(
            "dynamic desired retention resolver import failed", exc_info=True
        )
        return {
            card.id: EffectiveDesiredRetention(base_desired_retentions[card.id])
            for card in cards
        }

    if not callable(bulk_resolver):
        return {
            card.id: get_effective_desired_retention(
                card, base_desired_retentions[card.id]
            )
            for card in cards
        }

    try:
        kwargs = {
            "collection": mw.col,
            "cards": cards,
            "current_desired_retentions": base_desired_retentions,
        }
        if _resolver_accepts_answer_grades(bulk_resolver):
            answer_grades = {}
            for card in cards:
                try:
                    answer_grade = latest_review_grade_for_card(card)
                except Exception:
                    logger.debug(
                        "failed to resolve latest review grade for card %s",
                        getattr(card, "id", None),
                        exc_info=True,
                    )
                    continue
                if answer_grade is not None:
                    answer_grades[card.id] = answer_grade
            if answer_grades:
                kwargs["answer_grades"] = answer_grades
        results = bulk_resolver(**kwargs)
    except Exception:
        _log_dynamic_dr_warning_once(
            "dynamic desired retention bulk resolver failed", exc_info=True
        )
        return {
            card.id: get_effective_desired_retention(
                card, base_desired_retentions[card.id]
            )
            for card in cards
        }

    return {
        card.id: _normalize_effective_desired_retention_result(
            results.get(card.id), base_desired_retentions[card.id]
        )
        for card in cards
    }


def latest_review_grade_for_card(card: Card) -> str | None:
    revlogs = filter_revlogs(get_revlogs(card.id))
    if not revlogs:
        return None

    button_chosen = getattr(revlogs[0], "button_chosen", None)
    if not isinstance(button_chosen, int):
        button_chosen = getattr(revlogs[0], "ease", None)
    return _GRADE_BY_BUTTON_CHOSEN.get(button_chosen)


def _log_fsrs_source_warning_once(message: str, *args, **kwargs) -> None:
    global _fsrs_source_warning_logged
    if _fsrs_source_warning_logged:
        return
    _fsrs_source_warning_logged = True
    logger.warning(message, *args, **kwargs)


def _log_dynamic_dr_warning_once(message: str, *args, **kwargs) -> None:
    global _dynamic_dr_warning_logged
    if _dynamic_dr_warning_logged:
        return
    _dynamic_dr_warning_logged = True
    logger.warning(message, *args, **kwargs)


def _log_adr_warning_once(message: str, *args, **kwargs) -> None:
    global _adr_warning_logged
    if _adr_warning_logged:
        return
    _adr_warning_logged = True
    logger.warning(message, *args, **kwargs)


def fsrs_adr_desired_retention_for_card(
    card: Card,
    stability: float,
    difficulty: float,
    target_average_desired_retention: float,
) -> float:
    config = fsrs_config_for_card(card)
    try:
        return fsrs_adr.desired_retention_for_config(
            config,
            stability,
            difficulty,
            target_average_desired_retention,
        )
    except fsrs_adr.AdrConfigError as exc:
        _log_adr_warning_once(
            "FSRS ADR is enabled for card %s, but policy/calibration fields "
            "are unusable: %s; using target average desired retention",
            getattr(card, "id", None),
            exc,
        )
        return target_average_desired_retention


def fsrs_config_for_card(card: Card):
    preset_for_card = getattr(mw.col, "fsrs_preset_for_card", None)
    if callable(preset_for_card):
        try:
            return _fsrs_preset_as_config(preset_for_card(card.id))
        except Exception:
            _log_fsrs_source_warning_once(
                "failed to resolve active FSRS preset for card %s; using deck config",
                getattr(card, "id", None),
                exc_info=True,
            )

    did = card.odid if getattr(card, "odid", 0) else card.did
    return mw.col.decks.config_dict_for_deck_id(did)


def _fsrs_preset_as_config(preset):
    fsrs_version = getattr(preset, "fsrs_version", "seven")
    config = {
        "fsrsVersion": _FSRS_VERSION_TO_CONFIG_VALUE[fsrs_version],
        "desiredRetention": getattr(preset, "desired_retention"),
        "historicalRetention": getattr(preset, "historical_retention", 0.9),
        "ignoreRevlogsBeforeDate": getattr(preset, "ignore_revlogs_before_date", ""),
    }
    config[_FSRS_VERSION_PARAM_KEYS[fsrs_version]] = list(getattr(preset, "params", []))
    if getattr(preset, "fsrs_dynamic_desired_retention_enabled", False):
        config.update(
            {
                "fsrsDynamicDesiredRetentionEnabled": True,
                "fsrsDynamicDesiredRetentionParams": list(
                    getattr(preset, "fsrs_dynamic_desired_retention_params", [])
                ),
                "fsrsDynamicDesiredRetentionWeights": list(
                    getattr(preset, "fsrs_dynamic_desired_retention_weights", [])
                ),
                "fsrsDynamicDesiredRetentionAvgDrs": list(
                    getattr(preset, "fsrs_dynamic_desired_retention_avg_drs", [])
                ),
                "fsrsDynamicDesiredRetentionMin": getattr(
                    preset, "fsrs_dynamic_desired_retention_min", 0.0
                ),
                "fsrsDynamicDesiredRetentionMax": getattr(
                    preset, "fsrs_dynamic_desired_retention_max", 0.0
                ),
            }
        )
    else:
        config["fsrsDynamicDesiredRetentionEnabled"] = False
    return config


def get_effective_dr(card: Card, base_desired_retention: float) -> float:
    return _get_effective_desired_retention(
        card,
        base_desired_retention,
        include_interval_bounds=False,
    ).desired_retention


def _get_effective_desired_retention(
    card: Card, base_desired_retention: float, include_interval_bounds: bool
) -> EffectiveDesiredRetention:
    try:
        import dynamic_desired_retention

        effective_desired_retention = getattr(
            dynamic_desired_retention, "effective_desired_retention"
        )
        effective_desired_retention_info = (
            getattr(dynamic_desired_retention, "effective_desired_retention_info", None)
            if include_interval_bounds
            else None
        )
    except ModuleNotFoundError as exc:
        if exc.name == "dynamic_desired_retention":
            logger.debug("dynamic desired retention resolver is not installed")
        else:
            _log_dynamic_dr_warning_once(
                "dynamic desired retention resolver import failed: %s", exc
            )
        return EffectiveDesiredRetention(base_desired_retention)
    except (ImportError, AttributeError) as exc:
        _log_dynamic_dr_warning_once(
            "dynamic desired retention resolver is unavailable: %s", exc
        )
        return EffectiveDesiredRetention(base_desired_retention)
    except Exception:
        _log_dynamic_dr_warning_once(
            "dynamic desired retention resolver import failed", exc_info=True
        )
        return EffectiveDesiredRetention(base_desired_retention)

    try:
        kwargs = {
            "collection": mw.col,
            "card": card,
            "current_desired_retention": base_desired_retention,
        }
        if _resolver_accepts_answer_grade(effective_desired_retention):
            try:
                answer_grade = latest_review_grade_for_card(card)
            except Exception:
                logger.debug(
                    "failed to resolve latest review grade for card %s",
                    getattr(card, "id", None),
                    exc_info=True,
                )
                answer_grade = None
            if answer_grade is not None:
                kwargs["answer_grade"] = answer_grade
        if effective_desired_retention_info is not None:
            result = effective_desired_retention_info(**kwargs)
            return _normalize_effective_desired_retention_result(
                result, base_desired_retention
            )

        desired_retention = effective_desired_retention(**kwargs)
    except Exception:
        _log_dynamic_dr_warning_once(
            "dynamic desired retention resolver failed", exc_info=True
        )
        return EffectiveDesiredRetention(base_desired_retention)

    desired_retention = (
        base_desired_retention
        if desired_retention is None
        else float(desired_retention)
    )
    return EffectiveDesiredRetention(desired_retention)


def _normalize_effective_desired_retention_result(
    result, base_desired_retention: float
) -> EffectiveDesiredRetention:
    desired_retention = getattr(result, "desired_retention", result)
    if desired_retention is None:
        desired_retention = base_desired_retention

    return EffectiveDesiredRetention(
        desired_retention=float(desired_retention),
        minimum_interval=_optional_positive_interval(
            getattr(result, "minimum_interval", None)
        ),
        maximum_interval=_optional_positive_interval(
            getattr(result, "maximum_interval", None)
        ),
    )


def _optional_positive_interval(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def apply_effective_dr_interval_bounds(
    interval: int, effective_dr: EffectiveDesiredRetention
) -> int:
    if effective_dr.minimum_interval is not None:
        interval = max(interval, effective_dr.minimum_interval)
    if effective_dr.maximum_interval is not None:
        interval = min(interval, effective_dr.maximum_interval)
    return interval


def _resolver_accepts_answer_grade(resolver) -> bool:
    try:
        signature = inspect.signature(resolver)
    except (TypeError, ValueError):
        return False

    for parameter in signature.parameters.values():
        if parameter.kind == inspect.Parameter.VAR_KEYWORD:
            return True
    return "answer_grade" in signature.parameters


def _resolver_accepts_answer_grades(resolver) -> bool:
    try:
        signature = inspect.signature(resolver)
    except (TypeError, ValueError):
        return False

    return "answer_grades" in signature.parameters
