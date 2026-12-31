# 2026-12-31: font size of the Telegram panel texts in Admin

**Why:** owner request, with a screenshot of Admin, Telegram groups.
**Change:** the label, title and description of the panel each have a size select: default or 12 to 32 px. Phones show at most 24 px. Only listed values reach the page. The rules are in `blinq-unified-skin.css`, because `telegram-admin.css` is removed from the member page by `split_admin.py`. The checkbox stands beside its label.
**Storage:** `eyebrow_size`, `title_size` and `description_size` in the existing `telegram_groups` configuration. Without them the sizes are as before.
**Tests:** tests/test_telegram_text_size.py and a local browser check of the staged build, Admin and home, at 1440 and 390 px.
**Unchanged:** groups, links, access levels, other Admin areas. **Rollback:** revert this PR.
