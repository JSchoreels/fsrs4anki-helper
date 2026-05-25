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

If the optional add-on is missing, does not expose the resolver, returns `None`,
or raises an error, FSRS Helper keeps the base deck/preset desired retention.

## Reschedule Card Update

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
