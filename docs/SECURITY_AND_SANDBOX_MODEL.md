# Security & Sandbox Architecture Reference

> **Scope:** Authoritative security baseline for all standalone Flask Blueprints, utility engines, client-side JavaScript modules, and SQLite sandboxes in the **AI Campus Placement Agent**. Every new module adheres to these controls without requiring third-party security dependencies.

---

## 1. Input Length & Numeric Bounds

Every API endpoint validates and bounds incoming JSON payloads **before** invoking regex engines, SQLite queries, or memory-allocating formatters. Unbounded inputs are rejected with `HTTP 400 Bad Request` and a clear JSON error message (`{"success": false, "message": "..."}`).

| Surface / Module Category | Enforced Bound | Rejection Behavior | Reference Module |
| :--- | :---: | :---: | :--- |
| **Document / Regex Scanners** | `<= 40,000` characters per payload | Raises `RegexInputBoundsError` (`HTTP 400`) unless explicit truncation is requested | `utils/regex_perf_guard.py` |
| **Resume Bullet Evaluation** | `<= 30` bullets, `<= 12,000` total chars | Rejects oversized batches before line splitting | `utils/bullet_impact_engine.py` |
| **STAR Behavioral Story Blocks** | `<= 2,500` chars per section (`S`, `T`, `A`, `R`) | Rejects empty or oversized text blocks | `utils/star_story_engine.py` |
| **Offer Comparison Matrix** | `2` to `4` offers; `base_lpa` in `[0.5, 250.0]` | Rejects out-of-range numeric fields and >4 columns | `utils/offer_matrix_engine.py` |
| **OS Simulator Workloads** | `<= 15` processes; `<= 60` page references; `1–10` frames | Prevents CPU-heavy Gantt/frame table blowups | `utils/os_algorithms_engine.py` |
| **IPv4 CIDR & Subnet Splitter** | Valid IPv4 CIDR; `1–256` requested subnets | Rejects prefix overflows beyond `/32` | `utils/cidr_subnet_engine.py` |
| **Streaming Export Row Limit** | `1` to `100,000` rows per stream | Prevents unbounded synthetic stream loops | `utils/streaming_export_engine.py` |
| **Idempotency-Key Header** | `1` to `128` characters | Rejects blank or oversized keys with `HTTP 400` | `utils/idempotency_rate_guard.py` |

### Canonical Validation Rules
- Always coerce and range-check numeric inputs (`int`, `float`) inside explicit `try / except (TypeError, ValueError)` blocks.
- Strip and normalize text fields (`re.sub(r"\s+", " ", raw).strip()`), enforcing explicit character ceilings.
- Allow-list table names, column names, sort orders, and enum values (`ALLOWED_STREAM_TABLES`, `ALGORITHM_CATEGORIES`, `WORK_MODES`) rather than interpolating user strings into SQL or filenames.

---

## 2. Regex Safety & ReDoS Prevention

All pattern matching on user-supplied text (offer letters, README files, resume bullets, STAR stories, SQL DDL) must prevent **Regular Expression Denial of Service (ReDoS)** caused by catastrophic backtracking.

1. **Compile Once at Module Import:** Store all `re.Pattern` objects in module-level constants or inside `CompiledRegexRegistry` (`utils/regex_perf_guard.py`). Never call `re.compile()` inside per-request loops.
2. **Reject Nested Quantifiers:** Avoid ambiguous nested quantifiers such as `(a+)+`, `(a*)+`, `(a+)*`, or `(.+)+`. Use `inspect_pattern_redos_risk()` to statically block high-risk patterns before registration.
3. **Bound Input Chunks:** Pass all untrusted strings through `enforce_input_bounds(text, max_input_chars=40_000)` before calling `.search()` or `.findall()`.
4. **Enforce Microsecond Budgets in CI:** Run `scripts/benchmark_regex_rules.py` against adversarial near-miss payloads sized to `40,000` characters:
   ```bash
   python scripts/benchmark_regex_rules.py --iterations 30 --max-chars 40000 --max-p95-us 5000