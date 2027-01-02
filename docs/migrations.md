# Database and learning memory recovery

SQLite stores session, board, lecture and structured learning records. The default database is `data/whiteboard.db` in WAL mode. `WHITEBOARD_DATA_DIR` selects an alternate local data directory and `WHITEBOARD_DB_PATH` can select a SQLite file inside an existing directory. Tests use temporary directories and a separate memory path.

## SQLite version 1

The schema uses `PRAGMA user_version`. The initial upgrade applies the three previously implicit additive changes for `sessions.folder_id`, `transactions.changed_fields_json` and `exercises.student_method` where needed. It preserves tables and rows. An existing database that needs one of these columns is backed up with SQLite's online backup API and checked with `PRAGMA integrity_check` before any schema writes. The backup sits next to the database and has a `.before-v1-<id>.backup` suffix. Schema updates and the version stamp commit together. A database already at version 1 skips schema initialization.

To recover from a verified backup, stop every browser or desktop backend that has the database open. Retain the current database and any `-wal` and `-shm` files together in a separate recovery directory. Restore the verified backup as a new SQLite database in an empty directory, set `WHITEBOARD_DB_PATH` to that file, and confirm the expected sessions and notes before switching back to the default location. Use SQLite's backup API for a live database. Copying a live `.db` file alone can omit changes still in its WAL.

Future board events record revision information and the effective element changes produced by undo and redo. Existing event rows remain available through `/api/changes`. Page replay reconstructs up to 5,000 relevant events from a consistent SQLite read. When legacy events miss the effects of an undo or redo, reconstruction differs from the saved board, or the page exceeds the event limit, the UI offers the saved board and explains the reduced history.

The agent runtime stores checkpoints in the existing prompt and chat JSON columns. Older waiting prompts still resume using their saved question, page and focus IDs.

## SQLite version 3

Upgrading from version 1 or version 2 creates a verified online backup (`.before-v2-<id>.backup` or `.before-v3-<id>.backup`) checked with `PRAGMA integrity_check` before applying additive schema changes in a single transaction:
- `exercise_attempts` and `exercise_assistance_events` for append-only attempt history, deduplication (`client_submission_id`), and automatic assistance tracking.
- `learning_evidence_log` and `skill_mastery` for idempotent evidence processing and skill-level mastery tracking.
- `teaching_timelines` for persistent live presentation state, checkpoints, and restart recovery.
- Additive `skill_id` and `error_category` columns on `learner_misconceptions`.

## Learning Markdown

The five existing `memory/*.md` files retain their paths and remain editable. On the first synchronization, their existing bytes become the freeform notes. The application appends a marked, fingerprinted projection of the structured SQLite records. Later synchronizations replace the last intact projection. An externally edited projection is preserved as freeform content on the next export. AI, REST and MCP note writes use the same writer and retain the current intact projection. Whole-note replacement remains the behavior of an explicit `memory_update` or `PUT /api/memory/{filename}` call.

The application serializes its own edits and synchronization, then writes each Markdown file through an atomic replacement. A partial synchronization can leave some projections older than others. Syncing again rebuilds projections from SQLite and retains the existing notes. Back up Markdown notes separately from SQLite. Application locks do not coordinate with editors or another application process that writes the same Markdown files simultaneously.
