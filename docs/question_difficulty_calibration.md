# Question Difficulty Feedback Calibration Algorithm (#2956)

This document specifies how post-answer student difficulty ratings (`too_easy`, `about_right`, `too_hard`) are aggregated, calibrated, scored for confidence, surfaced to moderators on disagreement, and protected against abuse.

## 1. Rating Scale & Ordinal Tiers

- Nominal question bank difficulties normalize onto a 3-level ordinal scale:
  - `Easy` (`1`, aliases: `easy`, `beginner`)
  - `Medium` (`2`, aliases: `medium`, `intermediate`)
  - `Hard` (`3`, aliases: `hard`, `advanced`)
- Student post-answer votes use three choices:
  - `too_easy` (signed shift `-1`)
  - `about_right` (signed shift `0`, alias: `appropriate`)
  - `too_hard` (signed shift `+1`, alias: `too_difficult`)

## 2. Minimum Rating Threshold

- `MIN_RATINGS_FOR_ADJUSTMENT = 5` unique student votes.
- While `total_votes < 5`:
  - `displayed_difficulty` **stays equal to `nominal_difficulty`** (`is_adjusted = false`).
  - `confidence_level` is `"low"` and `confidence_score = round((total_votes / 5) * 0.39, 2)` (capped strictly below `0.40`).

## 3. Difficulty Adjustment & Polarization Guard

Once `total_votes >= 5`:

1. Compute normalized directional shift:
   - `mean_shift = (too_hard_count - too_easy_count) / total_votes` in `[-1.0, +1.0]`.
2. Compute polarization / disagreement index:
   - `easy_share = too_easy_count / total_votes`
   - `hard_share = too_hard_count / total_votes`
   - `disagreement_index = round(2.0 * min(easy_share, hard_share), 3)` in `[0.0, 1.0]`.
   - Maximum disagreement (`1.0`) occurs at a 50% `too_easy` / 50% `too_hard` split; complete agreement gives `0.0`.
3. Polarization guard (`DISAGREEMENT_BLOCK_ADJUST_THRESHOLD = 0.60`):
   - If `disagreement_index >= 0.60`, auto-adjustment is suppressed (`displayed_difficulty = nominal_difficulty`, `is_adjusted = false`) and the question is queued for moderator inspection.
4. Otherwise (`disagreement_index < 0.60`):
   - If `mean_shift >= 0.35`, bump displayed difficulty up by `+1` tier (clamped at `Hard`).
   - Else if `mean_shift <= -0.35`, lower displayed difficulty by `-1` tier (clamped at `Easy`).
   - Else retain `nominal_difficulty`.

## 4. Confidence Score & Tiers

When `total_votes >= 5`:

- Let `top_share = max(too_easy_count, about_right_count, too_hard_count) / total_votes`.
- Sample factor: `sample_factor = min(1.0, total_votes / 15.0)`.
- `confidence_score = clamp(round(0.55 * top_share + 0.45 * sample_factor - 0.35 * disagreement_index, 2), 0.05, 0.99)`.
- Tiers:
  - `"low"`: `total_votes < 5`, `disagreement_index >= 0.50`, or `confidence_score < 0.45`
  - `"high"`: `total_votes >= 10` and `confidence_score >= 0.70` and `disagreement_index < 0.35`
  - `"medium"`: otherwise

## 5. Moderator Disagreement Queue

- Any question with `total_votes >= 4` (`MIN_RATINGS_FOR_DISAGREEMENT`) and `disagreement_index >= 0.45` (`DISAGREEMENT_ALERT_THRESHOLD`) is flagged as having **large disagreement** (`large_disagreement = true`) unless resolved/dismissed by a moderator.
- Moderators can inspect full vote splits (`too_easy`, `about_right`, `too_hard`), confidence, nominal vs. displayed difficulty, override displayed difficulty, dismiss the flag, or reset votes after rewriting an ambiguous question.

## 6. Abuse Protections

1. **After-answering enforcement**: Requests without `answered: true` are rejected (`400`).
2. **One vote per `(student_id, question_id)`**: Stored with `PRIMARY KEY (student_id, question_id)` so repeat submissions update the existing vote rather than inflating `total_votes`.
3. **Per-question flip cap**: A student may revise their rating for a given question at most `MAX_EDITS_PER_QUESTION = 3` times (`429` afterward).
4. **Rolling burst rate limit**: More than `MAX_SUBMISSIONS_PER_WINDOW = 25` rating actions by one student within `RATE_LIMIT_WINDOW_SECONDS = 900` seconds (15 minutes) returns HTTP `429`.
