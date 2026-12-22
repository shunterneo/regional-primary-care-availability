"""Offline fetch recovery tests: no access bypass or unsupported intake publication."""
import sys,pathlib,requests,io
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'scripts'))
import check_sources as c
class Resp:
 def __init__(self,code=200):
  self.status_code=code;self.headers={'Content-Type':'text/html'};self.text='<html><p>Clinic registration information here.</p></html>';self.content=self.text.encode()
 def raise_for_status(self):
  if self.status_code>=400:raise requests.HTTPError(str(self.status_code),response=self)
with patch.object(c.requests,'get',side_effect=[requests.Timeout('timeout'),Resp()]) as get,patch.object(c.time,'sleep'):
 assert c.fetch_one(('https://example.org',{}))[1]['error'] is None;assert get.call_count==2
for code in [403,404]:
 with patch.object(c.requests,'get',return_value=Resp(code)) as get,patch.object(c.time,'sleep'):
  result=c.fetch_one(('https://example.org',{}))[1];assert result['error'];assert get.call_count==1
with patch.object(c.requests,'get',side_effect=requests.exceptions.SSLError('bad certificate')) as get:
 assert c.fetch_one(('https://example.org',{}))[1]['error_category']=='tls_error';assert get.call_count==1
r=Resp(429);r.headers['Retry-After']='60'
with patch.object(c.requests,'get',return_value=r) as get,patch.object(c.time,'sleep'):
 assert c.fetch_one(('https://example.org',{}))[1]['error'];assert get.call_count==1
r=Resp();r.headers={'Content-Type':'application/pdf'};r.content=b'%PDF-fixture'
class Page:
 def extract_text(self):return 'We are accepting new patients. Contact the clinic.'
class Reader:
 is_encrypted=False;pages=[Page()]
with patch.object(c.requests,'get',return_value=r),patch.object(c,'PdfReader',return_value=Reader()):
 result=c.fetch_one(('https://example.org/file.pdf',{}))[1]
 assert result['format']=='pdf' and result['error'] is None
 assert result['explicit_candidate'] is None,'PDF observations must remain review-only'
print('PASS: bounded transient retry, permanent/TLS no retry, Retry-After respected, PDF review only')

# Distinguish inaccessible pages from render-only shells without bypassing either.
for body,category in [
 ('<title>Just a moment...</title><script src="challenge.js"></script>','blocked_page'),
 ('<div id="root"></div><script src="app.js"></script>','render_required'),
 ('<noscript>Please enable JavaScript</noscript>','render_required'),
 ('<p>Sign in to continue</p>','login_required'),
 ('<html></html>','empty_content')]:
 r=Resp();r.text=body;r.content=body.encode()
 with patch.object(c.requests,'get',return_value=r) as get:
  result=c.fetch_one(('https://example.org',{}))[1]
  assert result['error_category']==category,(category,result)
  assert result['hash'] is None and get.call_count==1
assert c.usable_page('<h1>Patient information</h1><p>If you need support, please contact our clinic.</p>')
assert c.usable_page('<p>Our clinic has access denied parking areas for safety. Registration remains available.</p>')
print('PASS: challenges, login, JS shells and empty bodies diagnosed separately; no evidence or retry from inaccessible content')

# A slow or failed source must record its own actual observation interval.
start='2026-12-09T23:59:59+00:00'; finish='2026-12-10T00:00:03+00:00'
for response in (Resp(), Resp(403)):
 with patch.object(c,'utc_now',side_effect=[start,finish]),patch.object(c.requests,'get',return_value=response):
  result=c.fetch_one(('https://example.org',{}))[1]
  assert result['attempt_started_at']==start and result['attempt_finished_at']==finish
  assert bool(result['error'])==(response.status_code==403)
print('PASS: actual per-source start and finish clocks, including failure across midnight')

# Widespread transport failures receive a bounded second pass; other errors do not.
items=[(f'https://example.org/{i}',{}) for i in range(33)]
results=[(u,{'error':'network unavailable','error_category':'transient_network'}) for u,_ in items]
results[-1]=(items[-1][0],{'error':'blocked','error_category':'blocked_access'})
with patch.object(c,'fetch_one') as fetch:
 fetch.side_effect=lambda pair:(pair[0],{'error':None})
 updated,attempts,recovered=c.recover_network_batch(items,results,fetch)
 assert attempts==30 and recovered==30 and fetch.call_count==30
 assert updated[0][1]['batch_recovery_initial_failure']['error_category']=='transient_network'
 assert updated[-1][1]['error_category']=='blocked_access'
small=results[30:]
with patch.object(c,'fetch_one') as fetch:
 assert c.recover_network_batch(items[30:],small,fetch)[1:]==(0,0)
 assert not fetch.called
print('PASS: bounded network outage recovery without retrying access denials')

# A recovered transport failure must not bridge a consecutive evidence chain.
prior={'auto_observation': {'count': 2, 'candidate': 'accepting'}}
assert c.prior_evidence_for_scan(prior, {}, True)==prior['auto_observation']
assert c.prior_evidence_for_scan(prior, {}, False)=={}
assert c.prior_evidence_for_scan(prior, {'batch_recovery_initial_failure': {'error_category': 'transient_network'}}, True)=={}
print('PASS: recovered network failures reset prior consecutive evidence')

# HTTP-date Retry-After is valid as well as numeric seconds; defer long or malformed windows.
import datetime
now=datetime.datetime(2026,12,22,20,0,0,tzinfo=datetime.timezone.utc)
assert c.bounded_retry_delay('Tue, 22 Dec 2026 20:00:05 GMT',now)==5
assert c.bounded_retry_delay('Tue, 22 Dec 2026 20:01:00 GMT',now) is None
assert c.bounded_retry_delay('invalid',now) is None
assert c.bounded_retry_delay('NaN',now) is None
assert c.bounded_retry_delay('5',now)==5
assert c.bounded_retry_delay('60',now) is None
print('PASS: Retry-After seconds and HTTP-date respect bounded recovery window')
