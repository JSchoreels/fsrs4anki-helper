import unittest

from fsrs_math import (
    interval_for_target_retrievability,
    power_forgetting_curve,
    fsrs7_forgetting_curve,
)


class TestFsrsMath(unittest.TestCase):
    def test_interval_for_90_percent_matches_stability_for_scalar_decay(self):
        stability = 25.0
        s90 = interval_for_target_retrievability(
            stability=stability,
            desired_retention=0.9,
            decay=-0.5,
        )
        self.assertEqual(s90, 25)
        self.assertAlmostEqual(power_forgetting_curve(s90, stability, -0.5), 0.9, places=6)

    def fsrs7_params(self):
        return [
            0.1104, 2.2395, 3.9221, 11.7841, 6.1686, 0.6457, 3.6807, 1.9795,
            0.0, 1.3826, 0.7024, 0.5999, 0.8146, 0.6398, 1.0, 1.3207,
            0.6707, 3.8668, 0.4416, 0.0934, 1.8631, 0.6162, 1.0869, 0.1567,
            0.0801, 0.2421, 0.9464, 0.1433, 0.7145, 0.0, 0.5667, 0.3734,
            0.5333, 0.3048,
        ]

    def test_interval_for_90_percent_differs_from_stability_for_fsrs7(self):
        params = self.fsrs7_params()

        stability = 10.0
        s90 = interval_for_target_retrievability(
            stability=stability,
            desired_retention=0.9,
            params=params,
        )

        self.assertNotEqual(s90, round(stability))
        r_at_s90 = fsrs7_forgetting_curve(s90, stability, params)
        r_prev = fsrs7_forgetting_curve(max(1, s90 - 1), stability, params)
        r_next = fsrs7_forgetting_curve(s90 + 1, stability, params)
        self.assertLessEqual(abs(r_at_s90 - 0.9), abs(r_prev - 0.9))
        self.assertLessEqual(abs(r_at_s90 - 0.9), abs(r_next - 0.9))

    def test_fsrs7_forgetting_curve_preserves_anki_minimum_stability(self):
        params = self.fsrs7_params()

        self.assertEqual(
            fsrs7_forgetting_curve(1, 0.00001, params),
            fsrs7_forgetting_curve(1, 0.0001, params),
        )
        self.assertNotEqual(
            fsrs7_forgetting_curve(1, 0.0001, params),
            fsrs7_forgetting_curve(1, 0.001, params),
        )

    def legacy_fsrs7_preview_params(self):
        params = [0.0] * 35
        params[27] = 0.6
        params[28] = 1.1
        params[29] = 0.86
        params[30] = 0.95
        params[31] = 1.2
        params[32] = 0.7
        params[33] = 0.2
        params[34] = 0.15
        return params

    def test_legacy_preview_fsrs7_params_are_supported(self):
        params = self.legacy_fsrs7_preview_params()
        s90 = interval_for_target_retrievability(
            stability=10.0,
            desired_retention=0.9,
            params=params,
            decay=-0.5,
        )

        self.assertNotEqual(s90, 10)
        self.assertLessEqual(abs(fsrs7_forgetting_curve(s90, 10.0, params) - 0.9), 0.02)


if __name__ == "__main__":
    unittest.main()
