"""Retrain HGB, MLP and a within-stay MiGHTv2 adaptation on one HiRID mortality split.

This deliberately does not load MIMIC checkpoints: their inputs and labels differ.
The v2 encoder is reused; six within-stay bins replace longitudinal admissions.
All models see exactly the same bin features. Test data is scored after selection.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (roc_auc_score, average_precision_score, brier_score_loss,
                             precision_recall_curve, f1_score, precision_score, recall_score)
from common import ROOT, write_json


def threshold(y, p):
    precision, recall, thresholds = precision_recall_curve(y, p)
    f = 2*precision[:-1]*recall[:-1]/np.maximum(precision[:-1]+recall[:-1],1e-12)
    return float(thresholds[np.argmax(f)]) if len(f) else .5


def metrics(y, p, cutoff):
    decision=p>=cutoff
    ece=0.
    for lo,hi in zip(np.arange(10)/10,np.arange(1,11)/10):
        mask=(p>=lo)&((p<hi) if hi<1 else (p<=hi))
        if mask.any(): ece+=mask.mean()*abs(p[mask].mean()-y[mask].mean())
    return {'n':int(len(y)),'deaths':int(y.sum()),'base_rate':float(y.mean()),
        'auroc':float(roc_auc_score(y,p)),'auprc':float(average_precision_score(y,p)),
        'brier':float(brier_score_loss(y,p)),'ece_10_bins':float(ece),'threshold_from_validation':cutoff,
        'f1':float(f1_score(y,decision,zero_division=0)),
        'precision':float(precision_score(y,decision,zero_division=0)),
        'recall':float(recall_score(y,decision,zero_division=0))}


def paired_ci(y, a, b, n=1000):
    rng=np.random.default_rng(612); positive=np.flatnonzero(y); negative=np.flatnonzero(y==0)
    vals=[]
    for _ in range(n):
        ix=np.r_[rng.choice(positive,len(positive),replace=True),rng.choice(negative,len(negative),replace=True)]
        vals.append([roc_auc_score(y[ix],a[ix])-roc_auc_score(y[ix],b[ix]),
                     average_precision_score(y[ix],a[ix])-average_precision_score(y[ix],b[ix])])
    return {'delta_auroc_ci95':np.quantile(np.array(vals)[:,0],[.025,.975]).tolist(),
            'delta_auprc_ci95':np.quantile(np.array(vals)[:,1],[.025,.975]).tolist()}


def train_neural(kind, seed, X, y, train, val, test, out, epochs, patience, device):
    import torch
    from torch import nn
    torch.manual_seed(seed); np.random.seed(seed)
    if device=='cuda' and not torch.cuda.is_available():
        raise RuntimeError('CUDA requested but unavailable; use --device cpu for a smoke run')
    bins,features=X.shape[1:]
    if kind=='mlp':
        net=nn.Sequential(nn.Flatten(),nn.Linear(bins*features,512),nn.GELU(),nn.Dropout(.3),
            nn.Linear(512,256),nn.GELU(),nn.Dropout(.3),nn.Linear(256,1)).to(device)
        forward=lambda xb: net(xb).squeeze(-1)
    else:
        import dgl
        dgl.seed(seed)
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'newmodel'))
        from model_v2 import MiGHTv2
        relations=[('visit','within_stay','visit')]
        net=MiGHTv2(relations,['visit'],d_visit_in=features,n_drug=1,dropout=.3).to(device)
        net.heads=nn.ModuleDict({'mort':net.heads['mort']})
        cache={}
        def forward(xb):
            count=len(xb); n=count*bins
            if count not in cache:
                # Independent directed acyclic graphs: all earlier bins -> later bins.
                pairs=[(b*bins+i,b*bins+j) for b in range(count) for j in range(bins) for i in range(j)]
                src=torch.tensor([p[0] for p in pairs],dtype=torch.int64,device=device)
                dst=torch.tensor([p[1] for p in pairs],dtype=torch.int64,device=device)
                graph=dgl.heterograph({relations[0]:(src,dst)},num_nodes_dict={'visit':n},device=device)
                nodes=torch.arange(n,device=device)
                block=dgl.to_block(graph,{'visit':nodes})
                if not torch.equal(block.srcnodes['visit'].data[dgl.NID],nodes):
                    raise RuntimeError('Unexpected DGL source ordering; refuse misaligned graph inputs')
                targets=torch.arange(count,device=device)*bins+bins-1
                history=torch.arange(count,device=device)[:,None]*bins+torch.arange(bins-1,device=device)[None,:]
                mask=torch.ones((count,bins-1),dtype=torch.bool,device=device)
                protocol=json.loads((out.parent/'protocol.json').read_text())
                step=protocol['landmark_hours']/bins/24.
                positions=torch.arange(bins,device=device).repeat(count)*step
                gap=(bins-1-torch.arange(bins-1,device=device))[None,:].expand(count,-1)*step
                cache[count]=(block,targets,history,mask,positions,gap)
            block,targets,history,mask,positions,gap=cache[count]
            pred,_=net([block]*len(net.layers),{'visit':xb.reshape(n,features)},
                       [{} for _ in net.layers],positions,targets,history,mask,gap)
            return pred['mort'][:,1]-pred['mort'][:,0]
    optimizer=torch.optim.Adam(net.parameters(),lr=5e-4,weight_decay=1e-5)
    batch=128; best=-1.; best_epoch=0; rng=np.random.default_rng(seed)
    @torch.no_grad()
    def predict(ix):
        net.eval(); parts=[]
        for start in range(0,len(ix),batch):
            xb=torch.as_tensor(X[ix[start:start+batch]],device=device)
            parts.append(torch.sigmoid(forward(xb)).cpu().numpy())
        return np.concatenate(parts)
    checkpoint=out/f'{kind}_s{seed}.pt'
    for epoch in range(1,epochs+1):
        net.train()
        for start in range(0,len(train),batch):
            if start==0: order=rng.permutation(train)
            ix=order[start:start+batch]
            xb=torch.as_tensor(X[ix],device=device); yy=torch.as_tensor(y[ix],dtype=torch.float32,device=device)
            loss=nn.functional.binary_cross_entropy_with_logits(forward(xb),yy)
            optimizer.zero_grad(set_to_none=True); loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(),5.); optimizer.step()
        pv=predict(val); score=average_precision_score(y[val],pv)
        print(kind,seed,'epoch',epoch,'validation AUPRC',round(score,5),flush=True)
        if score>best:
            best=float(score); best_epoch=epoch
            torch.save({'state_dict':net.state_dict(),'epoch':epoch,'seed':seed,
                        'kind':kind,'task':'HiRID-only ICU discharge mortality'},checkpoint)
        if epoch-best_epoch>=patience: break
    state=torch.load(checkpoint,map_location=device,weights_only=False)
    net.load_state_dict(state['state_dict'])
    return predict(val),predict(test),best_epoch


def benchmark(root, models=('hgb','mlp','graph'), seeds=(612,613,614), epochs=100, patience=15, device='cuda'):
    data=root/'processed'/'icu_mortality'; z=np.load(data/'features.npz')
    X=z['x']; y=z['y']; train=z['train']; val=z['val']; test=z['test']
    if any(set(a)&set(b) for a,b in ((train,val),(train,test),(val,test))):
        raise ValueError('Split overlap')
    if len(np.unique(z['stay_id']))!=len(y): raise ValueError('Duplicate stay IDs')
    out=data/'models'; out.mkdir(parents=True,exist_ok=True)
    reports={}; predictions={}
    for kind in models:
        for seed in ((612,) if kind=='hgb' else seeds):
            if kind=='hgb':
                model=HistGradientBoostingClassifier(max_iter=300,max_leaf_nodes=31,
                    learning_rate=.05,l2_regularization=1.,early_stopping=False,random_state=seed)
                flat=X.reshape(len(X),-1); model.fit(flat[train],y[train])
                pv=model.predict_proba(flat[val])[:,1]; pt=model.predict_proba(flat[test])[:,1]; epoch=None
                import pickle
                with (out/'hgb.pkl').open('wb') as f: pickle.dump(model,f)
            else:
                pv,pt,epoch=train_neural(kind,seed,X,y,train,val,test,out,epochs,patience,device)
            name=f'{kind}_s{seed}'; cutoff=threshold(y[val],pv)
            reports[name]={'validation':metrics(y[val],pv,cutoff),'test':metrics(y[test],pt,cutoff),'selected_epoch':epoch}
            predictions[name]=pt
            np.savez_compressed(out/f'{name}_predictions.npz',stay_id=z['stay_id'][test],y=y[test],p=pt)
            write_json(out/f'{name}.json',reports[name])
            print(name,reports[name]['test'],flush=True)
    comparisons={}
    for seed in seeds:
        name=f'graph_s{seed}'
        if name not in predictions: continue
        for baseline in (f'mlp_s{seed}','hgb_s612'):
            if baseline in predictions:
                a,b=predictions[name],predictions[baseline]
                comparisons[f'{name}_minus_{baseline}']={
                    'delta_auroc':float(roc_auc_score(y[test],a)-roc_auc_score(y[test],b)),
                    'delta_auprc':float(average_precision_score(y[test],a)-average_precision_score(y[test],b)),
                    **paired_ci(y[test],a,b)}
    write_json(out/'comparison.json',{'protocol':json.loads((data/'protocol.json').read_text()),
        'results':reports,'paired_test_comparisons':comparisons,
        'ci_limitation':'Bootstrap is by stay; repeat persons cannot be linked. CIs condition on fitted models.'})
    print('BENCHMARK COMPLETE:',out/'comparison.json',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--models',nargs='+',choices=['hgb','mlp','graph'],default=['hgb','mlp','graph'])
    p.add_argument('--seeds',nargs='+',type=int,default=[612,613,614]); p.add_argument('--epochs',type=int,default=100)
    p.add_argument('--patience',type=int,default=15); p.add_argument('--device',choices=['cpu','cuda'],default='cuda')
    a=p.parse_args(); benchmark(a.root,a.models,a.seeds,a.epochs,a.patience,a.device)
