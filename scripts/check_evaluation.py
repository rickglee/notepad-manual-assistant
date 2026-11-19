"""Fail CI on offline regressions; never report model-answer accuracy."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def main():
    original=json.loads((ROOT/'reports/retrieval_results.json').read_text('utf-8'))
    supported=[row for row in original if row['kind']=='supported']
    current=json.loads((ROOT/'reports/quality_ci.json').read_text('utf-8'))
    metrics=current['metrics']
    checks={
        'original_top5_at_least_18_of_20':len(supported)==20 and sum(row['retrieval_pass'] for row in supported)>=18,
        'paraphrase_top5_at_least_95_percent':metrics['retrieval_cases']==24 and metrics['hit_at_5']>=0.95,
        'context_cases_pass':metrics['context_cases']==8 and metrics['context_pass']==8,
        'local_boundary_cases_pass':metrics['routing_cases']==8 and metrics['routing_pass']==8,
        'no_live_api':current['live_api_called'] is False,
    }
    print(json.dumps(checks,ensure_ascii=False,indent=2))
    if not all(checks.values()):
        raise SystemExit('Offline development regression failed; inspect reports. This is not a live model score.')


if __name__=='__main__':main()
