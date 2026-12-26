from pathlib import Path
import ast
import subprocess
from tbt.services.dashboard_kpis import admin_dashboard_kpi_config as meta

ROOT=Path(__file__).resolve().parents[1]

def test_exact_saved_config_metadata():
    base=meta(None); assert len(base['cards'])==4 and base['fourth_card_enabled'] is True and base['shared_home_kpis'] is False
    assert base['captions']==[False,False,False,True] and base['excluded_sections']==[]
    d={'dashboard':{'kpi_cards':[{'metric':'results_success','period':'7'},{'metric':'auto_success','period':'auto'},{'metric':'avg_odds','period':'today'}],'fourth_card_enabled':False,'shared_home_kpis':True,'show_roi_period':False,'kpi_period_visibility':[True,False,True,False],'daily_hub':{'tabs':{'daily':{'enabled':False},'ace':{'exclude_from_stats':True},'ace_winner':{'enabled':False},'see_all':{'enabled':False}}}}}
    m=meta(d); assert m['cards'][0]=={'metric':'results_success','period':'7'} and m['cards'][3]=={'metric':'results_roi','period':'30'} and not m['fourth_card_enabled'] and m['shared_home_kpis']
    assert m['captions']==[True,False,True,False] and m['excluded_sections']==['ace','ace_winner','top_daily']
    d['dashboard']['kpi_period_visibility']=[True,0,False,True]; assert meta(d)['captions']==[False,False,False,False]
    d['dashboard']['kpi_cards'][0]['period']='junk'; assert meta(d)['cards'][0]=={'metric':'today_picks','period':'today'}
    d={'dashboard':{'kpi_cards':[{'metric':'results_roi','period':'7'},{'metric':'auto_roi','period':'auto'},{'metric':'avg_odds','period':'today'}],'fourth_card_enabled':0,'shared_home_kpis':1,'show_roi_period':True}}
    m=meta(d); assert m['fourth_card_enabled'] is True and m['shared_home_kpis'] is False
    assert m['captions']==[True,True,False,True]

def test_metadata_admin_only_and_same_runtime():
    source=(ROOT/'api/function_app.py').read_text()
    begin=source.index('        # Admin editor must compare the config used for this exact scalar snapshot.')
    end=source.index('        trace_stage("results_kpis")',begin)
    node=ast.parse('if True:\n'+source[begin:end]).body[0].body[0]
    assert isinstance(node,ast.If) and ast.unparse(node.test)=='not results_only and is_admin(user, settings)'
    assert ast.unparse(node.body[0])=="data['dashboard_kpi_config'] = admin_dashboard_kpi_config(runtime_ui)"
    assert source.index('data.pop("dashboard_kpi_config", None)')<source.index('if results_only:\n                return scrub_clv_internal_fields(data)',source.index('data.pop("dashboard_kpi_config", None)'))<begin

def test_real_admin_preview_publication_matches():
    js=r'''const source=require('fs').readFileSync('web/app.js','utf8');
    const assert=(condition,label)=>{if(!condition)throw Error(label)};
    function block(start,end){const a=source.indexOf(start),b=source.indexOf(end,a);if(a<0||b<0)throw Error('missing source marker '+start);return source.slice(a,b);}
    const code=block("  const dashboardKpiDefaults=","  function renderDashboardKpis(")+block("  const STATS_MARKET_TABS=","  function resultPublicationStatsSection(")+block("  function adminPublishedKpiCard(","  function adminResultsRoiAudit(");
    const state={ui:{dashboard:{}},feed:{},previewPlan:null};
    let role=true,localCalls=0,local={value:.759,sample:10},best={value:.81,period:'14',source:'model_success',sample:20};
    const H=Function("state","isAdminAccount","adminKpiWindowMetric","adminKpiBestOfBoth","adminKpiAutoBest","dashboardAutoSources","dailyHubRows","dailyHubEntitlement","dashboardDailyRows","pct",code+"\nreturn {preview:adminDashboardKpiPreview,settings:dashboardKpiSettings,captions:dashboardKpiCaptionSettings,excluded:statsExcludedSections};")(state,()=>role,()=>{localCalls++;return local},()=>{localCalls++;return best},()=>{localCalls++;return best},{auto_success:['model_success','results_success'],auto_roi:['winner_roi','results_roi'],auto_avg_odds:['winner_avg_odds','results_avg_odds'],auto_yield_units:['winner_yield_units','results_yield_units']},()=>[],()=>null,()=>[{odds:1.75},{odds:2.05}],v=>(v*100).toFixed(1)+'%');
    function reset(metric='results_success',period='7',published=.758){
      role=true;state.previewPlan=null;localCalls=0;local={value:.759,sample:10};best={value:.81,period:'14',source:'model_success',sample:20};
      state.ui={dashboard:{kpi_cards:[{metric,period},{metric:'model_success',period:'auto'},{metric:'avg_odds',period:'today'},{metric:'results_roi',period:'30'}],shared_home_kpis:true}};
      state.feed={entitlements:{daily_pick_count:12},generated_at:'2026-12-25T12:00:00Z',dashboard_kpi_cards:[{metric,period,value:published}],dashboard_model_success:{accuracy:.73}};
      state.feed.dashboard_kpi_config={cards:H.settings(),fourth_card_enabled:true,shared_home_kpis:true,captions:H.captions(),excluded_sections:[...H.excluded()].sort()};
    }
    let n=0;
    function expect(text,label,expectedLocal=null,idx=0){const r=H.preview(H.settings()[idx],idx);assert(r.text===text,label+': '+JSON.stringify(r));if(expectedLocal!==null)assert(localCalls===expectedLocal,label+' local calls '+localCalls);n++;return r;}
    reset();expect('75.8%','observed mismatch regression',0);
    reset('results_success','7',null);expect('—','published null',0);
    reset('results_success','7',0);expect('0.0%','published zero',0);
    reset('results_roi','30',-.125);expect('-12.5%','published negative ROI',0);
    reset('results_yield_units','30',1.25);expect('+1.25u','published units',0);
    reset('results_avg_odds','7',1.72);expect('1.72','published odds',0);
    reset('auto_success','auto',.758);Object.assign(state.feed.dashboard_kpi_cards[0],{selected_period:'7',selected_source:'results_success',sample:12});
    const auto=expect('75.8%','AUTO scalar',0);assert(auto.meta==='Vybrané: výsledky · 7 dní · vzorka 12','resolved AUTO metadata');n++;
    reset('auto_roi','auto',null);expect('—','AUTO null no stale recompute',0);
    reset();state.ui.dashboard.kpi_cards[0].period='14';expect('75.9%','unsaved period',1);
    reset();state.ui.dashboard.kpi_cards[0].metric='results_top_success';expect('75.9%','unsaved metric',1);
    reset();state.ui.dashboard.kpi_cards[1].period='7';expect('75.9%','another slot draft',1);
    reset();state.ui.dashboard.shared_home_kpis=false;expect('75.9%','unsaved shared mode',1);
    reset();state.ui.dashboard.fourth_card_enabled=false;expect('75.9%','unsaved visibility',1);
    reset();state.ui.dashboard.kpi_period_visibility=[true,false,false,true];expect('75.9%','unsaved caption',1);
    reset();state.ui.dashboard.daily_hub={tabs:{ace:{exclude_from_stats:true}}};expect('75.9%','unsaved exclusion',1);
    reset();state.ui.dashboard.daily_hub={tabs:{ace_winner:{enabled:false}}};expect('75.9%','unsaved ace_winner visibility',1);
    reset();state.ui.dashboard.daily_hub={tabs:{ace:{exclude_from_stats:false,enabled:true}}};expect('75.8%','equivalent default flags',0);
    reset();state.feed.dashboard_kpi_config.excluded_sections=['top_daily','ace'];state.ui.dashboard.daily_hub={tabs:{daily:{enabled:false},ace:{exclude_from_stats:true}}};expect('75.9%','noncanonical metadata fail closed',1);
    reset();state.feed.dashboard_kpi_config.excluded_sections=['ace','top_daily'];state.ui.dashboard.daily_hub={tabs:{daily:{enabled:false},ace:{exclude_from_stats:true}}};expect('75.8%','matching exclusions',0);
    reset();state.ui.dashboard.shared_home_kpis=false;local.value=null;expect('—','local null cannot borrow published',1);
    reset('auto_success','auto',.758);state.ui.dashboard.shared_home_kpis=false;best={value:null,period:null,sample:0};expect('—','unsaved AUTO no stale fallback',1);
    reset();role=false;expect('75.9%','non-admin cannot trust metadata',1);
    reset();state.previewPlan='rookie';expect('75.9%','member preview ignores Admin scalar',1);
    reset();delete state.feed.dashboard_kpi_config;expect('75.9%','legacy feed local path',1);
    reset();state.feed.dashboard_kpi_config.cards=[];expect('75.9%','malformed metadata',1);
    reset();state.feed.dashboard_kpi_cards=[];expect('—','matching saved config missing scalar',0);
    reset();state.feed.dashboard_kpi_cards[0].period='14';expect('—','matching config mismatched scalar',0);
    reset('today_picks','today',999);expect('12','TODAY authorized count',0);
    reset('avg_odds','today',999);expect('1.90','TODAY authorized odds',0);
    reset();state.ui.dashboard.fourth_card_enabled=false;state.feed.dashboard_kpi_config.fourth_card_enabled=false;expect('75.9%','hidden fourth stays local',1,3);
    assert(n===31,'count');console.log(n);
    '''
    result=subprocess.run(['node','-e',js],cwd=ROOT,capture_output=True,text=True,check=True)
    assert result.stdout.strip()=='31'
