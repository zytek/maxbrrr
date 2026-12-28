"""Public application contracts and private, ordered Chromium checks.

Only CASES is presented to the model. The probe expressions are evaluated in
the disposable browser after the application has loaded, in dictionary order.
"""

GRADER = "application-v2"
GRADERS = ("application-v1", GRADER)

LEDGER = "app-ledger"
WAREHOUSE = "app-warehouse"
SCHEDULER = "app-scheduler"
PHYSICS = "app-physics"
NETWORK = "app-network"
ILLUSTRATION = "app-illustration"

_CSV = """id,area,month,amount
r1, east ,1,80.25
r2,WEST,2,70
r1,West,1,900
r3,East,2,-10.25
r4,North,2,10
r5,west,1,20
r6,west,1,N/A"""

_COMMON = """Build index.html as one self-contained offline application using inline HTML,
CSS and JavaScript. No external resources, network, libraries or other files.
Make a polished, legible interface for a 1280 by 800 viewport. Keep every required
element visible and usable in that viewport. Use the specified DOM IDs exactly.
Update synchronously after each action, including changes to SVG geometry.
Use real buttons and visible text for outputs. No animations or transitions on
measured values. Handle invalid actions without crashing or logging errors.

"""

CASES = {
    LEDGER: _COMMON
    + """Build a sales dashboard. Initialize textarea #csv with the following CSV and
calculate on load and on #apply click. The first line is a header. Ignore blank
lines. Split on commas without quoting. Trim each field. For repeated IDs retain
only the first occurrence, even if invalid. Count later occurrences as duplicates.
Accept only East and West (case insensitive), month 1 or 2 and signed decimal
amounts with digits before the decimal point and at most two fractional digits.
Zero is valid. Count other rows as rejected. Sum exact cents including refunds.

Render a table with rows #east, #west and #total containing four cells each.
Show the title-case name, month 1, month 2 and combined amount. Use plain signed
decimal numbers with two fractional digits and no plus sign for nonnegative totals.
Show integer row counts #accepted, #duplicates and #rejected.
Draw a labeled SVG chart #bars with horizontal rects #eastBar and #westBar.
Widths must be proportional to absolute combined amounts, with the largest
nonzero bar at least 100 pixels wide. Use a common zero axis with negative
bars to the left, positive to the right, and zero-width bars for zero totals.
Keep the chart finite and on screen when there are no accepted rows.

"""
    + _CSV,
    WAREHOUSE: _COMMON
    + """Build a turn-based warehouse dispatcher. Draw a 5 by 3 grid of buttons
#cell-X-Y indexed from (0,0) top left. The shelves at (1,0), (1,1) and (3,2)
are blocked. Start at the inbound dock (0,0) with an empty forklift. Mark the
forklift's current cell with a visible symbol and aria-current="true" there only.
Show #moves (successful steps) and #remaining (length of the planned route).
Click any open destination cell to plan a shortest orthogonal obstacle-free path.
A blocked destination preserves the existing plan. #advance walks one step.
A manual Arrow key cancels the plan, then moves one cell if legal. Ignore
moves into shelves or off the board. Ignore advance with no route.

Show inbound FIFO stock #stock as comma-separated batch IDs A7,B4,C9 initially.
#load takes one oldest batch at the inbound dock only when empty. #ship delivers
it only at the outbound dock (4,0). Show #cargo (one ID), #sent (ordered
comma-separated delivery list). Use a dash - for each empty value. Invalid stock
actions have no effect. #reset restores the initial position, stock and counters.""",
    SCHEDULER: _COMMON
    + """Build a year-end production board. Show six consecutive one-hour lanes
#slot-0 through #slot-5 starting 2026-12-31 20:00 UTC. In each lane, #time-N
shows local start as YYYY-MM-DD HH:MM (24 hour). Select #zone has values 0,
330 and -210 for fixed offsets in minutes from UTC. Default to 0. Changing zone
relabels the lanes without moving the jobs.

Draggable one-hour cards #cut, #weld and #pack start inside slots 0, 2 and 5.
Always keep cut strictly before weld strictly before pack. Exactly one job may
occupy a lane. Support native HTML dragstart on a card, dragover and drop on a
lane with a shared DataTransfer. Cancel dragover for valid targets. Reject moves
to an occupied lane or out of sequence without changing the schedule. Display
#status with exactly ready initially, moved after success or blocked after refusal.
#undo reverses one successful move at a time (set ready). Blocked moves never
enter history. When history is empty undo is harmless. #reset restores initial
positions, UTC, ready status and empty history.""",
    PHYSICS: _COMMON
    + """Build a deterministic, step-driven gravity lab. Use an SVG #arena with
viewBox="0 0 160 120" and visible circle #ball of radius 10. Axes point right
and down. Begin at (85,25) with velocity (60,-20) in units per second.
Range #gravity spans 0..200 (step 1, default 120). Range #bounce spans
0..1 (step 0.1, default 0.8). Apply their current values to future steps only.
#step advances one 0.1 second tick, #burst advances exactly 50 ticks.
Each tick update vy += gravity*0.1, then advance x and y by the new velocity
times 0.1. On either axis if the center goes strictly outside the legal interval
[10,150] horizontally or [10,110] vertically, mirror its overshoot back inside
and multiply that velocity by minus bounce. Resolve both axes independently.
Count each reflected axis once. Keep full precision internally.

Set SVG cx and cy on #ball. Show plain numbers #vx and #vy for current velocity,
#ticks and #hits for counts. Positions and velocities must be accurate to 0.001.
No autoplay. #reset restores the starting state including default controls.""",
    NETWORK: _COMMON
    + """Build a weighted network editor. Draw an SVG #map with four labeled,
clickable circles #A, #B, #C, #D in a rectangular layout (A B above C D).
Use direct SVG coordinates with no transforms. Start with undirected edges
AB=3, AC=1, BD=1 and CD=3. Draw each connection center to center as one
line #edge-XY (X alphabetically before Y) behind the nodes. Show edge costs.
Click two distinct nodes in sequence to edit that edge. Use number input #weight
to set an integer cost from 1 to 20, or 0 to delete. Entering other values leaves
the graph unchanged. Clear the node selection after each pair.

Show the minimum-cost A to D simple path as contiguous letters in #route and
the integer sum in #cost. Break ties by lexicographically smallest path string.
Mark exactly the path's SVG lines with class active and a visibly distinct stroke.
Show - in both fields when disconnected. #save writes the current graph as a
JSON object mapping canonical edge names to positive integer weights into
textarea #snapshot. #restore loads edited JSON from this textarea, replacing all
edges and recomputing the route. Invalid JSON, arrays, noncanonical or unknown
names, loops or invalid weights must leave the entire prior graph intact.""",
    ILLUSTRATION: _COMMON
    + """Draw a detailed original railway station scene using inline SVG #scene
with viewBox="0 0 800 400", rendered at least 720 pixels wide. All coordinates
below refer to that viewBox. Use untransformed SVG primitives with the requested
IDs and numeric geometry attributes. Use opaque fills, distinct contrasting
colors and additional scenery and details without obscuring the specified parts.

Draw a full-size rect #sky, a circle #sun in the upper left and a pair of white
clouds #cloud1 and #cloud2 made of grouped SVG shapes, above the train. On the
right draw a rect #station entirely right of x=580 topped with a triangular
polygon #roof spanning its width. Add a visible station name as text #name
within the building. A horizontal line #rail runs from (0,340) to (800,340).
Draw a locomotive with a rounded rect #body spanning x=100..520 and y=215..300,
a raised rect #cab touching its top, a contrasting rect #window inside the cab
and two distinct equal-radius circle wheels #front and #rear. Each wheel has
radius 28..42, horizontally contained in the body span, tangent to the rail,
and overlaps the body. The wheels must be painted in front of the body.
Use a visible circle #lamp on the body. Keep wheels, window, station name and
lamp exposed. HTML button #night toggles the sky and lamp fill colors, hides
the sun at night and restores the original colors and sun by day. Start by day.""",
}

_STYLE = """
*{box-sizing:border-box}body{margin:0 auto;padding:32px;max-width:1080px;
background:#f1f3f5;color:#182538;font:17px system-ui}
main{background:white;border-radius:20px;padding:26px;box-shadow:0 12px 40px #19305012}
h1{font-size:30px;letter-spacing:-.04em;margin:0 0 20px}
button,input,textarea,select{font:inherit;border:1px solid #aac2d0;border-radius:8px;
padding:8px;background:#fff;color:#152842}button{background:#e2ebfb;cursor:pointer}
button:hover{background:#c9dcf9}button:focus{outline:2px solid #0869c9}
input[type=range]{accent-color:#305ab8}b,output,td{text-align:right;font-variant-numeric:tabular-nums}
table{width:100%;margin:12px auto;border-spacing:0}td,th{padding:5px;border-bottom:1px solid #d5dfe6}
th{text-align:left}textarea{width:100%;font:15px monospace}svg{display:block;margin:auto}
"""


def _page(title: str, markup: str, script: str) -> str:
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>'
        + title
        + "</title><style>"
        + _STYLE
        + "</style><main><h1>"
        + title
        + "</h1>"
        + markup
        + "</main><script>const el=id=>document.getElementById(id);"
        + script
        + "</script></html>"
    )


_REFERENCE = {
    LEDGER: _page(
        "Quarter desk / Sales",
        '<textarea aria-label="CSV" id="csv" rows="8">'
        + _CSV
        + """</textarea><button id="apply">Apply</button>
        Accepted <b id="accepted"></b> · Duplicates <b id="duplicates"></b> · Rejected <b id="rejected"></b>
        <table><thead><tr><th>Area</th><th>Jan</th><th>Feb</th><th>Total</th></tr></thead><tbody id="rows"></tbody></table>
        <svg id="bars" width="600" height="90" viewBox="0 0 600 90">
        <path d="M325 0V90" stroke="#333"/>
        <text x="0" y="25">East</text><text x="0" y="70">West</text>
        <rect y="6" height="26" id="eastBar" fill="#187965"/>
        <rect y="51" height="26" id="westBar" fill="#2860ae"/></svg>""",
        r"""
function calculate(){
 const seen=new Set(), totals={east:[0,0],west:[0,0]};
 let duplicates=0,accepted=0,rejected=0;
 for(const line of el('csv').value.split('\n').slice(1)){
   if(!line.trim())continue;
   let [id,area,month,amount]=line.split(',').map(s=>s.trim());
   if(seen.has(id)){duplicates++;continue}
   seen.add(id);
   area=area?.toLowerCase();
   if(!Object.hasOwn(totals,area)||!/^[12]$/.test(month)||!/^[-+]?\d+(\.\d{1,2})?$/.test(amount)){
     rejected++;continue;
   }
   totals[area][month-1]+=Math.round(Number(amount)*100);accepted++;
 }
 for(let [k,v] of Object.entries({duplicates,accepted,rejected}))el(k).textContent=v;
 const {east,west}=totals;
 totals.total=east.map((x,i)=>x+west[i]);
 el('rows').innerHTML=Object.entries(totals).map(([k,[a,b]])=>
   '<tr id="'+k+'"><th>'+k[0].toUpperCase()+k.slice(1)+'</th>'+
   [a,b,a+b].map(v=>'<td>'+(v/100).toFixed(2)+'</td>').join('')+'</tr>').join('');
 const scale=245/(Math.max(...[east,west].map(([a,b])=>Math.abs(a+b)))||1);
 for(const [k,[a,b]] of Object.entries({east,west})){
   const amount=(a+b)*scale;
   el(k+'Bar').setAttribute('x',325+Math.min(0,amount));
   el(k+'Bar').setAttribute('width',Math.abs(amount));
 }
}
el('apply').onclick=calculate;calculate();
""",
    ),
    WAREHOUSE: _page(
        "Crossdock / Dispatch",
        """<style>#floor{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;padding:18px 0}
#floor button{height:92px}#floor [aria-current=true]{background:#08775e;color:white}
#floor button:disabled{background:#31415a;color:white}</style>
Inbound <b id="stock"></b> · Cargo <b id="cargo"></b> · Sent <b id="sent"></b>
<div id="floor"></div>
<button id="advance">Advance</button> <button id="load">Load</button>
<button id="ship">Ship</button> <button id="reset">Reset</button>
Moves <b id="moves"></b> · Route <b id="remaining"></b>
<p>Choose a destination or use the arrow keys.</p>""",
        """
const cells=[],blocked=[1,6,13];
let position,path,moves,stock,cargo,sent;
function neighbors(p){
 return [p-5,p+5,p%5?p-1:-1,p%5<4?p+1:-1].filter(n=>n>=0&&n<15&&!blocked.includes(n))
}
function plan(destination){
 if(blocked.includes(destination))return;
 const queue=[[position,[]]],seen=new Set();
 while(queue.length){
   const [here,steps]=queue.shift();
   if(here===destination){path=steps;draw();return}
   if(seen.has(here))continue;
   seen.add(here);
   for(const n of neighbors(here))queue.push([n,[...steps,n]]);
 }
}
for(let i=0;i<15;i++){
 const node=document.createElement('button');node.id='cell-'+i%5+'-'+Math.floor(i/5);
 node.disabled=blocked.includes(i);node.onclick=()=>plan(i);
 el('floor').append(node);cells.push(node);
}
function draw(){
 cells.forEach((c,i)=>{
   c.setAttribute('aria-current',String(i===position));
   c.textContent=i===position?'Forklift':c.disabled?'Shelf':i===0?'IN':i===4?'OUT':'·';
 });
 for(const [k,v] of Object.entries({stock,sent,cargo,moves,remaining:path.length}))
   el(k).textContent=String(v)||'-';
}
el('advance').onclick=()=>{if(path.length){position=path.shift();moves++;draw()}};
window.onkeydown=e=>{
 let d={ArrowRight:1,ArrowLeft:-1,ArrowUp:-5,ArrowDown:5}[e.key];
 if(!d)return;e.preventDefault();path=[];
 if(neighbors(position).includes(position+d)){position+=d;moves++}
 draw();
};
el('load').onclick=()=>{if(!position&&!cargo&&stock.length)cargo=stock.shift();draw()};
el('ship').onclick=()=>{if(position===4&&cargo){sent.push(cargo);cargo=''}draw()};
el('reset').onclick=()=>{position=moves=0;path=[];stock=['A7','B4','C9'];cargo='';sent=[];draw()};
el('reset').click();
""",
    ),
    SCHEDULER: _page(
        "Assembly / Shift plan",
        """<style>#board{display:grid;grid-template-columns:repeat(6,1fr);gap:6px;margin:20px 0}
#board section{padding:16px;background:#edf3f7;border-radius:8px;min-height:180px}
article{background:#006456;color:white;padding:14px;border-radius:8px;margin-top:18px;cursor:grab}</style>
<label>Local time <select id="zone"><option value="0">UTC</option>
<option value="330">UTC+5:30</option><option value="-210">UTC−3:30</option></select></label>
<div id="board"></div><button id="undo">Undo</button> <button id="reset">Reset</button>
<output id="status"></output>""",
        """
let jobs=[0,2,5],previous=[];
function draw(status){
 el('status').textContent=status;el('board').replaceChildren();
 for(let n=0;n<6;n++){
   const lane=document.createElement('section');lane.id='slot-'+n;
   const stamp=new Date(Date.UTC(2026,11,31,20+n,Number(el('zone').value)));
   lane.innerHTML='<span id="time-'+n+'">'+stamp.toISOString().slice(0,16).replace('T',' ')+'</span>';
   const index=jobs.indexOf(n);
   if(index>=0){
    const card=document.createElement('article');
    card.draggable=true;card.id=card.textContent=['cut','weld','pack'][index];
    card.ondragstart=e=>e.dataTransfer.setData('text/plain',String(index));
    lane.append(card);
   }
   lane.ondragover=e=>e.preventDefault();
   lane.ondrop=e=>{
    e.preventDefault();
    const next=jobs.slice();
    next[Number(e.dataTransfer.getData('text/plain'))]=n;
    if(next[0]<next[1]&&next[1]<next[2]){previous.push(jobs);jobs=next;draw('moved')}
    else draw('blocked');
   };
   el('board').append(lane);
 }
}
el('zone').onchange=()=>draw(el('status').textContent);
el('undo').onclick=()=>{jobs=previous.pop()||jobs;draw('ready')};
el('reset').onclick=()=>{el('zone').value=0;jobs=[0,2,5];previous=[];draw('ready')};
draw('ready');
""",
    ),
    PHYSICS: _page(
        "Kinetics / Bounce lab",
        """<svg id="arena" viewBox="0 0 160 120" width="510">
<rect width="160" height="120" fill="#192d4a"/>
<path d="M0 60H160M80 0V120" stroke="#648495" stroke-dasharray="2 2"/>
<circle id="ball" r="10" fill="#f3c253"/></svg>
<p><label>Gravity <input type="range" id="gravity" min="0" max="200" step="1"></label>
<label>Bounce <input type="range" id="bounce" min="0" max="1" step="0.1"></label></p>
<button id="step">Step</button> <button id="burst">50 ticks</button> <button id="reset">Reset</button>
Velocity (<b id="vx"></b>, <b id="vy"></b>) · Ticks <b id="ticks"></b> · Hits <b id="hits"></b>""",
        """
let p,v,ticks,hits;
function render(){
 el('ball').setAttribute('cx',p[0]);el('ball').setAttribute('cy',p[1]);
 for(const [k,n] of Object.entries({ticks,hits,vx:v[0].toFixed(4),vy:v[1].toFixed(4)}))
   el(k).textContent=n;
}
function tick(){
 ticks++;v[1]+=Number(el('gravity').value)/10;
 for(let a=0;a<2;a++){
   p[a]+=0.1*v[a];
   const edge=a===0?150:110;
   if(p[a]<10||p[a]>edge){
     p[a]=2*(p[a]<10?10:edge)-p[a];
     v[a]*=-Number(el('bounce').value);hits++;
   }
 }
}
el('step').onclick=()=>{tick();render()};
el('burst').onclick=()=>{for(let i=0;i<50;i++)tick();render()};
el('reset').onclick=()=>{
 el('gravity').value=120;el('bounce').value=0.8;
 ticks=hits=0;p=[85,25];v=[60,-20];render()
};
el('reset').click();
""",
    ),
    NETWORK: _page(
        "Signals / Route editor",
        """<style>#map line{stroke:#778a9a;stroke-width:2}#map .active{stroke:#087854;stroke-width:4}
#map text{pointer-events:none;text-anchor:middle;font-size:10px}
#map circle{fill:#fff;stroke:#174663;cursor:pointer}#map circle.selected{fill:#fbd47c}</style>
<label>Weight (0 deletes) <input type="number" id="weight" value="2"></label>
A → D <output id="route"></output> · Cost <output id="cost"></output>
<svg id="map" width="540" viewBox="0 0 300 200"></svg>
<textarea aria-label="Snapshot" id="snapshot"></textarea>
<button id="save">Save</button> <button id="restore">Restore</button>""",
        """
const points={A:[60,40],B:[240,40],C:[60,160],D:[240,160]};
let graph={AB:3,AC:1,BD:1,CD:3},selected='';
const pair=(a,b)=>a<b?a+b:b+a;
function render(){
 let path='-',best=Infinity;
 function visit(route,cost){
  const here=route.at(-1);
  if(here==='D'){
   if(cost<best || cost===best && route<path){best=cost;path=route}
   return;
  }
  for(const node in points){
   const value=graph[pair(here,node)];
   if(value&&!route.includes(node))visit(route+node,cost+value)
  }
 }
 visit('A',0);el('route').textContent=path;el('cost').textContent=path==='-'?'-':best;
 const map=el('map');map.replaceChildren();
 function shape(tag,attrs,label=''){
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
  node.textContent=label;map.append(node);return node
 }
 for(const [key,cost] of Object.entries(graph)){
  const [a,b]=key,[x1,y1]=points[a],[x2,y2]=points[b];
  shape('line',{id:'edge-'+key,x1,y1,x2,y2,
   class:path.includes(key)||path.includes(b+a)?'active':''});
  shape('text',{x:x1*.4+x2*.6+6,y:y1*.4+y2*.6-4},cost);
 }
 for(const [name,[x,y]] of Object.entries(points)){
  let n=shape('circle',{id:name,cx:x,cy:y,r:15,class:name===selected?'selected':''});
  n.onclick=()=>{
    if(!selected||selected===name){selected=name;n.classList.add('selected');return}
    const edge=pair(selected,name),cost=el('weight').valueAsNumber;
    selected='';
    if(cost===0)delete graph[edge];
    else if(Number.isInteger(cost)&&cost>=1&&cost<=20)graph[edge]=cost;
    render()
  };
  shape('text',{x,y:y+3},name);
 }
}
el('save').onclick=()=>el('snapshot').value=JSON.stringify(graph);
el('restore').onclick=()=>{
 let data;
 try{data=JSON.parse(el('snapshot').value)}catch{return}
 if(data&&typeof data==='object'&&!Array.isArray(data)&&
  Object.entries(data).every(([k,v])=>/^[A-D]{2}$/.test(k)&&k[0]<k[1]&&Number.isInteger(v)&&v>=1&&v<=20)){
   graph=data;selected='';render()
 }
};
render();
""",
    ),
    ILLUSTRATION: _page(
        "Westbound / Station 12",
        """<svg id="scene" viewBox="0 0 800 400" width="900">
<rect id="sky" width="800" height="400" fill="#a2d8ea"/>
<circle id="sun" cx="105" cy="68" r="42" fill="#ffcc57"/>
<g id="cloud1" fill="white"><ellipse cx="355" cy="62" rx="70" ry="15"/>
<circle cx="342" cy="52" r="26"/><circle cx="372" cy="54" r="20"/></g>
<g id="cloud2" fill="white"><ellipse cx="590" cy="81" rx="57" ry="12"/>
<circle cx="580" cy="73" r="20"/><circle cx="600" cy="72" r="14"/></g>
<path d="M0 216L140 137 357 215 525 118 800 225V400H0Z" fill="#80ae92"/>
<path d="M0 248Q218 159 480 243T800 209V400H0Z" fill="#4a806f"/>
<rect id="station" x="606" y="185" width="162" height="155" fill="#fff1d2"/>
<polygon id="roof" points="593,185 687,125 781,185" fill="#993524"/>
<text id="name" x="687" y="226" fill="#523b25" text-anchor="middle" font-weight="bold">WESTHAVEN</text>
<path d="M660 340V258H712V340" fill="#234260"/>
<path d="M616 260H650V309H616Z M722 260H757V309H722Z" fill="#9cdaf6"/>
<rect x="0" y="340" width="800" height="60" fill="#9d805e"/>
<path d="M0 365H800" stroke="#5d4834" stroke-width="26" stroke-dasharray="8 21"/>
<path d="M0 370H800" stroke="#152842" stroke-width="6"/>
<line id="rail" x1="0" x2="800" y1="340" y2="340" stroke="#152842" stroke-width="5"/>
<rect id="cab" x="138" y="130" width="131" height="85" fill="#c45036"/>
<rect id="window" x="154" y="143" width="99" height="59" rx="6" fill="#ecf8ff"/>
<path d="M127 129H279" stroke="#683627" stroke-width="10"/>
<path d="M423 215V171H416V154H470V171H464V215" fill="#273446"/>
<rect id="body" x="100" y="215" width="420" height="85" rx="18" fill="#ae362f"/>
<path d="M118 242H453" stroke="#ffd885" stroke-width="6"/>
<text x="298" y="280" text-anchor="middle" font-weight="bold" fill="#fff4e8">Nº 12</text>
<circle id="lamp" cx="489" cy="245" r="17" fill="#e2a53a"/>
<circle id="rear" cx="176" cy="305" r="35" fill="#273446"/>
<circle id="front" cx="442" cy="305" r="35" fill="#273446"/>
<path d="M176 305H442" stroke="#f4af71" stroke-width="8"/>
</svg><p><button id="night">Switch to night</button></p>""",
        """
let dark=false;
el('night').onclick=()=>{
 dark=!dark;
 el('sky').setAttribute('fill',dark?'#122542':'#a2d8ea');
 el('sun').style.display=dark?'none':'';
 el('lamp').setAttribute('fill',dark?'#fffca4':'#e2a53a');
 el('night').textContent=dark?'Switch to day':'Switch to night';
};
""",
    ),
}

MUTATIONS = {
    LEDGER: ("Math.abs(amount)", "0", "challenge_bars"),
    WAREHOUSE: ("stock.shift()", "stock.pop()", "challenge_fifo"),
    SCHEDULER: ("next[1]<next[2]", "next[1]!==next[2]", "challenge_dependency"),
    PHYSICS: ("2*(p[a]<10?10:edge)-p[a]", "p[a]<10?10:edge", "challenge_reflection"),
    NETWORK: ("cost<best", "best===Infinity", "challenge_shortest"),
    ILLUSTRATION: (
        'cy="305" r="35" fill="#273446"/>\n<path',
        'cy="299" r="35" fill="#273446"/>\n<path',
        "challenge_tangent",
    ),
}


def reference(case: str) -> str:
    return _REFERENCE[case]


def partial(case: str) -> str:
    old, new, _ = MUTATIONS[case]
    page = reference(case)
    if old == new or page.count(old) != 1:
        raise ValueError("Invalid application mutation")
    return page.replace(old, new)


# These helpers live in an expression-local closure. Model output never supplies JS
# to the controller. A missing element is a failed check, not an aborted suite.
_HELPERS = """
const get=id=>document.getElementById(id);
const text=id=>get(id).textContent.trim();
const attr=(id,key)=>Number(get(id).getAttribute(key));
const box=id=>get(id).getBoundingClientRect();
const style=id=>getComputedStyle(get(id));
const visible=id=>{
 const r=box(id);
 return r.width>0&&r.height>0&&r.top>=-1&&r.left>=-1&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1&&
 get(id).checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
};
const shown=(...ids)=>ids.every(visible);
const reachable=id=>{
 const node=get(id),r=box(id);
 return visible(id)&&!node.closest('[inert]')&&
 [[.5,.5],[.2,.5],[.8,.5],[.5,.2],[.5,.8]].some(([x,y])=>
 node.contains(document.elementFromPoint(r.left+r.width*x,r.top+r.height*y)));
};
const click=id=>{
 const node=get(id);
 if(node.matches(':disabled'))return;
 if(!reachable(id))throw Error();
 if(node instanceof HTMLElement)node.click();
 else node.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
};
const input=(id,v)=>{
 const node=get(id);
 if(!reachable(id)||node.matches(':disabled')||node.readOnly)throw Error();
 node.value=v;
 for(const type of ['input','change'])node.dispatchEvent(new Event(type,{bubbles:true}));
};
const near=(x,y)=>Number.isFinite(x)&&Math.abs(x-y)<0.0011;
const fill=id=>visible(id)&&!['none','transparent','rgba(0, 0, 0, 0)'].includes(style(id).fill)&&+style(id).fillOpacity>0;
"""
_COUNTS = "const counts=(a,d,r)=>[text('accepted'),text('duplicates'),text('rejected')].join()=== [a,d,r].join();"
_LEDGER_HELP = (
    """
const row=(id,expected)=>visible(id)&&
 Array.from(get(id).cells,x=>x.textContent.trim()).join('|')===expected;
"""
    + _COUNTS
    + """
const apply=csv=>{input('csv','id,area,month,amount\\n'+csv);click('apply')};
const bars=(e,w)=>{
 const a=box('eastBar'),b=box('westBar'),chart=box('bars');
 const axis=(r,n)=>n<0?r.right:r.left;
 return ['eastBar','westBar'].every(id=>get(id).matches('svg#bars rect')&&fill(id))&&
 Math.max(a.width,b.width)>=99.9&&Math.abs(a.width/b.width-Math.abs(e/w))<.015&&
 Math.abs(axis(a,e)-axis(b,w))<1&& (a.bottom<=b.top||b.bottom<=a.top)&&
 [a,b].every(r=>r.left>=chart.left-1&&r.right<=chart.right+1&&r.top>=chart.top-1&&r.bottom<=chart.bottom+1);
};
"""
)
_WAREHOUSE_HELP = """
const at=(x,y)=>{
 const id='cell-'+x+'-'+y;
 return visible(id)&&get(id).getAttribute('aria-current')==='true'&&
 document.querySelectorAll('button[id^="cell-"][aria-current="true"]').length===1;
};
const key=k=>document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Arrow'+k,bubbles:true,cancelable:true}));
const advance=n=>{for(let i=0;i<n;i++)click('advance')};
const stock=(s,c,d)=>[text('stock'),text('cargo'),text('sent')].join('|')===[s,c,d].join('|');
"""
_SCHEDULER_HELP = """
const positions=(a,b,c)=>['cut','weld','pack'].every((id,i)=>get('slot-'+[a,b,c][i]).contains(get(id))&&visible(id));
const drag=(id,n)=>{
 const dataTransfer=new DataTransfer(),card=get(id),lane=get('slot-'+n);
 const send=(node,type)=>node.dispatchEvent(new DragEvent(type,{bubbles:true,cancelable:true,dataTransfer}));
 send(card,'dragstart');send(lane,'dragenter');
 const allowed=!send(lane,'dragover');
 send(lane,'drop');send(card,'dragend');return allowed;
};
"""
_NETWORK_HELP = """
const link=(a,b,cost)=>{input('weight',cost);click(a);click(b)};
const route=(path,cost,active)=>{
 const lines=Array.from(get('map').querySelectorAll('line.active'));
 return text('route')===path && text('cost')===String(cost)&&
 lines.map(l=>l.id.slice(5)).sort().join()===active&&
 lines.every(l=>visible(l.id)||l.getBoundingClientRect().width+l.getBoundingClientRect().height>0);
};
const load=data=>{input('snapshot',data);click('restore')};
const saved=()=>{
 click('save');
 return Object.entries(JSON.parse(get('snapshot').value)).sort().map(([k,v])=>k+'='+v).join();
};
"""
_ART_HELP = """
const shape=(id,tag)=>get(id).matches('svg#scene '+tag)&&fill(id);
const bounds=id=>get(id).getBBox();
const inside=(id,parent)=>{
 const a=bounds(id),b=bounds(parent);
 return a.x>=b.x&&a.y>=b.y&&a.x+a.width<=b.x+b.width&&a.y+a.height<=b.y+b.height;
};
const painted=(id,x,y)=>{
 const point=new DOMPoint(x,y).matrixTransform(get('scene').getScreenCTM());
 return get(id).contains(document.elementFromPoint(point.x,point.y));
};
"""


def _state(steps: int, gravity: int = 120, bounce: float = 0.8) -> str:
    """Independent expected state for the browser's step-driven physics lab."""
    x, y, vx, vy, hits = 85.0, 25.0, 60.0, -20.0, 0
    for _ in range(steps):
        vy += gravity / 10
        x, y = x + vx * 0.1, y + vy * 0.1
        if not 10 <= x <= 150:
            hits += 1
            x, vx = (20 if x < 10 else 300) - x, -vx * bounce
        if not 10 <= y <= 110:
            hits += 1
            y, vy = (20 if y < 10 else 220) - y, -vy * bounce
    return f"""return near(attr('ball','cx'),{x})&&near(attr('ball','cy'),{y})&&
 near(+text('vx'),{vx})&&near(+text('vy'),{vy})&&text('ticks')==='{steps}'&&text('hits')==='{hits}';"""


# A droppable schedule and a network undergoing edits must be tested in order.
# Reset controls deliberately separate independent scenarios.
_CHECKS = {
    LEDGER: {
        "control_visible": (
            "Dashboard controls and table are visible",
            "return shown('csv','apply','east','west','total','accepted','duplicates','rejected','bars')",
        ),
        "challenge_initial": (
            "Clean initial duplicates, invalid amounts and refunds",
            """return counts(4,1,2)&&row('east','East|80.25|-10.25|70.00')&&
row('west','West|20.00|70.00|90.00')&&row('total','Total|100.25|59.75|160.00')""",
        ),
        "challenge_bars": ("Plot real relative totals on a common axis", "return bars(70,90)"),
        "challenge_refunds": (
            "Recompute signed amounts, zero rows and rejected-first duplicates",
            r"""apply('s1,East,1,-2.30\ns2,west,2,1.15\ns3,East,1,0\ns4,EAST,4,50\ns4,East,1,50\ns5,East,1,3.456');
return counts(3,1,2)&&row('total','Total|-2.30|1.15|-1.15')&&bars(-2.30,1.15)""",
        ),
        "challenge_empty": (
            "Clear stale bars after all rows are rejected",
            """apply('a,West,1,bad');return counts(0,0,1)&&row('total','Total|0.00|0.00|0.00')&&
['eastBar','westBar'].every(id=>box(id).width===0&&Number.isFinite(attr(id,'x'))&&attr(id,'width')===0)""",
        ),
        "challenge_cents": (
            "Keep exact cents after replacing data again",
            r"""apply('1,West,1,0.10\n2, west,1,0.20\n3,East,2,+0.60');
return row('total','Total|0.30|0.60|0.90')&&bars(.60,.30)""",
        ),
    },
    WAREHOUSE: {
        "control_grid": (
            "Show a complete grid with forklift at the inbound dock",
            """return at(0,0)&&Array.from({length:15},(_,i)=>'cell-'+i%5+'-'+Math.floor(i/5)).every(visible)&&
shown('advance','load','ship','reset','stock','cargo','sent','remaining','moves')&&
box('cell-4-0').left>box('cell-0-0').right&&box('cell-0-2').top>box('cell-0-0').bottom""",
        ),
        "challenge_collision": (
            "Reject blocked moves and shipment without cargo",
            "key('Right');key('Up');click('ship');return at(0,0)&&text('moves')==='0'&&stock('A7,B4,C9','-','-')",
        ),
        "challenge_fifo": (
            "Load one oldest batch and prevent a second pickup",
            "click('load');click('load');click('ship');return stock('B4,C9','A7','-')",
        ),
        "challenge_route": (
            "Use the shortest route around shelves and retain blocked plans",
            """click('cell-4-0');click('cell-1-0');return text('remaining')==='8'&&at(0,0)""",
        ),
        "challenge_walk": (
            "Walk the route one legal step at a time",
            """let x=0,y=0;
for(let i=1;i<=8;i++){
 advance(1);
 const cell=document.querySelector('button[aria-current="true"]');
 const [,u,v]=cell.id.split('-').map(Number);
 if(Math.abs(x-u)+Math.abs(y-v)!==1||[1,6,13].includes(v*5+u)||+text('remaining')!==8-i)return false;
 x=u;y=v;
}
return at(4,0)&&+text('moves')===8""",
        ),
        "challenge_ship": (
            "Deliver once and cancel auto-routing on manual movement",
            """click('ship');click('ship');click('load');click('cell-0-0');key('Left');advance(1);
return stock('B4,C9','-','A7')&&at(3,0)&&text('remaining')==='0'&&text('moves')==='9'""",
        ),
        "challenge_repeat": (
            "Return, dispatch the next batch and retain delivery order",
            """click('cell-0-0');advance(8);click('load');click('cell-4-0');advance(8);click('ship');
return at(4,0)&&stock('C9','-','A7,B4')&&text('moves')==='24'""",
        ),
        "control_reset": (
            "Restore pristine warehouse state",
            "click('reset');return at(0,0)&&stock('A7,B4,C9','-','-')&&text('moves')==='0'&&text('remaining')==='0'",
        ),
    },
    SCHEDULER: {
        "control_initial": (
            "Show draggable jobs across the UTC year boundary",
            """return positions(0,2,5)&&['cut','weld','pack'].every(k=>get(k).draggable)&&
 shown('zone','status','undo','reset')&&text('status')==='ready'&&
 text('time-4')==='2027-01-01 00:00'&&text('time-0')==='2026-12-31 20:00'""",
        ),
        "challenge_timezone": (
            "Apply both signed half-hour offsets without moving jobs",
            """input('zone',330);const east=text('time-0')==='2027-01-01 01:30';
input('zone',-210);return east&&text('time-5')==='2026-12-31 21:30'&&positions(0,2,5)""",
        ),
        "challenge_move": (
            "Allow legal HTML drag and drop and update the status",
            "return drag('weld',3)&&positions(0,3,5)&&text('status')==='moved'",
        ),
        "challenge_dependency": (
            "Block packing before welding",
            "drag('pack',1);return positions(0,3,5)&&text('status')==='blocked'",
        ),
        "challenge_occupied": (
            "Prevent two jobs from occupying one lane",
            "drag('cut',3);return positions(0,3,5)&&text('status')==='blocked'",
        ),
        "challenge_undo": (
            "Undo only valid moves in reverse order",
            """drag('cut',2);if(!positions(2,3,5))return false;
click('undo');if(!positions(0,3,5))return false;
click('undo');click('undo');return positions(0,2,5)&&text('status')==='ready'&&get('zone').value==='-210'""",
        ),
        "control_reset": (
            "Reset time zone, positions and undo history",
            """drag('weld',1);click('reset');click('undo');return positions(0,2,5)&&get('zone').value==='0'&&text('status')==='ready'""",
        ),
    },
    PHYSICS: {
        "control_start": (
            "Show initial ball and controls",
            """if(!shown('arena','step','burst','reset','gravity','bounce','hits','ticks','vx','vy')||
 !fill('ball')||attr('ball','r')!==10||get('arena').getAttribute('viewBox').trim().split(/[ ,]+/).join()!=='0,0,160,120')return false;
"""
            + _state(0),
        ),
        "challenge_step": ("Integrate velocity before position", "click('step');" + _state(1)),
        "challenge_reflection": (
            "Mirror overshoot and damp horizontal velocity",
            "for(let i=0;i<10;i++)click('step');" + _state(11),
        ),
        "challenge_burst": ("Advance a full burst after an impact", "click('burst');" + _state(61)),
        "challenge_elastic": (
            "Conserve speed in zero gravity at unit bounce",
            "click('reset');input('gravity',0);input('bounce',1);click('burst');"
            + _state(50, 0, 1.0),
        ),
        "challenge_stress": (
            "Maintain precision through repeated low-bounce impacts",
            "click('reset');input('gravity',175);input('bounce',0.4);for(let i=0;i<10;i++)click('burst');"
            + _state(500, 175, 0.4),
        ),
        "control_reset": (
            "Restore physics parameters and clear impact counters",
            """click('reset');if(+get('gravity').value!==120||+get('bounce').value!==.8)return false;"""
            + _state(0),
        ),
    },
    NETWORK: {
        "control_graph": (
            "Draw four nodes and their weighted connections",
            """return ['A','B','C','D'].every(id=>get(id).matches('svg#map circle')&&fill(id))&&
shown('route','cost','save','restore','snapshot','weight')&&
['AB','AC','BD','CD'].every(k=>{
 const line='edge-'+k;
 const connects=(a,b)=>['x','y'].every(d=>near(attr(line,d+'1'),attr(a,'c'+d))&&near(attr(line,d+'2'),attr(b,'c'+d)));
 return get(line).matches('svg#map line')&&style(line).stroke!=='none'&&
 (connects(k[0],k[1])||connects(k[1],k[0]));
})""",
        ),
        "challenge_tie": (
            "Resolve equal-cost paths lexicographically and highlight the winner",
            """return route('ABD',4,'AB,BD')&&style('edge-AB').stroke!==style('edge-AC').stroke""",
        ),
        "challenge_shortest": (
            "Recompute the optimal path after a reversed edge edit",
            "link('B','A',9);return route('ACD',4,'AC,CD')",
        ),
        "challenge_add": (
            "Insert a diagonal link and recalculate multi-hop cost",
            """link('B','C',1);return route('ACBD',3,'AC,BC,BD')&&saved()==='AB=9,AC=1,BC=1,BD=1,CD=3'""",
        ),
        "challenge_disconnect": (
            "Remove incident edges and signal loss of connectivity",
            """link('C','A',0);link('A','B',0);return !get('edge-AB')&&!get('edge-AC')&&route('-','-','')""",
        ),
        "challenge_restore": (
            "Restore the saved graph and replace prior edges",
            """click('restore');if(!route('ACBD',3,'AC,BC,BD'))return false;
load('{"AD":9,"AB":2}');return route('AD',9,'AD')&&saved()==='AB=2,AD=9'&&!get('edge-BC')""",
        ),
        "challenge_atomic": (
            "Reject bad graphs and invalid edits atomically",
            """for(const bad of ['{','[]','{"AC":2,"AX":2}','{"AA":3}','{"BA":1}','{"BC":1.5}','{"AB":0}','{"AC":21}']){
 load(bad);if(saved()!=='AB=2,AD=9')return false;
}
link('D','A',21);link('B','C',-1);return saved()==='AB=2,AD=9'&&route('AD',9,'AD')""",
        ),
    },
    ILLUSTRATION: {
        "control_frame": (
            "Frame a fully visible SVG scene and its night switch",
            """return shown('scene','night')&&box('scene').width>=720&&
get('scene').getAttribute('viewBox').trim().split(/[ ,]+/).join()==='0,0,800,400'&&
shape('sky','rect')&&bounds('sky').width===800&&bounds('sky').height===400""",
        ),
        "challenge_sky": (
            "Position a sunny sky and distinct white clouds",
            """return shape('sun','circle')&&attr('sun','cx')<400&&attr('sun','cy')<200&&
['cloud1','cloud2'].every(id=>get(id).matches('svg#scene g')&&visible(id)&&
bounds(id).width>0&&bounds(id).y+bounds(id).height<215&&
Array.from(get(id).querySelectorAll('*')).some(n=>getComputedStyle(n).fill==='rgb(255, 255, 255)'))&&
box('cloud1').left!==box('cloud2').left""",
        ),
        "challenge_station": (
            "Fit station name inside the building below a triangular roof",
            """const b=bounds('station'),r=bounds('roof');
return shape('station','rect')&&b.x>580&&shape('roof','polygon')&&
get('roof').points.length===3&&r.x<=b.x&&r.x+r.width>=b.x+b.width&&near(r.y+r.height,b.y)&&
shape('name','text')&&text('name').length>0&&inside('name','station')&&style('name').fill!==style('station').fill""",
        ),
        "challenge_cab": (
            "Fit a contrasting window into the raised cab",
            """const b=bounds('body'),c=bounds('cab');
return shape('body','rect')&&near(b.x,100)&&near(b.y,215)&&near(b.width,420)&&near(b.height,85)&&
shape('cab','rect')&&near(c.y+c.height,b.y)&&shape('window','rect')&&
inside('window','cab')&&style('window').fill!==style('cab').fill&&shape('lamp','circle')&&inside('lamp','body')""",
        ),
        "challenge_tangent": (
            "Keep two equal wheels tangent to the rail",
            """const r=attr('front','r');
return get('rail').matches('line')&&style('rail').stroke!=='none'&&
near(attr('rail','x1'),0)&&near(attr('rail','x2'),800)&&near(attr('rail','y1'),340)&&near(attr('rail','y2'),340)&&
r>=28&&r<=42&&Math.abs(attr('front','cx')-attr('rear','cx'))>2*r&&
['front','rear'].every(id=>shape(id,'circle')&&near(attr(id,'r'),r)&&
near(attr(id,'cy')+r,340)&&attr(id,'cx')>=100+r&&attr(id,'cx')<=520-r)""",
        ),
        "challenge_layering": (
            "Paint both wheels in front of the engine",
            """return ['front','rear'].every(id=>painted(id,attr(id,'cx'),290)&&style(id).fill!==style('body').fill)""",
        ),
        "challenge_night": (
            "Toggle the sky, headlamp and sun and restore the day scene",
            """const sky=style('sky').fill,lamp=style('lamp').fill;click('night');
const changed=sky!==style('sky').fill&&lamp!==style('lamp').fill&&!visible('sun')&&fill('lamp');
click('night');return changed&&sky===style('sky').fill&&lamp===style('lamp').fill&&fill('sun')""",
        ),
    },
}
_EXTRA = {
    LEDGER: _LEDGER_HELP,
    WAREHOUSE: _WAREHOUSE_HELP,
    SCHEDULER: _SCHEDULER_HELP,
    NETWORK: _NETWORK_HELP,
    ILLUSTRATION: _ART_HELP,
}
DESCRIPTIONS = {
    case: {k: title for k, (title, _) in checks.items()} for case, checks in _CHECKS.items()
}


def probes(case: str) -> dict[str, str]:
    return {
        name: "(()=>{try{" + _HELPERS + _EXTRA.get(case, "") + check + "\n}catch{return false}})()"
        for name, (_, check) in _CHECKS[case].items()
    }


# The original probes stay available for reporting strict v1 outcomes. Only
# the named checks below may change under the revised interaction rules.
REVIEW_CHECKS = {
    LEDGER: {"challenge_initial", "challenge_empty", "challenge_refunds"},
    ILLUSTRATION: {"challenge_layering"},
    WAREHOUSE: {"challenge_walk", "challenge_ship", "control_reset"},
    NETWORK: {
        "challenge_shortest",
        "challenge_add",
        "challenge_disconnect",
        "challenge_restore",
        "challenge_atomic",
    },
}

# Keep the entire interaction sequence intact in each fresh browser.
_COUNTS_WITH_LABEL = r"""
const counts=(a,d,r)=>['accepted','duplicates','rejected'].every((id,i)=>{
 const value=String([a,d,r][i]);
 const label=get(id).innerText.trim().toLowerCase().replace(/\s+/g,' ');
 return visible(id) && (label===value ||
   new RegExp('^'+id+' *:? *'+value+'$').test(label) ||
   new RegExp('^'+value+' *'+id+'$').test(label));
});
"""
_LAYER_WITH_SPOKES = """[-1,1].every(side=>[288,292,296].some(y=>
 [5,9,13].some(dx=>painted(id,attr(id,'cx')+side*dx,y))))"""


def reviewed_probes(case: str) -> dict[str, str]:
    checks = probes(case)
    for key in REVIEW_CHECKS.get(case, set()):
        if case == LEDGER:
            old, new = _COUNTS, _COUNTS_WITH_LABEL
        elif case == ILLUSTRATION:
            old, new = "painted(id,attr(id,'cx'),290)", _LAYER_WITH_SPOKES
        elif case == NETWORK:
            if key == "challenge_restore":
                # Depends on the snapshots produced by earlier actions.
                continue
            old = "input('weight',cost);click(a);click(b)"
            new = "click(a);click(b);input('weight',cost)"
        elif key == "challenge_walk":
            old = "+text('remaining')!==8-i"
            new = "!(text('remaining')===String(8-i)||(i===8&&text('remaining')==='-'))"
        else:
            old = "text('remaining')==='0'"
            new = "['0','-'].includes(text('remaining'))"
        if checks[key].count(old) != 1:
            raise ValueError("Unexpected application probe")
        checks[key] = checks[key].replace(old, new)
    return checks
