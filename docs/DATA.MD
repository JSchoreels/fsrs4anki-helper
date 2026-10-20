# FSRS Helper Data

## Dynamic Desired Retention Read

During rescheduling, FSRS Helper asks Anki core for the card's current FSRS
source through `Collection.compute_memory_state()` and uses the returned
desired retention as the base value. If that card-level source lookup is not
available, FSRS Helper falls back to the deck/preset desired retention.

If the optional Dynamic Desired Retention add-on is available, FSRS Helper calls
`dynamic_desired_retention.effective_desired_retention()` with the current
collection, card and base desired retention. When the installed resolver
supports grade context, FSRS Helper reads the card's latest real review entry
from review history, maps the answer button to `again`, `hard`, `good`, or
`easy`, and passes that grade so current grade rules can be applied during
rescheduling.

When the installed Dynamic Desired Retention add-on exposes
`effective_desired_retention_info()`, FSRS Helper uses that richer read instead.
It includes the same effective desired retention plus optional minimum and
maximum interval bounds from the matched field-rule slice. FSRS Helper applies
those bounds to the rescheduled interval after its normal FSRS interval, fuzz,
load-balance, and easy-day calculation. Older Dynamic Desired Retention versions
without the richer API continue to use the desired-retention-only resolver.

During full rescheduling, FSRS Helper prepares eligible cards in batches of up
to 500 cards. For each batch, it reads the current memory state and base desired
retention, then calls
`dynamic_desired_retention.effective_desired_retention_info_for_cards()` when
that bulk resolver is available. The call passes the current collection, the
prepared cards, the card-id to base desired-retention mapping, and latest review
grades when the resolver supports them. If the bulk resolver is missing or
fails, FSRS Helper falls back to the per-card resolver path.

If the optional add-on is missing, does not expose the resolver, returns `None`,
or raises an error, FSRS Helper keeps the base deck/preset desired retention.

If the card's deck preset has core Dynamic DR (SSP-MMC) enabled, FSRS Helper
then treats the resolved desired retention as the target average ADR DR. It reads
the active FSRS preset through `Collection.fsrs_preset_for_card()` when Anki
exposes it, so add-on-provided `fsrsPresetOverlay` presets use the same ADR
policy that Anki core resolves for review scheduling. On older Anki builds, FSRS
Helper reads the card's deck config instead. It then infers the matching cost
weight and evaluates the policy with the card's internal stability and
difficulty. If those ADR fields are missing or invalid, FSRS Helper keeps the
resolved fixed desired retention.

## Reschedule Card Update

Before rescheduling an eligible card, FSRS Helper recomputes the card memory
state through `Collection.compute_memory_state()` and writes the recomputed
stability, difficulty, internal stability when available, and decay back to the
card. This keeps full-deck, recent-card, selected-card, and sync-triggered
rescheduling aligned with Anki core's current FSRS source for the card.

When a review card is rescheduled, FSRS Helper writes the desired retention used
for the calculation back to `card.desired_retention`, updates the card interval
and due date, and marks custom data key `v` as `reschedule`. If Dynamic Desired
Retention supplied interval bounds for the matched field-rule slice, the written
interval is clamped to those bounds before the due date is updated.

## Reschedule Benchmark Logging

After a reschedule operation, FSRS Helper writes one informational log line with
the total elapsed time, eligible card count, updated card count, and elapsed time
for the main reschedule phases: configuration load, FSRS setup, load-balance
setup when applicable, card query, per-card rescheduling loop, and card update.
The benchmark log does not store card IDs, note IDs, due dates, intervals, or
memory state values.

## FSRS Stability Data

On this Anki fork, `card.data.s` and `memory_state.stability` are the S90 value:
the interval, in days, where retrievability reaches 90%. FSRS Helper uses this
value for display and `prop:s`-style output.

FSRS interval and retrievability calculations require the model's internal
stability. New card data stores that value in `card.data.s_int`, exposed in
Python as `memory_state.stability_internal`. When `s_int` or
`stability_internal` is missing, FSRS Helper falls back to `s`/`stability` for
legacy card data.

The shared interval wrapper passes internal stability to Anki's
`fsrs_interval_at_retrievability()` API. It must not pass it to
`fsrs_next_interval()`, whose contract on the S90 fork expects displayed S90;
mixing these values can turn a short overdue interval into months. If the
internal-stability API is absent, the wrapper uses the existing local math.
Both paths keep the existing minimum interval of one day. These scalar helpers
remain FSRS-7 approximations with difficulty 5 and equal fast/slow stability;
they do not reconstruct the complete FSRS-7 state.
