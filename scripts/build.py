#!/usr/bin/env python3
"""Build privacy-preserving static site, DOCX directory, PDF directory from a single JSON database."""
from __future__ import annotations
import datetime, json, pathlib, html, sys, collections, os
from zoneinfo import ZoneInfo
from common import ROOT, STATUSES, CARE_MODELS, CITY_COORDS, load_data, effective_status, ongoing_eligible
from evidence_policy import verification_display, display_expiry
from monitor_health import current as monitoring_health
from audit_inventory import write_files
from review_dashboard import write_dashboard
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether, PageBreak
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.units import inch
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics

# Ontario guidance checked 2026-11-16; clinic-specific eligibility remains separate.
HCC_URL='https://www.ontario.ca/page/health-care-connect-find-family-doctor-or-nurse-practitioner'
HCC_TEXT='Health Care Connect: register online or call 811 (TTY 711), available 24/7. If you have used the service before, register again by phone. When moving or seeking a new provider, you can keep your current provider while waiting. A match is not guaranteed or immediate. Individual clinics may have separate eligibility rules.'

today=datetime.datetime.now(datetime.timezone.utc).date()
quality_summary=write_files()
site=ROOT/'site'; docs=site/'documents'; docs.mkdir(parents=True,exist_ok=True)
(docs/'font-license.txt').write_text((ROOT/'scripts/fonts/LICENSE.txt').read_text())
D=load_data(); archived=[c for c in D['clinics'] if c.get('operating_status') in ('closed','archived')]; clinics=[c for c in D['clinics'] if c.get('operating_status') not in ('closed','archived')]; source_state=json.loads((ROOT/'data'/'source_state.json').read_text()); queue=json.loads((ROOT/'data'/'review_queue.json').read_text()); history=json.loads((ROOT/'data'/'review_history.json').read_text()); discovery=json.loads((ROOT/'data'/'discovery_queue.json').read_text()); discovery_state=json.loads((ROOT/'data'/'discovery_state.json').read_text())
for c in clinics:
    c['display_status']=effective_status(c,today)
    c['display_expires_on']=display_expiry(c,today)
    c['evidence_label']=verification_display(c)
    c['public_evidence_reviewed']=((c.get('intake_verification') or {}).get('reviewed_on') or 'Not independently verified')
    r=c.get('online_review') or {}
    c['online_review_text']=(r.get('reviewed_on','')+' — '+r.get('finding','')) if r else ''
    c['online_review_sources']=' | '.join(r.get('sources',[]))
WALK_LABELS={'advertised':'Service advertised; not live availability','uncertain':'Details need confirmation','not_available':'No walk-in service advertised'}
def service_review_text(c,field):
    r=c.get(field) or {}
    if not r:return ''
    prefix=(WALK_LABELS.get(r.get('status'),'Not verified')+' | ') if field=='walk_in_review' else ''
    return prefix+'Reviewed '+r.get('reviewed_on','unknown')+' | '+r.get('finding','')

ORDER=['accepting','reported','limited','waitlist','not_accepting','needs_review','unknown']
clinics.sort(key=lambda c:(ORDER.index(c['display_status']),c['community'].lower(),c['name'].lower()))
counts=collections.Counter(c['display_status'] for c in clinics)
report={
 'generated_on':today.isoformat(),'monitoring_health':monitoring_health(),'data_as_of':D.get('data_as_of',''), 'audit_summary':quality_summary,'count':len(clinics),'archived_count':len(archived),
 'communities':len({c['community'] for c in clinics}), 'verified_green_count':counts.get('accepting',0), 'status_counts':dict(counts),'evidence_policy':'clinic-specific public source; maximum 21 days; no phone/roster confirmation',
 'care_model_counts':dict(collections.Counter(c['care_model'] for c in clinics)),
 'clinic_coordinate_verified_count':sum('latitude' in c and 'longitude' in c for c in clinics),
 'clinic_coordinate_unverified_count':sum('latitude' not in c or 'longitude' not in c for c in clinics),
 'source_urls_monitored':len(source_state['sources']),'pending_source_reviews':len([r for r in queue['items'] if r.get('review_status')=='pending']),
 'pending_new_clinic_leads':len([r for r in discovery['items'] if r.get('review_status')=='pending']),
 'last_source_scan':source_state.get('last_run'),'last_discovery_scan':discovery_state.get('last_run'),
 'source_scan_summary':source_state.get('last_summary',{}),
}
review_findings=write_dashboard(ROOT,clinics,report['monitoring_health'])
report['review_findings_counts']=review_findings['counts']
report['review_findings_input_errors']=review_findings['input_errors']
(site/'report.json').write_text(json.dumps(report,indent=2)+'\n')

# DOCX helpers
def add_link(p, label, url):
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    part=p.part; rid=part.relate_to(url,RT.HYPERLINK,is_external=True)
    h=OxmlElement('w:hyperlink');h.set(qn('r:id'),rid)
    run=OxmlElement('w:r');props=OxmlElement('w:rPr')
    color=OxmlElement('w:color');color.set(qn('w:val'),'185B78');props.append(color)
    under=OxmlElement('w:u');under.set(qn('w:val'),'single');props.append(under)
    run.append(props);t=OxmlElement('w:t');t.text=label;run.append(t);h.append(run);p._p.append(h)

def make_docx():
    doc=Document();sec=doc.sections[0];sec.top_margin=Inches(.68);sec.bottom_margin=Inches(.62);sec.left_margin=Inches(.75);sec.right_margin=Inches(.75)
    styles=doc.styles
    normal=styles['Normal'];normal.font.name='Carlito';normal.font.size=Pt(9.5);normal.font.color.rgb=RGBColor(39,57,66)
    normal.paragraph_format.space_after=Pt(4)
    for name,size,color in [('Title',23,(18,52,66)),('Heading 1',14,(16,82,103)),('Heading 2',11,(21,74,91))]:
        s=styles[name];s.font.name='Carlito';s.font.size=Pt(size);s.font.bold=True;s.font.color.rgb=RGBColor(*color)
    head=sec.header.paragraphs[0];head.text='PRIMARY CARE AVAILABILITY  |  REGIONAL DIRECTORY';head.style='Caption'
    foot=sec.footer.paragraphs[0];foot.text='Public clinic listings only  •  Not a guarantee of patient enrolment  •  Check the evidence before referral';foot.alignment=WD_ALIGN_PARAGRAPH.CENTER
    foot.runs[0].font.size=Pt(8)
    doc.add_heading('Primary care availability',0)
    p=doc.add_paragraph('Tillsonburg-centred region  •  75 km straight-line radius  •  Research starting set')
    p.style='Subtitle'
    doc.add_paragraph('Generated '+today.strftime('%B %-d, %Y')+'  |  Baseline source audit as of: '+D['data_as_of']+'  |  '+str(len(clinics))+' clinic/service listings across '+str(report['communities'])+' communities')
    doc.add_paragraph('IMPORTANT: Intake status is based on public information, not live telephone confirmation. An application does not guarantee attachment. Green requires a recent clinic-specific public intake notice (never just a directory or program-wide lead); it does not guarantee a roster space. Records become “Needs reconfirmation” when their review date expires.').italic=True
    doc.add_paragraph(HCC_TEXT)
    doc.add_paragraph('Ontario guidance checked November 16, 2026: '+HCC_URL)
    doc.add_paragraph(f'Quality audit: {quality_summary["records_examined"]} clinic/service records were checked for structural and source-integrity issues; {quality_summary["records_with_review_flags"]} have follow-up flags (including missing clinical intake evidence or office contact information). This does NOT mean all clinics were independently verified. See the downloadable audit CSV for the record-level review.').italic=True
    doc.add_paragraph('Care classification is separate from intake status. A walk-in appointment does not mean a physician or NP is accepting new patients for ongoing care. Combined clinics appear in ongoing-care listings with a separate dated walk-in review. Walk-in evidence does not establish availability today. This is an incomplete walk-in inventory. The website offers community and clinic-location views. Clinic map uses only sourced in-radius building/planning points; unresolved locations remain listed but have no clinic pin. Community overview is approximate. Neither identifies entrances or suites.')
    p=doc.add_paragraph('Directory key: ')
    for st in ORDER:
        if counts[st]:
            x=p.add_run(f'{STATUSES[st][0]}: {counts[st]}  |  ');x.bold=(st=='accepting')
    care_sections=[
        ('ONGOING FAMILY DOCTOR / NURSE PRACTITIONER CARE',lambda c:ongoing_eligible(c),True),
        ('WALK-IN ONLY — NOT FAMILY-DOCTOR ATTACHMENT',lambda c:c['care_model']=='walk_in_only',False),
        ('SERVICE TYPE REQUIRES VERIFICATION',lambda c:c['care_model']=='unverified',False),
    ]
    for heading,selected,group_status in care_sections:
        subset=[c for c in clinics if selected(c)]
        if not subset:continue
        doc.add_heading(heading+'  ('+str(len(subset))+')',level=1)
        if not group_status:doc.add_paragraph('These listings are not confirmed opportunities for continuing family physician or NP attachment.')
        statuses=ORDER if group_status else ['unknown']
        for st in statuses:
            records=[c for c in subset if c['display_status']==st] if group_status else subset
            if not records:continue
            if group_status:doc.add_heading(f'{STATUSES[st][0]}  ({len(records)})',level=2)
            if st=='reported' and group_status:doc.add_paragraph('Network or regional leads need office-specific confirmation of ongoing-care attachment.')
            if st=='needs_review' and group_status:doc.add_paragraph('Older information requires reconfirmation; it does not establish an open or closed patient roster.')
            for c in records:
                p=doc.add_paragraph();p.paragraph_format.keep_with_next=True
                rr=p.add_run(f'{c["community"]}  |  {c["name"]}');rr.bold=True
                t=doc.add_table(rows=0,cols=2);t.autofit=False;t.columns[0].width=Inches(1.00);t.columns[1].width=Inches(5.9)
                for label,value in [('Office',c['address']),('Service model',CARE_MODELS[c['care_model']]),('Provider',c['clinic_type']),('Phone',c.get('phone','') or 'Not listed'),('Family-practice intake',c.get('intake_detail','') or 'No current details'),('Family-care review',service_review_text(c,'ongoing_care_review')),('Family-care sources',' | '.join((c.get('ongoing_care_review') or {}).get('sources',[]))),('Walk-in / episodic care',service_review_text(c,'walk_in_review')),('Walk-in sources',' | '.join((c.get('walk_in_review') or {}).get('sources',[]))),('Uncertainty reason',c.get('uncertainty_label','')),('Evidence level',c['evidence_label']),('Intake evidence checked',c['public_evidence_reviewed']+' (public only; not confirmed by telephone)'),('Record last edited',c['last_reviewed']),('Online research',c.get('online_review_text','')),('Research sources',c.get('online_review_sources',''))]:
                    row=t.add_row();row.cells[0].text=label;row.cells[1].text=value
                    row.cells[0].paragraphs[0].runs[0].bold=True
                    for cell in row.cells:
                        cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                        for cp in cell.paragraphs:cp.paragraph_format.space_after=Pt(1);cp.paragraph_format.space_before=Pt(1)
                p=doc.add_paragraph();p.paragraph_format.space_after=Pt(7)
                if c.get('evidence_url'):add_link(p,'Open supporting evidence',c['evidence_url'])
    out=docs/'primary-care-directory.docx';doc.save(out);return out

# PDF uses scalable textual directory and clickable source links.
def make_pdf():
    font='/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf'
    bold='/usr/share/fonts/truetype/crosextra/Carlito-Bold.ttf'
    if not pathlib.Path(font).exists():font='/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf';bold='/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf'
    if not (pathlib.Path(font).exists() and pathlib.Path(bold).exists()):
        import reportlab
        packaged=pathlib.Path(reportlab.__file__).parent/'fonts'
        font=str(packaged/'Vera.ttf');bold=str(packaged/'VeraBd.ttf')
    if pathlib.Path(font).exists() and pathlib.Path(bold).exists():
        regular_name='ClinicSans';bold_name='ClinicSans-Bold'
        pdfmetrics.registerFont(TTFont(regular_name,font));pdfmetrics.registerFont(TTFont(bold_name,bold))
        from reportlab.pdfbase.pdfmetrics import registerFontFamily
        registerFontFamily(regular_name,normal=regular_name,bold=bold_name,italic=regular_name,boldItalic=bold_name)
    else:
        # Runners without system font packages can still produce PDFs.
        regular_name='Helvetica';bold_name='Helvetica-Bold'
    dark=colors.HexColor('#15354A');teal=colors.HexColor('#18617B'); muted=colors.HexColor('#55717F')
    title=ParagraphStyle('Title',fontName=bold_name,fontSize=20,leading=24,textColor=dark,spaceAfter=9)
    h1=ParagraphStyle('Section',fontName=bold_name,fontSize=13,leading=16,textColor=teal,spaceBefore=14,spaceAfter=7,keepWithNext=True)
    h2=ParagraphStyle('Clinic',fontName=bold_name,fontSize=10.5,leading=13,textColor=dark,spaceBefore=7,spaceAfter=4,keepWithNext=True)
    body=ParagraphStyle('Body',fontName=regular_name,fontSize=9,leading=12.5,textColor=dark,spaceAfter=6)
    small=ParagraphStyle('Small',fontName=regular_name,fontSize=8.3,leading=11,textColor=muted,spaceAfter=3)
    story=[Paragraph('Primary care availability',title),Paragraph(f'75 km around Tillsonburg  |  Generated {today.isoformat()}  |  {len(clinics)} listings, {report["communities"]} communities',body),
        Paragraph('<b>Research directory, not live enrolment confirmation.</b> Intake advertisements do not guarantee attachment. The green category requires a dated clinic-specific public notice; unverified and stale intake claims are downgraded automatically. Clinic map shows sourced in-radius building/planning points, not exact entrances; unresolved locations have no clinic pin. Community overview remains approximate.',body)]
    sections=[('ONGOING FAMILY DOCTOR / NURSE PRACTITIONER CARE',lambda c:ongoing_eligible(c),True),
              ('WALK-IN ONLY — NO ATTACHMENT IMPLIED',lambda c:c['care_model']=='walk_in_only',False),
              ('SERVICE TYPE UNVERIFIED',lambda c:c['care_model']=='unverified',False)]
    story.append(Paragraph(html.escape(HCC_TEXT),body))
    story.append(Paragraph('Ontario guidance checked November 16, 2026: <link href="'+HCC_URL+'" color="#185B78">Health Care Connect</link>',small))
    story.append(Paragraph('A walk-in appointment is not registration with a family doctor. Mixed-service clinics are explicitly labeled; intake statuses relate to ongoing care only. Walk-in evidence is reviewed separately and does not establish availability today. This is an incomplete walk-in inventory.',body))
    story.append(Paragraph(f'Quality review: {quality_summary["records_examined"]} records structurally audited; {quality_summary["records_with_review_flags"]} have follow-up flags, often because intake or address has not been individually reconfirmed. Not a census or live telephone-confirmed availability.',body))
    for title_text,select,group_status in sections:
        subset=[c for c in clinics if select(c)]
        if not subset:continue
        story.append(Paragraph(html.escape(title_text)+' ('+str(len(subset))+')',h1))
        for st in ORDER if group_status else ['unknown']:
            records=[c for c in subset if c['display_status']==st] if group_status else subset
            if not records:continue
            if group_status:story.append(Paragraph(html.escape(STATUSES[st][0])+' ('+str(len(records))+')',h2))
            for c in records:
                e=html.escape
                lines=[Paragraph(e(c['community'])+'  |  '+e(c['name']),h2),
                    Paragraph('<b>Office:</b> '+e(c['address'])+'   <b>Care:</b> '+e(CARE_MODELS[c['care_model']])+'   <b>Type:</b> '+e(c['clinic_type'])+'   <b>Phone:</b> '+e(c.get('phone') or 'Not listed'),small),
                    Paragraph('<b>Family-practice intake:</b> '+e(c.get('intake_detail') or 'No current intake details'),body),
                    Paragraph('<b>Evidence level:</b> '+e(c['evidence_label'])+'   <b>Evidence checked:</b> '+e(c['public_evidence_reviewed'])+' (public only; not telephone verified)',small)]
                for field,title_label in [('ongoing_care_review','Family-care review'),('walk_in_review','Walk-in / episodic care')]:
                    if c.get(field):
                        lines.append(Paragraph('<b>'+title_label+':</b> '+e(service_review_text(c,field)),small))
                        for u in c[field].get('sources',[]):
                            lines.append(Paragraph('<link href="'+e(u,quote=True)+'" color="#185B78">'+e(u)+'</link>',small))
                if c.get('uncertainty_label'):
                    lines.append(Paragraph('<b>Unconfirmed because:</b> '+e(c['uncertainty_label']),small))
                if c.get('online_review_text'):
                    lines.append(Paragraph('<b>Online research:</b> '+e(c['online_review_text']),small))
                    for u in (c.get('online_review') or {}).get('sources',[]):
                        lines.append(Paragraph('<link href="'+e(u,quote=True)+'" color="#185B78">'+e(u)+'</link>',small))
                if c.get('evidence_url'):lines.append(Paragraph('Record last edited: '+e(c['last_reviewed'])+'  |  <link href="'+e(c['evidence_url'],quote=True)+'" color="#185B78">Supporting source</link>',small))
                story.append(KeepTogether(lines))
    out=docs/'primary-care-directory.pdf'
    pd=SimpleDocTemplate(str(out),pagesize=(612,792),rightMargin=51,leftMargin=51,topMargin=54,bottomMargin=53,title='Regional Primary Care Directory')
    def footer(canvas,doc):
        canvas.saveState();canvas.setFont(regular_name,8);canvas.setFillColor(muted)
        canvas.drawString(51,31,'Public clinic information only  |  Verify current intake with the practice')
        canvas.drawRightString(561,31,f'Page {doc.page}')
        canvas.restoreState()
    pd.build(story,onFirstPage=footer,onLaterPages=footer);return out

site_json={
 'health_care_connect':{'text':HCC_TEXT,'url':HCC_URL,'reviewed_on':'2026-11-16'},
 'review_findings_counts':review_findings['counts'],
 'clinic_coordinate_unverified_count':report['clinic_coordinate_unverified_count'],
 'review_findings_input_errors':review_findings['input_errors'],
 'source_scan_summary':source_state.get('last_summary',{}),
 'generated_on':today.isoformat(), 'monitoring_health':monitoring_health(), 'data_as_of':D['data_as_of'], 'center':D['center'], 'community_coords':CITY_COORDS,
 'counts':dict(counts), 'care_model_counts':report['care_model_counts'], 'archived_count':len(archived), 'queue_count':len([r for r in queue['items'] if r.get('review_status')=='pending']), 'discovery_queue_count':len([r for r in discovery['items'] if r.get('review_status')=='pending']), 'monitored_count':len(source_state['sources']), 'last_source_scan':source_state.get('last_run'),'last_discovery_scan':discovery_state.get('last_run'), 'change_history':history[-15:][::-1], 'clinics':clinics,
}
# Avoid literal closing script tags in inlined source text.
jsdata=json.dumps(site_json,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
template=(ROOT/'scripts'/'site_template.html').read_text(encoding='utf8')
template=template.replace('<!--HCC_GUIDANCE-->',html.escape(HCC_TEXT)).replace('HCC_SOURCE_URL',HCC_URL)
template=template.replace('<!--LOCATION_VERIFICATION_COUNT-->',str(report['clinic_coordinate_unverified_count']))
template=template.replace('// PDF_FONT_JS','const PDF_FONT='+ (ROOT/'scripts/fonts/pdf-font.json').read_text().strip()+';')
template=template.replace('// FRESHNESS_JS',(ROOT/'scripts/freshness.js').read_text())
template=template.replace('// FEATURES_JS',(ROOT/'scripts/site_features.js').read_text())
html_text=template.replace('<!--INLINE_DATA-->',f'<script id="clinic-data" type="application/json">{jsdata}</script>')
(site/'index.html').write_text(html_text,encoding='utf-8')
print(f'Site: {site / "index.html"} ({len(clinics)} clinics, {len(counts)} statuses)')
print('DOCX:',make_docx())
print('PDF:',make_pdf())
