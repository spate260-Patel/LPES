"""Prepare a separate HiRID ICU mortality experiment, never an existing-checkpoint score.

24-hour landmark with valid HR documented at/after the landmark as a retention proxy.
Uses measurement AND entry timestamps <= landmark; excludes unknown outcome, age <18.
Six 4-hour bins, 26 predefined raw variable IDs; no clinical-variable selection using test data.
Native HiRID units only: this is NOT a harmonized MIMIC/HiRID feature matrix.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from sklearn.model_selection import train_test_split
from common import ROOT, connect, discover, write_json

# Fixed raw IDs from the HiRID team's published variable reference. No learned
# mapping, cross-variable merging, or unit conversion is performed here.
VARIABLES = {
 200:'heart_rate',100:'systolic_bp_invasive',120:'diastolic_bp_invasive',110:'map_invasive',
 410:'core_temperature',4000:'spo2',300:'respiratory_rate',15001565:'rass',
 20000600:'creatinine',20000400:'sodium',20000500:'potassium',24000439:'chloride',
 20004200:'arterial_bicarbonate',20004100:'urea',24000523:'glucose',20000900:'hemoglobin',
 20000700:'wbc',20000110:'platelets',20004300:'bilirubin_total',24000605:'albumin',
 24000524:'lactate_arterial',24000567:'inr',24000230:'magnesium',20005100:'calcium_total',
 1000:'cardiac_output',20002200:'crp'}


def split_indices(y, seed=612):
    idx = np.arange(len(y))
    train, other = train_test_split(idx, test_size=.3, stratify=y, random_state=seed)
    val, test = train_test_split(other, test_size=.5, stratify=y[other], random_state=seed)
    return np.sort(train), np.sort(val), np.sort(test)


def normalize(values, train):
    # Fit quantiles, imputation and scaling on training stays only, across their bins.
    result = np.zeros_like(values, dtype=np.float32)
    stats = []
    for j in range(values.shape[-1]):
        fit = values[train, :, j].reshape(-1)
        fit = fit[np.isfinite(fit)]
        if not len(fit):
            lo=hi=mu=0.; sd=1.
        else:
            lo,hi=np.quantile(fit,[.01,.99]); clipped=np.clip(fit,lo,hi)
            mu=float(clipped.mean()); sd=max(float(clipped.std()),1e-6)
        x=np.clip(values[:,:,j],lo,hi)
        result[:,:,j]=np.where(np.isfinite(x),(x-mu)/sd,0.)
        stats.append({'lo':float(lo),'hi':float(hi),'mean':mu,'sd':sd})
    return result, stats


def prepare(root, hours=24., bins=6):
    if hours <= 0 or bins < 1:
        raise ValueError('hours and bins must be positive')
    con=connect(root); groups=discover(con,root)
    if not {'observations','general'} <= groups.keys():
        raise ValueError('Need raw observations and general tables')
    oc={r[0] for r in con.execute('DESCRIBE observations').fetchall()}
    gc={r[0] for r in con.execute('DESCRIBE general').fetchall()}
    if not {'entertime','status'} <= oc or 'discharge_status' not in gc:
        raise ValueError('Need entry timestamps, status flags and explicit ICU discharge status; no fallback labels')
    if con.execute('SELECT count(*)-count(DISTINCT patientid) FROM general').fetchone()[0]:
        raise ValueError('General table contains duplicate/null stay IDs')
    con.execute('''CREATE TEMP VIEW general_clean AS SELECT try_cast(patientid AS BIGINT) AS patientid,
        try_cast(admissiontime AS TIMESTAMP) AS admissiontime, try_cast(age AS DOUBLE) AS age,
        upper(trim(cast(sex AS VARCHAR))) AS sex, lower(trim(cast(discharge_status AS VARCHAR))) AS outcome
        FROM general''')
    con.execute('''CREATE TEMP VIEW observed AS SELECT try_cast(patientid AS BIGINT) AS patientid,
        try_cast(variableid AS BIGINT) AS variableid, try_cast(datetime AS TIMESTAMP) AS measured,
        try_cast(entertime AS TIMESTAMP) AS entered, try_cast(status AS BIGINT) AS status,
        try_cast(value AS DOUBLE) AS value FROM observations''')
    # Retention proxy uses measurement time and valid HR, not a claimed discharge timestamp.
    con.execute(f'''CREATE TEMP TABLE cohort AS SELECT g.* FROM general_clean g JOIN
        (SELECT patientid,max(measured) AS last_hr FROM observed
         WHERE variableid=200 AND (status & 227)=0 AND value BETWEEN 1 AND 300 GROUP BY patientid) h
        USING(patientid) WHERE age>=18 AND outcome IN ('alive','dead')
        AND epoch(h.last_hr-g.admissiontime)>={hours*3600}''')
    c=con.execute('SELECT * FROM cohort ORDER BY patientid').fetchdf()
    if len(c)<40 or c.outcome.value_counts().min()<10 or c.outcome.nunique()!=2:
        raise ValueError('Too few eligible stays/outcomes for a stratified experiment; see audit')
    ids=c.patientid.to_numpy(dtype=np.int64); y=(c.outcome=='dead').to_numpy(dtype=np.int64)
    ids_sql=','.join(map(str,VARIABLES))
    con.execute(f'''CREATE TEMP VIEW windowed AS SELECT o.*,
        least({bins-1},floor(epoch(o.measured-c.admissiontime)/{hours*3600/bins}))::INTEGER AS bin
        FROM observed o JOIN cohort c USING(patientid)
        WHERE o.variableid IN ({ids_sql}) AND o.measured>=c.admissiontime
        AND o.measured<=c.admissiontime+INTERVAL '{hours} hours'
        AND o.entered<=c.admissiontime+INTERVAL '{hours} hours'
        QUALIFY row_number() OVER(PARTITION BY o.patientid,o.variableid,o.measured
            ORDER BY o.entered DESC,o.value DESC NULLS LAST)=1''')
    agg=con.execute('''SELECT patientid,variableid,bin,avg(value) AS mean,min(value) AS minimum,
        max(value) AS maximum,arg_max(value,struct_pack(t:=measured,e:=entered)) AS last,count(*) AS n
        FROM windowed WHERE isfinite(value) AND (status & 227)=0
        GROUP BY patientid,variableid,bin ORDER BY patientid,variableid,bin''').fetchdf()
    mapping={v:i for i,v in enumerate(VARIABLES)}; vi=agg.variableid.map(mapping).to_numpy(dtype=int)
    rows=np.searchsorted(ids,agg.patientid.to_numpy()); bb=agg['bin'].to_numpy(dtype=int)
    raw=np.full((len(c),bins,len(VARIABLES)*4),np.nan,dtype=np.float32)
    counts=np.zeros((len(c),bins,len(VARIABLES)),dtype=np.float32)
    for j,name in enumerate(['mean','minimum','maximum','last']):
        raw[rows,bb,vi*4+j]=agg[name].to_numpy(dtype=np.float32)
    counts[rows,bb,vi]=agg.n.to_numpy(dtype=np.float32)
    # Exclude stays with no usable predictor after quality/availability filters.
    keep=counts.sum((1,2))>0; c=c[keep].reset_index(drop=True); ids=ids[keep]; y=y[keep]
    raw=raw[keep]; counts=counts[keep]
    train,val,test=split_indices(y)
    scaled,stats=normalize(raw,train)
    missing=(counts==0).astype(np.float32)
    demo=np.stack([c.age.to_numpy()/100.,(c.sex=='M').to_numpy(),(c.sex=='F').to_numpy()],1).astype(np.float32)
    X=np.concatenate([scaled,missing,np.log1p(counts),np.repeat(demo[:,None,:],bins,axis=1)],axis=2)
    out=root/'processed'/'icu_mortality'; out.mkdir(parents=True,exist_ok=True)
    # These are sensitive derived records: outside git, on Sol only.
    np.savez_compressed(out/'features.npz',x=X,y=y,stay_id=ids,train=train,val=val,test=test)
    raw_names=[f'{name}_{stat}' for name in VARIABLES.values() for stat in ('mean','min','max','last')]
    names=raw_names+[f'{name}_missing' for name in VARIABLES.values()]+[f'{name}_log_count' for name in VARIABLES.values()]+['age_div100','male','female']
    sizes={k:{'stays':int(len(ix)),'deaths':int(y[ix].sum())} for k,ix in [('train',train),('val',val),('test',test)]}
    write_json(out/'protocol.json',{'task':'HiRID-only ICU discharge mortality; architecture adaptation',
        'zero_shot_existing_checkpoint':False,'landmark_hours':hours,'bins':bins,'split_seed':612,'split':sizes,
        'cohort_proxy':'adult known outcome, valid HR recorded at/after landmark, >=1 usable predictor',
        'limitations':['HR retention is an observation-supported proxy, not a verified discharge time.',
            'Each patientid denotes a stay; repeated persons across splits cannot be detected.',
            'Within-stay bins replace longitudinal visits; original checkpoint and four-task mean are not applicable.',
            'Native raw variable units; no MIMIC/HiRID unit harmonization or physiologic range clipping except HR cohort support.'],
        'availability':'measurement and entry time <= landmark; missing entry time excluded',
        'status_excluded_bits':[1,2,32,64,128], 'features':names,
        'variables':{str(k):v for k,v in VARIABLES.items()},'training_normalization':stats})
    print('PREPARED', X.shape, sizes, flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--hours',type=float,default=24.); p.add_argument('--bins',type=int,default=6)
    a=p.parse_args(); prepare(a.root,a.hours,a.bins)
