# Label spot-check (Phases.md Phase 2, Design.md §2.3)

`spot_check_sample_100.csv` is a fixed random sample (seed 20261215) of 100
sessions: 40 `suspicious`, 40 `probable_bot`, plus 10 `legit` and 10 `bot`
as controls. The label column is shown on purpose so the reviewer judges
whether the label is believable, as Design.md §2.3 asks.

**This review has to be done by a person.** Fill the last two columns for
each row (human / bot / unsure, plus a short note), then record the result in
the report's Methodology section, for example "x of 80 inferred labels looked
believable on manual review; the main disagreement was ...".

Because the dataset is synthetic, the rows were produced by the simulator
from the same rubric, so a high agreement rate is expected and says less
than it would on real data. State that alongside the result.
