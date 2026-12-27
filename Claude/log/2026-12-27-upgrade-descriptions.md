# Upgrade: short and long plan descriptions are both shown

- Findings: N2 and P2-18 of the re-audit #2722.
- Change: when Admin sets a short and a different long description, the plan card shows both, complete. The same text is shown only once. Prices, links, buttons and access rules are unchanged.
- Tests: `tests/browser_upgrade_descriptions.py`: short, long, both, equal and empty, in the general and the locked view, all four offered plans, 360, 390, 768, 1280 and 1440 px.
- Not checked: real payment page, physical phone.
- Risk: low; text only, cards can be taller. Rollback: revert this commit.
