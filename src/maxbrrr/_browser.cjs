// Runs only inside the disposable Linux sandbox. Use a private CDP pipe, no listener.
const fs = require("node:fs");
const {spawn} = require("node:child_process");
const probes = JSON.parse(fs.readFileSync("/probes.json", "utf8"));
const html = fs.readFileSync("index.html");
const chrome = spawn("/browser/usr/lib/chromium/chromium-headless-shell", [
  "--remote-debugging-pipe", "--no-sandbox", "--disable-gpu",
  "--disable-dev-shm-usage", "--disable-background-networking", "--disable-extensions",
  "--no-first-run", "--user-data-dir=/tmp/profile", "--window-size=1280,800",
  "--mute-audio", "about:blank"
], {stdio:["ignore","ignore","inherit","pipe","pipe"]});
let id = 0, pending = "", target, phase = "startup", errors = 0, remote = false;
const waiting = new Map();
function rpc(method,params={},sessionId) {
  return new Promise((resolve,reject)=>{
    waiting.set(++id,{resolve,reject});
    chrome.stdio[3].write(JSON.stringify({id,method,params,sessionId})+"\0");
  });
}
function stop(reason){
  process.stdout.write(JSON.stringify({reason})+"\n");
  chrome.kill("SIGKILL");
  process.exitCode = 1;
}
chrome.on("error",()=>stop("startup"));
chrome.on("exit",()=>{ if (phase!=="done") process.exitCode=1; });
chrome.stdio[4].setEncoding("utf8");
chrome.stdio[4].on("data",chunk=>{
  pending+=chunk;
  if (pending.length>12*1024*1024) throw Error("oversize protocol message");
  let end;
  while ((end=pending.indexOf("\0"))>=0) {
    const msg=JSON.parse(pending.slice(0,end));
    pending=pending.slice(end+1);
    if(msg.id && waiting.has(msg.id)){
      const call=waiting.get(msg.id);
      waiting.delete(msg.id);
      if(msg.error) call.reject(Error("protocol error"));
      else call.resolve(msg.result);
    }
    const p=msg.params || {};
    if(msg.method==="Runtime.exceptionThrown" ||
       (msg.method==="Runtime.consoleAPICalled" && p.type==="error") ||
       (msg.method==="Log.entryAdded" && p.entry.level==="error")) errors++;
    if(msg.method==="Network.requestWillBeSent" && !p.request.url.startsWith("data:")) remote=true;
    if(msg.method==="Network.webSocketCreated" || msg.method==="Page.windowOpen" ||
       msg.method==="Page.frameAttached" || msg.method==="Network.webTransportCreated") remote=true;
    if(msg.method==="Page.javascriptDialogOpening"){
      errors++;
      rpc("Page.handleJavaScriptDialog",{accept:false},target).catch(()=>{});
    }
  }
});
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function main(){
  const {targetId}=await rpc("Target.createTarget",{url:"about:blank"});
  target=(await rpc("Target.attachToTarget",{targetId,flatten:true})).sessionId;
  const call=(method,params)=>rpc(method,params,target);
  for(const name of ["Runtime","Page","Log","Network"]) await call(name+".enable");
  await call("Emulation.setDeviceMetricsOverride",{width:1280,height:800,deviceScaleFactor:1,mobile:false});
  await call("Network.setBlockedURLs",{urls:["http:*","https:*","file:*","ws:*","wss:*"]});
  phase="navigation";
  const url="data:text/html;charset=utf-8;base64,"+html.toString("base64");
  const {frameId,errorText}=await call("Page.navigate",{url});
  if(errorText) throw Error("navigation");
  for(let n=0;n<50;n++){
    await delay(50);
    const tree=await call("Page.getFrameTree");
    if(tree.frameTree.frame.url.startsWith("data:") &&
      (await call("Runtime.evaluate",{expression:"document.readyState"})).result.value==="complete") break;
    if(n===49) throw Error("not ready");
  }
  await delay(150);
  phase="checks";
  const {executionContextId}=await call("Page.createIsolatedWorld",{frameId,worldName:"checks"});
  const shot=async()=> (await call("Page.captureScreenshot",{format:"jpeg",quality:82})).data;
  const before=await shot();
  const checks={}, exceptions=[];
  for(const [key,expr] of Object.entries(probes)){
    const r=await call("Runtime.evaluate",{contextId:executionContextId,
      expression:"(async()=>{return ("+expr+")===true})()",awaitPromise:true,returnByValue:true});
    checks[key]=r.result.value===true;
    if(r.exceptionDetails) exceptions.push(key);
  }
  await delay(100);
  const after=await shot();
  const tree=await call("Page.getFrameTree");
  checks.self_contained=!remote && tree.frameTree.frame.url===url && !tree.frameTree.childFrames?.length;
  checks.console_clean=errors===0;
  phase="done";
  chrome.kill("SIGKILL");
  process.stdout.write(JSON.stringify({checks,exceptions,errors,before,after})+"\n");
}
main().catch(()=>stop(phase));
