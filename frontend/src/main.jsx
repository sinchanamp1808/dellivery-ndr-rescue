import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import "./styles.css";

const nav = ["Operations", "Shipments", "Customer Chat", "Analytics", "AI Quality Lab"];
const chart = [{name:"Mon",value:18},{name:"Tue",value:24},{name:"Wed",value:21},{name:"Thu",value:31},{name:"Fri",value:28},{name:"Sat",value:36},{name:"Sun",value:22}];

function App(){
  const [section,setSection]=useState("Operations");
  const [chat,setChat]=useState([]);
  const [message,setMessage]=useState("");
  const send=()=>{ if(!message.trim())return; setChat(c=>[...c,{from:"customer",text:message},{from:"agent",text:"Agent preview: connect an evaluation conversation to process this message."}]); setMessage(""); };
  return <div className="shell">
    <aside><div className="brand"><b>RESCUE</b><span>IQ</span></div><small>DELIVERY RECOVERY</small>
      <nav>{nav.map(n=><button className={section===n?"active":""} onClick={()=>setSection(n)} key={n}>{n}</button>)}</nav>
      <div className="tenant">Sandbox tenant<br/><b>RESCUE IQ</b></div>
    </aside>
    <main>
      <header><div><small>CONTROL CENTRE</small><h1>{section}</h1></div><span className="status">● System operational</span></header>
      {section==="Operations" && <Operations/>}
      {section==="Shipments" && <Shipments/>}
      {section==="Customer Chat" && <Chat chat={chat} message={message} setMessage={setMessage} send={send}/>}
      {section==="Analytics" && <Analytics chart={chart}/>}
      {section==="AI Quality Lab" && <Lab/>}
    </main>
  </div>
}

function Operations(){
  return <><section className="metrics">
    <Metric label="Open NDR" value="—" note="Live TMS lookup required"/>
    <Metric label="Scheduled" value="—" note="No synthetic success claim"/>
    <Metric label="Resolved" value="—" note="Awaiting measured outcomes"/>
    <Metric label="Opted out" value="—" note="Live TMS state"/>
  </section>
  <section className="grid"><div className="card"><h3>Recovery pipeline</h3><div className="pipeline"><i/><i/><i/><i/><i/></div><p>Connect your tenant API key to populate live shipments.</p></div>
  <div className="card"><h3>Priority interventions</h3><div className="empty">No live shipments loaded</div></div></section></>
}
function Metric({label,value,note}){return <div className="metric"><small>{label}</small><strong>{value}</strong><p>{note}</p></div>}
function Shipments(){return <div className="card"><h3>Shipment workspace</h3><div className="toolbar"><input placeholder="Search AWB"/><select><option>All statuses</option></select></div><div className="empty">Live shipment data is not loaded. This console does not use fabricated records.</div></div>}
function Chat({chat,message,setMessage,send}){return <div className="chat card"><div className="chathead"><b>Customer conversation</b><span>Preview only</span></div><div className="messages">{chat.length?chat.map((m,i)=><div className={"bubble "+m.from} key={i}>{m.text}</div>):<div className="empty">Start a conversation preview</div>}</div><div className="composer"><input value={message} onChange={e=>setMessage(e.target.value)} onKeyDown={e=>e.key==="Enter"&&send()} placeholder="Type a message"/><button onClick={send}>Send</button></div></div>}
function Analytics({chart}){return <div className="grid"><div className="card"><h3>Observed contact volume</h3><p>Sample chart structure only; no reported savings or success rates.</p><ResponsiveContainer width="100%" height={240}><BarChart data={chart}><XAxis dataKey="name"/><YAxis/><Tooltip/><Bar dataKey="value" fill="#20b8a6"/></BarChart></ResponsiveContainer></div><div className="card"><h3>Cost & outcomes</h3><div className="empty">Measured tenant outcomes required</div></div></div>}
function Lab(){return <div className="card"><h3>AI Quality Lab</h3><p>Evaluation harness and baseline tooling are available through backend tests; no performance improvement is claimed.</p><button className="primary">Run local harness</button></div>}

createRoot(document.getElementById("root")).render(<App />);
