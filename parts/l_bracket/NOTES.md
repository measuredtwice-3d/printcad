# l_bracket

Worked example, not a real commission. Demonstrates the build123d idioms worth copying:

- parameters as module-level constants, so a change is one edit
- a fillet placed by *selecting an edge geometrically* (`sort_by_distance` to the inner
  corner) rather than by hardcoding an edge index, which breaks the moment the model
  changes
- counterbored M3 holes placed on a face selected by orientation and position
- `emit(bracket.part)` at the end — the pipeline takes it from there

Prints as modelled: shelf leg flat on the plate, no support.
