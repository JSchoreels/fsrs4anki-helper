import math


class AdrConfigError(ValueError):
    pass


def desired_retention_for_config(
    config,
    stability: float,
    difficulty: float,
    target_average_desired_retention: float,
) -> float:
    if not config.get("fsrsDynamicDesiredRetentionEnabled", False):
        return target_average_desired_retention

    params = config.get("fsrsDynamicDesiredRetentionParams", [])
    weights = config.get("fsrsDynamicDesiredRetentionWeights", [])
    avg_drs = config.get("fsrsDynamicDesiredRetentionAvgDrs", [])
    retention_min = config.get("fsrsDynamicDesiredRetentionMin")
    retention_max = config.get("fsrsDynamicDesiredRetentionMax")
    if not _valid_adr_policy(params, weights, avg_drs, retention_min, retention_max):
        raise AdrConfigError("invalid policy/calibration fields")

    cost_weight = _cost_weight_for_average_dr(
        target_average_desired_retention,
        weights,
        avg_drs,
    )
    if cost_weight is None:
        raise AdrConfigError("target average DR outside calibration range")

    return _evaluate_policy(
        params,
        stability,
        difficulty,
        cost_weight,
        retention_min,
        retention_max,
    )


def _valid_adr_policy(params, weights, avg_drs, retention_min, retention_max) -> bool:
    return (
        isinstance(params, list)
        and len(params) == 15
        and all(isinstance(value, (float, int)) and math.isfinite(value) for value in params)
        and isinstance(weights, list)
        and isinstance(avg_drs, list)
        and len(weights) == len(avg_drs)
        and len(weights) >= 2
        and all(
            isinstance(value, (float, int)) and math.isfinite(value) and value >= 0
            for value in weights
        )
        and all(
            isinstance(value, (float, int)) and math.isfinite(value) and 0 <= value <= 1
            for value in avg_drs
        )
        and isinstance(retention_min, (float, int))
        and isinstance(retention_max, (float, int))
        and math.isfinite(retention_min)
        and math.isfinite(retention_max)
        and 0 < retention_min < retention_max < 1
    )


def _cost_weight_for_average_dr(target, weights, avg_drs):
    if not isinstance(target, (float, int)) or not math.isfinite(target):
        return None
    calibration = sorted(zip(weights, avg_drs), key=lambda pair: pair[0])
    for (left_weight, left_dr), (right_weight, right_dr) in zip(
        calibration,
        calibration[1:],
    ):
        if (left_dr - target) * (right_dr - target) > 0:
            continue
        if abs(left_dr - right_dr) < 1e-12:
            return float(left_weight)
        ratio = min(max((target - left_dr) / (right_dr - left_dr), 0.0), 1.0)
        left_log = math.log1p(left_weight)
        right_log = math.log1p(right_weight)
        return math.expm1(left_log + (right_log - left_log) * ratio)
    return None


def _evaluate_policy(
    params,
    stability: float,
    difficulty: float,
    cost_weight: float,
    retention_min: float,
    retention_max: float,
) -> float:
    phi = _state_features(stability, difficulty)
    z = _normalized_cost_weight(cost_weight)
    base = _dot(params[0:5], phi)
    z_effect = _softplus(_dot(params[5:10], phi)) * z
    z2_effect = _softplus(_dot(params[10:15], phi)) * z * z
    return retention_min + (retention_max - retention_min) * _sigmoid(
        base - z_effect - z2_effect
    )


def _state_features(stability: float, difficulty: float):
    s_min = 0.0001
    s_max = 36500
    d_min = 1
    d_max = 10
    s = min(max(float(stability), s_min), s_max)
    d = min(max(float(difficulty), d_min), d_max)
    log_s_min = math.log(s_min)
    log_s_span = math.log(s_max) - log_s_min
    x_s = min(max((math.log(s) - log_s_min) / log_s_span, 0.0), 1.0)
    x_d = min(max((d - d_min) / (d_max - d_min), 0.0), 1.0)
    return [1, x_s, x_d, x_s * x_d, x_s * x_s]


def _normalized_cost_weight(cost_weight: float) -> float:
    weight = min(max(float(cost_weight), 0.0), 1024.0)
    return min(max(math.log1p(weight) / math.log1p(1024.0), 0.0), 1.0)


def _dot(lhs, rhs) -> float:
    return sum(left * right for left, right in zip(lhs, rhs))


def _sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-value)
        return 1 / (1 + z)
    z = math.exp(value)
    return z / (1 + z)


def _softplus(value: float) -> float:
    if value > 20:
        return value
    if value < -20:
        return math.exp(value)
    return math.log1p(math.exp(value))
