# Private pre-match VALUE evidence (#2204)

Record the model's signed player-one serve/return edge in the existing private singles candidate snapshot only when creation and capture are both before scheduled start. Preserve explicit null separately from missing or invalid evidence. Freeze the effective filter switch and threshold using the same settings as the live predicate. No reconstruction, new writer, provider requests or selection policy changes.

Local checks against e5d52ef plus this proposal passed 76 tests across market selection, VALUE serve/return and coinflip modules. An offline comparison of 784 flag, threshold, edge and side combinations found identical gate decisions. Historical gaps remain. No production execution.

Risk is missing replay evidence when capture is skipped or clocks cannot be verified. Revert to stop future capture. Existing private history stays intact.
