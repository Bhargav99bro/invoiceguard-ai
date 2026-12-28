"use strict";
const $=id=>document.getElementById(id);
let samples=[], last=null, baselineValues={};
const names={invoice_number:"Invoice number",invoice_date:"Invoice date",vendor:"Vendor",po_number:"Purchase order",currency:"Currency",subtotal:"Subtotal",tax:"Tax",total:"Total"};
function node(tag,text,cls){const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el;}
async function api(path,body){
  const opts=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
  const res=await fetch(path,opts);const out=await res.json();if(!res.ok)throw new Error(out.error||"Request failed");return out;
}
function selectSample(){
  const s=samples.find(x=>x.id===$("samples").value);if(s){$("source").value=s.text;$("error").textContent="";}
}
function render(data){
  last=data; baselineValues={};
  $("empty").hidden=true;$("result").hidden=false;
  $("status").className="status "+data.status.toLowerCase();
  $("status").textContent=({MATCHED:"✓ MATCHED · all supplied checks passed",REVIEW:"! REVIEW · human verification required",BLOCK:"× BLOCK · reconciliation discrepancy"})[data.status];
  $("count").textContent=Object.values(data.fields).filter(x=>x.value!==null).length+"/8";
  $("mlcount").textContent=Object.values(data.fields).filter(x=>x.method==="nlp").length;
  $("issues-count").textContent=data.issues.length;
  $("issues").replaceChildren();
  if(!data.issues.length)$("issues").append(node("div","No issues detected in these checks.","finding good"));
  for(const i of data.issues)$("issues").append(node("div",i.severity.toUpperCase()+" · "+i.message,"finding "+i.severity));
  $("fields").replaceChildren();
  for(const [key,field] of Object.entries(data.fields)){
    const tr=node("tr");const a=node("td"), b=node("td");
    a.append(node("strong",names[key]||key));const inp=node("input");inp.value=field.value??"";inp.dataset.field=key;inp.setAttribute("aria-label",names[key]||key);inp.placeholder="Missing";
    baselineValues[key]=inp.value; a.append(inp);
    const desc=field.method==="human"?"Human correction":field.method.toUpperCase()+" · "+Math.round((field.confidence??0)*100)+"% score";
    b.append(node("span",desc,"method "+(field.confidence!==null&&field.confidence<.8?"low":"")));
    if(field.evidence)b.append(node("div","Line "+field.line+": "+field.evidence,"evidence"));
    else b.append(node("div","No source evidence found.","evidence"));
    if(field.candidates?.length>1){
      const det=node("details"),sum=node("summary", field.candidates.length+" candidate lines");
      det.append(sum);for(const c of field.candidates)det.append(node("div","Line "+c.line+" · "+c.evidence,"evidence"));b.append(det);
    }
    tr.append(a,b);$("fields").append(tr);
  }
  $("matched").replaceChildren(node("div",data.purchase_order?JSON.stringify(data.purchase_order,null,2):"No unambiguous reference PO.","record"));
  $("items").replaceChildren();
  if(!data.line_items.length)$("items").append(node("div","No ITEM-format lines found. Line item sum not checked.","record"));
  for(const item of data.line_items)$("items").append(node("div",(item.arithmetic_ok?"✓ ":"× ")+item.description+" · "+item.quantity+" × "+item.unit_price+" = "+item.amount+" · line "+item.line,"finding "+(item.arithmetic_ok?"good":"block")));
}
async function run(edits){
  $("run").disabled=true;$("revalidate").disabled=true;$("error").textContent="Analyzing locally…";
  try{const orders=JSON.parse($("orders").value);const r=await api("/api/analyze",{text:$("source").value,orders,mode:$("mode").value,edits});render(r);$("error").textContent="";}
  catch(e){$("error").textContent=e.message;}finally{$("run").disabled=false;$("revalidate").disabled=false;}
}
$("samples").addEventListener("change",selectSample);
$("run").addEventListener("click",()=>run());
$("revalidate").addEventListener("click",()=>{
  const edits={};for(const input of $("fields").querySelectorAll("input")){
    const key=input.dataset.field;
    if(input.value!==baselineValues[key]||last.fields[key].method==="human")edits[key]=input.value;
  }run(edits);
});
$("export").addEventListener("click",()=>{
  if(!last)return;const url=URL.createObjectURL(new Blob([JSON.stringify(last,null,2)],{type:"application/json"}));
  const a=node("a");a.href=url;a.download="invoice-review.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
$("file").addEventListener("change",async()=>{
  const f=$("file").files[0];if(!f)return;
  if(f.size>2_000_000){$("error").textContent="Choose a file under 2 MB.";return;}
  try{const bytes=new Uint8Array(await f.arrayBuffer());let bin="";for(let i=0;i<bytes.length;i+=8192)bin+=String.fromCharCode(...bytes.subarray(i,i+8192));const out=await api("/api/document",{name:f.name,content:btoa(bin)});$("source").value=out.text;$("error").textContent="Loaded text layer. Analyze to continue.";}
  catch(e){$("error").textContent=e.message;}
});
async function init(){
  try{
    samples=await api("/api/samples");$("samples").replaceChildren();
    for(const s of samples){const o=node("option",s.name);o.value=s.id;$("samples").append(o);}
    $("orders").value=JSON.stringify(await api("/api/orders"),null,2);selectSample();
    const b=await api("/api/benchmark");$("benchmark").replaceChildren();
    for(const [key,label] of [["rules","Rules-only exact field recall"],["hybrid","Hybrid exact field recall"]]){
      const c=node("div",undefined,"benchcard");c.append(node("small",label),node("strong",(b[key].field_recall*100).toFixed(1)+"%"),node("small",b[key].field_correct+" / "+b.field_count+" expected fields"));$("benchmark").append(c);
    }
    $("benchmark").append(node("p",b.document_count+" held-out synthetic invoices · hybrid status agreement "+b.hybrid.status_correct+"/"+b.document_count+" · inspect docs/benchmark.json for failures.","benchdetail"));
  }catch(e){$("error").textContent=e.message;}
}
init();
