# Android startup candidate A

- Use the original BlinQ wordmark with evenly spaced racket strings as the large manifest candidate. Keep iQ artwork for smaller sizes, the original launcher artwork file, PWA identity, launch route, theme and HTML loading animation.
- Link the Android installation guide to the canonical public domain blinq.is-cool.dev. The legacy Azure origin remains available and an installed app cannot move between origins via a manifest update.
- Local proof: JSON identity, dimensions and decoding of both new assets, identical rendered iQ pixels and alpha against the 192 px reference, Python test syntax, and six size-selection calculations. Desktop browser fixture updated; native Android selection and existing WebAPK refresh remain to be verified. No CDB, data job or API changes.
- Risk: no standard splash-only selector; actual selection varies with Chrome version and screen density. If the launcher changes to the wordmark or cold startup does not improve, revert this PR and verify the restored manifest before retesting.
