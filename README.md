# InvoiceGuard AI

**Project 04 / AI 02 — Local, evidence-led invoice extraction and reconciliation.**

A realistic accounts-payable review prototype. It turns text-layer invoices into eight typed fields, shows the actual evidence line for each value, compares to a supplied purchase order, validates money with decimal arithmetic, and routes uncertain results for human review. It does not make payments, interact with a bank, or perform autonomous accounting decisions.

## Why this project?

Invoice layouts and label names differ; an exact-key regex can miss unfamiliar labels. Blindly trusting generated structured output can misstate amounts. This project explores a different approach: a lightweight local NLP classifier for **label understanding**, followed by deterministic field normalization and checks that do not rely on model judgment. The original source remains visible throughout.

## Quick start (Windows)

Install Python 3.10–3.13. Extract this source archive into a normal folder, then double-click `run-windows.bat`. The first setup needs internet to download Python dependencies, but the app and model work locally afterwards without a cloud service, credentials or API keys.

Manual setup:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m invoiceguard --open
```

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m invoiceguard --open
```

Open **http://127.0.0.1:8767**. Press Ctrl+C in the terminal to stop.

### Two-minute demo

1. Choose **Matched purchase order**, click Analyze. Result: MATCHED (₹25,000 subtotal + ₹4,500 tax = ₹29,500; supplied PO agrees).
2. Choose **Incorrect total**. Result: BLOCK because the invoice total and PO total disagree.
3. Choose **Unseen label variants**. The local classifier extracts previously unseen label variants including "Supplier legal name", with a low-confidence invoice ID escalated for REVIEW. Switch to **Rules-only baseline** to see missing fields.
4. Choose **Conflicting and ambiguous data**. Numeric date and conflicting totals require REVIEW. Correct the values and recheck; original uncertainty remains flagged.
5. Choose **Purchase-order discrepancy**. Correct internal arithmetic alone is insufficient; the PO difference is identified.
6. Optionally upload your own UTF-8 text or **text-layer** PDF and supply the correct trusted reference JSON. Export review JSON only where appropriate, because it contains the document evidence. There is no automatic storage or transmission.

CLI review (one JSON object per input file):

```bash
python -m invoiceguard demo/clean.txt demo/clean.txt
python -m invoiceguard demo/wrong-po.txt
python -m invoiceguard demo/unseen.txt --rules
python -m invoiceguard demo/clean.txt --orders demo/orders.json
```

The duplicate-ID check is scoped to the vendor and files within one CLI invocation; the same file supplied twice produces a duplicate flag on the second result. The browser processes one invoice at a time and has no persistent invoice database.

## Architecture

```text
PDF text layer / TXT / pasted label-value text
                       |
             Bounded line parsing
                       |
    alias lookup OR char n-gram TF-IDF + Logistic Regression
                       |
         evidence candidate + label score + source line
                       |
       strict schema + date/ID/currency/Decimal validation
                       |
         invoice arithmetic and reference purchase-order checks
                       |
             MATCHED / REVIEW / BLOCK
                       |
          human corrections + JSON export (local only)
```

The model learns field-label categories from original synthetic alias examples and label-only augmentations. It is not a generative large language model; it uses TF-IDF character 2–5 grams and multiclass logistic regression via scikit-learn. Unknown labels use an explicit threshold and margin; uncertain candidates may be refused instead of forcing a field. Known aliases use deterministic matching; their displayed 100% score simply indicates an exact match, not evidence correctness. NLP probabilities are not calibrated estimates of business risk.

Fields: `invoice_number`, `invoice_date`, `vendor`, `po_number`, `currency`, `subtotal`, `tax`, `total`.

Reference PO JSON is an array of objects with `po_number`, `vendor`, `currency`, `subtotal`, `tax`, `total`. All monetary comparisons use Decimal, two decimal places, and a fixed tolerance of 0.01 currency units. `ITEM|description|quantity|unit_price|amount` rows optionally enable quantity × unit-price and subtotal checks.

### Decision semantics

- **MATCHED:** no missing fields, uncertainty warnings or discrepancies identified by the checks. This is _not_ authorization to pay.
- **REVIEW:** missing, low-confidence, ambiguous or conflicting values; no recognized PO; invalid fields; malformed items. Human corrections record a separate method and retain source values/warnings.
- **BLOCK:** known invoice/PO disagreement, totals mismatch, line-item math disagreement, duplicate in the supplied CLI batch, ambiguous PO catalog. BLOCK outranks REVIEW.

### API

- `GET /api/samples`, `GET /api/orders`, `GET /api/benchmark`
- `POST /api/analyze`: JSON `{"text":"…","mode":"hybrid","orders":[...],"edits":{"total":"29500.00"}}`. Optional orders default to the demo catalog.
- `POST /api/document`: JSON `{"name":"invoice.pdf","content":"<base64 bytes>"}`.

Bound to 127.0.0.1. Requests with an unexpected Host or Origin are rejected. No login, cloud endpoint, payment API, telemetry, or persistent private document storage exists. The server is designed for a trusted single-user local environment, not exposure to external users.

## Measured evaluation

A small original **14-invoice synthetic holdout** (109 valid expected fields) includes unfamiliar label paraphrases, unsupported shorthand, missing/invalid values, totals that do not add, line-item problems and PO mismatches. Fixture labels/values were authored separately from training aliases. It is intentionally not a representative real invoice dataset.

| Metric | Rules only | Hybrid |
|---|---:|---:|
| Exact field recall | 85/109 (78.0%) | 100/109 (91.7%) |
| Exact field precision | 85/85 (100%) | 100/100 (100%) |
| Correct decision label | 11/14 | 12/14 |
| Missing valid fields | 24 | 9 |

Hybrid recovered 15 more fields, an increase of 13.8 percentage points in field recall (rounded). The nine missing fields are visible in `docs/benchmark.json`: one unfamiliar invoice-number label and eight out-of-distribution shorthand labels. The two decision disagreements were conservative REVIEW outcomes on expected matched cases; this should not be generalized to real invoices. No production precision, throughput, customer or savings claim is made. The benchmark evaluates the prototype as written, not a tuned holdout guarantee.

Reproduce:

```bash
python -m invoiceguard.benchmark
python -m unittest discover -s tests -v
```

Results are saved in `docs/benchmark.json` and `docs/test-results.txt`. Python tests cover extraction, exact evidence, money, date, conflicting values, low-confidence model fallback, reconciliation, duplicate batch, PDF text-layer extraction, API and host/origin validation. The local HTTP application was tested using an actual in-process loopback server; JavaScript parsing was checked. The build environment did not have a working browser binary, so visual and interaction tests on Windows remain to be performed.

## Limitations and next steps

- Only English label-value invoices and supported two-decimal currencies (INR, USD, EUR, GBP, CAD, AUD). No OCR, image-only documents, arbitrary tables, discounts, shipping terms, multiple tax rates, credit notes, exchange rates, two- or three-way receipt matching, or persistent AP ledger.
- PDF reading processes the existing text layer only; extraction order may differ from visual order. Source line numbers refer to that extracted text. Limits: 2 MB files, 50 PDF pages, 100,000 characters.
- A field's actual label may be unfamiliar or mislabeled; the model can classify incorrect values or miss fields. Compare evidence to the source and independently verify supplier/payment details.
- Reference POs are supplied by the reviewer, not independently authenticated. Positive matches cannot prove the invoice is authentic, complete, non-duplicated across systems, or approved.
- The prototype is a review helper, not accounting advice or financial automation. A production system would need comprehensive independent evaluation, OCR/layout models, a secure persistent audit log, identity/access control, robust PDF sandboxing, supplier verification and human approval gates.
- Built with AI-assisted development. No employer deployment or customer validation has been performed.

## Repository layout

```text
invoiceguard/    model.py, engine.py, server.py, benchmark.py, CLI
demo/            original fictional invoices, purchase orders, holdout cases
web/             responsive HTML/CSS/JavaScript
tests/           unittest engineering and HTTP tests
docs/            measured results, limitations
run-windows.bat  local setup + launch
.github/workflows/test.yml  continuous integration
```


## Verified demo evidence

The graphic below is generated from the measured synthetic demo results. It is not a screenshot or production deployment evidence.

![Measured synthetic demo results](docs/verification-evidence.png)
