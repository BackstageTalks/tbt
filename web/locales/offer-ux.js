/* Short copy used by the offer's toolbar and empty-state interactions. */
(() => {
  const copy = {
    sk: {
      tabsMore:'Ďalšie kategórie', tabsStart:'Späť na prvé kategórie',
      filterEmpty:'Filter skryl všetky tipy.', filterReset:'Zrušiť filter',
      noValue:'Dnes bez VALUE tipu.', noPicks:'V tejto kategórii dnes nie sú vydané tipy.',
      unavailable:'Ponuka v tejto kategórii teraz nie je dostupná.',
      noOpen:'V tejto kategórii teraz nie sú otvorené predikcie.', history:'Zobraziť históriu',
      preparing:'Pripravuje sa', todayResultsEmpty:'Pre vybrané filtre dnes nie sú vyhodnotené tipy (06:00–06:00).',
    },
    cz: {
      tabsMore:'Další kategorie', tabsStart:'Zpět na první kategorie',
      filterEmpty:'Filtr skryl všechny tipy.', filterReset:'Zrušit filtr',
      noValue:'Dnes bez VALUE tipu.', noPicks:'V této kategorii dnes nejsou vydané tipy.',
      unavailable:'Nabídka v této kategorii teď není dostupná.',
      noOpen:'V této kategorii teď nejsou otevřené predikce.', history:'Zobrazit historii',
      preparing:'Připravuje se', todayResultsEmpty:'Pro vybrané filtry dnes nejsou vyhodnocené tipy (06:00–06:00).',
    },
    en: {
      tabsMore:'More categories', tabsStart:'Back to first categories',
      filterEmpty:'No picks match these filters.', filterReset:'Clear filters',
      noValue:'No VALUE pick today.', noPicks:'No picks have been published in this category today.',
      unavailable:'The offer in this category is currently unavailable.',
      noOpen:'There are no open predictions in this category.', history:'Show history',
      preparing:'Preparing', todayResultsEmpty:'No settled picks match these filters today (06:00–06:00).',
    },
    de: {
      tabsMore:'Weitere Kategorien', tabsStart:'Zurück zu den ersten Kategorien',
      filterEmpty:'Keine Tipps entsprechen den Filtern.', filterReset:'Filter zurücksetzen',
      noValue:'Heute kein VALUE-Tipp.', noPicks:'Heute wurden in dieser Kategorie keine Tipps veröffentlicht.',
      unavailable:'Das Angebot in dieser Kategorie ist derzeit nicht verfügbar.',
      noOpen:'In dieser Kategorie gibt es keine offenen Prognosen.', history:'Verlauf anzeigen',
      preparing:'Wird vorbereitet', todayResultsEmpty:'Für diese Filter gibt es heute keine ausgewerteten Tipps (06:00–06:00).',
    },
    pl: {
      tabsMore:'Więcej kategorii', tabsStart:'Wróć do pierwszych kategorii',
      filterEmpty:'Żaden typ nie pasuje do filtrów.', filterReset:'Wyczyść filtry',
      noValue:'Dziś brak typu VALUE.', noPicks:'Dziś nie opublikowano typów w tej kategorii.',
      unavailable:'Oferta w tej kategorii jest obecnie niedostępna.',
      noOpen:'W tej kategorii nie ma otwartych prognoz.', history:'Pokaż historię',
      preparing:'W przygotowaniu', todayResultsEmpty:'Dziś brak rozliczonych typów dla tych filtrów (06:00–06:00).',
    },
    hu: {
      tabsMore:'További kategóriák', tabsStart:'Vissza az első kategóriákhoz',
      filterEmpty:'Egyik tipp sem felel meg a szűrőknek.', filterReset:'Szűrők törlése',
      noValue:'Ma nincs VALUE tipp.', noPicks:'Ma nem jelent meg tipp ebben a kategóriában.',
      unavailable:'A kínálat ebben a kategóriában jelenleg nem érhető el.',
      noOpen:'Ebben a kategóriában nincs aktív előrejelzés.', history:'Előzmények megtekintése',
      preparing:'Előkészítés alatt', todayResultsEmpty:'Ma nincsenek kiértékelt tippek ezekhez a szűrőkhöz (06:00–06:00).',
    },
  };
  window.BlinqOfferUx = (lang, key, fallback) => (copy[lang] || copy.en)[key] || fallback;
})();
