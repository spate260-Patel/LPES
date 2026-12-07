from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

OUT=Path(__file__).with_name("next_datasets_to_apply.pptx")
P=Presentation(); P.slide_width=Inches(13.333); P.slide_height=Inches(7.5)
P.core_properties.title="LPES | Next datasets to apply for"
P.core_properties.subject="Prioritized global clinical dataset access roadmap"
P.core_properties.author="LPES research team"
C={"ink":"1C2B33","deep":"0F3B47","teal":"0E7C7B","amber":"E39B3B","red":"B8474D","blue":"2F5D8A","muted":"6C8A93","mint":"7FB7A8","paper":"FFFFFF","pale":"EEF4F5","softblue":"E9F0F5","softgold":"FBF3E7"}
def color(k): return RGBColor.from_string(C.get(k,k))
def text(s,x,y,w,h,t,size=14,c="ink",bold=False,align=None,val=MSO_ANCHOR.TOP,margin=.03,italic=False):
 a=s.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h)); f=a.text_frame; f.clear(); f.word_wrap=True
 f.margin_left=f.margin_right=Inches(margin); f.margin_top=f.margin_bottom=Inches(margin); f.vertical_anchor=val; q=f.paragraphs[0]
 if align is not None:q.alignment=align
 r=q.add_run(); r.text=t; r.font.name="Aptos"; r.font.size=Pt(size); r.font.bold=bold; r.font.italic=italic; r.font.color.rgb=color(c); return a
def rect(s,x,y,w,h,c="paper",rounded=True):
 a=s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,Inches(x),Inches(y),Inches(w),Inches(h)); a.fill.solid(); a.fill.fore_color.rgb=color(c); a.line.fill.background(); return a
def page(title,n):
 s=P.slides.add_slide(P.slide_layouts[6]); s.background.fill.solid(); s.background.fill.fore_color.rgb=color("paper"); rect(s,0,0,13.333,.12,"teal",False)
 text(s,.58,.32,12.1,.55,title,26,"deep",True,margin=0); text(s,.6,7.12,10,.2,"LPES | DATA ACCESS ROADMAP | 02 DEC 2026",9,"muted",True,margin=0); text(s,12.15,7.08,.55,.22,str(n).zfill(2),10,"muted",True,PP_ALIGN.RIGHT,margin=0); return s
def card(s,x,y,w,h,k,t,b,c="teal",size=13):
 rect(s,x,y,w,h,"pale"); rect(s,x,y,.07,h,c,False); text(s,x+.22,y+.15,w-.4,.25,k.upper(),9,c,True,margin=0); text(s,x+.22,y+.47,w-.4,.45,t,18,"deep",True,margin=0); text(s,x+.22,y+1.02,w-.4,h-1.13,b,size,"ink",margin=.01)
def note(s,t): text(s,.62,6.78,12,.2,t,8,"muted",italic=True,margin=0)
# Cover
s=P.slides.add_slide(P.slide_layouts[6]); s.background.fill.solid(); s.background.fill.fore_color.rgb=color("deep"); rect(s,0,0,13.333,.14,"teal",False)
rect(s,.78,.82,2.15,.31,"teal"); text(s,.82,.84,2.07,.26,"DATA COLLECTION PLAN",9,"paper",True,PP_ALIGN.CENTER,MSO_ANCHOR.MIDDLE,0)
text(s,.78,1.55,8.45,1.7,"Next datasets\nto apply for",38,"paper",True,margin=0)
text(s,.82,3.55,8.25,.85,"A prioritized global shortlist for extending LPES beyond its current hospital and ICU cohorts.",19,"paper",margin=0)
rect(s,9.55,1.18,2.95,4.75,"paper"); text(s,9.88,1.5,2.2,.3,"START HERE",10,"teal",True,margin=0)
for i,(a,b,c) in enumerate([("eICU-CRD","US • multicenter ICU","teal"),("AmsterdamUMCdb","Netherlands • ICU","blue"),("SICdb","Austria • ICU","amber")]):
 y=2.08+i*1.15; text(s,9.9,y,2.35,.33,a,14,"deep",True,margin=0); text(s,9.9,y+.4,2.35,.3,b,10,c,True,margin=0)
text(s,.82,6.53,8.5,.28,"Prepared from LPES project documentation and official access pages • 2 Dec 2026",10,"mint",margin=0); text(s,12.15,7.08,.55,.22,"01",10,"mint",True,PP_ALIGN.RIGHT,margin=0)
# Current foundation and target data
s=page("LPES today: broad clinical data, limited independent sites",2); text(s,.65,1.12,6,.3,"CURRENT DATA FOUNDATION",11,"teal",True,margin=0)
for i,(a,b,c) in enumerate([("MIMIC-IV 3.1","Main hospital-admission anchor","Diagnoses • procedures • prescriptions • labs"),("INSPIRE 1.4.2","Brazilian surgical admissions","Diagnoses • medications • labs • relative time"),("HiRID 1.1.1","Swiss ICU stays; high-frequency signals","Observations • pharma • ICU outcomes"),("MIMIC-III 1.4","Legacy cohort; possible MIMIC-IV overlap","Excluded from primary independent evaluation")]):
 y=1.5+i*.91; rect(s,.64,y,7,.77,"pale"); text(s,.84,y+.1,1.55,.26,a,12,"deep",True,margin=0); text(s,2.5,y+.08,4.9,.25,b,11,"ink",True,margin=0); text(s,2.5,y+.39,4.9,.24,c,10,"muted",margin=0)
rect(s,7.95,1.4,4.72,4.5,"softblue"); text(s,8.26,1.72,4,.35,"THE NEXT DATASET SHOULD ADD",13,"blue",True,margin=0)
for i,(a,b) in enumerate([("Independent hospitals","New health systems and populations"),("Patient linkage","Repeat admissions where available"),("Time-stamped care","Labs, medication administrations, diagnoses"),("Compatible outcomes","Mortality, readmission and length of stay")]):
 y=2.2+i*.81; text(s,8.27,y,4,.27,a,13,"deep",True,margin=0); text(s,8.27,y+.3,4,.35,b,11,"ink",margin=0)
note(s,"Source: LPES combined graph dataset and label catalogue.")
# Top priority
s=page("Wave 1: apply for the closest clinical-data matches",3)
card(s,.62,1.28,3.92,4.98,"MULTICENTER • US","eICU-CRD","Why it fits\n• >200,000 ICU encounters across many hospitals\n• Patient care, labs, diagnoses and treatment data\n• Strong first move for multi-hospital ICU validation\n\nAccess\nPhysioNet credentialing + CITI DSOR training + application; official guidance says review may take several business days.")
card(s,4.71,1.28,3.92,4.98,"SINGLE-CENTER • NETHERLANDS","AmsterdamUMCdb","Why it fits\n• Detailed European ICU data\n• Adds a health system alongside HiRID\n• Useful for cross-country ICU transfer evaluation\n\nAccess\nInstitutional email, CITI DSOR, practicing intensivist reference, license acceptance; request approved files through DANS.","blue")
card(s,8.8,1.28,3.92,4.98,"SINGLE-CENTER • AUSTRIA","SICdb","Why it fits\n• >27,000 ICU cases\n• Labs, medications, hourly/monitor data and outcomes\n• Adds another European ICU site\n\nAccess\nResearch request via PhysioNet; check documentation and required citation.","amber")
note(s,"Official access pages [1–3]; full clickable links on slide 8.")
# Broader longitudinal
s=page("Wave 2: pursue broader longitudinal data where access permits",4)
card(s,.62,1.3,3.92,4.88,"MULTICENTER • UNITED STATES","N3C","Potential value\n• Large multisite clinical resource in a secure enclave\n\nFit caveat\n• Current program centers on COVID-19 research\n• Confirm general-task cohort coverage and export rules\n\nAccess\nInstitutional DUA → registration/training → project Data Use Request.","blue")
card(s,4.71,1.3,3.92,4.88,"NATIONAL LINKAGE • WALES","SAIL Databank","Potential value\n• Linked population, hospital and primary-care records\n• Longitudinal follow-up and linkage\n\nFit caveat\n• Secure Gateway analysis, not a downloadable EHR\n• Confirm lab and medication granularity\n\nAccess\nScope with SAIL → IGRP application → data-owner approvals.")
card(s,8.8,1.3,3.92,4.88,"PRIMARY CARE • UK","CPRD","Potential value\n• Longitudinal diagnoses, prescriptions and linked outcomes\n\nFit caveat\n• Primary-care focus; weaker inpatient lab time series\n\nAccess\nEligible institution + protocol review; data specification and licence after approval.","amber")
note(s,"Official access pages [4–6]; full clickable links on slide 8.")
# Regional registries
s=page("Wave 3: add regional reach after checking variable depth",5)
card(s,.72,1.45,5.72,4.75,"AUSTRALIA + NEW ZEALAND","ANZICS Adult Patient Database","Scale\n• >3.5 million ICU episodes; data from >97% of regional ICUs\n\nLPES fit\n• ICU outcomes and external benchmarking\n• Verify event-level labs and medication detail; registry may be less granular than HiRID\n\nRequest\nANZICS CORE form: study, variables, security, ethics and outputs.")
card(s,6.65,1.45,5.72,4.75,"JAPAN","JIPAD","Scale\n• Japanese Society of Intensive Care Medicine nationwide ICU registry\n\nLPES fit\n• Japanese ICU population and outcome validation\n• Confirm exact variables and timestamps; registry is not raw event-level EHR\n\nRequest\nEligibility tied to participating facilities and approved personnel; apply through JIPAD data-use process.","blue")
rect(s,.72,6.28,11.65,.34,"softgold"); text(s,.9,6.32,11.25,.24,"Prioritize after receiving the current data dictionary and confirming target fields exist.",11,"ink",True,PP_ALIGN.CENTER,MSO_ANCHOR.MIDDLE,0); note(s,"Official data-use pages [7–8].")
# Order
s=page("Recommended application order",6)
for h,x,w in [("ORDER",.85,.75),("DATASET",1.75,2.2),("MAIN VALUE",4.08,3.05),("FIT / CAUTION",7.25,2.7),("NEXT ACTION",10.08,2.3)]:text(s,x,1.23,w,.25,h,10,"muted",True,margin=0)
rows=[("1","eICU-CRD","Multicenter ICU; strongest site diversity","Closest match; US-only","Start credentialing"),("2","AmsterdamUMCdb","Detailed European ICU data","Single-center; ICU-only","Prepare reference + DSOR"),("3","SICdb","European ICU labs + treatments","Single-center; ICU-only","Check PhysioNet"),("4","N3C","Scale across US systems","COVID-centered; enclave","Check cohort + fields"),("5","SAIL / CPRD","Longitudinal linked care","May lack lab detail","Scope fit and costs"),("6","ANZICS / JIPAD","Australasia + Japan reach","Registry depth varies","Get data dictionary")]
for i,r in enumerate(rows):
 y=1.59+i*.71; rect(s,.68,y,11.95,.62,"pale" if i%2==0 else "paper"); text(s,.88,y+.15,.65,.27,r[0],13,"teal",True,margin=0); text(s,1.75,y+.13,2.2,.3,r[1],11,"deep",True,margin=0); text(s,4.08,y+.08,3.05,.43,r[2],10,"ink",margin=0); text(s,7.25,y+.08,2.7,.43,r[3],10,"ink",margin=0); text(s,10.08,y+.08,2.3,.43,r[4],10,"teal",True,margin=0)
rect(s,.68,6.03,11.95,.57,"deep"); text(s,.9,6.14,11.5,.3,"Prioritize independent sites + timestamped diagnoses, labs and medications + feasible terms.",12,"paper",True,PP_ALIGN.CENTER,MSO_ANCHOR.MIDDLE,0); note(s,"LPES fit assessment from project requirements and official access descriptions, not a general quality ranking.")
# Application checklist
s=page("Application checklist: request evidence before committing",7)
checks=[("01","Define the use","External validation, transfer learning or graph construction; state LPES outcomes and cohort."),("02","Verify the fields","Patient linkage, admission/discharge dates, diagnoses, lab times/units, medication orders vs administrations."),("03","Confirm governance","PI/sponsor eligibility, training, ethics, DUA/EULA, collaborators and renewal rules."),("04","Plan the environment","Download or enclave, compute/storage, retention, export review and publication terms."),("05","Check comparability","Coverage, sites, cohort, missingness, coding, timestamp shifts, linkage and overlap."),("06","Preserve a decision trail","Record version, approvals, restrictions, costs, fields and LPES task supported.")]
for i,(n,h,b) in enumerate(checks):
 x=.68+(i%2)*6.05; y=1.3+(i//2)*1.57; rect(s,x,y,5.77,1.35,"pale"); text(s,x+.2,y+.16,.55,.32,n,15,"teal",True,margin=0); text(s,x+.88,y+.13,4.6,.3,h,14,"deep",True,margin=0); text(s,x+.88,y+.5,4.6,.72,b,10,"ink",margin=0)
rect(s,.68,6.08,11.82,.52,"softblue"); text(s,.9,6.17,11.38,.3,"Ask each provider for its current data dictionary and confirmation of fields for the proposed cohort.",11,"blue",True,PP_ALIGN.CENTER,MSO_ANCHOR.MIDDLE,0); note(s,"Provider governance terms control; checklist supports feasibility and application planning.")
# Source register, clickable
s=page("Official access pages and dataset references",8)
src=[("[1] eICU-CRD access","https://eicu.mit.edu/gettingstarted/access/"),("[2] AmsterdamUMCdb","https://amsterdammedicaldatascience.nl/"),("[3] SICdb","https://www.sicdb.com/"),("[3a] SICdb on PhysioNet","https://physionet.org/content/sicdb/1.0.8/"),("[4] NCATS N3C access","https://ncats.nih.gov/research/research-activities/n3c/data-overview/access"),("[5] SAIL application","https://saildatabank.com/data/apply-to-work-with-the-data/"),("[6] CPRD data access","https://www.cprd.com/access-data"),("[6a] CPRD applications","https://cprd.com/research-applications"),("[7] ANZICS data requests","https://www.anzics.org/advocacy/core-icu-registries/registry-impact/data-requests-and-research"),("[7a] ANZICS APD","https://www.anzics.org/advocacy/core-icu-registries/registry-datasets/adult-patient-database"),("[8] JIPAD data-use conditions","https://www.jipad.org/kiyakudatariyou/269-datariyou"),("[8a] JIPAD English","https://www.jipad.org/en")]
for i,(title,url) in enumerate(src):
 c=0 if i<6 else 1; row=i if i<6 else i-6; x=.72+c*6.12; y=1.15+row*.82; rect(s,x,y,5.76,.66,"pale"); a=text(s,x+.17,y+.09,5.4,.3,title,10,"blue",True,margin=0); a.text_frame.paragraphs[0].runs[0].hyperlink.address=url; text(s,x+.17,y+.4,5.4,.16,url.replace("https://",""),7,"muted",margin=0)
text(s,.75,6.52,11.8,.25,"Dataset characteristics and access can change; confirm current terms directly with each provider.",10,"red",True,margin=0); note(s,"Prepared from LPES project materials and official provider pages; links are clickable.")
OUT.parent.mkdir(parents=True,exist_ok=True); P.save(OUT); print(f"Created {OUT} ({OUT.stat().st_size:,} bytes; {len(P.slides)} slides)")
