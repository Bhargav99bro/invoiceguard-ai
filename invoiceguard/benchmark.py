"""Reproducible evaluation of a small original, synthetic holdout corpus."""
import json
from pathlib import Path
from .engine import analyze,FIELDS
ROOT=Path(__file__).resolve().parent.parent

def evaluate():
    cases=json.loads((ROOT/"demo"/"benchmark_cases.json").read_text(encoding="utf-8"))
    expected_count=sum(v is not None for case in cases for v in case["expected"].values())
    report={"document_count":len(cases),"field_count":expected_count,
            "description":"Exact-value field recall excludes intentionally missing or invalid fields; precision penalizes extra and wrong predicted fields. Decision label agreement is a separate metric. Holdout labels and fixtures are synthetic and were authored separately from training aliases."}
    for mode in ("rules","hybrid"):
        correct=predicted=missing=wrong=extra=status_correct=0
        rows=[]
        for row in cases:
            result=analyze(row["text"],mode=mode)
            failures=[]
            for field in FIELDS:
                actual=result["fields"][field]["value"]
                expected=row["expected"][field]
                predicted+=actual is not None
                if expected is not None and actual==expected: correct+=1
                elif expected!=actual:
                    if actual is None:missing+=1
                    elif expected is None:extra+=1
                    else:wrong+=1
                    failures.append({"field":field,"expected":expected,"actual":actual})
            status_correct+=result["status"]==row["status"]
            rows.append({"id":row["id"],"description":row["description"],"expected_status":row["status"],"actual_status":result["status"],"field_errors":failures,
                         "review_codes":[issue["code"] for issue in result["issues"]]})
        report[mode]={"field_correct":correct,"predicted_fields":predicted,"field_recall":correct/expected_count,
                      "field_precision":correct/predicted if predicted else 0,"missing":missing,"wrong":wrong,"unexpected":extra,
                      "status_correct":status_correct,"cases":rows}
    return report
if __name__=="__main__":
    report=evaluate()
    (ROOT/"docs"/"benchmark.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps({k:({a:b for a,b in v.items() if a!="cases"} if isinstance(v,dict) else v) for k,v in report.items()},indent=2))
