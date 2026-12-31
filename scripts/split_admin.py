"""Extract admin UI in the staging tree, before whitespace optimization."""
import hashlib
import re
from pathlib import Path


def split_admin(web: Path):
    app = web / "app.js"
    index = web / "index.html"
    source = app.read_text(encoding="utf-8")
    html = index.read_text(encoding="utf-8")
    if "admin-csv-export.js?" not in html:
        return
    start = source.index("  function adminLevelChips(")
    end = source.index("  function planAvatarHtml(", start)
    admin = source[start:end]
    shared = ""
    for first, last in [("  function adminTelegramIcon(", "  function adminTgEligible("),
                        ("  const TELEGRAM_SENDING_FIELDS=", "  function tgBotConfig(")]:
        part = admin[admin.index(first):admin.index(last)]
        shared += part
        admin = admin.replace(part, "")
    public = source[:start] + shared + source[end:]
    # Pass immutable app bindings explicitly. The session generation must stay live.
    names = ",".join("""
        $ PANEL_END_ICON PANEL_NODES PANEL_PERSONAL_IDS applyPanel panelNoAccess panelTeaser panelLabel panelRule DAILY_HUB_TABS MONTHLY_LEVELS MONTHLY_SECTIONS RESULT_CATEGORY_BY_TAB STATS_MARKET_TABS
        TELEGRAM_SENDING_FIELDS TELEGRAM_SIZE_FIELDS TELEGRAM_TEXT_SIZES telegramTextSize VERIFIED_RUNTIME_UI_KEY accessContexts adminTierLabel
        aceWithoutMarketOdds csvArchiveState retryCsvArchive aceDfLegacyResultDisplayOdds aceDfResultKpiOdds adminTelegramIcon applyV6514AdminCleanup
        approvedLocalAceResultOdds bannerColorOptions bannerCreativeClasses bannerCreativeStyle
        bannerLineHtml bannerSocialLabel bracketAnalysisAccessConfig bracketFinancialsAccessConfig bracketPageAllowed bracketPageConfig
        bratislavaBettingDayKey clone comparatorAccessConfig dailyHubConfig dailyHubEntitlement
        dailyHubRows dailyHubTabLabel dashboardDailyRows dashboardKpiAllowed
        dashboardKpiCaptionSettings dashboardKpiDefaults dashboardKpiPeriodChoices
        dashboardKpiSettings dateOnlyAddDays draftKey elements escapeHtml filtered filteredResults
        fmtDate fmtTime formatProjectMoney getJSON heroSocialLinksHtml insightAudienceText
        insightTypeLabel isAdminAccount isProjectionPublication liveHistoryAccessRule
        liveRadarSet2Stats loadFeed loadInsights localResultMetrics matchDetailAccessConfig
        matchDetailSectionMinimum membershipAtLeast membershipHierarchy membershipLevelsFrom memberTiers
        mergeConfig modelPickName monthlyPerformanceState monthlyReportPeriod monthlyValidDate
        moveDailyHubTab notificationAudienceConfig number orderedDailyHubTabs pct planAvatarHtml
        planDefaultExpiry planDurationDays planEyebrowHtml planIsUnlimited planTermLabel
        populateFilters projectEntryLabel projectGroupColor projectLockLabel
        projectionIndicativeOdds projectionPickText projectionResultProjectionText
        projectionResultSelectionText publicPlanLabel publicResultPublications publicationOutcome
        renderAllUiContent renderDashboardKpis renderHeroBanner renderInsightBell
        renderInsightDrawer renderMonthlyPerformance renderTelegramGroupsPanel restoreAdminDraft
        resultCategoryLabel resultPickIdentity resultsAccessAllowed resultVisibleOdds resultVisibleUnits
        safeExternalUrl safeLink safePhotoUrl setRoute startLevelPreview settledPublishedEntries showStatus state statsExcludedSections
        TT_KPI_DAYS TT_KPI_METRICS TT_READY loadTT ttCard ttCardLabel ttCardName ttCards
        ttKpiCards ttKpiFourth ttKpiValue ttPageOpen ttPlans
        HB_KPI_METRICS hbCard hbCardLabel hbCardName hbCards hbHub hbKpiCards hbKpiFourth hbKpiValue hbPageOpen loadHB refreshSport
        upgradePlanFeatureList upgradePlanLabel verifiedTelegramSending
    """.split())
    admin = re.sub(r"\bfeedGeneration\b", "getGeneration()", admin)
    route = next(line for line in public.splitlines() if "host.innerHTML=renderAdminRoute();wireAdmin();" in line)
    module = ("export function createAdmin({" + names + "},getGeneration){\n" + admin +
              "\nreturn {pollAdminModelFactory,rerenderAdmin,render(host){\n" + route + "};\n}\n")
    version = hashlib.sha256((module + (web / "admin-csv-export.js").read_text(encoding="utf-8") +
                              (web / "telegram-admin.css").read_text(encoding="utf-8")).encode()).hexdigest()[:16]
    loader = """
  let adminUI, adminFlight;
  function rerenderAdmin(){if(isAdminAccount())adminUI?.rerenderAdmin();}
  function openAdmin(host){
    if(!isAdminAccount() || state.route!=='admin')return;
    if(adminUI){adminUI.render(host);return;}
    host.textContent='Načítavam administráciu…';
    if(adminFlight)return;
    const style=document.createElement('link');
    style.rel='stylesheet';
    style.href='/telegram-admin.css?v=VERSION';
    const css=new Promise((resolve,reject)=>{style.onload=resolve;style.onerror=reject;});
    document.head.append(style);
    adminFlight=Promise.all([import('/admin-panel.js?v=VERSION'),import('/admin-csv-export.js?v=VERSION'),css])
      .then(([panel])=>{
        // A page opened before a deployment would pair its old app.js with the new panel: load the new page once.
        if(panel.adminVersion!=='VERSION'){
          let tried='';try{tried=sessionStorage.getItem('blinq.admin.reload')||'';sessionStorage.setItem('blinq.admin.reload','VERSION');}catch{tried='VERSION';}
          if(tried!=='VERSION'){location.reload();return;}
          throw new Error('Admin version mismatch');
        }
        adminUI=panel.createAdmin({BINDINGS},()=>feedGeneration);
        if(isAdminAccount() && state.route==='admin')adminUI.render($('routePanel'));
      }).catch(error=>{
        style.remove();
        adminUI=null;
        console.error('Admin UI',error);
        if(isAdminAccount() && state.route==='admin'){
          const retry=document.createElement('button');
          retry.textContent='Skúsiť znova načítať administráciu';
          retry.onclick=()=>openAdmin(host);
          host.replaceChildren(retry);
        }
      }).finally(()=>{adminFlight=null;});
  }
""".replace("VERSION", version).replace("BINDINGS", names)
    public = public.replace(route, "      openAdmin(host);return;}").replace(
        "pollAdminModelFactory().catch", "adminUI?.pollAdminModelFactory().catch")
    public = public.replace("  function renderRoute(route){", loader + "  function renderRoute(route){")
    for asset in ("admin-csv-export.js", "telegram-admin.css"):
        html, count = re.subn(r'^\s*<(?:script|link) [^>]+"/' + re.escape(asset) +
                              r'\?[^>]+>(?:</script>)?', '', html, flags=re.M)
        if count != 1:
            raise ValueError(asset)
    # Outside the hash on purpose: the constant carries it.
    module += f"export const adminVersion='{version}';\n"
    (web / "admin-panel.js").write_text(module, encoding="utf-8")
    app.write_text(public, encoding="utf-8")
    index.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    split_admin(Path("web"))
