# Retry only coherent offers awaiting confirmation

Three failed reads preceded confirmation by 58–230 seconds on Dec 16. Repeat full integrity checks up to four times at 60s intervals, skip with summary only for persistent non-confirmation. Risk: delayed capture. Tests cover recovery, exhaustion and immediate integrity failure.

Validation: regression tests included. Local pytest and change-note checker unavailable (executor disconnected). Check PR CI before approval. Rollback: revert this isolated change.
