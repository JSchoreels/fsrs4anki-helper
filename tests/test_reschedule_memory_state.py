import importlib.util
import sys
import types
import unittest
from pathlib import Path


PACKAGE_NAME = "fsrs4anki_helper_test"


def _install_anki_stubs():
    anki = types.ModuleType("anki")

    cards = types.ModuleType("anki.cards")
    cards.Card = object
    cards.FSRSMemoryState = object

    decks = types.ModuleType("anki.decks")
    decks.DeckManager = object

    stats = types.ModuleType("anki.stats")
    stats.CARD_TYPE_REV = 2
    stats.QUEUE_TYPE_NEW = 0
    stats.QUEUE_TYPE_PREVIEW = 1
    stats.QUEUE_TYPE_SUSPENDED = -1

    anki_utils = types.ModuleType("anki.utils")
    anki_utils.ids2str = lambda ids: f"({','.join(str(id) for id in ids)})"
    anki_utils.point_version = lambda: 250900

    aqt = types.ModuleType("aqt")
    aqt.QAction = object
    aqt.browser = types.SimpleNamespace(Browser=object)

    gui_hooks = types.ModuleType("aqt.gui_hooks")
    gui_hooks.browser_menus_did_init = []

    aqt_utils = types.ModuleType("aqt.utils")
    aqt_utils.tooltip = lambda *_args, **_kwargs: None

    sys.modules.update(
        {
            "anki": anki,
            "anki.cards": cards,
            "anki.decks": decks,
            "anki.stats": stats,
            "anki.utils": anki_utils,
            "aqt": aqt,
            "aqt.gui_hooks": gui_hooks,
            "aqt.utils": aqt_utils,
        }
    )


def _load_reschedule_module():
    root = Path(__file__).resolve().parents[1]
    package = types.ModuleType(PACKAGE_NAME)
    package.__path__ = [str(root)]

    schedule_package = types.ModuleType(f"{PACKAGE_NAME}.schedule")
    schedule_package.__path__ = [str(root / "schedule")]

    configuration = types.ModuleType(f"{PACKAGE_NAME}.configuration")
    configuration.Config = object

    i18n = types.ModuleType(f"{PACKAGE_NAME}.i18n")
    i18n.t = lambda key, **_kwargs: key

    utils = types.ModuleType(f"{PACKAGE_NAME}.utils")

    disperse_siblings = types.ModuleType(f"{PACKAGE_NAME}.schedule.disperse_siblings")
    disperse_siblings.disperse_siblings = lambda *_args, **_kwargs: None

    sys.modules.update(
        {
            PACKAGE_NAME: package,
            f"{PACKAGE_NAME}.schedule": schedule_package,
            f"{PACKAGE_NAME}.configuration": configuration,
            f"{PACKAGE_NAME}.i18n": i18n,
            f"{PACKAGE_NAME}.utils": utils,
            f"{PACKAGE_NAME}.schedule.disperse_siblings": disperse_siblings,
        }
    )

    module_name = f"{PACKAGE_NAME}.schedule.reschedule"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(
        module_name,
        root / "schedule" / "reschedule.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class FakeConfig:
    def load(self):
        self.reschedule_threshold = 0
        self.days_to_reschedule = 7
        self.easy_dates = []
        self.reschedule_set_due_date = False
        self.auto_disperse_after_reschedule = False


class FakeDeckManager:
    def config_dict_for_deck_id(self, _did):
        return {"rev": {"maxIvl": 36500}}


class FakeFsrs:
    def __init__(self):
        self.DM = FakeDeckManager()
        self.load_balancer_enabled = False
        self.apply_easy_days = False
        self.reschedule_threshold = 0


class FakeDb:
    def __init__(self, rows=None):
        self.rows = rows or [[123, 456, 789]]

    def all(self, _query):
        return self.rows


class FakeCollection:
    def __init__(self, rows=None):
        self.db = FakeDb(rows)
        self.sched = types.SimpleNamespace(day_cutoff=0)
        self.updated_cards = None
        self.merged_undo_entry = None
        self.card = None
        self.memory_state = None

    def add_custom_undo_entry(self, _name):
        return 42

    def update_cards(self, cards):
        self.updated_cards = cards

    def merge_undo_entries(self, undo_entry):
        self.merged_undo_entry = undo_entry

    def get_card(self, _cid):
        return self.card

    def compute_memory_state(self, _cid):
        return self.memory_state


class FakeTaskman:
    def run_on_main(self, callback):
        callback()


class FakeProgress:
    def __init__(self):
        self.updates = []

    def start(self, **_kwargs):
        pass

    def update(self, **kwargs):
        self.updates.append(kwargs)

    def want_cancel(self):
        return False


class TestRescheduleMemoryState(unittest.TestCase):
    def setUp(self):
        _install_anki_stubs()
        self.reschedule = _load_reschedule_module()
        self.reschedule.Config = FakeConfig
        self.reschedule.FSRS = FakeFsrs
        self.reschedule.get_dr = lambda _deck_manager, _did: 0.9
        self.reschedule.mw = types.SimpleNamespace(
            col=FakeCollection(),
            taskman=FakeTaskman(),
            progress=FakeProgress(),
        )

    def tearDown(self):
        for name in list(sys.modules):
            if name == PACKAGE_NAME or name.startswith(f"{PACKAGE_NAME}."):
                sys.modules.pop(name, None)

    def test_full_deck_reschedule_recomputes_memory_state(self):
        calls = []

        def fake_prepare_reschedule_card(cid, desired_retention, recompute=True):
            calls.append(
                {
                    "phase": "prepare",
                    "cid": cid,
                    "recompute": recompute,
                    "desired_retention": desired_retention,
                }
            )
            return types.SimpleNamespace(
                card=types.SimpleNamespace(id=cid),
                base_desired_retention=desired_retention,
                stability=1.0,
                difficulty=2.0,
                recompute=recompute,
            )

        def fake_get_effective_desired_retentions(cards, base_desired_retentions):
            calls.append(
                {
                    "phase": "bulk",
                    "card_ids": [card.id for card in cards],
                    "base_desired_retentions": base_desired_retentions,
                }
            )
            return {
                card.id: types.SimpleNamespace(
                    desired_retention=base_desired_retentions[card.id],
                    minimum_interval=None,
                    maximum_interval=None,
                )
                for card in cards
            }

        def fake_finish_reschedule_card(
            prepared, fsrs, effective_dr, auto_reschedule=False
        ):
            calls.append(
                {
                    "phase": "finish",
                    "cid": prepared.card.id,
                    "auto_reschedule": auto_reschedule,
                    "desired_retention": fsrs.desired_retention,
                    "maximum_interval": fsrs.maximum_interval,
                    "did": fsrs.did,
                    "effective_desired_retention": effective_dr.desired_retention,
                }
            )
            return types.SimpleNamespace(id=prepared.card.id), True

        self.reschedule.prepare_reschedule_card = fake_prepare_reschedule_card
        self.reschedule.get_effective_desired_retentions = (
            fake_get_effective_desired_retentions
        )
        self.reschedule.finish_reschedule_card = fake_finish_reschedule_card

        count, _finish_text = self.reschedule.reschedule_background(
            did=None,
            filter_flag=False,
        )

        self.assertEqual(count, 1)
        self.assertEqual(
            calls,
            [
                {
                    "phase": "prepare",
                    "cid": 123,
                    "recompute": True,
                    "desired_retention": 0.9,
                },
                {
                    "phase": "bulk",
                    "card_ids": [123],
                    "base_desired_retentions": {123: 0.9},
                },
                {
                    "phase": "finish",
                    "cid": 123,
                    "auto_reschedule": False,
                    "desired_retention": 0.9,
                    "maximum_interval": 36500,
                    "did": 456,
                    "effective_desired_retention": 0.9,
                }
            ],
        )

    def test_full_deck_reschedule_bulk_resolves_in_batches(self):
        rows = [[cid, 456, 1000 + cid] for cid in range(1, 502)]
        self.reschedule.mw.col = FakeCollection(rows)
        calls = []

        def fake_prepare_reschedule_card(cid, desired_retention, recompute=True):
            return types.SimpleNamespace(
                card=types.SimpleNamespace(id=cid),
                base_desired_retention=desired_retention,
                stability=1.0,
                difficulty=2.0,
                recompute=recompute,
            )

        def fake_get_effective_desired_retentions(cards, base_desired_retentions):
            calls.append([card.id for card in cards])
            return {
                card.id: types.SimpleNamespace(
                    desired_retention=base_desired_retentions[card.id],
                    minimum_interval=None,
                    maximum_interval=None,
                )
                for card in cards
            }

        def fake_finish_reschedule_card(
            prepared, _fsrs, _effective_dr, auto_reschedule=False
        ):
            return types.SimpleNamespace(id=prepared.card.id), True

        self.reschedule.prepare_reschedule_card = fake_prepare_reschedule_card
        self.reschedule.get_effective_desired_retentions = (
            fake_get_effective_desired_retentions
        )
        self.reschedule.finish_reschedule_card = fake_finish_reschedule_card

        count, _finish_text = self.reschedule.reschedule_background(
            did=None,
            filter_flag=False,
        )

        self.assertEqual(count, 501)
        self.assertEqual([len(call) for call in calls], [500, 1])
        self.assertEqual(
            [update["value"] for update in self.reschedule.mw.progress.updates],
            [500, 501],
        )

    def test_reschedule_card_applies_core_adr_after_effective_dr(self):
        class FakeMemoryState:
            def __init__(self, stability, difficulty):
                self.stability = stability
                self.difficulty = difficulty
                self.stability_internal = stability

        class FakeReviewCard:
            id = 123
            did = 456
            odid = 0
            type = 0
            reps = 3
            ivl = 10
            due = 20
            odue = 0
            custom_data = ""
            memory_state = None

        class FakeRuntimeFsrs:
            def __init__(self):
                self.desired_retention = 0.9
                self.reschedule_threshold = 0
                self.apply_easy_days = False
                self.load_balancer_enabled = False
                self.easy_specific_due_dates = []
                self.next_interval_desired_retention = None

            def set_card(self, card):
                self.card = card

            def set_fuzz_factor(self, _cid, _reps):
                pass

            def next_interval(self, _stability):
                self.next_interval_desired_retention = self.desired_retention
                return 42

        collection = self.reschedule.mw.col
        collection.card = FakeReviewCard()
        collection.card.type = self.reschedule.CARD_TYPE_REV
        collection.memory_state = types.SimpleNamespace(
            stability=30.0,
            difficulty=6.0,
            stability_internal=12.0,
            decay=0.2,
        )
        self.reschedule.FSRSMemoryState = FakeMemoryState
        self.reschedule.get_effective_desired_retention = (
            lambda _card, _base: types.SimpleNamespace(
                desired_retention=0.86,
                minimum_interval=None,
                maximum_interval=None,
            )
        )
        self.reschedule.EffectiveDesiredRetention = types.SimpleNamespace
        self.reschedule.fsrs_stability_internal = lambda memory_state: (
            memory_state.stability_internal
        )
        self.reschedule.fsrs_adr_desired_retention_for_card = (
            lambda _card, stability, difficulty, target: 0.82
            if (stability, difficulty, target) == (12.0, 6.0, 0.86)
            else target
        )
        self.reschedule.apply_effective_dr_interval_bounds = (
            lambda interval, _effective_dr: interval
        )
        self.reschedule.update_card_due_ivl = lambda card, interval: setattr(
            card, "ivl", interval
        ) or card
        self.reschedule.write_custom_data = lambda *_args: None

        fsrs = FakeRuntimeFsrs()
        card, updated = self.reschedule.reschedule_card(123, fsrs)

        self.assertTrue(updated)
        self.assertIs(card, collection.card)
        self.assertEqual(card.desired_retention, 0.82)
        self.assertEqual(card.ivl, 42)
        self.assertEqual(fsrs.next_interval_desired_retention, 0.82)


if __name__ == "__main__":
    unittest.main()
