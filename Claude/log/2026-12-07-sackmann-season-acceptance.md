# Sackmann season acceptance (#2169)

- Baseline ATP 2025: 15,416 / 32,479 identity-unconfirmed; 562 / 12,477 major conflicts. Potential 204,817, no live write.
- Add a strictly two-way exact normalized name + DOB + country profile route, with canonical holds, competing history/profile evidence and handedness veto. Include explicit-tour profile rivals even if absent from relevant matches; profile-only IDs cannot be admitted. Existing history and pilot routes remain.
- Aggregate major conflicts by source family, field, direction, winner orientation, rule and same-field swap counterfactual; report identity failures per raw row and family. Counterfactuals never change orientation or stage eligibility.
- Independently enforce both strict seasonal gates in stage and publisher. No change to 3% threshold, NULL-only, source pin, App token, lock or predecessor proof.
- Test evidence: regression tests added; hosted CI and same-snapshot ATP 2025 dry-run not yet verified. No paid calls or production dispatch.
- Risk: profiles can be incomplete/ambiguous and yield may still fail; conflict cause remains unproven until aggregate dry-run. Rollback: do not merge; revert this code if needed, not canonical data.
