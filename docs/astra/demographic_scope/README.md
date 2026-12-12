# Demographic evidence by validation population · draft v1

One submission can describe sex for every patient and race for one site.
A complete table can also mark nearly every image unknown. The proposed
[record schema](schema.json) keeps coverage and missing values separate for
each demographic flag. The [three example rows](examples.json) are fictional.
Their IDs, digests and quotes are test data only.

## Interpretation

One row records one positive finding. The key is
`(submission_number, source_sha256, cohort_id, field)`. Keep supplements
distinct. Hash the exact source bytes. Give distinct populations, including
subgroups, stable IDs within a submission. Page labels are strings as printed.
Keep the source label and up to 40 consecutive words as written.

* `reported` describes the submission's disclosure for this field. Use
  `partial` for subgroup-only evidence. Do not infer a negative from a missing
  child row. The original review owns N and unassessed statuses.
* `scope` describes whom the number covers. Use `whole_cohort` for all of one
  validation cohort, `subgroup` for a subset, `pooled` for combined cohorts
  and `unclear` when coverage cannot be established. Name the population,
  including any restriction or the original unit when using `other`.
* `denominator` counts units in the field's stated population, including
  explicit unknowns. `unknown_count` counts only explicitly missing or
  unknown values in that same population. A null means unstated. Use zero
  only when supported. Never infer missing counts from rounded shares,
  recode “Other” as unknown or count people from image totals.

## Migration and rollback

1. Leave all existing CSVs and exports unchanged. Create an optional, empty
   evidence file alongside a future review after approval. No backfill.
2. Write one JSON object per line for new evidence. Validate each row against
   draft 2020-12 and check unique keys and `unknown_count <= denominator`
   when both are known. These last two checks run outside JSON Schema.
   Match the parent review by ID and digest, verify the field and quote on
   its page and hold conflicts for review. Retain earlier source versions.
3. Join only the selected source version. Aggregate by submission and field
   before joining counts. Do not sum overlapping cohorts or pool unlike
   units. Publish no new fields without an explicit consumer change.
4. To roll back, stop reading and writing this optional file. Preserve the
   audit copy. The original review remains usable independently.

Run `python -m pytest tests/devices/test_demographic_scope.py -q` from the
repository root with the development dependencies installed.
