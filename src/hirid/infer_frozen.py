"""Run the saved, unchanged v2 graph on converted HiRID; never fit or score proxy labels."""
import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import tempfile
import shutil

from common import ROOT, write_json
from frozen_contract import BLOCKERS, check_complete, sha256


def import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def retained_columns(names, args):
    groups = {
        'demo': lambda n: n in ('age', 'male'),
        'admit': lambda n: n.startswith(('adm_type=', 'adm_loc=')),
        'codes': lambda n: n in ('log_n_dx', 'log_n_px', 'has_px'),
        'history': lambda n: n in ('log_days_since_prev', 'first_visit', 'log_n_prev_visits',
                                   'log_visits_prev_365d', 'log_prev_los'),
        'labs': lambda n: n.startswith('lab_') or n == 'no_labs',
    }
    if args.get('no_clinical'):
        keep = []
    elif args.get('no_labs'):
        keep = [i for i, n in enumerate(names) if not groups['labs'](n)]
    else:
        keep = list(range(len(names)))
    for group in filter(None, args.get('drop_feats', '').split(',')):
        if group not in groups:
            raise ValueError(f'Unknown saved feature ablation: {group}')
        keep = [i for i in keep if not groups[group](names[i])]
    return keep


def summarize(predictions):
    import numpy as np
    result = {}
    for task, probs in predictions.items():
        if not np.isfinite(probs).all() or (probs < 0).any() or (probs > 1).any():
            raise ValueError(f'Invalid output probabilities for {task}')
        p = np.clip(probs.astype('float64'), 1e-12, 1 - 1e-12)
        r = {'shape': list(probs.shape), 'mean_probability': float(p.mean()),
             'probability_quantiles': dict(zip(('p01', 'p10', 'p50', 'p90', 'p99'),
                                               np.quantile(p, [.01, .1, .5, .9, .99]).tolist()))}
        if task == 'drug':
            r['mean_bernoulli_entropy_nats'] = float((-(p * np.log(p) + (1 - p) * np.log1p(-p))).mean())
            r['mean_probability_per_output'] = p.mean(0).tolist()
        else:
            if not np.allclose(probs.sum(1), 1, atol=1e-5):
                raise ValueError(f'Class probabilities do not sum to one for {task}')
            r['mean_entropy_nats'] = float((-(p * np.log(p)).sum(1)).mean())
            r['predicted_class_counts'] = np.bincount(probs.argmax(1), minlength=probs.shape[1]).tolist()
            if task in ('mort', 'readm'):
                r['mean_class_1_probability'] = float(p[:, 1].mean())
        result[task] = r
    return result


def infer(root, base, data=None, out=None, checkpoint=None, device='cpu', batch_size=512):
    import numpy as np
    import pandas as pd
    import torch
    import dgl
    root, base = Path(root).resolve(), Path(base).resolve()
    data = Path(data or root / 'processed/v2_external').resolve()
    out = Path(out or root / 'processed/v2_external_predictions').resolve()
    if not out.is_relative_to(root / 'processed') or out.exists():
        raise ValueError('Choose a NEW output directory under HIRID_ROOT/processed')
    if batch_size < 1:
        raise ValueError('Batch size must be positive')
    meta = check_complete(data)
    p2 = base / 'processed/v2'
    checkpoint = Path(checkpoint or base / 'ckpt/v2_best.pt').resolve()
    reference = [checkpoint, p2 / 'feat_stats_v2.json', p2 / 'graph_v2.bin',
                 p2 / 'visit_feats_v2.pt', base / 'processed/feats_leakfree.pt',
                 p2 / 'drug_vocab_v2.json', base / 'src/newmodel/model_v2.py',
                 base / 'src/newmodel/data_v2.py']
    for path in reference:
        if not path.is_file():
            raise FileNotFoundError(f'Required saved v2 artifact is missing: {path}; no fitting fallback')
    hashes = {str(p): sha256(p) for p in reference}
    if hashes[str(p2 / 'feat_stats_v2.json')] != meta['source_stats_sha256']:
        raise ValueError('Converter and inference reference different saved normalization')
    # These are the user's existing trusted local LPES artifacts, never downloaded weights.
    load = lambda p: torch.load(p, map_location='cpu', weights_only=False)
    ck = load(checkpoint)
    a = ck['args'] if isinstance(ck['args'], dict) else vars(ck['args'])
    vocab = json.loads((p2 / 'drug_vocab_v2.json').read_text())
    if ck['vocab'] != vocab:
        raise ValueError('Checkpoint output vocabulary differs from saved source vocabulary')
    cfpath = (p2 / a.get('cfeats', 'concept_feats_v2.pt')).resolve()
    if not cfpath.is_file():
        raise FileNotFoundError(f'Saved concept features required by checkpoint: {cfpath}')
    hashes[str(cfpath)] = sha256(cfpath)
    cf = load(cfpath)
    vf = load(p2 / 'visit_feats_v2.pt')
    ef = load(data / 'feats.pt')
    names = list(vf['names'])
    if names != ef['names'] or names != meta['feature_names']:
        raise ValueError('Source and external clinical feature order differs')
    labels = pd.read_parquet(data / 'visits.parquet')
    n = len(labels)
    if n != meta['stays'] or n < 1 or labels.hadm_id.duplicated().any():
        raise ValueError('Converted visit IDs/count do not match manifest')
    if labels.subject_id.notna().any() or any(labels[k].any() for k in
            ('m_mr', 'elig2', 'm_drug', 'core_mr', 'core_los', 'core_drug')):
        raise ValueError('Diagnostic inputs must not fabricate person identity or scoring eligibility')
    if any(labels[k].notna().any() for k in ('y_mort', 'y_readm', 'y_los')):
        raise ValueError('Original-task labels must remain unavailable')
    for kind in ('dx', 'prim', 'px', 'rx', 'dl'):
        if len(pd.read_parquet(data / f'{kind}.parquet')):
            raise ValueError('This runner accepts only the declared missing-input diagnostic')
    if (labels.visit_idx != 0).any() or (labels.t_rel_days != 0).any() or torch.count_nonzero(ef['transe']):
        raise ValueError('Unexpected history or learned external embeddings')
    if tuple(ef['x'].shape) != (n, len(names)) or tuple(ef['transe'].shape) != (n, 128):
        raise ValueError('Converted input dimensions differ from the established external format')
    if not torch.isfinite(ef['x']).all():
        raise ValueError('Nonfinite external inputs')
    g = dgl.load_graphs(str(p2 / 'graph_v2.bin'))[0][0]
    v = g.num_nodes('visit')
    tre = load(base / 'processed/feats_leakfree.pt')['visit'].float()
    if tuple(tre.shape) != (v, 128) or tuple(vf['x'].shape) != (v, len(names)):
        raise ValueError('Original visit graph and saved features are misaligned')
    # Append disconnected external nodes in memory. No base graph file is written.
    gn = dgl.add_nodes(g, n, data={'visit_idx': torch.zeros(n, dtype=torch.int64),
                      't_rel_days': torch.zeros(n, dtype=torch.float32)}, ntype='visit')
    if a.get('drop_rels'):
        drop = set(a['drop_rels'].split(','))
        gn = dgl.edge_type_subgraph(gn, [c for c in gn.canonical_etypes if c[1] not in drop])
    model_module = import_file('hirid_original_model_v2', base / 'src/newmodel/model_v2.py')
    data_module = import_file('hirid_original_data_v2', base / 'src/newmodel/data_v2.py')
    keep = retained_columns(names, a)
    clinical = torch.cat([vf['x'].float(), ef['x'].float()])[:, keep]
    vx = torch.cat([torch.cat([tre, ef['transe'].float()]), clinical], 1)
    net = model_module.MiGHTv2(gn.canonical_etypes, gn.ntypes, d_visit_in=vx.shape[1],
                              n_drug=len(vocab), dropout=a['dropout'], use_gap=not a.get('no_gap'))
    net.load_state_dict(ck['net'], strict=True)
    net.requires_grad_(False)
    net.to(device).eval()
    bat = data_module.Batcher(gn, vx, cf, device=device,
                              fanout_k=a.get('fanout', 10), max_hist=a.get('max_hist', 50))
    if a.get('no_npmi_w'):
        bat.wtypes = []
    floor, epochs = float(a['temp_floor']), float(a['temp_epochs'])
    if not 0 < floor <= 1 or epochs <= 0:
        raise ValueError('Invalid saved temperature schedule')
    temperature = max(floor, floor ** (ck['epoch'] / epochs))
    if not math.isfinite(temperature):
        raise ValueError('Nonfinite saved temperature')
    rows = torch.arange(v, v + n)
    outputs = {k: [] for k in ('mort', 'readm', 'los', 'drug')}
    torch.manual_seed(0)
    print(f'Frozen checkpoint: {checkpoint}; {n:,} HiRID stays, all without graph neighbours.', flush=True)
    with torch.inference_mode():
        for start in range(0, n, batch_size):
            logits, _ = net(*bat.make(rows[start:start + batch_size]))
            for task in outputs:
                probs = (torch.sigmoid(logits[task].float() / temperature) if task == 'drug'
                         else logits[task].float().softmax(-1))
                outputs[task].append(probs.cpu())
            if start % (batch_size * 10) == 0:
                print(f'Predicted {min(n, start + batch_size):,}/{n:,}', flush=True)
    predictions = {k: torch.cat(values).numpy() for k, values in outputs.items()}
    summary = summarize(predictions)
    for path, digest in hashes.items():
        if sha256(path) != digest:
            raise RuntimeError(f'Original artifact changed during inference: {path}')
    check_complete(data)
    report = {'mode': 'frozen_missing_input_diagnostic', 'stays': n,
              'checkpoint': str(checkpoint), 'checkpoint_epoch': ck['epoch'],
              'reference_sha256_before_and_after': hashes, 'conversion': str(data / 'conversion.json'),
              'temperature': temperature, 'device': device, 'predictions': summary,
              'drug_output_vocabulary': vocab, 'scorable_stays': meta['scorable_stays'],
              'scores': None, 'scoring_blockers': BLOCKERS, 'non_graph_status': 'blocked_missing_fitted_artifact',
              'external_isolated_stays': n, 'graph_edges_added': 0, 'input_limitations': meta['input_limitations'],
              'interpretation': 'Output distributions only. No clinical accuracy, AUROC or full graph-vs-flat '
                                'comparison is established by disconnected visits with imputed features.',
              'fitted_parameters': 0}
    report['runner_code_sha256'] = sha256(Path(__file__))
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='.v2_predictions_incomplete_', dir=out.parent))
    try:
        np.savez_compressed(work / 'predictions.npz', source_stay_id=labels.hadm_id.to_numpy(), **predictions)
        write_json(work / 'summary.json', report)
        (work / 'summary.txt').write_text(
            f'Frozen v2 graph diagnostic: {n:,} HiRID stays.\n'
            f'Checkpoint: {checkpoint}\n'
            f'Mean class-1 output: mortality {summary["mort"]["mean_class_1_probability"]:.4f}, '
            f'readmission {summary["readm"]["mean_class_1_probability"]:.4f}\n'
            'All stays lack matched graph neighbours and longitudinal history.\n'
            'Accuracy/AUROC: unavailable (original target labels cannot be derived).\n'
            'Non-graph: blocked (saved fitted model/preprocessing not found).\n'
            'No training or parameter updates.\n')
        os.rename(work, out)
        work = None
    finally:
        if work is not None:
            shutil.rmtree(work)
    print('FROZEN DIAGNOSTIC COMPLETE:', out / 'summary.txt', flush=True)
    return report


if __name__ == '__main__':
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--base', type=Path, default=Path(os.environ.get('MIGHTEHR_BASE', '~/lpes/mightehr')).expanduser())
    p.add_argument('--data', type=Path)
    p.add_argument('--out', type=Path)
    p.add_argument('--checkpoint', type=Path)
    p.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    p.add_argument('--batch-size', type=int, default=512)
    a = p.parse_args()
    infer(a.root, a.base, a.data, a.out, a.checkpoint, a.device, a.batch_size)
