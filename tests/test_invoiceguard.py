import base64, json, io, threading, unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from invoiceguard.engine import analyze,load_document,normalize_money,normalize_value,extract_invoice,validate
from invoiceguard.model import classify_label
from invoiceguard.server import Server
from invoiceguard.benchmark import evaluate
ROOT=Path(__file__).resolve().parent.parent
SAMPLES={x["id"]:x["text"] for x in json.loads((ROOT/"demo"/"samples.json").read_text())}

class EngineTests(unittest.TestCase):
    def test_clean(self):
        result=analyze(SAMPLES["clean"])
        self.assertEqual(result["status"],"MATCHED")
        self.assertEqual(result["fields"]["total"]["value"],"29500.00")
        self.assertEqual(len(result["line_items"]),2)
        self.assertEqual(result["issues"],[])
    def test_total_mismatch(self):
        result=analyze(SAMPLES["total-mismatch"])
        self.assertEqual(result["status"],"BLOCK")
        self.assertIn("total_mismatch",[i["code"] for i in result["issues"]])
    def test_wrong_po(self):
        self.assertEqual(analyze(SAMPLES["wrong-po"])["status"],"BLOCK")
    def test_unknown_po(self):
        result=analyze(SAMPLES["clean"].replace("PO-4401","PO-9999"))
        self.assertEqual(result["status"],"REVIEW")
        self.assertIn("po_missing",[i["code"] for i in result["issues"]])
    def test_bad_line_math(self):
        result=analyze(SAMPLES["clean"].replace("50|300.00","50|301.00"))
        self.assertIn("line_mismatch",[i["code"] for i in result["issues"]])
    def test_bad_line_sum(self):
        result=analyze(SAMPLES["clean"].replace("50|300.00|15000.00","50|200.00|10000.00"))
        self.assertIn("items_mismatch",[i["code"] for i in result["issues"]])
    def test_bad_item_syntax(self):
        result=analyze(SAMPLES["clean"]+"\nITEM|nonsense")
        self.assertEqual(result["status"],"REVIEW")
    def test_conflicting_total(self):
        result=analyze(SAMPLES["clean"]+"\nTotal: 999")
        self.assertIn("conflicting_candidates",[i["code"] for i in result["issues"]])
        self.assertEqual(result["status"],"REVIEW")
    def test_numeric_date(self):
        result=analyze(SAMPLES["ambiguous"])
        self.assertIsNone(result["fields"]["invoice_date"]["value"])
    def test_date_normalization(self):
        self.assertEqual(normalize_value("invoice_date","12 Dec 2026"),"2026-12-12")
    def test_money_exact(self):
        self.assertEqual(normalize_money("₹1,234.05"),"1234.05")
    def test_invalid_money(self):
        for val in ["1,23.45","-1.00","NaN","1.005","1 000"]:
            with self.subTest(val=val), self.assertRaises(ValueError):normalize_money(val)
    def test_unsupported_currency(self):
        self.assertEqual(analyze(SAMPLES["clean"].replace("Currency: INR","Currency: JPY"))["status"],"REVIEW")
    def test_source_evidence(self):
        result=analyze(SAMPLES["clean"])
        for field in result["fields"].values():
            self.assertEqual(field["evidence"],SAMPLES["clean"].splitlines()[field["line"]-1])
            self.assertIn(field["raw_value"],field["evidence"])
    def test_human_edit_provenance(self):
        result=analyze(SAMPLES["clean"],edits={"total":"29501"})
        self.assertEqual(result["fields"]["total"]["method"],"human")
        self.assertEqual(result["fields"]["total"]["raw_value"],"₹29,500.00")
        self.assertEqual(result["fields"]["total"]["value"],"29501.00")
        self.assertEqual(result["status"],"BLOCK")
    def test_invalid_edit(self):
        with self.assertRaises(ValueError):analyze(SAMPLES["clean"],edits={"total":"none"})
    def test_correction_cannot_erase_original_warning(self):
        result=analyze(SAMPLES["ambiguous"],edits={"invoice_date":"2026-04-03","total":"1140"})
        self.assertEqual(result["status"],"REVIEW")
        self.assertIn("conflicting_candidates",[i["code"] for i in result["issues"]])
    def test_duplicate_batch(self):
        seen=set()
        self.assertEqual(analyze(SAMPLES["clean"],seen=seen)["status"],"MATCHED")
        self.assertIn("duplicate_invoice",[i["code"] for i in analyze(SAMPLES["clean"],seen=seen)["issues"]])
    def test_unknown_reference_fields(self):
        with self.assertRaises(ValueError):analyze(SAMPLES["clean"],orders=[1])
    def test_missing_reference_fields(self):
        result=analyze(SAMPLES["clean"],orders=[{"po_number":"PO-4401"}])
        self.assertIn("invalid_po",[i["code"] for i in result["issues"]])
    def test_nlp_unseen_variant(self):
        result=analyze(SAMPLES["unseen"])
        self.assertEqual(result["fields"]["vendor"]["value"],"Cedarline Logistics")
        self.assertEqual(result["fields"]["vendor"]["method"],"nlp")
        self.assertIsNone(analyze(SAMPLES["unseen"],mode="rules")["fields"]["vendor"]["value"])
    def test_training_distractor(self):
        self.assertEqual(classify_label("customer name")[0],"other")
    def test_input_limit(self):
        with self.assertRaises(ValueError):extract_invoice("x"*100001)
    def test_utf8_loading(self):
        self.assertEqual(load_document("invoice.txt","Invoice: ₹1".encode()),"Invoice: ₹1")
    def test_invalid_extension(self):
        with self.assertRaises(ValueError):load_document("x.exe",b"txt")
    def test_pdf_text_layer(self):
        # Construct an original one-page PDF content stream using pypdf, no reportlab dependency.
        from pypdf import PdfWriter
        from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
        writer=PdfWriter();page=writer.add_blank_page(width=300,height=300)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        stream=DecodedStreamObject();stream.set_data(b"BT /F1 12 Tf 20 250 Td (Invoice Number: PDF-1) Tj ET")
        page[NameObject("/Contents")]=writer._add_object(stream)
        buf=io.BytesIO();writer.write(buf)
        self.assertIn("Invoice Number: PDF-1",load_document("test.pdf",buf.getvalue()))
    def test_pdf_without_text(self):
        from pypdf import PdfWriter
        writer=PdfWriter();writer.add_blank_page(width=300,height=300);buf=io.BytesIO();writer.write(buf)
        with self.assertRaisesRegex(ValueError,"No text layer"):load_document("test.pdf",buf.getvalue())

class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),Server)
        cls.base=f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def post(self,path,body,headers=None):
        request=Request(self.base+path,data=json.dumps(body).encode(),headers={"Content-Type":"application/json",**(headers or {})})
        return json.load(urlopen(request,timeout=10))
    def test_home(self):
        with urlopen(self.base+"/",timeout=10) as res:self.assertIn("InvoiceGuard AI",res.read().decode())
    def test_api_analyze(self):
        self.assertEqual(self.post("/api/analyze",{"text":SAMPLES["clean"]})["status"],"MATCHED")
    def test_api_upload(self):
        out=self.post("/api/document",{"name":"invoice.txt","content":base64.b64encode(b"Invoice Number: INV-1").decode()})
        self.assertEqual(out["text"],"Invoice Number: INV-1")
    def test_api_invalid_input(self):
        with self.assertRaises(HTTPError) as err:self.post("/api/analyze",{"text":""})
        self.assertEqual(err.exception.code,400)
    def test_cross_origin_block(self):
        with self.assertRaises(HTTPError) as err:self.post("/api/analyze",{"text":SAMPLES["clean"]},{"Origin":"https://unknown.test"})
        self.assertEqual(err.exception.code,403)
    def test_invalid_host(self):
        with self.assertRaises(HTTPError) as err:self.post("/api/analyze",{"text":SAMPLES["clean"]},{"Host":"unknown.test"})
        self.assertEqual(err.exception.code,403)
    def test_benchmark_api(self):
        with urlopen(self.base+"/api/benchmark",timeout=10) as res:self.assertEqual(json.load(res)["document_count"],14)
    def test_bad_path(self):
        with self.assertRaises(HTTPError) as err:urlopen(self.base+"/wrong",timeout=10)
        self.assertEqual(err.exception.code,404)

if __name__=="__main__":unittest.main()
