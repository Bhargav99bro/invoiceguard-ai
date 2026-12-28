"""Train a small local NLP label classifier from original synthetic examples.

No invoice identities, values or held-out benchmark rows are used to train it.
"""
import re
from functools import lru_cache
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression

ALIASES = {
    "invoice_number": ["invoice number", "invoice no", "invoice id", "invoice reference", "invoice #", "inv number", "inv no", "inv id", "bill no", "bill number", "document no", "document number"],
    "invoice_date": ["invoice date", "date issued", "issue date", "issued on", "billing date", "bill date", "date of invoice", "document date", "dated", "invoice issued"],
    "vendor": ["vendor", "supplier", "seller", "vendor name", "supplier name", "sold by", "billed by", "from company", "seller name", "issuer", "merchant name", "company issuing invoice"],
    "po_number": ["purchase order", "purchase order number", "purchase order reference", "po number", "po no", "po id", "po reference", "purchase ref", "po #", "order reference"],
    "currency": ["currency", "currency code", "invoice currency", "settlement currency", "billing currency", "payment currency", "transaction currency", "currency type"],
    "subtotal": ["subtotal", "sub total", "net amount", "net total", "taxable value", "amount before tax", "pre tax total", "total before tax", "net subtotal", "exclusive amount", "net payable before tax"],
    "tax": ["tax", "total tax", "sales tax", "gst", "gst total", "vat", "vat total", "tax amount", "tax value", "gst amount", "vat amount", "tax charged"],
    "total": ["total", "grand total", "amount payable", "amount due", "total due", "invoice total", "total payable", "gross total", "payment due", "balance due", "total incl tax", "gross amount"],
    "other": ["ship to", "bill to", "customer name", "buyer", "due date", "delivery date", "email", "phone", "tax identification number", "gstin", "vat registration", "bank account", "address", "terms", "payment terms", "description", "discount", "shipping", "account no", "notes", "prepared by", "contact person", "quantity", "unit price", "line total", "tax rate", "payment method", "invoice status", "delivery location", "payment reference", "order date", "credit amount"]
}

def normalize_label(label):
    return re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()

# Explicit alias lookup is a deterministic baseline; unseen variations go to ML.
EXACT = {normalize_label(a): field for field, aliases in ALIASES.items() for a in aliases}

@lru_cache(maxsize=1)
def classifier():
    x, y = [], []
    for field, aliases in ALIASES.items():
        for alias in aliases:
            normalized = normalize_label(alias)
            x.append(normalized)
            y.append(field)
            # Training augmentations are label-only, not test data.
            for prefix, suffix in [("field ", ""), ("", " details"), ("", " value")]:
                x.append(prefix + normalized + suffix)
                y.append(field)
    model = Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)),
        ("classifier", LogisticRegression(C=12, max_iter=1000, class_weight="balanced", random_state=21))
    ])
    model.fit(x,y)
    return model

def classify_label(label, mode="hybrid"):
    key = normalize_label(label)
    if not key:
        return None
    if key in EXACT:
        return EXACT[key], 1.0, "alias"
    if mode == "rules":
        return None
    model = classifier()
    p = model.predict_proba([key])[0]
    ranked = sorted(zip(model.classes_,p),key=lambda pair:pair[1],reverse=True)
    field, score = ranked[0]
    if score < 0.42 or score-ranked[1][1]<0.13:
        return None
    return str(field), float(score), "nlp"
