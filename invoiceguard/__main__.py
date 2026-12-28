import argparse, json
from pathlib import Path
from .engine import analyze, load_document, load_demo_orders

def main():
    p=argparse.ArgumentParser(description="InvoiceGuard AI: local, read-only invoice review")
    p.add_argument("files",nargs="*")
    p.add_argument("--orders",help="Optional purchase-order JSON file")
    p.add_argument("--rules",action="store_true",help="Deterministic alias baseline")
    p.add_argument("--port",type=int,default=8767)
    p.add_argument("--open",action="store_true",help="Open local web UI")
    args=p.parse_args()
    if not args.files:
        from .server import run
        run(args.port,args.open)
        return
    orders=json.loads(Path(args.orders).read_text(encoding="utf-8")) if args.orders else load_demo_orders()
    seen=set()
    for filename in args.files:
        path=Path(filename)
        try:
            result=analyze(load_document(path.name,path.read_bytes()),orders,"rules" if args.rules else "hybrid",seen=seen)
            print(json.dumps({"file":path.name,**result},ensure_ascii=False))
        except (ValueError,OSError) as e:
            print(json.dumps({"file":path.name,"error":str(e)}))
if __name__=="__main__": main()
