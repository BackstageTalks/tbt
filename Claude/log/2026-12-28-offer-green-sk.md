# 2026-12-28: green offer rules and one Slovak term for predictions

**Change (#2267, #2259):** Admin → Ponuka has the approved green glass and one checkbox style. Slovak texts say predikcia instead of tip or pick in the offer rules, the match detail, the results sample and the Admin menu. Rounds and surfaces are in Slovak. The history button in empty Results no longer touches the text. The healthy footer dot is announced as "Údaje sú aktuálne" instead of ONLINE.
**Evidence:** full test suite and new wording tests. Screenshots at 360, 390 and 1280 px without sideways overflow. A physical phone was not checked.
**Risk:** texts and scoped CSS only. API values, rules and data are unchanged. **Rollback:** revert.
