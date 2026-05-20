# FSRS Helper Data

## Dynamic Desired Retention Read

During rescheduling, FSRS Helper reads the deck/preset desired retention as the
base value. If the optional Dynamic Desired Retention add-on is available, FSRS
Helper calls `dynamic_desired_retention.effective_desired_retention()` with the
current collection, card and base desired retention.

If the optional add-on is missing, does not expose the resolver, returns `None`,
or raises an error, FSRS Helper keeps the base deck/preset desired retention.

## Reschedule Card Update

When a review card is rescheduled, FSRS Helper writes the desired retention used
for the calculation back to `card.desired_retention`, updates the card interval
and due date, and marks custom data key `v` as `reschedule`.

## FSRS Stability Data

On this Anki fork, `card.data.s` and `memory_state.stability` are the S90 value:
the interval, in days, where retrievability reaches 90%. FSRS Helper uses this
value for display and `prop:s`-style output.

FSRS interval and retrievability calculations require the model's internal
stability. New card data stores that value in `card.data.s_int`, exposed in
Python as `memory_state.stability_internal`. When `s_int` or
`stability_internal` is missing, FSRS Helper falls back to `s`/`stability` for
legacy card data.
