# Auto-merge: priame zlúčenie už zeleného PR (#2013)

- **Zmena:** keď GitHub odmietne zapnúť auto-merge, lebo je PR už zlúčiteľný (`is in clean/unstable status`), workflow PR zlúči priamo. Iná chyba = nič. Pred zlúčením znova načíta PR (jeden head SHA): draft/`hold`, stav, chránené cesty a povinnú kontrolu `checks` z `github-actions` na tom SHA. Zlúčenie posiela `sha`, takže pri posune headu ho GitHub odmietne.
- **Dôkaz:** #2005 uviazol s `gh: Pull request is in unstable status` (run 46687814598).
- **Riziko:** nízke, výnimky politiky sa neuvoľňujú. **Rollback:** revert tohto PR.
- **Test:** iba YAML/shell v workflowe, bez unit testu. Overí sa na prvom reálnom PR.
