# context

**Invented**, like everything in `sample-data/`. The chase-list builder's tests and `pixi run demo`
run on these. They are not the Cog's defaults: those are empty, so a run on real data never uses
invented cardholders.

| File | Used by | Copied to |
|---|---|---|
| `cards.yaml` | chase-list builder | its `evaluation/fixtures/context/` |

The auto-coder's context is the invented subscription list in `../subscription-list/`.

Each Cog's tests fail if a copy drifts from the file here.
