import React from 'react'
import {DataTable} from './PhaseTwo'

type Metrics = {n:number; positive:number; negative:number; roc_auc:number|null; average_precision:number|null;
  balanced_accuracy:number|null; specificity:number|null; sensitivity:number|null; brier:number|null; ece10:number|null}
export type Validation = {raw:Metrics; calibrated:Metrics; prior_baseline:Metrics; coverage:number;
  stress:{raw:Metrics;calibrated:Metrics;prior_baseline:Metrics;domain_coverage:number};
  screening_gate_passed:boolean; assays:{assay:string;cohort:string;document:string;records:number;historical_overlap:number;eligible_molecules:number}[]}
function format(value:number|null){return value===null?'不可估计':Number(value.toFixed(4))}
export function ValidationResults({summary}:{summary:Validation}){
  const cohorts=[
    {name:'首批测定',raw:summary.raw,calibrated:summary.calibrated,baseline:summary.prior_baseline,coverage:summary.coverage},
    {name:'阴性压力测试',raw:summary.stress.raw,calibrated:summary.stress.calibrated,baseline:summary.stress.prior_baseline,coverage:summary.stress.domain_coverage}]
  return <div><h3>筛选用途验收　{summary.screening_gate_passed?'通过':'未通过'}</h3>
    {cohorts.map(group=><div key={group.name}><p>{group.name} · {group.raw.positive} 个阳性，{group.raw.negative} 个阴性，适用域覆盖 {(group.coverage*100).toFixed(1)}%</p>
      <DataTable title={group.name+'的模型表现'} columns={ [['model','评分'],['bacc','平衡准确率'],['sens','灵敏度'],['spec','特异度'],['auc','ROC-AUC'],['ap','平均精确率'],['brier','Brier'],['ece','ECE']] }
        rows={([['原模型',group.raw],['校准后',group.calibrated],['训练阳性率基线',group.baseline]] as const).map(([model,m])=>({
          model,bacc:format(m.balanced_accuracy),sens:format(m.sensitivity),spec:format(m.specificity),auc:format(m.roc_auc),
          ap:format(m.average_precision),brier:format(m.brier),ece:format(m.ece10)}))}/></div>)}
    <details><summary>测定来源与分子重叠审计</summary><DataTable title="完整测定" rows={summary.assays.map(a=>({...a,cohort:a.cohort==='initial'?'首批':'压力组'}))}
      columns={ [['cohort','数据组'],['assay','测定'],['document','文献'],['records','原始行数'],['historical_overlap','历史结构重叠'],['eligible_molecules','合格分子数']] }/></details></div>
}
