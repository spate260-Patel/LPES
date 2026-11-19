"""Read-only HiRID format and saved-model inventory. No model fitting or inference.

Finds the exact CSV that fails to parse, records source schemas, and inventories
the MIMIC-side artifacts required to convert into existing v2 external inputs.
It never calls external/flat_external.py: that script fits models at top level.
"""
import argparse
import gzip
import json
import os
from pathlib import Path
from common import ROOT, connect, describe_files, write_json
from reference_csv import FILENAME as PREPROCESSED_REFERENCE, parse_reference


def artifact(path):
    return {'path':str(path),'exists':path.is_file(),
            'bytes':path.stat().st_size if path.is_file() else None}


def inspect(root, base):
    con=connect(root); tables=[]; failures=[]
    for path in sorted((root/'tables').rglob('*')):
        if not path.is_file() or not path.name.endswith(('.parquet','.csv','.csv.gz')):
            continue
        item={'path':str(path),'bytes':path.stat().st_size}
        try:
            if path.name == PREPROCESSED_REFERENCE:
                _, item['reference_csv_parsing'] = parse_reference(path)
                info = item['reference_csv_parsing']
                print('REFERENCE CSV:', path.name, '| records:', info['records'],
                      '| reconstructed ID lists:', len(info['reconstructed_id_lists']), flush=True)
            schema=describe_files(con,[path])
            item['columns']=[{'name':r[0],'type':r[1]} for r in schema]
            item['schema_readable']=True
        except Exception as exc:
            item['schema_readable']=False
            item['error']=str(exc)
            if path.name.endswith(('.csv','.csv.gz')):
                opener=gzip.open if path.name.endswith('.gz') else open
                with opener(path,'rb') as f: header=f.readline(1000)
                # Header only, no patient records or example data rows.
                item['header_bytes']=repr(header)
            failures.append(item)
            print('UNREADABLE TABLE:',path,flush=True)
            if 'header_bytes' in item: print('HEADER BYTES:',item['header_bytes'],flush=True)
            print('READ ERROR:',str(exc).splitlines()[0],flush=True)
        tables.append(item)
    paths=['processed/v2/feat_stats_v2.json','processed/v2/graph_v2.bin',
        'processed/v2/visit_feats_v2.pt','processed/feats_leakfree.pt',
        'processed/vocab_dx.csv','processed/vocab_px.csv','processed/v2/vocab_drug_v2.csv',
        'processed/v2/drug_vocab_v2.json','ckpt/v2_best.pt']
    reference={p:artifact(base/p) for p in paths}
    stats_path=base/'processed/v2/feat_stats_v2.json'
    feature_names=None
    if stats_path.is_file():
        stats=json.loads(stats_path.read_text())
        feature_names=stats.get('feature_names')
    graph=[artifact(p) for p in sorted((base/'ckpt').glob('v2*_best.pt'))]
    candidates={}
    for folder in ('ckpt','models','results/flat','results/external/flat'):
        directory=base/folder
        for p in directory.rglob('*'):
            if not p.is_file() or p.suffix.lower() not in ('.pt','.pth','.pkl','.pickle','.joblib','.safetensors'):
                continue
            hint=str(p.relative_to(base)).lower()
            if any(name in hint for name in ('mlp','flat','hgb','non_graph','nongraph')):
                candidates[str(p)]=artifact(p)
    report={
      'mode':'frozen-model preparation only; no fitting, optimizer updates or threshold selection',
      'hirid_root':str(root),'existing_model_base':str(base),
      'tables':tables,'schema_failures':failures,
      'reference_artifacts':reference,'v2_feature_order':feature_names,
      'graph_checkpoint_candidates':graph,'non_graph_checkpoint_candidates':list(candidates.values()),
      'non_graph_search_folders':[str(base/p) for p in ('ckpt','models','results/flat','results/external/flat')],
      'non_graph_note':'Candidates require inspection of weights, feature order and saved normalization. Original baseline_flat.py and external/flat_external.py save predictions, not reusable fitted models; never invoke them as an inference-only fallback.',
      'conversion_target':{
        'directory':'<MIGHTEHR_BASE>/external/hirid/',
        'visits.parquet':'One row per ICU stay; patientid maps to an admission identifier, not longitudinal person identity.',
        'feats.pt':'Exact existing v2 clinical feature order and MIMIC-fitted normalizer; no new feature vocabulary or HiRID-fitted statistics.',
        'dx.parquet / prim.parquet / px.parquet':'Map only actual source codes. Standard HiRID lacks equivalent longitudinal ICD/CCS tables; never invent codes or replace them with four-hour nodes.',
        'rx.parquet / dl.parquet':'Map administered drug IDs via verified source dictionary/ingredients and existing vocabulary; report unmatched drugs and prescription-vs-administration differences.',
        'normalization':'Use saved MIMIC training statistics and checked source-unit conversions. Missing groups need an explicit diagnostic missing-input protocol.',
        'non_graph_inputs':'Exact feature order, original fitted model weights, saved scaling and top-drug ordering are required. No refitting if any artifact is absent.'},
      'scoring_constraints':{
        'next_admission_mortality':'Unscorable from standard HiRID: no linkage across stays. ICU discharge death is a different outcome.',
        'readmission':'Unscorable: person-level repeat visits are unavailable.',
        'hospital_length_of_stay':'Unscorable as the original hospital LOS target without matching endpoint; last measurement is not true discharge time.',
        'drug_recommendation':'Pending verified target and drug mapping; hospital prescriptions and ICU administrations differ.'},
      'ready_for_conversion':False,
      'blocking_reasons':['Resolve unreadable files before converting.' if failures else 'Validate source units and vocabulary mappings.',
         'Verify reusable non-graph weights and their preprocessing artifacts.' if not candidates else 'Validate non-graph artifact contents.',
         'Define missing-input diagnostics and score only genuinely matching targets.'],
      'next_step':'Review this report, fix the identified source format, then build the frozen external-data adapter. This command does not launch models.'}
    out=root/'reports'; out.mkdir(parents=True,exist_ok=True)
    write_json(out/'frozen_readiness.json',report)
    print('V2 graph checkpoint candidates:',len(graph),flush=True)
    print('Non-graph fitted-model candidates:',len(candidates),flush=True)
    print('Reference stats available:',stats_path.is_file(),flush=True)
    print('Unreadable source files:',len(failures),flush=True)
    print('Report:',out/'frozen_readiness.json',flush=True)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--base',type=Path,default=Path(os.environ.get('MIGHTEHR_BASE',str(Path.home()/'lpes/mightehr'))))
    a=p.parse_args(); inspect(a.root,a.base)
