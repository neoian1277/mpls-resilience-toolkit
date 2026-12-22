"""Self-contained, offline dashboard for the analysis engine."""
import json


def render_dashboard(topology, report):
    """Return standalone HTML; topology strings are never interpolated into HTML."""
    payload = {
        "routers": list(topology.routers),
        "mpls_candidate_links": sum(link.mpls for link in topology.links),
        "links": [{"a": link.a, "b": link.b, "ab": link.cost_ab,
                   "ba": link.cost_ba, "up": link.up} for link in topology.links],
        **report,
    }
    # JSON is kept in a raw-text script element; escaping < prevents end tags.
    data = json.dumps(payload, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    return TEMPLATE.replace("__MRT_PAYLOAD__", data, 1)


TEMPLATE = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>MPLS Resilience Toolkit — Explorer</title>
<style>
:root{color-scheme:dark;--bg:#080e19;--panel:#101a29;--border:#23334a;--muted:#9aafc4;--ink:#f2f7fb;--mint:#52e0b6;--amber:#ffc56e;--red:#ff7188;--blue:#79b8ff}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 80% 0%,#142d3e 0%,var(--bg) 49%);color:var(--ink);font:14px/1.5 system-ui,sans-serif}
main{max-width:1440px;margin:auto;padding:28px 36px 40px}header{display:flex;gap:16px;align-items:center;justify-content:space-between;margin-bottom:25px}.identity{display:flex;align-items:center;gap:14px}.mark{width:52px;height:52px;border:1px solid #39786e;border-radius:15px;background:#143832;display:grid;place-items:center;font-family:monospace;font-weight:bold;letter-spacing:-4px;font-size:27px;color:var(--mint);padding-right:4px}h1,h2,h3,p{margin:0}h1{font-size:25px;letter-spacing:-.8px;line-height:1.1}h2{font-size:17px;letter-spacing:-.25px}h3{font-size:15px}.sub{color:var(--muted);font-size:12px;margin-top:5px}.status{font:700 11px/1.3 monospace;color:var(--mint);border:1px solid #356259;border-radius:20px;padding:8px 12px;white-space:nowrap}.status::before{content:"● ";color:var(--mint)}
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:13px;margin-bottom:19px}.kpi,.panel{background:linear-gradient(150deg,#142133,#101927);border:1px solid var(--border);border-radius:15px;box-shadow:0 10px 32px #0003}.kpi{padding:17px 19px}.eyebrow{font:700 10px/1.4 monospace;letter-spacing:1.1px;color:var(--muted);text-transform:uppercase}.big{font-size:34px;line-height:1.2;font-weight:750;letter-spacing:-1.5px;margin-top:7px;font-variant-numeric:tabular-nums}.mint{color:var(--mint)}.amber{color:var(--amber)}.blue{color:var(--blue)}.bar{height:5px;margin-top:13px;background:#24354a;border-radius:8px;overflow:hidden}.bar i{display:block;height:100%;background:var(--mint);border-radius:8px}.bar.amber i{background:var(--amber)}
.workspace{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(300px,1fr);gap:16px}.panel{padding:20px;min-width:0}.panelhead{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:12px}.pill{color:var(--muted);border:1px solid var(--border);padding:5px 9px;border-radius:20px;font:11px monospace;white-space:nowrap}.topology{position:relative;background:#0a1320;border:1px solid #202f43;border-radius:11px;overflow:hidden;background-image:radial-gradient(#253348 1px,transparent 1px);background-size:20px 20px}canvas{width:100%;height:350px;display:block}.legend{display:flex;flex-wrap:wrap;gap:15px;font-size:11px;color:var(--muted);margin-top:12px}.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px}.controls{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:12px}label{display:block;font-size:11px;font-weight:700;color:var(--muted);margin-bottom:5px}select{min-width:0;width:100%;background:#0b1523;border:1px solid #34485e;border-radius:8px;padding:10px;color:var(--ink);font:600 13px system-ui}select:focus-visible,button:focus-visible{outline:2px solid var(--mint);outline-offset:2px}.modes{display:flex;gap:7px;margin:13px 0}button{font:700 12px system-ui;border:1px solid #3a5064;border-radius:8px;padding:9px 12px;color:var(--muted);background:#111e2d;cursor:pointer}button[aria-pressed="true"]{border-color:#3fb79a;background:#183c39;color:#80f3d1}button:hover{filter:brightness(1.15)}.result{border-radius:11px;padding:14px;border:1px solid #31594e;background:#102b2c;margin-top:12px;overflow-wrap:anywhere}.result.bad{border-color:#6e4658;background:#301e2c}.result.warn{border-color:#695437;background:#302817}.result strong{display:block;font-size:17px;margin:4px 0}.result small{color:var(--muted)}.facts{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:13px}.facts div{padding:11px;background:#0b1523;border:1px solid #26364b;border-radius:9px;overflow-wrap:anywhere}.facts b{display:block;font-size:14px;margin-top:5px}.note{color:var(--muted);font-size:11px;margin-top:13px}
.audit{margin-top:16px}.tablewrap{max-height:300px;overflow:auto}table{border-collapse:collapse;width:100%;text-align:left;font-size:12px}th{color:var(--muted);font:700 10px monospace;letter-spacing:.7px;text-transform:uppercase;position:sticky;top:0;background:#111d2d}td,th{padding:10px 9px;border-bottom:1px solid #253348;overflow-wrap:anywhere}td:last-child{color:var(--amber)}footer{color:var(--muted);font-size:11px;padding:20px 2px 0}.empty{padding:12px;color:var(--muted)}
@media(max-width:850px){main{padding:20px 16px}.workspace{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:470px){h1{font-size:20px}.status{display:none}.kpi{padding:14px}.big{font-size:26px}.controls,.facts{grid-template-columns:1fr}canvas{height:300px}.panel{padding:14px}}
</style>
</head>
<body>
<main>
<header><div class="identity"><div class="mark" aria-hidden="true">&lt;↗&gt;</div><div><h1>MPLS Resilience Toolkit</h1><p class="sub">Network protection explorer · Offline IGP model</p></div></div><div class="status">OFFLINE ONLY</div></header>
<section class="kpis" aria-label="Coverage summary">
<div class="kpi"><div class="eyebrow">Link protection · LFA</div><div id="linkPct" class="big mint"></div><div id="linkCaption" class="sub"></div><div class="bar"><i id="linkBar"></i></div></div>
<div class="kpi"><div class="eyebrow">Node protection · LFA</div><div id="nodePct" class="big amber"></div><div id="nodeCaption" class="sub"></div><div class="bar amber"><i id="nodeBar"></i></div></div>
<div class="kpi"><div class="eyebrow">Topology</div><div id="routers" class="big blue"></div><div id="links" class="sub"></div></div>
<div class="kpi"><div class="eyebrow">Endpoint observations</div><div id="findings" class="big amber"></div><div id="endpointCaption" class="sub">Review or unknown · not automatic faults</div></div>
</section>
<section class="workspace">
<div class="panel"><div class="panelhead"><h2>Topology &amp; alternate next hops</h2><span class="pill" id="mapLabel">IGP model</span></div><div class="topology"><canvas id="map" role="img" aria-label="Topology diagram; selected primary failure and eligible local alternate neighbors. See protection result for text details."></canvas></div><div class="legend"><span><i class="dot" style="background:#647c96"></i>Active link</span><span><i class="dot" style="background:#ff7188"></i>Selected failure</span><span><i class="dot" style="background:#52e0b6"></i>LFA next hop</span><span><i class="dot" style="background:#79b8ff"></i>Destination</span><span><i class="dot" style="background:#ffc56e"></i>Source</span></div><p class="note">Highlighted alternatives are local next hops, not verified forwarding paths. Dashed gray links are inactive.</p></div>
<div class="panel"><div class="panelhead"><h2>Failure lab</h2><span class="pill">RFC 5286</span></div>
<div class="controls"><div><label for="source">Source router</label><select id="source"></select></div><div><label for="dest">Destination</label><select id="dest"></select></div></div>
<label for="primary">Primary next hop (failure target)</label><select id="primary"></select>
<div class="modes" role="group" aria-label="Failure type"><button id="linkMode" aria-pressed="true">Link failure</button><button id="nodeMode" aria-pressed="false">Node failure</button></div>
<div class="result" id="result" aria-live="polite"><div class="eyebrow">Local repair estimate</div><strong id="verdict"></strong><small id="alternates"></small></div>
<div class="facts"><div><span class="eyebrow">Baseline metric</span><b id="baseline"></b></div><div><span class="eyebrow">After convergence</span><b id="converged"></b></div></div>
<p class="note">Post-convergence reachability is separate from local LFA feasibility. No MPLS labels, hardware repair state or SLA are validated.</p>
</div>
</section>
<section class="panel audit"><div class="panelhead"><h2>MPLS endpoint observations</h2><span id="findingLabel" class="pill"></span></div><div class="tablewrap"><table><thead><tr><th>Router</th><th>Peer</th><th>Adjacency</th><th>Check</th><th>Observed</th><th>Category</th></tr></thead><tbody id="auditRows"></tbody></table></div><p class="note">Missing data stays unknown. BFD down on an inactive link may be expected.</p></section>
<footer>Developed in Zambia · Independent open-source toolkit · Modelled estimates only</footer>
</main>
<script id="data" type="application/json">__MRT_PAYLOAD__</script>
<script>
"use strict";
const data=JSON.parse(document.getElementById("data").textContent), s=data.summary;
const $=id=>document.getElementById(id), put=(id,v)=>{$(id).textContent=String(v)};
const percent=v=>v===null?"N/A":v.toFixed(2)+"%";
put("linkPct",percent(s.link_lfa_percent));put("nodePct",percent(s.node_lfa_percent));
put("linkCaption",s.link_lfa_protected+" / "+s.link_cases+" eligible cases");put("nodeCaption",s.node_lfa_protected+" / "+s.node_cases+" eligible cases");
$("linkBar").style.width=(s.link_lfa_percent||0)+"%";$("nodeBar").style.width=(s.node_lfa_percent||0)+"%";
put("routers",s.routers+" routers");put("links",s.active_links+" / "+s.links+" active links · "+s.unreachable_ordered_pairs+" unreachable pairs");
const assessed=data.mpls_candidate_links>0;
put("findings",assessed?s.mpls_endpoint_findings:"N/A");put("findingLabel",assessed?s.mpls_endpoint_findings+" findings":"Not assessed");
if(!assessed)put("endpointCaption","No MPLS-tagged adjacencies supplied");
for(const f of data.findings){const tr=document.createElement("tr");for(const v of [f.router,f.peer,f.link_up?"Active":"Inactive",f.check==="ldp_sync"?"LDP–IGP sync":"BFD",f.observed,f.category]){const td=document.createElement("td");td.textContent=v;tr.append(td)}$("auditRows").append(tr)}
if(!data.findings.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=6;td.textContent=assessed?"No endpoint findings for supplied MPLS adjacencies.":"Endpoint state not assessed; no MPLS candidate adjacencies supplied.";tr.append(td);$("auditRows").append(tr)}
const src=$("source"),dst=$("dest"),hop=$("primary");let mode="link";
function fill(el,values,preferred){const old=preferred===undefined?el.value:preferred;el.replaceChildren();for(const value of values){const o=document.createElement("option");o.value=value;o.textContent=value;el.append(o)}if(values.includes(old))el.value=old;el.disabled=!values.length}
fill(src,data.routers);
function destinations(preferred){fill(dst,data.routers.filter(x=>x!==src.value),preferred);hops()}
function hops(preferred){fill(hop,data.cases.filter(c=>c.source===src.value&&c.destination===dst.value).map(c=>c.primary),preferred);render()}
src.addEventListener("change",()=>destinations());dst.addEventListener("change",()=>hops());hop.addEventListener("change",render);
for(const m of ["link","node"]){$(m+"Mode").addEventListener("click",()=>{mode=m;for(const n of ["link","node"])$(n+"Mode").setAttribute("aria-pressed",String(n===m));render()})}
function selected(){return data.cases.find(c=>c.source===src.value&&c.destination===dst.value&&c.primary===hop.value)}
function render(){const c=selected(),eligible=c&&(mode==="link"||c.node_failure_eligible),alts=eligible?c[mode+"_lfa"]:[];
let verdict,detail,cls;
if(!c){verdict="Unreachable at baseline";detail="No primary next hop in the active topology.";cls="bad"}
else if(!eligible){verdict="Not an eligible node case";detail="The primary neighbor is the destination itself.";cls="warn"}
else if(alts.length){verdict="Local alternate available";detail="Candidate next hops: "+alts.join(", ");cls=""}
else{verdict="No local alternate found";detail="No neighbor meets the strict local "+mode+" protection conditions.";cls="bad"}
$("result").className="result "+cls;put("verdict",verdict);put("alternates",detail);
put("baseline",c?c.primary_metric:"Unreachable");
const metric=eligible?c["post_"+mode+"_failure_metric"]:null;
put("converged",!eligible?"N/A":metric===null?"Unreachable":"Reachable · "+metric);
put("mapLabel",c?mode==="link"?"Link failure":"Node failure":"Baseline");draw(c,alts)}
function draw(c,alts){const canvas=$("map"),w=canvas.clientWidth,h=canvas.clientHeight,dpr=window.devicePixelRatio||1;canvas.width=w*dpr;canvas.height=h*dpr;const ctx=canvas.getContext("2d");ctx.scale(dpr,dpr);
const layout=new Map(),r=data.routers;const demo={"CORE-A":[.34,.42],"CORE-B":[.66,.42],"PE-NORTH":[.50,.15],"PE-SOUTH":[.33,.78],"PE-EAST":[.81,.78],"PE-WEST":[.15,.15]};
const fixture=r.length===6&&r.every(n=>Object.hasOwnProperty.call(demo,n));
r.forEach((n,i)=>{const a=i*2*Math.PI/r.length-Math.PI/2, p=fixture?demo[n]:[.5+.38*Math.cos(a),.5+.37*Math.sin(a)];layout.set(n,[w*p[0],h*p[1]])});
const isAlt=l=>c&&((l.a===c.source&&alts.includes(l.b))||(l.b===c.source&&alts.includes(l.a)));
const isFailed=l=>c&&(mode==="node"?(l.a===c.primary||l.b===c.primary):((l.a===c.source&&l.b===c.primary)||(l.b===c.source&&l.a===c.primary)));
for(const l of data.links){const [x,y]=layout.get(l.a),[u,v]=layout.get(l.b),failed=isFailed(l),alt=isAlt(l)&&!failed;
ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.strokeStyle=failed?"#ff7188":alt?"#52e0b6":l.up?"#607890":"#334457";ctx.lineWidth=failed||alt?3:1.6;ctx.setLineDash(failed||!l.up?[7,6]:[]);ctx.stroke();ctx.setLineDash([]);
if(r.length<=18){const label=l.ab===l.ba?String(l.ab):l.ab+"→"+l.ba;ctx.font="11px monospace";const mw=ctx.measureText(label).width;ctx.fillStyle="#101b2b";ctx.fillRect((x+u)/2-mw/2-4,(y+v)/2-8,mw+8,16);ctx.fillStyle="#aebfd1";ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillText(label,(x+u)/2,(y+v)/2)}}
const radius=r.length>40?5:r.length>18?9:20;
for(const n of r){const [x,y]=layout.get(n),failed=c&&mode==="node"&&n===c.primary,source=n===src.value,dest=n===dst.value,alt=alts.includes(n);const color=failed?"#ff7188":source?"#ffc56e":dest?"#79b8ff":alt?"#52e0b6":"#8197af";ctx.beginPath();ctx.arc(x,y,radius,0,2*Math.PI);ctx.fillStyle="#111f30";ctx.fill();ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke();
if(r.length<=18){ctx.lineWidth=1.5;ctx.beginPath();ctx.moveTo(x-8,y);ctx.lineTo(x+8,y);ctx.moveTo(x,y-8);ctx.lineTo(x,y+8);ctx.moveTo(x+4,y-4);ctx.lineTo(x+8,y);ctx.lineTo(x+4,y+4);ctx.moveTo(x-4,y-4);ctx.lineTo(x,y-8);ctx.lineTo(x+4,y-4);ctx.stroke();ctx.font="600 11px system-ui";ctx.fillStyle=color;ctx.textAlign="center";ctx.textBaseline="top";const lab=n.length>22?n.slice(0,20)+"…":n;ctx.fillText(lab,Math.max(60,Math.min(w-60,x)),y+radius+8)}}
if(r.length>40){ctx.fillStyle="#aebfd1";ctx.font="11px system-ui";ctx.textAlign="left";ctx.fillText("Dense overview — use the selectors for exact route details.",12,h-9)}}
window.addEventListener("resize",render);
if(data.routers.includes("CORE-A"))src.value="CORE-A";destinations(data.routers.includes("PE-EAST")?"PE-EAST":undefined);hops("CORE-B");
</script>
</body>
</html>'''
