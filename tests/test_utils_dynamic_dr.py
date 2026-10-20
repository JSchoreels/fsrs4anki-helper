import importlib
import sys
import types
import unittest


def _install_anki_stubs():
    anki = types.ModuleType("anki")

    decks = types.ModuleType("anki.decks")
    decks.DeckManager = object

    stats = types.ModuleType("anki.stats")
    stats.REVLOG_LRN = 0
    stats.REVLOG_REV = 1
    stats.REVLOG_RELRN = 2
    stats.REVLOG_CRAM = 3

    stats_pb2 = types.ModuleType("anki.stats_pb2")
    stats_pb2.CardStatsResponse = type(
        "CardStatsResponse",
        (),
        {"StatsRevlogEntry": object},
    )

    cards = types.ModuleType("anki.cards")
    cards.Card = object

    aqt = types.ModuleType("aqt")
    aqt.mw = types.SimpleNamespace(col=object())

    aqt_utils = types.ModuleType("aqt.utils")
    aqt_utils.askUser = lambda *_args, **_kwargs: False

    sys.modules.update(
        {
            "anki": anki,
            "anki.decks": decks,
            "anki.stats": stats,
            "anki.stats_pb2": stats_pb2,
            "anki.cards": cards,
            "aqt": aqt,
            "aqt.utils": aqt_utils,
        }
    )


class TestDynamicDesiredRetentionIntegration(unittest.TestCase):
    def setUp(self):
        _install_anki_stubs()
        sys.modules.pop("utils", None)
        self.utils = importlib.import_module("utils")

    def tearDown(self):
        sys.modules.pop("dynamic_desired_retention", None)

    def test_next_interval_passes_internal_stability_to_internal_api(self):
        calls = []

        def internal_interval(**kwargs):
            calls.append(kwargs)
            return 0.25

        self.utils.mw.col = types.SimpleNamespace(
            fsrs_interval_at_retrievability=internal_interval,
            fsrs_next_interval=lambda **_kwargs: self.fail("S90 API called"),
        )

        self.assertEqual(self.utils.fsrs_next_interval(123, 2.2635, 0.74116), 1)
        self.assertEqual(calls, [{
            "card_id": 123,
            "stability": 2.2635,
            "target_retrievability": 0.74116,
        }])

    def test_next_interval_uses_local_math_without_internal_api(self):
        self.utils.mw.col = types.SimpleNamespace(
            get_card=lambda _cid: object(),
            fsrs_next_interval=lambda **_kwargs: self.fail("S90 API called"),
        )
        self.utils.fsrs_params_for_card = lambda _card: []
        self.utils.fsrs_scalar_decay_for_params = lambda _params, _card: -0.5

        self.assertEqual(self.utils.fsrs_next_interval(123, 10.0, 0.9), 10)

    def test_get_effective_dr_falls_back_when_resolver_is_missing(self):
        sys.modules.pop("dynamic_desired_retention", None)

        self.assertEqual(self.utils.get_effective_dr(object(), 0.9), 0.9)

    def test_get_effective_dr_falls_back_when_resolver_is_not_exported(self):
        sys.modules["dynamic_desired_retention"] = types.ModuleType(
            "dynamic_desired_retention"
        )

        with self.assertLogs("utils", level="WARNING") as logs:
            self.assertEqual(self.utils.get_effective_dr(object(), 0.9), 0.9)

        self.assertIn(
            "dynamic desired retention resolver is unavailable",
            "\n".join(logs.output),
        )

    def test_get_effective_dr_uses_optional_resolver(self):
        module = types.ModuleType("dynamic_desired_retention")
        module.effective_desired_retention = (
            lambda *, collection, card, current_desired_retention: 0.95
        )
        sys.modules["dynamic_desired_retention"] = module

        self.assertEqual(self.utils.get_effective_dr(object(), 0.9), 0.95)

    def test_get_effective_desired_retention_uses_interval_bounds_when_available(self):
        module = types.ModuleType("dynamic_desired_retention")
        module.effective_desired_retention = (
            lambda *, collection, card, current_desired_retention: 0.95
        )
        module.effective_desired_retention_info = (
            lambda *, collection, card, current_desired_retention: types.SimpleNamespace(
                desired_retention=0.95,
                minimum_interval=10,
                maximum_interval=30,
            )
        )
        sys.modules["dynamic_desired_retention"] = module

        result = self.utils.get_effective_desired_retention(object(), 0.9)

        self.assertEqual(result.desired_retention, 0.95)
        self.assertEqual(result.minimum_interval, 10)
        self.assertEqual(result.maximum_interval, 30)

    def test_get_effective_desired_retention_falls_back_to_legacy_resolver(self):
        module = types.ModuleType("dynamic_desired_retention")
        module.effective_desired_retention = (
            lambda *, collection, card, current_desired_retention: 0.95
        )
        sys.modules["dynamic_desired_retention"] = module

        result = self.utils.get_effective_desired_retention(object(), 0.9)

        self.assertEqual(result.desired_retention, 0.95)
        self.assertIsNone(result.minimum_interval)
        self.assertIsNone(result.maximum_interval)

    def test_get_effective_desired_retentions_uses_bulk_resolver(self):
        calls = []
        cards = [types.SimpleNamespace(id=1), types.SimpleNamespace(id=2)]
        collection = types.SimpleNamespace(
            get_review_logs=lambda cid: [
                types.SimpleNamespace(
                    button_chosen=1 if cid == 1 else 3,
                    review_kind=1,
                )
            ]
        )
        self.utils.mw.col = collection
        module = types.ModuleType("dynamic_desired_retention")

        def effective_desired_retention_info_for_cards(
            *,
            collection,
            cards,
            current_desired_retentions,
            answer_grades=None,
        ):
            calls.append(
                {
                    "collection": collection,
                    "card_ids": [card.id for card in cards],
                    "current_desired_retentions": current_desired_retentions,
                    "answer_grades": answer_grades,
                }
            )
            return {
                1: types.SimpleNamespace(
                    desired_retention=0.91,
                    minimum_interval=2,
                    maximum_interval=30,
                ),
                2: types.SimpleNamespace(
                    desired_retention=0.82,
                    minimum_interval=None,
                    maximum_interval=None,
                ),
            }

        module.effective_desired_retention_info_for_cards = (
            effective_desired_retention_info_for_cards
        )
        sys.modules["dynamic_desired_retention"] = module

        results = self.utils.get_effective_desired_retentions(
            cards,
            {1: 0.9, 2: 0.8},
        )

        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0]["collection"], collection)
        self.assertEqual(calls[0]["card_ids"], [1, 2])
        self.assertEqual(calls[0]["current_desired_retentions"], {1: 0.9, 2: 0.8})
        self.assertEqual(calls[0]["answer_grades"], {1: "again", 2: "good"})
        self.assertEqual(results[1].desired_retention, 0.91)
        self.assertEqual(results[1].minimum_interval, 2)
        self.assertEqual(results[1].maximum_interval, 30)
        self.assertEqual(results[2].desired_retention, 0.82)

    def test_apply_effective_dr_interval_bounds(self):
        self.assertEqual(
            self.utils.apply_effective_dr_interval_bounds(
                5,
                self.utils.EffectiveDesiredRetention(
                    desired_retention=0.9,
                    minimum_interval=10,
                    maximum_interval=30,
                ),
            ),
            10,
        )
        self.assertEqual(
            self.utils.apply_effective_dr_interval_bounds(
                40,
                self.utils.EffectiveDesiredRetention(
                    desired_retention=0.9,
                    minimum_interval=10,
                    maximum_interval=30,
                ),
            ),
            30,
        )

    def test_get_effective_dr_passes_latest_review_grade_when_supported(self):
        card = types.SimpleNamespace(id=123)
        self.utils.mw.col = types.SimpleNamespace(
            get_review_logs=lambda _cid: [
                types.SimpleNamespace(button_chosen=1, review_kind=1)
            ]
        )
        module = types.ModuleType("dynamic_desired_retention")

        def effective_desired_retention(
            *, collection, card, current_desired_retention, answer_grade=None
        ):
            return 0.95 if answer_grade == "again" else current_desired_retention

        module.effective_desired_retention = effective_desired_retention
        sys.modules["dynamic_desired_retention"] = module

        self.assertEqual(self.utils.get_effective_dr(card, 0.9), 0.95)

    def test_get_effective_dr_keeps_resolver_when_grade_lookup_fails(self):
        module = types.ModuleType("dynamic_desired_retention")

        def effective_desired_retention(
            *, collection, card, current_desired_retention, answer_grade=None
        ):
            return current_desired_retention + 0.01

        module.effective_desired_retention = effective_desired_retention
        sys.modules["dynamic_desired_retention"] = module

        self.assertEqual(self.utils.get_effective_dr(object(), 0.9), 0.91)

    def test_get_effective_dr_falls_back_when_resolver_fails(self):
        module = types.ModuleType("dynamic_desired_retention")

        def fail(**_kwargs):
            raise RuntimeError("resolver failed")

        module.effective_desired_retention = fail
        sys.modules["dynamic_desired_retention"] = module

        self.assertEqual(self.utils.get_effective_dr(object(), 0.9), 0.9)

    def test_base_desired_retention_uses_core_fsrs_source(self):
        card = types.SimpleNamespace(id=123)
        self.utils.mw.col = types.SimpleNamespace(
            compute_memory_state=lambda _cid: types.SimpleNamespace(
                desired_retention=0.86
            )
        )

        self.assertEqual(
            self.utils.fsrs_base_desired_retention_for_card(card, 0.9),
            0.86,
        )

    def test_base_desired_retention_falls_back_when_core_resolution_fails(self):
        card = types.SimpleNamespace(id=123)

        def fail(_cid):
            raise RuntimeError("missing backend method")

        self.utils.mw.col = types.SimpleNamespace(compute_memory_state=fail)

        self.assertEqual(
            self.utils.fsrs_base_desired_retention_for_card(card, 0.9),
            0.9,
        )

    def test_card_effective_dr_applies_dynamic_dr_after_core_fsrs_source(self):
        card = types.SimpleNamespace(id=123)
        self.utils.mw.col = types.SimpleNamespace(
            compute_memory_state=lambda _cid: types.SimpleNamespace(
                desired_retention=0.86
            )
        )
        module = types.ModuleType("dynamic_desired_retention")
        module.effective_desired_retention = (
            lambda *, collection, card, current_desired_retention: current_desired_retention
            + 0.01
        )
        sys.modules["dynamic_desired_retention"] = module

        self.assertEqual(self.utils.get_card_effective_dr(card, 0.9), 0.87)

    def test_core_adr_policy_uses_preset_config(self):
        card = types.SimpleNamespace(id=123, did=1, odid=0)
        config = {
            "fsrsDynamicDesiredRetentionEnabled": True,
            "fsrsDynamicDesiredRetentionParams": [0.0] * 15,
            "fsrsDynamicDesiredRetentionWeights": [0.0, 15.0],
            "fsrsDynamicDesiredRetentionAvgDrs": [0.9, 0.8],
            "fsrsDynamicDesiredRetentionMin": 0.7,
            "fsrsDynamicDesiredRetentionMax": 0.9,
        }
        self.utils.mw.col = types.SimpleNamespace(
            decks=types.SimpleNamespace(config_dict_for_deck_id=lambda _did: config)
        )

        desired_retention = self.utils.fsrs_adr_desired_retention_for_card(
            card,
            stability=10.0,
            difficulty=5.0,
            target_average_desired_retention=0.85,
        )

        self.assertAlmostEqual(desired_retention, 0.7917027200090815)

    def test_core_adr_policy_uses_active_preset_api(self):
        card = types.SimpleNamespace(id=123, did=1, odid=0)
        preset = types.SimpleNamespace(
            fsrs_version="seven",
            params=[0.0] * 21,
            desired_retention=0.9,
            historical_retention=0.9,
            ignore_revlogs_before_date="",
            fsrs_dynamic_desired_retention_enabled=True,
            fsrs_dynamic_desired_retention_params=[0.0] * 15,
            fsrs_dynamic_desired_retention_weights=[0.0, 15.0],
            fsrs_dynamic_desired_retention_avg_drs=[0.9, 0.8],
            fsrs_dynamic_desired_retention_min=0.7,
            fsrs_dynamic_desired_retention_max=0.9,
        )
        self.utils.mw.col = types.SimpleNamespace(
            fsrs_preset_for_card=lambda cid: preset,
            decks=types.SimpleNamespace(
                config_dict_for_deck_id=lambda _did: {
                    "fsrsDynamicDesiredRetentionEnabled": False
                }
            ),
        )

        desired_retention = self.utils.fsrs_adr_desired_retention_for_card(
            card,
            stability=10.0,
            difficulty=5.0,
            target_average_desired_retention=0.85,
        )

        self.assertAlmostEqual(desired_retention, 0.7917027200090815)

    def test_core_adr_policy_keeps_target_when_disabled(self):
        card = types.SimpleNamespace(id=123, did=1, odid=0)
        self.utils.mw.col = types.SimpleNamespace(
            decks=types.SimpleNamespace(
                config_dict_for_deck_id=lambda _did: {
                    "fsrsDynamicDesiredRetentionEnabled": False
                }
            )
        )

        self.assertEqual(
            self.utils.fsrs_adr_desired_retention_for_card(
                card,
                stability=10.0,
                difficulty=5.0,
                target_average_desired_retention=0.85,
            ),
            0.85,
        )


if __name__ == "__main__":
    unittest.main()
