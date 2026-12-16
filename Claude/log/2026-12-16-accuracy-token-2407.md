# Guard the TOP/Value report token before private readback

Run 49707106454 passed an empty GH_TOKEN. Use the existing persistence credential only in the trusted main job. Risk: compute now receives write capability. Test the binding and empty-token shell exit offline.

Validation: regression tests included. Local pytest and change-note checker unavailable (executor disconnected). Check PR CI before approval. Rollback: revert this isolated change.
