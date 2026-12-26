# Splitting `routes/analysis.py` & `routes/interview.py` (#2778)

Incremental plan to decompose the two largest route modules without changing URLs or endpoint names:

- **`routes/analysis.py`** → `analysis_upload.py`, `analysis_dashboard.py`, `analysis_compare.py`, `analysis_export.py`, `analysis_demo.py`
- **`routes/interview.py`** → `interview_session.py`, `interview_feedback.py`, `interview_question_bank.py`, `interview_gd.py`, `interview_transcript.py`

Each extracted submodule should be registered from the parent package with existing `endpoint=` names preserved so `url_for(...)` calls across templates remain untouched.
