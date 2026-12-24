"use strict";
const BASE = config.csvBase;
const endpoints = {companies:"", factories:"/factories", revenue:"/monthly-revenue", events:"/announcements"};
const labels = {master:"共同主檔",companies:"商工",factories:"工廠",revenue:"月營收",events:"重大訊息"};
// a78a547 正式五表。以鍵名排序的 JSON 列做校驗，不依賴後端的回傳順序。
const checksums = {
  master:"b9a5d206312401cda603d5b1d7dd0226edf03a07489ee3b5c106e53f8c53841b",
  companies:"1e3b6f64b8e507098c907d89224a5069672c503379d653f5d188f8024fb5336d",
  factories:"4736ff71ff5f96752a00c56de1a290413c38d475b4826673109f4d500de8c04d",
  revenue:"b69430deb3474460d24d2d5c97f0e4fcc3f2272afa102adb4dd3ab455a5266af",
  events:"a7280286f2f77fc7b1956f0b1c10bef7d881e1273cac6f3fc85c7535f19f6106"
};
async function request(url,kind,signal,timeout=config.timeout) {
  const timer = AbortSignal.timeout(timeout);
  try {
    const r = await fetch(url,{credentials:"omit",cache:"no-store",redirect:"error",
      signal:signal ? AbortSignal.any([timer,signal]) : timer});
    if (!r.ok) throw Error("HTTP "+r.status);
    if (kind==="csv") return await r.text();
    if (!/^application\/json\b/i.test(r.headers.get("content-type")||"")) throw Error("回應不是 JSON");
    return await r.json();
  } catch(e) {
    const detail = timer.aborted ? "連線逾時" : e instanceof SyntaxError ? "JSON 格式錯誤" :
      e instanceof TypeError ? "連線失敗，請檢查服務、網路與 CORS" : e.message;
    throw Error(url+" · "+detail);
  }
}
async function verifyRows(k,rows,api) {
  const fail = msg => {throw Error(labels[k]+"："+msg)};
  if (!Array.isArray(rows)||rows.length!==expected[k]) fail("筆數不符，預期 "+expected[k]+" 筆");
  const canonical = rows.map(row=>{
    if (!row || typeof row!=="object" || Array.isArray(row)) fail("紀錄格式錯誤");
    const fields=Object.keys(row).sort().map(f=>{
      const v=row[f];
      if (api && v==="") fail(f+" 空值應使用 null");
      if (typeof v!=="string" && v!==null &&
          !(typeof v==="number" && (f.endsWith("_twd")?Number.isSafeInteger(v):f.endsWith("_pct")&&Number.isFinite(v))))
        fail(f+" 型態錯誤");
      return [f,String(v??"").replace(/\r\n?/g,"\n")];
    });
    return JSON.stringify(Object.fromEntries(fields));
  });
  const bytes=new TextEncoder().encode(canonical.sort().join("\n"));
  const hash=await crypto.subtle.digest("SHA-256",bytes);
  if (Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,"0")).join("")!==checksums[k])
    fail("欄位、值或資料版本與 a78a547 不符");
  return rows;
}
async function readCSV(k,signal){
  return verifyRows(k,csv(await request(BASE+paths[k],"csv",signal)),false);
}
async function readCsvSnapshot(signal) {
  const pairs=await Promise.all(Object.keys(paths).map(async k=>[k,await readCSV(k,signal)]));
  return validateSnapshot(Object.fromEntries(pairs));
}
function apiRoot(base) {
  if (!base) throw Error("尚未設定 API 網址。請開啟本機整合入口或選擇 CSV 備用展示");
  const u=new URL(base,location.origin);
  if (u.username||u.password||u.search||u.hash||
      !(u.protocol==="https:" || (u.protocol==="http:" && ["127.0.0.1","localhost","[::1]"].includes(u.hostname))))
    throw Error("API 僅支援本機 HTTP 或正式 HTTPS");
  return u.href.replace(/\/$/,"");
}
async function readApiSnapshot(signal,base=config.apiBase) {
  const api=apiRoot(base), root=api+"/companies";
  const master=await verifyRows("master",await request(api+"/company-master","json",signal),true);
  const companies=await verifyRows("companies",await request(root,"json",signal),true);
  const snapshot={master,companies};
  await Promise.all(["factories","revenue","events"].map(async k=>{
    const records=[];
    for (const {company_tax_id:id} of master) {
      const rows=await request(root+"/"+id+endpoints[k],"json",signal);
      if (!Array.isArray(rows)||!rows.length||rows.some(r=>r?.company_tax_id!==id))
        throw Error(labels[k]+" "+id+" 明細缺漏、格式或企業不符");
      records.push(...rows);
    }
    snapshot[k]=await verifyRows(k,records,true);
  }));
  return validateSnapshot(snapshot);
}
