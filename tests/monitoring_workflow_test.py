"""Recovery workflow may persist observations, never clinic or profile facts."""
import pathlib,re
ROOT=pathlib.Path(__file__).resolve().parents[1]
s=(ROOT/'.github/workflows/source-recovery.yml').read_text()
assert "AUTO_PUBLICATION_ENABLED: 'false'" in s
for forbidden in ['python scripts/auto_publish.py','python scripts/official_registry.py','python scripts/update_status.py','python scripts/apply_site_edit.py','python scripts/ai_triage.py','gh issue','gh pr']:
 assert forbidden not in s,forbidden
assert 'python scripts/check_sources.py' in s and 'python scripts/directory_discovery.py' in s
add=re.findall(r'^\s*git add (.+)$',s,re.M)
assert len(add)==1
assert set(add[0].split())=={'data/source_state.json','data/review_queue.json','data/directory_state.json','data/directory_queue.json'}
assert 'git diff --exit-code -- data/clinics.json data/review_history.json data/extra_communities.json data/official_registry_state.json' in s
assert s.index('Mark incomplete recovery visibly')>s.index('Preserve scan evidence')>s.index('Save scan state')
assert 'run: python scripts/monitor_health.py' in s
print('PASS: recovery is explicitly paused, checks source+directory, saves observation-only whitelist, preserves evidence before visible unhealthy exit, no outreach')

# Scheduled scans can consume the unauthenticated API quota before Pages polling.
# Keep the exact artifact/name gate and use only the job's read-scoped token.
daily=(ROOT/'.github/workflows/daily-site.yml').read_text()
assert re.search(r'^  actions: read$',daily,re.M)
poll=daily.split('name: Wait for the Pages archive to be visible',1)[1].split('- id: deployment',1)[0]
assert 'GH_TOKEN: ${{ github.token }}' in poll
assert 'Authorization: Bearer $GH_TOKEN' in poll
assert 'select(.name == $name and .expired == false)' in poll
assert 'exit 1' in poll
assert 'set -x' not in poll
print('PASS: Pages artifact visibility uses read-scoped authenticated API and retains exact non-expired artifact gate')

# Registry-only review changes must trigger publication just like other queues.
assert "      - 'data/registry_audit_queue.json'" in daily.split('  schedule:',1)[0]
print('PASS: registry review queue changes trigger publication')
