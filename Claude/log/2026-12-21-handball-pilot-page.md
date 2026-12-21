# Handball pilot page shell

- Add a standalone Slovak handball landing page at /hadzana/ with TOP and Góly O/U sections. Both explicitly show that there are no published predictions.
- Isolated static entrypoint, no API requests, models, public feed, data inputs, provider odds, tennis navigation changes, or PWA changes. No fixtures or implied availability.
- Pre-patch local HTTP smoke returned 200 at /hadzana/ with both headings, both empty messages, valid in-page links, return link, no script and noindex. Browser, Azure and data models are not verified.
- Keep as a draft until separate data/model validation and UI review. Rollback: revert this additive commit.
