import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const sections = ["Operations", "Shipments", "Customer Chat", "Analytics", "AI Quality Lab"];
const operatorHeaders = () => {
  const key = localStorage.getItem("rescue_operator_key") || "";
  return key ? {"X-Operator-Key": key} : {};
};
const operatorFetch = (url, options={}) => fetch(url,{
  ...options,
  headers:{...operatorHeaders(),...(options.headers||{})},
});

function OperatorLogin(){
  const [key,setKey]=useState(localStorage.getItem("rescue_operator_key")||"");
  function save(){localStorage.setItem("rescue_operator_key",key)}
  return <div className="operator-login"><input type="password" value={key} onChange={e=>setKey(e.target.value)} onBlur={save} placeholder="Operator key"/></div>
}

function App(){
  const [section,setSection]=useState("Operations");
  return <div className="shell">
    <aside><div className="brand">RESCUE <b>IQ</b></div><small>DELIVERY RECOVERY</small>
      <OperatorLogin/>
      <nav>{sections.map(s=> <button key={s} className={section===s?"active":""} onClick={()=>setSection(s)}>{s}</button>)}</nav>
    </aside>
    <main><header><div><small>CONTROL CENTRE</small><h1>{section}</h1></div><span className="status">● Connected</span></header>
      {section==="Operations" && <Operations/>}
      {section==="Shipments" && <Shipments/>}
      {section==="Customer Chat" && <CustomerChat/>}
      {section==="Analytics" && <Analytics/>}
      {section==="AI Quality Lab" && <Lab/>}
    </main>
  </div>
}

function Operations(){
  const [ndr,setNdr]=useState(null), [metrics,setMetrics]=useState(null), [error,setError]=useState("");
  useEffect(()=>{
    Promise.all([operatorFetch("/api/ndr?per_page=50"),operatorFetch("/api/operations/metrics")])
      .then(async ([n,m])=>{if(!n.ok||!m.ok)throw new Error("Live operations data unavailable");setNdr(await n.json());setMetrics(await m.json())})
      .catch(e=>setError(e.message))
  },[]);
  const count=ndr?.data?.length ?? ndr?.total ?? "—";
  const outcomes=metrics?.outcomes||[];
  return <><section className="metrics">
    <Metric label="Open NDR" value={count}/>
    <Metric label="Conversations" value={metrics?.conversations ?? "—"}/>
    <Metric label="Recorded outcomes" value={outcomes.reduce((s,r)=>s+r.n,0)}/>
    <Metric label="Opted out" value={outcomes.filter(r=>r.category==="STOP opt-out").reduce((s,r)=>s+r.n,0)}/>
  </section>{error&&<div className="error">{error}</div>}<section className="grid">
    <div className="card"><h3>Live priority queue</h3>{ndr?.data?.length?<ul>{ndr.data.slice(0,8).map((r,i)=><li key={i}><b>{r.awb||"Unknown AWB"}</b><span>{r.reason_code||"NDR"}</span></li>)}</ul>:<div className="empty">No open NDR rows returned.</div>}</div>
    <div className="card"><h3>Genuine measured outcomes</h3>{outcomes.length?outcomes.map((r,i)=><div className="outcome" key={i}><span>{r.category}</span><b>{r.n}</b></div>):<div className="empty">No measured outcomes recorded.</div>}</div>
  </section></>
}

function Metric({label,value,note}){return <div className="metric"><small>{label}</small><strong>{value}</strong>{note&&<p>{note}</p>}</div>}

function Shipments(){
  const [rows,setRows]=useState([]),[search,setSearch]=useState(""),[status,setStatus]=useState("all"),[selected,setSelected]=useState(null),[error,setError]=useState("");
  const [detail,setDetail]=useState(null);
  const [meta,setMeta]=useState({});
  async function load(){
    setError("");
    const r=await operatorFetch(`/api/ndr/view?per_page=50&search=${encodeURIComponent(search)}&status=${encodeURIComponent(status==="all"?"":status)}`);
    if(!r.ok){setError("Live shipment lookup unavailable");return}
    const d=await r.json();setRows(d.data||[]);setMeta(d);
  }
  async function sync(){setError("");const r=await operatorFetch("/api/ndr/sync",{method:"POST"});if(!r.ok){setError("TMS synchronization unavailable");return}await load()}
  useEffect(()=>{load()},[]);
  async function openRow(row){setSelected(row.awb||row);setDetail(null);const awb=row.awb||row;if(!awb)return;try{const r=await operatorFetch("/api/shipments/"+encodeURIComponent(awb));if(r.ok)setDetail(await r.json())}catch{}}
  async function takeover(active){if(!selected)return;await operatorFetch("/api/operations/takeover",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({awb:selected,active,note:"Operator takeover"})})}
  const filtered=rows.filter(r=>(status==="all"||(r.status||"open")===status)&&JSON.stringify(r).toLowerCase().includes(search.toLowerCase()));
  return <div className="card"><h3>Shipment workspace</h3><div className="toolbar"><input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search AWB or reason"/><select value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All statuses</option><option value="open">Open</option></select><button onClick={load}>Apply</button><button onClick={sync}>Sync open NDR</button></div>
    <small>{meta.open_total!=null?`${meta.total ?? 0} filtered / ${meta.open_total} open total`:"Synchronize to load live NDR data"}</small>
    {error&&<div className="error">{error}</div>}
    {filtered.length?<table className="shiptable"><thead><tr><th>AWB</th><th>Reason</th><th>Status</th><th></th></tr></thead><tbody>{filtered.map((r,i)=><tr key={i}><td>{r.awb||"—"}</td><td>{r.reason_code||"—"}</td><td>{r.status||"open"}</td><td><button onClick={()=>openRow(r)}>Open</button></td></tr>)}</tbody></table>:<div className="empty">No shipments match filters.</div>}
    {selected&&<div className="detail"><h3>Timeline: {selected}</h3>{detail?(<pre>{JSON.stringify({next_attempt:detail.next_attempt,address:detail.address,timeline:detail.timeline||[]},null,2)}</pre>):<p>Loading authoritative shipment state…</p>}<div className="actions"><button onClick={()=>takeover(true)}>Take human control</button><button onClick={()=>takeover(false)}>Resume automation</button></div></div>}
  </div>
}

function CustomerChat(){
  const [awb,setAwb]=useState(""),[cid,setCid]=useState(""),[messages,setMessages]=useState([]),[text,setText]=useState(""),[error,setError]=useState("");
  async function create(){setError("");const r=await operatorFetch("/api/operations/conversations",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({awb})});const d=await r.json();if(!r.ok){setError(d.detail||"Conversation could not start");return}setCid(d.conversation_id);setMessages(d.messages||[])}
  async function send(){if(!cid||!text)return;const r=await fetch(`/api/eval/conversations/${cid}/messages`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text})});const d=await r.json();if(r.ok){setMessages(m=>[...m,{text},{text:d.messages[0]?.text}]);setText("")}else setError(d.detail||"Message failed")}
  return <div className="chat card"><div className="toolbar"><input value={awb} onChange={e=>setAwb(e.target.value)} placeholder="Synthetic AWB"/><button onClick={create}>Start live conversation</button></div>{error&&<div className="error">{error}</div>}<div className="messages">{messages.map((m,i)=><div className={"bubble "+(i%2?"agent":"customer")} key={i}>{m.text}</div>)}</div><div className="composer"><input value={text} onChange={e=>setText(e.target.value)} onKeyDown={e=>e.key==="Enter"&&send()} placeholder="Message"/><button onClick={send}>Send</button></div></div>
}

function Analytics(){return <div className="card"><h3>Measured operations analytics</h3><div className="empty">No externally validated savings or success rates are reported. Live outcome counts are shown on Operations.</div></div>}
function Lab(){const [out,setOut]=useState("");async function run(){const r=await fetch("/api/quality/offline",{method:"POST"});setOut(r.ok?JSON.stringify(await r.json(),null,2):"Offline harness unavailable")}return <div className="card"><h3>AI Quality Lab</h3><p>Offline deterministic checks run locally; no fabricated accuracy score.</p><button onClick={run}>Run offline harness</button>{out&&<pre>{out}</pre>}</div>}

createRoot(document.getElementById("root")).render(<App />);
