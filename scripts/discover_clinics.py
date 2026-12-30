#!/usr/bin/env python3
"""Bounded, no-key RSS discovery of PUBLIC leads for new practices/intake notices.

Never enrolls patients, labels offices accepting, or alters the published clinic data.
Google News RSS is an unofficial discovery feed, not an exhaustive physician register.
"""
from __future__ import annotations
import datetime as dt, hashlib, json, pathlib, re, sys
from urllib.parse import urlencode, urlparse
import requests
from bs4 import BeautifulSoup
from xml.etree import ElementTree as ET
from common import ROOT

DATA=ROOT/'data'; CONF=DATA/'search_queries.json'; QUEUE=DATA/'discovery_queue.json'; STATE=DATA/'discovery_state.json'
USER_AGENT='RegionalPrimaryCareDiscovery/2.0 (public news only; no patient data)'
HEALTH=re.compile(r'\b(?:family\s+(?:doctor|physician|medicine|practice)|primary\s+care|nurse\s+practitioner|medical\s+(?:clinic|centre|center)|health\s+centre|patient\s+attachment|new\s+patients?)\b',re.I)
ACTION=re.compile(r'\b(?:accept(?:ing)?|new|open(?:ing|ed)?|intake|enrol|register|attach|roster|wait\s?list|recruit|launch|expand|clos(?:e|ed|ing|ure)|retir(?:e|ed|ement|ing)|relocat(?:e|ed|ion)|merg(?:e|ed|er)|new\s+(?:office|location|physician|doctor))\b',re.I)

# Geography is a DISCOVERY filter, not evidence that a physical office is within
# the strict 75-km radius. Every resulting lead still needs its exact clinic address.
REGIONAL_PLACE=re.compile(r'\b(?:Tillsonburg|Oxford County|Woodstock|Ingersoll|Norwich|Courtland|Otterville|Tavistock|Aylmer|St\.?\s*Thomas|Elgin County|Delhi|Simcoe|Waterford|Port Rowan|Port Burwell|Vienna|Norfolk County|Brantford|Brant County|Paris|Burford|Cambridge|Kitchener|Waterloo|Stratford|Strathroy|Middlesex|London[, ]+Ontario|London[, ]+ON\b|Southwestern Ontario|Southwest Ontario|New Hamburg|Ayr|Breslau|Ilderton|Mount Brydges|Ailsa Craig)\b',re.I)
# High precision explicit exclusions. Never make a real-world radius decision from
# a town name; an inside-area title still needs its precise clinic location checked.
OUTSIDE_PLACE=re.compile(r'\b(?:Islington Council|London[, ]+England|London[, ]+UK|United Kingdom|Waupaca|Wisconsin|Michigan|Fort Erie|Chatham-Kent|Chatham Daily News|Ramara|Toronto|Mississauga|Ottawa|Alberta|British Columbia|Nova Scotia|New Brunswick|Saskatchewan|Manitoba)\b',re.I)
ONTARIO_CONTEXT=re.compile(r'\b(?:Ontario|Ont\.?|ON\b|Canada|Canadian)\b',re.I)

def relevant_headline(title):
    """Triage public news; do not confuse query match with geographic evidence."""
    if not (HEALTH.search(title) and ACTION.search(title)):return False
    if OUTSIDE_PLACE.search(title):return False
    return bool(REGIONAL_PLACE.search(title))

def build_feed(query):
    return 'https://news.google.com/rss/search?'+urlencode({'q':query+' when:7d','hl':'en-CA','gl':'CA','ceid':'CA:en'})

def parse_rss(xml_bytes):
    # Strict size cap from fetcher prevents oversized XML or memory exhaustion.
    root=ET.fromstring(xml_bytes)
    out=[]
    for item in root.findall('.//channel/item')[:50]:
        val=lambda name: (item.findtext(name) or '').strip()
        title=BeautifulSoup(val('title'),'html.parser').get_text(' ',strip=True)[:240]
        url=val('link')[:1400]
        pub=val('pubDate')[:100]
        if not title or not url.startswith('https://'):continue
        if urlparse(url).netloc not in ('news.google.com','www.google.com'):continue
        out.append({'title':title,'url':url,'published':pub})
    return out

def fetch_feed(url):
    r=requests.get(url,headers={'User-Agent':USER_AGENT,'Accept':'application/rss+xml,application/xml'},timeout=(7,18),allow_redirects=True)
    r.raise_for_status()
    if len(r.content)>700_000:raise ValueError('RSS feed exceeds 700 KB cap')
    return parse_rss(r.content)

def run():
    conf=json.loads(CONF.read_text());state=json.loads(STATE.read_text());queue=json.loads(QUEUE.read_text())
    now=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    queries=conf['queries'];take=min(conf.get('queries_per_run',12),len(queries))
    start=int(state.get('next_query_index',0))%len(queries)
    # Retry a small number of failed queries on the next scan, not immediately
    # against a throttling feed. Preserve the configured request budget and
    # reserve at least one slot for rotation through fresh queries.
    retries=[]
    for error in state.get('last_summary',{}).get('errors',[]):
        q=error.get('query')
        if q in queries and q not in retries and len(retries)<min(2,max(0,take-1)):
            retries.append(q)
    chosen=list(retries)
    advanced=0
    while len(chosen)<take and advanced<len(queries):
        q=queries[(start+advanced)%len(queries)]
        advanced+=1
        if q not in chosen:
            chosen.append(q)
    errors=[];found=0;queued=0;duplicates=0;geography_filtered=0
    existing_ids={x['id'] for x in queue['items']}
    for query in chosen:
        try: items=fetch_feed(build_feed(query))
        except (requests.RequestException, ValueError, ET.ParseError) as exc:
            errors.append({'query':query,'error':str(exc)[:140]});continue
        for row in items:
            found+=1
            if not relevant_headline(row['title']):
                geography_filtered+=1;continue
            key=hashlib.sha256((row['url']+'|'+row['title']).encode()).hexdigest()[:16]
            if key in state['seen'] or key in existing_ids:
                duplicates+=1;continue
            state['seen'][key]=now
            queue['items'].append({
              'id':key,'detected_at':now,'title':row['title'],'news_link':row['url'],
              'published':row['published'],'matched_query':query,
              'source_type':'news_search_feed','proposed_action':'investigate clinic or intake',
              'within_75km':'not verified','current_intake':'not verified','geography':'headline appears regional; clinic-specific address and straight-line distance NOT verified',
              'review_status':'pending',
              'note':'Lead only. Identify original source, exact office address, radius, current clinic-specific intake and eligibility.'})
            queued+=1
    # Limit history growth without forgetting recently detected duplicates.
    cutoff=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(days=180)).isoformat(timespec='seconds')
    state['seen']={k:v for k,v in state['seen'].items() if v>=cutoff}
    state['next_query_index']=(start+advanced)%len(queries)
    state['last_run_started_at']=now
    state['last_run']=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    state['last_summary']={'queries_attempted':len(chosen),'retried_prior_failures':len(retries),'queries_failed':len(errors),'feed_items_seen':found,'new_leads_queued':queued,'duplicates_skipped':duplicates,'headlines_filtered':geography_filtered,'errors':errors}
    STATE.write_text(json.dumps(state,indent=2,ensure_ascii=False)+'\n')
    QUEUE.write_text(json.dumps(queue,indent=2,ensure_ascii=False)+'\n')
    print('Discovery:',state['last_summary'])
    return 0
if __name__=='__main__':sys.exit(run())
