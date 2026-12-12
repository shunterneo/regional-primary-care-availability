"""Prove curated-directory discovery is review-only and resilient to missing sites."""
from __future__ import annotations
import sys,json, pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'scripts'))
import directory_discovery as d
import registry_audit as a
source={'id':'cambridge','name':'Cambridge recruiting doctors','url':'https://www.doctors4cambridge.com/contact.htm','mode':'table'}
html='''<html><body><table><tr><td>Dr. Amara Test</td><td>New Family Medical Centre</td><td>100 Main Street, Cambridge</td></tr></table></body></html>'''
rows=d.parse_candidates(html,source)
assert d.parse_candidates('<table><tr><td>Walk In Clinic</td><td>Address</td><td>Telephone</td></tr></table>',source)==[]
assert len(rows)==1 and rows[0]['title']=='Dr. Amara Test',rows
healthline={'id':'healthline_oxford','name':'Oxford/ Norfolk family medical centres','url':'https://www.southwesthealthline.ca/listServices.aspx?id=10075&region=Oxford','mode':'healthline'}
healthline_html='''<table><tr><td><a href="displayservice.aspx?id=1234">Tillsonburg Family Physicians</a></td><td>594 Broadway, Tillsonburg, ON</td></tr><tr><td><a href="https://other.example/redirect">Untrusted entry</a></td></tr></table>'''
healthline_rows=d.parse_candidates(healthline_html,healthline)
assert len(healthline_rows)==1 and healthline_rows[0]['title']=='Tillsonburg Family Physicians',healthline_rows
assert healthline_rows[0]['link']=='https://www.southwesthealthline.ca/displayservice.aspx?id=1234'
page_source={'id':'woodstock_news','name':'Woodstock news','url':'https://www.cityofwoodstock.ca/news/','mode':'news'}
news='''<a href="/news/posts/new-family-physician-opens/">New family physician opens clinic in Woodstock</a><a href="/news/posts/pool-closed/">Pool closure announced</a>'''
assert len(d.parse_candidates(news,page_source))==1
brant={'id':'brant_hospital','name':'Brant BCHS','url':'https://www.bchsys.org/patients-and-visitors/finding-a-doctor/','mode':'people'}
brant_html='<p>Dr. Clara Obanor</p><p>Bonavista Medical Center</p><p>Health811</p>'
assert len(d.parse_candidates(brant_html,brant))==2
state={'sources':{}};queue={'items':[]};clinics=[{'id':'c1','name':'Existing Clinic','providers':'Dr. Existing','community':'Cambridge'}]
sources=[source]
res=d.process(sources,{'cambridge':html},state,queue,clinics,'2026-11-11')
assert res['baselines']==1 and res['new_directory_leads']==1,res
assert queue['items'][0]['intake_status']=='unconfirmed'
assert queue['items'][0]['review_status']=='pending'
assert queue['items'][0]['radius_checked'] is False
res=d.process(sources,{'cambridge':html},state,queue,clinics,'2026-11-12')
assert res['new_directory_leads']==0 and len(queue['items'])==1
changed_text=html.replace('New Family Medical Centre','New Family Medical Centre now has waitlist')
res=d.process(sources,{'cambridge':changed_text},state,queue,clinics,'2026-11-12')
assert res['new_directory_leads']==1 and len(queue['items'])==2
res=d.process(sources,{'cambridge':None},state,queue,clinics,'2026-11-13')
assert res['failed']==1 and len(queue['items'])==2
# A changed directory doesn't imply closed intake.
changed='<html><body><table><tr><td>Dr. Other Test</td><td>Family Medical Centre</td></tr></table></body></html>'
res=d.process(sources,{'cambridge':changed},state,queue,clinics,'2026-11-14')
assert res['new_directory_leads']==1 and res['listing_removals_to_review']==1
assert all(x['intake_status']=='unconfirmed' for x in queue['items'])
assert all('clinic' not in x.get('new_status','') for x in queue['items'])
# Professional register audit is manual only, and deduplicated within a week.
s={'last_week':None};q={'items':[]}
assert a.prepare(s,q,'2026-11-16')==1
assert a.prepare(s,q,'2026-11-16')==0
assert a.prepare(s,q,'2026-11-17')==0
assert q['items'][0]['intake_status']=='not provided by registries'
print('PASS: directory discovery queues only review items; no auto acceptance/closures; audits are manual and bounded')

# A verified same-organization replacement for a broken page URL must not
# generate phantom clinic additions/removals or intake claims on migration.
old_huron = {'id':'huron_perth_oht','name':'Huron Perth OHT','url':'https://hpaoht.ca/get-primary-care/','mode':'page'}
new_huron = dict(old_huron,url='https://hpaoht.ca/resources/register-for-a-family-doctor-or-nurse-practitioner/')
state_h={'sources':{}}; queue_h={'items':[]}
old_html='<html><body><h1>Register for primary care</h1><p>Register to be matched with a family doctor or nurse practitioner when capacity becomes available.</p></body></html>'
new_html='<html><body><h1>Register for a Family Doctor or Nurse Practitioner</h1><p>Health811 can register people to be matched when a provider has capacity. Unattached care is separate from attachment.</p></body></html>'
d.process([old_huron],{'huron_perth_oht':old_html},state_h,queue_h,[],'2026-12-05')
assert d.process([old_huron],{'huron_perth_oht':None},state_h,queue_h,[],'2026-12-06')['failed']==1
assert state_h['sources']['huron_perth_oht']['last_success']=='2026-12-05'
result_h=d.process([new_huron],{'huron_perth_oht':new_html},state_h,queue_h,[],'2026-12-07')
assert result_h['success']==1 and result_h['version_baselines']==1 and result_h['new_directory_leads']==0 and result_h['listing_removals_to_review']==0,result_h
assert queue_h['items']==[] and state_h['sources']['huron_perth_oht']['last_success']=='2026-12-07'
print('PASS: same-organization replacement endpoint migrates discovery baseline without false intake or removal notices')

# An ordered-to-unordered markup switch must not strip contact details.
people={'id':'london_association','name':'LDAM','url':'https://www.ldam.ca/find-a-doctor','mode':'people'}
ordered='<ol><li><strong>Dr. Amara Test</strong>. 100 Main Street. Call 519-555-0100 to register.</li></ol>'
unordered=ordered.replace('<ol>','<ul>').replace('</ol>','</ul>')
assert d.parse_candidates(ordered,people)==d.parse_candidates(unordered,people)
assert '519-555-0100' in d.parse_candidates(unordered,people)[0]['excerpt']
changed=unordered.replace('519-555-0100','519-555-0101')
assert d.fingerprint(d.parse_candidates(changed,people))!=d.fingerprint(d.parse_candidates(unordered,people))
print('PASS: provider list markup switch preserves contact details and material changes')

# General LDAM advice is not a clinic; removing the parser artifact must not
# create a false clinic removal, and genuine provider changes still alert.
advice='<ul><li>Register with Health Care Connect. Those without a family doctor can register.</li><li>If you have a family member with a family physician, ask that physician.</li><li><strong>Dr. Amara Test</strong> Call 519-555-0100 to register.</li></ul>'
filtered=d.parse_candidates(advice,people)
assert len(filtered)==1 and filtered[0]['title']=='Dr. Amara Test',filtered
legacy=d.candidate('Register with Health Care Connect','Register with Health Care Connect. Those without a family doctor can register.',people['url'],dict(people,id='other'),'directory')
assert legacy is not None
st={'sources':{}}; qu={'items':[]}
d.process([people],{'london_association':advice},st,qu,[],'2026-12-11')
st['sources']['london_association']['entries'][legacy['key']]=legacy
result=d.process([people],{'london_association':advice.replace('519-555-0100','519-555-0101')},st,qu,[],'2026-12-12')
assert result['listing_removals_to_review']==0 and result['new_directory_leads']==1,result
print('PASS: known generic LDAM advice does not generate clinic additions or removals')
