# ToolUp Decisions Log

| Decision | Reason | Alternatives Rejected | Date |
| :--- | :--- | :--- | :--- |
| Keep `toolup/` for `settings.py` & `urls.py` alongside `config/constants.py` | Avoids unnecessary refactoring of Django's default project package while keeping Cebu City constants centralized | Renaming `toolup/` to `config/` | 2026-11-28 |
| Install `psycopg[binary]`, `ruff`, and `coverage` | Required for Supabase PostgreSQL connectivity, Rule 01 linting, and Rule 06 `>= 80%` coverage enforcement | Manual lint/coverage or SQLite-only | 2026-11-28 |
| Store verification documents in private Supabase Storage bucket | Matches Supabase infrastructure choice and keeps personal IDs off public web directories; served via permission-checked signed URLs | Local `media/` folder | 2026-11-28 |
| Require `>= 2` approved Government/Valid IDs + `>= 1` approved Barangay Clearance + explicit Admin verification (Trade License optional) | Enforces strong human-in-the-loop screening for Cebu City homeowners while preserving optional trade license uploads from the proposal | Auto-verifying without Admin confirmation or requiring only 1 ID | 2026-11-28 |
| Sync `PROJECT_CONTEXT.md` (Sections 4, 6, 7.1, 7.4) | User approved aligning project context with `toolup/`, `contact_number`, Supabase Storage, and 2-ID + 1-Barangay-Clearance rule | Leaving context out of sync with approved decisions | 2026-11-28 |
