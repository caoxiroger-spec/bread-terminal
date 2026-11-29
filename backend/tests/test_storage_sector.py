"""Offline regression for public prices, provenance, cache and lifecycle behavior."""
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from app.services import storage_sector as s

F=Path(__file__).parent/'fixtures/storage'

def source(ident):return next(x for x in s.sources() if x['id']==ident)

def test_cfm_actual_public_snapshot_daily():
    result=s.parse_cfm((F/'cfm.html').read_text(),source('cfm-nand'))
    row=next(p for p in result['prices'] if p['specification']=='512Gb TLC')
    assert row['price']==15 and row['previous']==17 and row['change_pct']==-11.76
    assert row['quoted_at']=='2026-11-24T18:00:00+08:00'
    assert row['currency']=='USD' and 'die' in row['unit']
    assert '前一个报价日' in row['comparison']

def test_weekly_baseline_not_daily():
    rows=s.parse_cfm((F/'cfm-ddr.html').read_text(),source('cfm-ddr'))['prices']
    assert len(rows)==8
    assert all('上一个报价周' in r['comparison'] for r in rows)
    assert '上周价' in rows[0]['raw_fields']

def test_contract_rows_keep_missing_baseline_and_kind():
    rows=s.parse_cfm((F/'cfm-ufs.html').read_text(),source('cfm-ufs'))['prices']
    contract=[r for r in rows if r['price_kind']=='合约']
    assert len(contract)==6
    assert all(r['previous'] is None and r['change_pct'] is None for r in contract)
    assert rows[0]['price_kind']=='现货'

def test_dramexchange_specification_source_time_and_raw_change():
    rows=s.parse_dram((F/'dram.html').read_text(),source('dramexchange'))['prices']
    row=next(r for r in rows if r['specification']=='DDR5 16Gb (2Gx8) 4800/5600')
    assert row['price']==60.833 and row['change_pct']==0.22
    assert row['quoted_at']=='2026-11-24T18:10:00+08:00'
    assert row['previous'] is None
    assert any(r['category']=='NAND晶圆' for r in rows)
    assert any(r['category']=='NAND成品芯片' for r in rows)

def test_missing_source_time_is_never_today():
    html=(F/'cfm.html').read_text().replace('2026-11-24 18:00','unknown')
    assert s.parse_cfm(html,source('cfm-nand'))['prices'][0]['quoted_at'] is None

def test_login_or_changed_schema_is_failure():
    with pytest.raises(ValueError):s.parse_cfm('<p>请登录</p>',source('cfm-nand'))

def test_failed_source_preserves_success_and_quote_time():
    data=s.parse_cfm((F/'cfm.html').read_text(),source('cfm-nand'))
    good=s.merge_source({},source('cfm-nand'),data)
    failed=s.merge_source(good,source('cfm-nand'),error='timeout')
    assert failed['data']==good['data'] and failed['last_success']==good['last_success']
    assert '历史缓存' in failed['status']

def test_unchanged_ignores_new_collection_time():
    data={'prices':[{'id':'x','price':1,'quoted_at':'old','collected_at':'yesterday'}]}
    row=s.merge_source({},source('cfm-nand'),data)
    data['prices'][0]['collected_at']='today'
    assert s.merge_source(row,source('cfm-nand'),data)['status']=='无变化'

def feed(title,body=''):
    return f'<rss><channel><item><title>{title}</title><link>https://news.skhynix.com/en/test/</link><pubDate>Wed, 28 Oct 2026 08:00:00 GMT</pubDate><description><![CDATA[{body}]]></description></item></channel></rss>'

def test_guidance_not_inferred_from_earnings_title():
    rows=s.parse_feed(feed('SK hynix Announces 3Q26 Financial Results','DRAM sales increased.'),source('hynix-ir'))['events']
    assert any(r['category']=='业绩发布' for r in rows)
    assert not any(r['category']=='管理层指引' for r in rows)
    assert all(r.get('value') is None for r in rows)

def test_explicit_guidance_is_separate_from_actual():
    rows=s.parse_feed(feed('SK hynix Announces 3Q26 Financial Results','<p>DRAM revenue increased.</p><p>We expect HBM demand to grow next year.</p>'),source('hynix-ir'))['events']
    guidance=next(r for r in rows if r['category']=='管理层指引')
    assert 'expect' in guidance['body'] and '前瞻' in guidance['evidence']

def test_guidance_estimate_not_earnings_actual():
    rows=s.parse_feed(feed('Samsung Earnings Guidance for Third Quarter 2026','DRAM demand; sales estimates'),source('samsung-results'))['events']
    assert any(r['category']=='管理层指引' for r in rows)
    assert not any(r['category']=='业绩发布' for r in rows)

def test_conference_invitation_is_not_actual_results():
    rows=s.parse_feed(feed('Q3 2026 Earnings Conference Call Invitation','DRAM'),source('hynix-ir'))['events']
    assert not any(r['category']=='业绩发布' for r in rows)

def test_news_cannot_become_official_guidance():
    rows=s.parse_feed(feed('DRAM earnings and guidance','We expect HBM to grow'),source('industry-rss'))['events']
    assert len(rows)==1 and rows[0]['category']=='产业事件'

def test_facts_keep_duration_units_and_no_quarter_inference():
    data={'cik':723125,'facts':{'us-gaap':{'NetIncomeLoss':{'units':{'USD':[{'start':'2026-01-01','end':'2026-09-30','val':123,'form':'10-Q','filed':'2026-10-28','accn':'000-1','fp':'Q3'}]}}}}}
    rows=s.parse_facts(json.dumps(data),source('sec-mu-facts'))['events']
    assert rows[0]['value']==123 and rows[0]['unit']=='USD'
    assert rows[0]['report_period']=='2026-01-01 — 2026-09-30'
    assert rows[0]['category']=='业绩数据'

def test_sec_8k_not_mislabeled_earnings():
    d={'cik':723125,'filings':{'recent':{'form':['8-K'],'filingDate':['2026-11-24'],'accessionNumber':['000-1'],'primaryDocument':['x.htm'],'reportDate':['2026-11-23']}}}
    row=s.parse_sec(json.dumps(d),source('sec-mu-filings'))['events'][0]
    assert row['category']=='监管公告' and row['report_period']=='2026-11-23'

def test_atomic_persistence_and_no_tmp_left(tmp_path,monkeypatch):
    path=tmp_path/'sector.json';monkeypatch.setattr(s,'CACHE_PATH',path)
    s.persist(s.initial());assert json.loads(path.read_text())['schema']==1
    assert not path.with_suffix('.tmp').exists()

def test_startup_idempotency_and_debounce(monkeypatch):
    monkeypatch.setattr(s,'_state',s.initial());monkeypatch.setattr(s,'_running',False)
    with patch.object(s.threading.Thread,'start') as start:
        assert s.request_refresh('startup')['accepted']
        assert not s.request_refresh('launcher')['accepted']
        assert start.call_count==1
        monkeypatch.setattr(s,'_running',False)
        assert not s.request_refresh('manual')['accepted']

def test_refresh_partial_failure_and_cache_fallback(tmp_path,monkeypatch):
    initial=s.initial();good=s.merge_source({},source('cfm-nand'),{'prices':[{'id':'old','price':1,'quoted_at':'2026-11-24T18:00:00+08:00'}]});initial['sources']['cfm-nand']=good
    monkeypatch.setattr(s,'_state',initial);monkeypatch.setattr(s,'CACHE_PATH',tmp_path/'sector.json')
    monkeypatch.setattr(s,'sources',lambda:[{'id':'cfm-nand','name':'CFM','url':'https://example.org'},{'id':'other','name':'Other','url':'https://example.com'}])
    def collect(src):
        if src['id']=='cfm-nand':raise ValueError('timeout')
        return {'events':[]}
    monkeypatch.setattr(s,'collect',collect);s.refresh_worker()
    assert s._state['sources']['cfm-nand']['data']==good['data']
    assert s._state['last_success'] and not s._running
    assert len(s._state['history'])==1

def test_universe_not_tied_to_workbooks_and_excludes_youcai():
    names=' '.join(n for _,_,n in s.UNIVERSE)
    assert len(s.UNIVERSE)>30 and '优彩' not in names
    assert '长江存储' in names and '江波龙' in names

def test_url_rejects_javascript():
    assert s.safe_url('javascript:alert(1)')==''

def test_corrupt_cache_recovers(tmp_path,monkeypatch):
    p=tmp_path/'bad.json';p.write_text('{bad');monkeypatch.setattr(s,'CACHE_PATH',p);monkeypatch.setattr(s,'_state',None)
    assert s.load()==s.initial()

def test_monthly_server_dram_contract_is_not_spot_or_daily():
    rows=s.parse_cfm((F/'cfm-rdimm.html').read_text(),source('cfm-rdimm'))['prices']
    row=next(r for r in rows if r['specification']=='DDR5 RDIMM 64GB')
    assert row['price']==1800 and row['previous']==1630 and row['change_pct']==10
    assert row['cadence']=='monthly' and row['price_kind']=='月度合约参考'
    assert '11月价格 对比 10月价格' in row['comparison']
    assert row['quoted_at']=='2026-11-10T11:00:00+08:00'

def test_leadership_and_brand_expected_language_are_not_guidance():
    for title in ['Samsung announces new leadership','Samsung best global brands']:
        rows=s.parse_feed(feed(title,'DRAM leader is expected to improve the brand outlook.'),source('samsung'))['events']
        assert not any(r['category']=='管理层指引' for r in rows)

def test_guidance_forward_period_not_earnings_release_period():
    rows=s.parse_feed(feed('Samsung Third Quarter 2026 Results','DRAM sales. <p>In Q4 2026, we expect memory demand to grow.</p>'),source('samsung-results'))['events']
    row=next(r for r in rows if r['category']=='管理层指引')
    assert row['report_period']=='Q4 2026'
    assert row['release_report_period']=='Third Quarter 2026'

def test_archive_retains_previous_events_without_overwriting_original_dates():
    old=s.merge_source({},source('cfm-nand'),{'events':[{'id':'a','category':'产业事件','published_at':'2026-11-01'}]})
    merged=s.merge_source(old,source('cfm-nand'),{'events':[{'id':'b','category':'产业事件','published_at':'2026-11-24'}]})
    assert {e['id'] for e in merged['data']['events']}=={'a','b'}
    assert merged['data']['events'][1]['published_at']=='2026-11-01'


def test_two_metrics_same_filing_keep_distinct_ids():
    data={'cik':723125,'facts':{'us-gaap':{
        'Revenues':{'units':{'USD':[{'start':'2026-07-01','end':'2026-09-30','val':10,'form':'10-Q','filed':'2026-10-28','accn':'000-1','fp':'Q3'}]}},
        'NetIncomeLoss':{'units':{'USD':[{'start':'2026-07-01','end':'2026-09-30','val':2,'form':'10-Q','filed':'2026-10-28','accn':'000-1','fp':'Q3'}]}},
    }}}
    rows=s.parse_facts(json.dumps(data),source('sec-mu-facts'))['events']
    assert len(rows)==2 and rows[0]['id']!=rows[1]['id']
    assert {r['metric'] for r in rows}=={'收入','净利润（GAAP）'}
