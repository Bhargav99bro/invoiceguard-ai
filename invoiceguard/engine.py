"""Extract invoice fields and reconcile against a purchase order; never pay."""
from __future__ import annotations
import re, json, io
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from .model import classify_label

FIELDS = ("invoice_number","invoice_date","vendor","po_number","currency","subtotal","tax","total")
AMOUNTS = {"subtotal","tax","total"}
SUPPORTED_CURRENCIES = {"INR","USD","EUR","GBP","CAD","AUD"}
TOLERANCE = Decimal("0.01")
MAX_TEXT = 100_000
MAX_BYTES = 2_000_000
MAX_PAGES = 50

def normalize_money(raw):
    s=str(raw).strip()
    s=re.sub(r"^(INR|USD|EUR|GBP|CAD|AUD)\s*|\s*(INR|USD|EUR|GBP|CAD|AUD)$","",s,flags=re.I)
    s=re.sub(r"^[₹$€£]\s*","",s).strip()
    if not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?",s):
        raise ValueError("Unsupported, negative or ambiguous amount")
    v=Decimal(s.replace(",",""))
    if v > Decimal("1000000000"):
        raise ValueError("Amount exceeds supported limit")
    return str(v.quantize(Decimal(".01")))

def normalize_value(field, value):
    v=str(value).strip()
    if not v or len(v)>180:
        raise ValueError("Missing or oversized field")
    if field in AMOUNTS:
        return normalize_money(v)
    if field=="currency":
        if v.upper() not in SUPPORTED_CURRENCIES:
            raise ValueError("Use a supported ISO currency code")
        return v.upper()
    if field=="invoice_date":
        for fmt in ("%Y-%m-%d","%d %b %Y","%d %B %Y","%b %d, %Y","%d-%b-%Y"):
            try:
                return datetime.strptime(v,fmt).date().isoformat()
            except ValueError:
                pass
        raise ValueError("Use ISO or month-name date; ambiguous numeric dates require review")
    if field in {"invoice_number","po_number"}:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,63}",v):
            raise ValueError("Unexpected invoice or purchase order reference")
        return v
    if not re.search(r"[A-Za-z]",v):
        raise ValueError("Vendor name needs letters")
    return " ".join(v.split())

def _line_parts(line):
    # Split only the first explicit delimiter; colons inside values are preserved.
    m=re.match(r"^\s*([^:=\t]{2,80}?)\s*(?:[:=]|\t+)\s*(.+?)\s*$",line)
    if not m:
        m=re.match(r"^\s*([^\d]{2,60}?)\s{2,}(.+?)\s*$",line)
    return (m[1],m[2]) if m else None

def load_document(filename, raw):
    if not isinstance(raw,bytes) or not raw or len(raw)>MAX_BYTES:
        raise ValueError("Use a non-empty file no larger than 2 MB")
    suffix=Path(filename).suffix.lower()
    if suffix in {".txt",".md"}:
        try: text=raw.decode("utf-8-sig")
        except UnicodeError as exc: raise ValueError("Use UTF-8 text") from exc
    elif suffix==".pdf":
        try:
            from pypdf import PdfReader
            reader=PdfReader(io.BytesIO(raw))
            if reader.is_encrypted: raise ValueError("Encrypted PDFs are not supported")
            if len(reader.pages)>MAX_PAGES: raise ValueError("PDF exceeds the 50-page limit")
            text="\n".join(page.extract_text() or "" for page in reader.pages)
        except ValueError: raise
        except Exception as exc: raise ValueError("Could not parse PDF") from exc
        if not text.strip():
            raise ValueError("No text layer found. OCR the scanned PDF first.")
    else:
        raise ValueError("Supported documents: .pdf, .txt, .md")
    if len(text)>MAX_TEXT:
        raise ValueError("Extracted text exceeds 100,000 characters")
    return text

def _issue(code, message, severity="review"):
    return {"code":code,"message":message,"severity":severity}

def extract_invoice(text, mode="hybrid"):
    if mode not in {"hybrid","rules"}:
        raise ValueError("Unknown extraction mode")
    if not isinstance(text,str) or not text.strip() or len(text)>MAX_TEXT:
        raise ValueError("Paste 1–100,000 characters of invoice text")
    candidates={f:[] for f in FIELDS}
    invalid=[]; line_items=[]
    for n,line in enumerate(text.splitlines(),1):
        if line.strip().startswith("ITEM|"):
            parts=line.strip().split("|")
            try:
                if len(parts)!=5 or not parts[1].strip():
                    raise ValueError("Expected ITEM|description|quantity|unit price|amount")
                qty=Decimal(parts[2].strip())
                if not qty.is_finite() or qty<=0 or qty>1_000_000:
                    raise ValueError("Invalid quantity")
                rate=Decimal(normalize_money(parts[3]))
                value=Decimal(normalize_money(parts[4]))
                line_items.append({"description":parts[1],"quantity":str(qty),"unit_price":str(rate),"amount":str(value),"line":n,
                                   "evidence":line,"arithmetic_ok":abs(qty*rate-value)<=TOLERANCE})
            except (ValueError,InvalidOperation):
                invalid.append(_issue("invalid_item",f"Line {n}: malformed line item"))
            continue
        parts=_line_parts(line)
        if not parts: continue
        label,raw=parts
        cls=classify_label(label,mode)
        if not cls: continue
        field,score,method=cls
        if field not in candidates: continue
        try: val=normalize_value(field,raw)
        except ValueError as exc:
            invalid.append(_issue("invalid_field",f"Line {n}, {field}: {exc}"))
            continue
        candidates[field].append({"value":val,"raw_value":raw,"label":label,"line":n,"evidence":line,"confidence":round(score,3),"method":method})
    fields={}
    for field,rows in candidates.items():
        rows=sorted(rows,key=lambda r:(-r["confidence"],r["line"]))
        if not rows:
            fields[field]={"value":None,"confidence":0,"method":"missing","candidates":[]}
            continue
        best=rows[0]
        fields[field]={**best,"candidates":rows}
        if len(set(row["value"] for row in rows))>1:
            invalid.append(_issue("conflicting_candidates",f"{field}: {len(set(row['value'] for row in rows))} conflicting values; choose a source manually"))
        if best["method"]=="nlp" and best["confidence"]<0.80:
            invalid.append(_issue("low_confidence",f"{field}: local classifier score {best['confidence']:.0%}; verify source"))
    return {"fields":fields,"line_items":line_items,"extraction_issues":invalid}

def load_demo_orders():
    return json.loads((Path(__file__).resolve().parent.parent/"demo"/"orders.json").read_text(encoding="utf-8"))

def validate(result, orders, edits=None, seen=None):
    if not isinstance(orders,list) or any(not isinstance(po,dict) for po in orders):
        raise ValueError("Purchase orders must be an array of JSON objects")
    fields={k:dict(v) for k,v in result["fields"].items()}
    edits=edits or {}
    if not isinstance(edits,dict) or set(edits)-set(FIELDS):
        raise ValueError("Invalid field corrections")
    issues=list(result["extraction_issues"])
    for field,raw in edits.items():
        val=normalize_value(field,str(raw))
        fields[field].update(value=val,method="human",confidence=None)
        # Human values are separate provenance; do not present them as source quotes.
        fields[field]["reviewed"]=True
    for field,row in fields.items():
        if row["value"] is None:
            issues.append(_issue("missing_field",f"{field}: no valid evidence"))
    values={field:row["value"] for field,row in fields.items()}
    if all(values[f] is not None for f in AMOUNTS):
        if abs(Decimal(values["subtotal"])+Decimal(values["tax"])-Decimal(values["total"]))>TOLERANCE:
            issues.append(_issue("total_mismatch","Subtotal plus tax does not match invoice total","block"))
    for item in result["line_items"]:
        if not item["arithmetic_ok"]:
            issues.append(_issue("line_mismatch",f"Line {item['line']}: quantity × unit price does not match amount","block"))
    if result["line_items"] and values["subtotal"] is not None:
        if abs(sum(Decimal(i["amount"]) for i in result["line_items"])-Decimal(values["subtotal"]))>TOLERANCE:
            issues.append(_issue("items_mismatch","Sum of parsed line items does not match subtotal","block"))
    matches=[po for po in orders if po.get("po_number")==values["po_number"]]
    matched=None
    if len(matches)==1:
        matched=matches[0]
        try:
            for field in ("vendor","currency"):
                expected=normalize_value(field,matched[field])
                actual=values[field]
                if actual and actual.casefold()!=expected.casefold():
                    issues.append(_issue("po_mismatch",f"Purchase order {field} differs","block"))
            for field in ("subtotal","tax","total"):
                expected=Decimal(normalize_money(matched[field]))
                if values[field] is not None and abs(Decimal(values[field])-expected)>TOLERANCE:
                    issues.append(_issue("po_mismatch",f"Purchase order {field} differs","block"))
        except (KeyError,ValueError,TypeError):
            issues.append(_issue("invalid_po","Purchase order has invalid/missing reference fields"))
    elif not matches:
        issues.append(_issue("po_missing","No matching purchase order in selected reference data"))
    else:
        issues.append(_issue("po_ambiguous","More than one purchase order matches","block"))
    if seen is not None and values["invoice_number"] and values["vendor"]:
        key=(values["vendor"].casefold(), values["invoice_number"].casefold())
        if key in seen: issues.append(_issue("duplicate_invoice","Invoice identifier repeats for this vendor in the supplied batch","block"))
        seen.add(key)
    status="BLOCK" if any(i["severity"]=="block" for i in issues) else ("REVIEW" if issues else "MATCHED")
    return {"status":status,"fields":fields,"line_items":result["line_items"],"issues":issues,"purchase_order":matched,
            "disclaimer":"MATCHED means checks passed for parsed values and supplied PO only; it does not authorize payment."}

def analyze(text, orders=None, mode="hybrid", edits=None, seen=None):
    return validate(extract_invoice(text,mode),load_demo_orders() if orders is None else orders,edits,seen)
