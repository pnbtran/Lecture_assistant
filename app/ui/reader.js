// ---- Đọc lại bài giảng: Nga – Việt theo mốc thời gian ----
let LOG=null,LOGS=[],logSeq=0,logNow=-1;
$("tabLog").onclick=async()=>{showPane("log");await loadLogs();if(!LOG&&LOGS.length)openLog($("logPick").value)};
async function loadLogs(){
  try{LOGS=await (await fetch("/api/transcripts")).json()}catch(e){$("logErr").textContent="Không kết nối được tới app.";return}
  const by={};for(const x of LOGS)(by[x.subject||"(chung)"]??=[]).push(x);
  let last=LOG?.id;try{last=last||localStorage.getItem("ra_log")}catch(e){}
  $("logPick").innerHTML=Object.entries(by).map(([k,v])=>`<optgroup label="${esc(k)}">`+v.map(x=>`<option value="${esc(x.id)}">${esc(x.doc)}${x.date?" · "+esc(x.date):""}${x.duration?" · "+Math.round(x.duration/60)+" phút":""}</option>`).join("")+"</optgroup>").join("");
  if(LOGS.some(x=>x.id===last))$("logPick").value=last;
  $("logGo").disabled=!LOGS.length;
  if(!LOGS.length)$("logRows").innerHTML='<span class="muted">Chưa có bài nào được phiên âm. Thêm ghi âm rồi bấm “Xử lý bài giảng mới”.</span>';
}
async function getLog(id){const r=await fetch("/api/transcript?id="+encodeURIComponent(id));const j=await r.json();if(!r.ok)throw Error(j.error||r.status);return j}
async function openLog(id,at){
  const seq=++logSeq;$("logErr").textContent="";
  if(LOG?.id!==id)FIX="",$("logRows").innerHTML='<span class="spin"></span> Đang tải…';
  try{const j=await getLog(id);if(seq!==logSeq)return;LOG=j}catch(e){if(seq===logSeq)$("logErr").textContent="Không mở được bài: "+e.message;return}
  try{localStorage.setItem("ra_log",id)}catch(e){}
  $("logPick").value=id;$("logErr").textContent=LOG.error;logNow=-1;$("logFind").value="";drawLog();logStatus();
  if(at!=null)setView("text");else if(document.body.classList.contains("logsum"))loadSum();
  if(at!=null)jumpLog(at);
}
function logTime(t){
  const base=$("logClock").checked&&LOG.recorded_at?new Date(LOG.recorded_at).getTime():NaN;
  return Number.isFinite(base)?new Date(base+t*1000).toLocaleTimeString("vi-VN",{hour12:false}):fmt(t);
}
function viCell(x){
  const again=`<button class="again" data-tr="${x.n}">${x.vi?"Dịch lại":"Dịch đoạn này"}</button>`;
  return x.vi?`<p lang="vi">${esc(x.vi)}</p>${x.numbers.length?`<span class="lnum">⚠ Cần đối chiếu số liệu hoặc công thức: ${x.numbers.map(esc).join(", ")}</span>`:""}${again}`:`<p class="none">Chưa dịch.</p>${again}`;
}
function drawLog(){
  const typed=document.querySelector(".lfix textarea"),keep=typed&&typed.closest(".lfix").dataset.a+"-"+typed.closest(".lfix").dataset.b===FIX?typed.value:null;
  $("logClockBox").hidden=!LOG.recorded_at;
  const miss=[...LOG.holes,...LOG.removed.map(h=>({...h,gone:true}))].sort((a,b)=>a.start-b.start),before=t=>{let s="";while(miss.length&&miss[0].start<=t)s+=holeRow(miss.shift());return s};
  $("logRows").innerHTML='<div class="lhead"><span>Thời gian</span><span class="ru">Bản gốc tiếng Nga</span><span class="vi">Bản dịch tiếng Việt</span></div>'+LOG.rows.map(x=>
    before(x.start)+(x.gap&&!LOG.holes.some(h=>h.end===x.start)?`<div class="lgap">Khoảng ${Math.round(x.gap/60)} phút không có lời ghi được</div>`:"")+
    `<div class="lrow" data-i="${x.n}">`+(LOG.audio?`<button class="ltime" data-play="${esc(LOG.audio)}" data-start="${x.start}" data-label="${esc(LOG.doc)}" title="Nghe từ đây">${logTime(x.start)}</button>`:`<span class="ltime">${logTime(x.start)}</span>`)+
    `<div class="ru"><p lang="ru">${esc(x.text)}</p>${flagLine(x)}</div><div class="vi">${viCell(x)}</div>${fixBox(x)}</div>`).join("")+before(Infinity);
  const again=document.querySelector(".lfix textarea");if(again&&keep!=null)again.value=keep;
  $("logCheckN").textContent=`(${LOG.holes.length+LOG.rows.filter(x=>x.flags.length).length})`;
  findLog();
}
// ---- Kiểm tra bản phiên âm: nghe lại, sửa tay, phiên âm lại một đoạn. Bản gốc của máy không đổi. ----
let FIX="";
const SRC={manual:"Bạn đã sửa",retry:"Dùng bản phiên âm lại",checked:"Bạn đã nghe và xác nhận",removed:"Bạn đã bỏ, không có lời này"},kid=k=>k[0]+"-"+k[1];
const sameLog=(a,b)=>JSON.stringify([a.rows.map(x=>[x.text,x.flags,x.source]),a.holes,a.removed,a.tries])===JSON.stringify([b.rows.map(x=>[x.text,x.flags,x.source]),b.holes,b.removed,b.tries]);
function flagLine(x){
  const id=kid(x.key);
  return x.flags.map(f=>`<span class="lflag">⚠ ${esc(LOG.labels[f]||f)}</span>`).join("")+(x.source?`<span class="lflag done">${esc(SRC[x.source]||x.source)}</span>`:"")+
    `<div><button class="again" data-fix="${id}" aria-expanded="${FIX===id}">${FIX===id?"Đóng":"Kiểm tra / sửa"}</button></div>`;
}
function hear(a,b,s){return LOG.audio?`<button data-play="${esc(LOG.audio)}" data-start="${a}" data-end="${b}" data-label="${esc(LOG.doc)}">${s||"Nghe đúng đoạn này"}</button>`:""}
function holeRow(h){
  const id=kid([h.start,h.end]),sec=Math.round(h.end-h.start);
  const how=h.active==null?"chưa đo âm thanh":`có âm thanh trong ${Math.round(h.active*100)}% thời gian`;
  return `<div class="lhole${h.gone?" gone":""}"><b>${logTime(h.start)} – ${logTime(h.end)}</b><span>${h.gone?`${SRC.removed}: <s lang="ru">${esc(h.text)}</s>`:`⚠ ${esc(LOG.labels[h.kind]||h.kind)} (${sec} giây, ${how})`}</span><button class="again" data-fix="${id}" aria-expanded="${FIX===id}">${FIX===id?"Đóng":"Kiểm tra / sửa"}</button>${fixBox({key:[h.start,h.end],text:"",raw:h.raw||h.text||"",hole:true,gone:h.gone,source:h.gone?"removed":""})}</div>`;
}
function fixBox(x){
  const id=kid(x.key);if(FIX!==id)return "";
  const [a,b]=x.key,rows=LOG.rows.filter(r=>kid(r.key)===id),text=x.hole?"":rows.map(r=>r.text).join("\n"),t=LOG.tries.find(t=>t.start===a&&t.end===b);
  if(!x.hole&&rows[0].n!==x.n)return "";
  return `<div class="lfix" data-a="${a}" data-b="${b}"><div class="acts">${hear(a,b)}${hear(Math.max(0,a-10),b+10,"Nghe thêm 10 giây hai bên")}</div>`+
    (x.raw?`<p class="muted">Bản gốc của máy: <span lang="ru">${esc(x.raw)}</span></p>`:"")+
    `<textarea lang="ru" aria-label="Lời giảng đã sửa" placeholder="Gõ đúng những gì bạn nghe được">${esc(text)}</textarea>
    <div class="acts"><button class="primary" data-do="save">Lưu bản sửa</button>${x.gone?"":`<button data-do="ok">${x.hole?"Đã nghe, không có lời cần ghi":"Đã nghe, bản này đúng"}</button>`}${x.source?'<button data-do="undo">Hoàn tác về bản máy</button>':""}<button data-do="retry"${LOG.busy||!LOG.audio?" disabled":""}>${LOG.retry?"Đang phiên âm lại…":"Phiên âm lại đoạn này"}</button>${x.seen?'<button data-do="drop">Đoạn này không có lời</button>':""}</div>
    ${x.seen?`<div class="drop" role="group" aria-label="Xác nhận bỏ đoạn này" hidden><p>Chỉ bỏ khi bạn đã nghe và chắc rằng máy bịa. Hỏi đáp sẽ không dùng chữ này nữa sau khi cập nhật chỉ mục. Chữ sẽ bị bỏ:</p><p lang="ru"><b>${esc(text)}</b></p><div class="acts"><button data-do="keep">Không bỏ</button><button data-do="remove">Bỏ đoạn này</button></div></div>`:""}<div class="err" role="alert"></div>
    <p class="muted">Bản máy luôn được giữ nguyên. Sau khi sửa, bấm “Cập nhật chỉ mục” để hỏi đáp dùng bản mới.${LOG.retry_failed?" <b>Lần phiên âm lại gần nhất bị lỗi. Đóng ứng dụng khác đang dùng GPU rồi thử lại.</b>":""}</p>`+
    (t?t.candidates.map((c,i)=>`<div class="try"><b>${esc(c.label)}</b> <span class="muted">${c.skipped?esc(c.skipped):c.error?"Lỗi "+esc(c.error):c.seconds+" giây xử lý"}</span>`+
      (c.rows.length?c.rows.map(r=>`<p lang="ru"><span class="muted">${logTime(r.start)}</span> ${esc(r.text)}${r.flags.length?`<span class="lflag">⚠ ${r.flags.map(f=>esc(LOG.labels[f]||f)).join(" · ")}</span>`:""}${r.weak&&r.weak.length?`<span class="lnum">Từ máy kém chắc: ${r.weak.map(esc).join(", ")}</span>`:""}</p>`).join("")+`<button data-do="use" data-c="${i}">Dùng bản này</button>`:c.skipped||c.error?"":'<p class="muted">Không nhận ra lời nào.</p>')+"</div>").join(""):"")+"</div>";
}
async function fixPost(path,body){
  const say=m=>{$("logErr").textContent=m;const p=document.querySelector(".lfix .err");if(p)p.textContent=m};say("");
  try{const r=await fetch("/api/transcript/"+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:LOG.id,...body})});
    const j=await r.json();if(!r.ok){say(j.error||"Không lưu được.");return null}return j}
  catch(e){say("Không kết nối được tới app.");return null}
}
$("logRows").addEventListener("click",async e=>{
  const o=e.target.closest("[data-fix]");if(o){FIX=FIX===o.dataset.fix?"":o.dataset.fix;const y=scrollY;drawLog();logStatus();scrollTo(0,y);return}
  const b=e.target.closest("[data-do]");if(!b)return;
  const box=b.closest(".lfix"),start=Number(box.dataset.a),end=Number(box.dataset.b),id=kid([start,end]),act=b.dataset.do,text=box.querySelector("textarea").value.trim();
  const rows=LOG.rows.filter(r=>kid(r.key)===id).map(r=>({start:r.start,end:r.end,text:r.text}));
  if(act==="drop"||act==="keep"){const d=box.querySelector(".drop");d.hidden=act==="keep";box.querySelector(act==="keep"?"[data-do=drop]":"[data-do=keep]").focus();return}
  if(act==="retry"){if(await fixPost("retry",{start,end})){LOG.busy=LOG.retry=true;drawLog();logStatus()}return}
  const j=await fixPost("review",act==="save"?{start,end,rows:[{start,end,text}],source:"manual"}:act==="ok"?{start,end,rows,source:"checked"}:act==="undo"?{start,end,rows:null}:act==="remove"?{start,end,rows:[],source:"removed",seen:LOG.rows.find(r=>kid(r.key)===id).seen}:
    {start,end,rows:LOG.tries.find(t=>t.start===start&&t.end===end).candidates[Number(b.dataset.c)].rows.map(r=>({start:r.start,end:r.end,text:r.text})),source:"retry"});
  if(j){LOG=j;FIX="";const y=scrollY;drawLog();logStatus();scrollTo(0,y)}
});
$("logCheck").onchange=()=>{if(LOG)findLog()};
function findLog(){
  const q=$("logFind").value.trim().normalize("NFC").toLowerCase(),only=$("logCheck").checked;
  for(const el of $("logRows").querySelectorAll(".lrow")){const x=LOG.rows[el.dataset.i];el.hidden=only&&!x.flags.length&&FIX!==kid(x.key)||!!q&&!(x.text+"\n"+x.vi).normalize("NFC").toLowerCase().includes(q);el.style.display=el.hidden?"none":""}
  for(const el of $("logRows").querySelectorAll(".lgap"))el.style.display=q||only?"none":"";
  for(const el of $("logRows").querySelectorAll(".lhole"))el.style.display=q||only&&el.classList.contains("gone")?"none":"";
}
function logStatus(){
  const j=LOG.job,run=!!(j&&j.running),n=LOG.rows.length;
  $("logStop").hidden=!run;$("logGo").hidden=run||LOG.done>=n;$("logGo").disabled=LOG.busy||!!LOG.error;
  $("logGo").textContent=LOG.done?"Dịch tiếp phần còn lại":"Dịch sang tiếng Việt";
  for(const b of $("logRows").querySelectorAll("[data-tr]"))b.disabled=LOG.busy||!!LOG.error;
  let m=`Đã dịch ${LOG.done}/${n} đoạn.`;
  if(run)m=`Đang dịch trên máy: ${j.done}/${j.total} đoạn. Hỏi đáp tạm dừng trong lúc này.`;
  else if(LOG.busy)m+=" Máy đang bận việc khác, chờ xong rồi dịch.";
  else if(j&&j.ok===false)m+=" Dịch bị dừng. Kiểm tra Ollama rồi thử lại.";
  else if(j&&j.failed)m+=` ${j.failed} đoạn model dịch không đạt, đã bỏ qua.`;
  $("logInfo").textContent=m+(LOG.done?" Bản dịch máy có thể sai, hãy đối chiếu bản gốc.":"");
}
function setView(v){
  document.body.classList.toggle("logsum",v==="sum");$("logSum").hidden=v!=="sum";
  for(const b of $("logView").children)b.setAttribute("aria-pressed",b.dataset.view===v);
  if(v==="sum"&&LOG)loadSum();
}
async function loadSum(){
  const box=$("logSum"),id=LOG.id;if(box.dataset.id===id)return;
  box.dataset.id="";box.innerHTML='<span class="spin"></span> Đang tải…';
  let d;try{const r=await fetch("/api/transcript/summary?id="+encodeURIComponent(id));d=await r.json();if(!r.ok)throw 0}catch(e){if(LOG.id===id)box.textContent="Không tải được tóm tắt.";return}
  if(LOG.id!==id)return;
  if(!d.exists){box.textContent=d.error||"Bài này chưa có tóm tắt. Bấm “Xử lý bài giảng mới” ở tab Hỏi đáp để tạo.";return}
  box.dataset.id=id;
  const ul=a=>"<ul>"+a.map(x=>`<li>${esc(x)}</li>`).join("")+"</ul>",go=(t,s)=>`<button class="ltime" data-goto="${Number(t)}" title="Mở lời giảng gốc tại đây">${s||fmt(t)}</button>`;
  const adm=d.sections.filter(x=>x.admin);
  box.innerHTML='<p class="sumnote">⚠ Tóm tắt do máy viết, có thể sai công thức và số liệu. Bấm mốc giờ để mở lời giảng gốc và đối chiếu.</p>'+
    (d.overview?`<h3>Tổng quan</h3><p>${esc(d.overview)}</p>`:"")+
    (adm.length?"<h3>Thông báo của giảng viên</h3><ul>"+adm.map(x=>`<li>${go(x.start)} ${esc(x.admin)}</li>`).join("")+"</ul>":"")+
    (d.takeaways.length?"<h3>Ý chính cần nhớ</h3>"+ul(d.takeaways):"")+
    (d.sections.length?"<h3>Nội dung theo thời gian</h3>"+d.sections.map(x=>`<section><h4>${go(x.start)}<span>${esc(x.title)}</span></h4>${ul(x.points)}</section>`).join(""):"")+
    (d.questions.length?`<details><summary>Câu hỏi ôn tập (${d.questions.length})</summary><ol>${d.questions.map(x=>`<li>${esc(x)}</li>`).join("")}</ol></details>`:"")+
    (d.terms.length?`<details><summary>Thuật ngữ (${d.terms.length})</summary><dl>${d.terms.map(x=>`<dt lang="ru">${esc(x.term)}</dt><dd>${esc(x.explain)}</dd>`).join("")}</dl></details>`:"")+
    (d.keywords.length?`<details><summary>Từ khóa trong lời giảng (${d.keywords.length})</summary><div class="kws">${d.keywords.map(x=>`<button data-goto="${x.first}" lang="ru" title="Mở chỗ xuất hiện đầu tiên">${esc(x.term)} · ${x.count}</button>`).join("")}</div></details>`:"");
}
$("logView").onclick=e=>{const v=e.target.dataset.view;if(v)setView(v)};
$("logSum").onclick=e=>{const b=e.target.closest("[data-goto]");if(b){$("logFind").value="";findLog();setView("text");jumpLog(Number(b.dataset.goto))}};
function jumpLog(at){let i=0;LOG.rows.forEach((x,n)=>{if(x.start<=at+0.5)i=n});markLog(i,true)}
async function pollLog(){
  if($("paneLog").hidden||!LOG||!(LOG.busy))return;
  const id=LOG.id,seq=logSeq;
  try{
    const j=await getLog(id);if(seq!==logSeq||LOG.id!==id)return;
    if(j.rows.length!==LOG.rows.length||!sameLog(j,LOG)||(LOG.retry&&!j.retry)){LOG=j;drawLog()}
    else{const old=LOG;LOG=j;j.rows.forEach((x,i)=>{if(x.vi!==old.rows[i].vi){const c=$("logRows").querySelector(`[data-i="${i}"] .vi`);if(c)c.innerHTML=viCell(x)}})}
    logStatus();$("logErr").textContent=LOG.error;
  }catch(e){$("logErr").textContent="Mất kết nối hoặc phiên đã hết hạn. Phần đã dịch vẫn được lưu; mở lại ứng dụng để xem."}
}
setInterval(pollLog,2500);
async function trLog(n){
  $("logErr").textContent="";
  try{
    const r=await fetch("/api/transcript/translate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(n==null?{id:LOG.id}:{id:LOG.id,n})});
    const j=await r.json();if(!r.ok){$("logErr").textContent=j.error||"Không dịch được.";return}
    LOG.busy=true;LOG.job={running:true,done:0,total:n==null?LOG.rows.length-LOG.done:1};logStatus();
  }catch(e){$("logErr").textContent="Không kết nối được tới app."}
}
$("logGo").onclick=()=>trLog();
$("logStop").onclick=()=>{$("logInfo").textContent="Đang dừng sau đoạn này…";fetch("/api/transcript/stop",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"}).catch(()=>{})};
$("logPick").onchange=()=>openLog($("logPick").value);
$("logFind").oninput=()=>{if(LOG)findLog()};
$("logClock").onchange=()=>{if(LOG)$("logRows").querySelectorAll(".lrow").forEach(el=>{el.firstElementChild.textContent=logTime(LOG.rows[el.dataset.i].start)})};
$("logMode").onclick=e=>{const m=e.target.dataset.mode;if(!m)return;$("logRows").dataset.mode=m;for(const b of $("logMode").children)b.setAttribute("aria-pressed",b===e.target)};
$("logRows").addEventListener("click",e=>{const b=e.target.closest("[data-tr]");if(b)trLog(Number(b.dataset.tr))});
function markLog(i,scroll){
  if(i===logNow&&!scroll)return;
  $("logRows").querySelector(".now")?.classList.remove("now");logNow=i;
  const el=$("logRows").querySelector(`[data-i="${i}"]`);if(!el)return;
  el.classList.add("now");if(scroll)el.scrollIntoView({block:"center"});
}
sound.addEventListener("timeupdate",()=>{
  if(!LOG||!LOG.audio||activeUrl!==LOG.audio||$("paneLog").hidden||sound.paused)return;
  let i=-1;for(const x of LOG.rows)if(x.start<=sound.currentTime+0.2)i=x.n;else break;
  if(i>=0&&i!==logNow)markLog(i,$("logFollow").checked);
});
document.addEventListener("click",async e=>{
  const b=e.target.closest("[data-log]");if(!b)return;
  showPane("log");await loadLogs();
  const x=LOGS.find(x=>x.doc===b.dataset.log&&(x.subject||"")===b.dataset.subject)||LOGS.find(x=>x.doc===b.dataset.log);
  if(x)openLog(x.id,Number(b.dataset.at));else $("logErr").textContent="Không tìm thấy bản ghi của bài này.";
});
