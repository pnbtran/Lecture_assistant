// ---- Ôn tập: sơ đồ tư duy + từ vựng Nga – Việt ----
const HUES=["#2f6fed","#d6336c","#0b8f7a","#c77700","#7a4fe0","#e0602b","#1493c4","#5c6b7a"];
let ST=null,stView="map",deck=[],pos=0,flipped=false,dir="ru",only=null,edit=false,stSeq=0;
$("tabStudy").onclick=()=>{showPane("study");if(!ST)loadStudy()};
async function loadStudy(keep){
  const seq=++stSeq;let want=$("stSubj").value;if(!want)try{want=localStorage.getItem("ra_study")||""}catch(e){}
  $("stErr").textContent="";
  let j;try{const r=await fetch("/api/study?subject="+encodeURIComponent(want));j=await r.json();if(!r.ok)throw 0}catch(e){if(seq===stSeq)$("stErr").textContent="Không tải được. Kiểm tra ứng dụng còn chạy hoặc phiên đã hết hạn.";return}
  if(seq!==stSeq)return;
  ST=j;ST.known=new Set(j.progress.known);ST.hidden=new Set(j.progress.hidden);ST.ok=new Set(j.progress.approved);ST.by=new Map(j.cards.map(c=>[c.id,c]));only=null;
  $("stErr").textContent=j.error;
  $("stSubj").innerHTML=j.subjects.map(x=>`<option value="${esc(x)}">${esc(x||"(chung)")}</option>`).join("");$("stSubj").value=j.subject;
  try{localStorage.setItem("ra_study",j.subject)}catch(e){}
  $("stLesson").innerHTML='<option value="">cả môn</option>'+j.lessons.map((x,i)=>`<option value="${i}">${esc(x.doc)}${x.date?" · "+esc(x.date):""}</option>`).join("");
  if(keep){const i=j.lessons.findIndex(x=>x.id===keep);if(i>=0)$("stLesson").value=i}
  CK={};drawStudy();
  if(j.concepts.length&&await loadChecks())refreshChecks();
}
function refreshChecks(){if(stView==="deep"&&!edit)$("fcNum").checked?newDeck(false):drawCard()}
const lesson=()=>$("stLesson").value===""?null:ST.lessons[$("stLesson").value];
const vi=c=>ST.progress.fixes[c.id]||c.vi;
const lessonIds=l=>new Set(l.sections.flatMap(s=>s.terms));
function pool(){
  const l=lesson();
  if(stView==="deep")return ST.concepts.filter(c=>!l||c.refs[0].id===l.id);
  const ids=only?only.ids:l?lessonIds(l):null;return ST.cards.filter(c=>!ids||ids.has(c.id));
}
function drawStudy(){
  for(const b of $("stView").children)b.setAttribute("aria-pressed",b.dataset.v===stView);
  $("stMap").hidden=stView!=="map";$("stCards").hidden=stView!=="cards"&&stView!=="deep";$("stList").hidden=stView!=="list";$("stQuiz").hidden=stView!=="quiz";$("stGen").hidden=stView!=="deep";$("fcDir").hidden=stView==="deep";$("fcNumBox").hidden=stView!=="deep";
  if(!ST.lessons.length){for(const k of ["stMap","stCards","stList","stQuiz","stGen"])$(k).hidden=k!=="stMap";$("stMap").innerHTML='<div class="card muted">Môn này chưa có bài nào được tóm tắt. Bấm “Xử lý bài giảng mới” ở tab Hỏi đáp trước.</div>';return}
  if(stView==="map")drawMap();else if(stView==="cards"||stView==="deep"){genStatus();newDeck(false)}else if(stView==="quiz")quizSetup();else drawList();
}
function drawMap(){
  const l=lesson(),chips=ids=>{const v=ids.map(i=>ST.by.get(i)).filter(c=>c&&!ST.hidden.has(c.id));return v.length?'<div class="chips">'+v.slice(0,6).map(c=>`<span lang="ru" title="${esc(vi(c).replace(/[$\\]/g,""))}">${esc(c.ru)}</span>`).join("")+(v.length>6?`<span>+${v.length-6}</span>`:"")+"</div>":""};
  const count=ids=>[...ids].filter(i=>ST.by.has(i)&&!ST.hidden.has(i)).length;
  let nodes,title,sub;
  if(l){
    title=l.doc;sub=l.sections.length+" mục";
    nodes=l.sections.map((s,i)=>`<h3>${esc(s.title)}</h3>${chips(s.terms)}<details><summary>${s.points.length} ý chính</summary><ul>${s.points.map(p=>`<li>${esc(p)}</li>`).join("")}</ul></details><div class="row"><button data-log="${esc(l.doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(s.start)}">Lời giảng ${fmt(s.start)}</button>${count(s.terms)?`<button data-learn="${i}">Học ${count(s.terms)} từ</button>`:""}</div>`);
  }else{
    title=ST.subject||"(chung)";sub=ST.lessons.length+" bài";
    nodes=ST.lessons.map((x,i)=>{const ids=lessonIds(x);return `<h3>${esc(x.doc)}</h3>${x.date?`<div class="muted">${esc(x.date)}</div>`:""}${chips([...ids])}<details><summary>Tổng quan</summary><p>${esc(x.overview||"Chưa có.")}</p></details><div class="row"><button data-open="${i}">Mở sơ đồ bài</button></div>`});
  }
  const live=ST.cards.filter(c=>!ST.hidden.has(c.id)&&(!l||lessonIds(l).has(c.id)));
  $("stMap").innerHTML=`<div class="map"><svg class="links" aria-hidden="true"></svg><div class="hub"><b>${esc(title)}</b>${sub} · ${live.length} từ<br>đã thuộc ${live.filter(c=>ST.known.has(c.id)).length}</div>${nodes.map((h,i)=>`<article class="node" style="--hue:${HUES[i%8]}">${h}</article>`).join("")}</div>`;
  for(const d of $("stMap").querySelectorAll("details"))d.ontoggle=drawLinks;
  drawLinks();
}
function drawLinks(){
  const m=$("stMap").querySelector(".map");if(!m||$("paneStudy").hidden)return;
  const o=m.getBoundingClientRect(),h=m.querySelector(".hub").getBoundingClientRect(),hx=h.left-o.left+h.width/2,hy=h.top-o.top+h.height/2;
  m.querySelector(".links").innerHTML=[...m.querySelectorAll(".node")].map((n,i)=>{
    const r=n.getBoundingClientRect(),left=r.left+r.width/2<h.left,x=(left?r.right:r.left)-o.left,y=r.top-o.top+28,mid=(x+hx)/2;
    return `<path d="M${hx} ${hy}C${mid} ${hy} ${mid} ${y} ${x} ${y}" stroke="${HUES[i%8]}"/>`}).join("");
}
addEventListener("resize",()=>{if(ST&&stView==="map")drawLinks()});addEventListener("scroll",()=>{if(ST&&stView==="map")drawLinks()},{passive:true});
function newDeck(mix){
  const id=deck[pos]?.id;
  deck=pool().filter(c=>!ST.hidden.has(c.id)&&(!$("fcNew").checked||!ST.known.has(c.id))&&(stView!=="deep"||!$("fcNum").checked||needs(c.id)));
  if(mix)for(let i=deck.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[deck[i],deck[j]]=[deck[j],deck[i]]}
  pos=mix?0:Math.max(0,deck.findIndex(c=>c.id===id));flipped=edit=false;drawCard();
}
function drawCard(){
  const all=pool().filter(c=>!ST.hidden.has(c.id)),known=all.filter(c=>ST.known.has(c.id)).length,c=deck[pos];
  const deep=stView==="deep";$("fcAll").hidden=!only||deep;if(only)$("fcAll").textContent="✕ "+only.name;
  $("fcPos").textContent=deck.length?`Thẻ ${pos+1} / ${deck.length}`:"";$("fcKnown").textContent=`Đã thuộc ${known}/${all.length}`;
  $("fcBar").style.width=(all.length?known/all.length*100:0)+"%";
  if(!c){$("fcBox").innerHTML=`<div class="card muted" style="margin-top:14px">${all.length&&!(deep&&$("fcNum").checked)?"Bạn đã thuộc hết các thẻ ở đây.":deep&&$("fcNum").checked?"Không có thẻ nào cần đối chiếu số liệu ở đây.":deep?"Chưa có thẻ khái niệm. Chọn một bài rồi bấm “Tạo thẻ cho bài này”.":"Không có thẻ nào."}</div>`;return}
  if(deep){drawDeep(c);return}
  const front=dir==="ru"?`<b lang="ru">${esc(c.ru)}</b>`:`<b lang="vi">${esc(vi(c))}</b>`,back=dir==="ru"?`<b lang="vi">${esc(vi(c))}</b>`:`<b lang="ru">${esc(c.ru)}</b>`;
  $("fcBox").innerHTML=`<button class="fc" id="fcCard" aria-live="polite">${flipped?front.replace("<b","<span").replace("</b>","</span>")+back+(c.more&&!ST.progress.fixes[c.id]?`<span>${esc(c.more)}</span>`:"")+(ST.progress.fixes[c.id]?"<span>Nghĩa do bạn sửa.</span>":""):front+"<span>Bấm để xem nghĩa</span>"}</button>
  <div class="fcnav"><button id="fcPrev">← Trước</button><button id="fcFlip">Lật</button><button class="primary" id="fcNext">Sau →</button><button id="fcKnow" aria-pressed="${ST.known.has(c.id)}">${ST.known.has(c.id)?"✓ Đã thuộc":"Đánh dấu đã thuộc"}</button></div>
  <div class="fcmore">${c.refs.slice(0,3).map(r=>`<button data-log="${esc(r.doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(r.start)}" title="Mở đầu mục có từ này">${esc(r.doc)} · từ ${fmt(r.start)}</button>`).join("")}<button id="fcEdit">Sửa nghĩa</button><button id="fcHide">Ẩn thẻ</button></div>
  ${edit?`<div class="fcmore"><input id="fcVi" maxlength="300" value="${esc(vi(c))}" aria-label="Nghĩa tiếng Việt" style="flex:1 1 240px"><button class="primary" id="fcSave">Lưu</button>${ST.progress.fixes[c.id]?'<button id="fcReset">Dùng lại nghĩa máy</button>':""}</div>`:""}
  <p class="muted">Phím tắt: ← → chuyển thẻ, Space lật, K đánh dấu đã thuộc.</p>`;
  if(edit)$("fcVi").focus();
}
function drawDeep(c){
  const ok=ST.ok.has(c.id);
  $("fcBox").innerHTML=`<button class="fc${flipped?" long":""}" id="fcCard" aria-live="polite">${flipped?`<span lang="ru">${esc(c.ru)}</span><b lang="vi">${esc(vi(c))}</b><q lang="ru">${esc(c.quote)}</q>`:`<b lang="ru">${esc(c.ru)}</b><span lang="vi">${esc(c.q_vi)}</span><span>Bấm để xem đáp án${needs(c.id)?" · ⚠ có số liệu cần đối chiếu":""}</span>`}</button>
  ${flipped?numBox(c):""}
  <div class="fcnav"><button id="fcPrev">← Trước</button><button id="fcFlip">Lật</button><button class="primary" id="fcNext">Sau →</button><button id="fcKnow" aria-pressed="${ST.known.has(c.id)}">${ST.known.has(c.id)?"✓ Đã thuộc":"Đánh dấu đã thuộc"}</button></div>
  <div class="fcmore"><button id="fcOk" class="${ok?"":"primary"}">${ok?"✓ Đã duyệt, dùng cho quiz":"Duyệt: đáp án đúng"}</button><button data-log="${esc(c.refs[0].doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(c.refs[0].start)}">Lời giảng ${fmt(c.refs[0].start)}</button><button id="fcEdit">Sửa đáp án</button><button id="fcHide">Ẩn thẻ</button></div>
  ${edit?`<div class="fcmore"><textarea id="fcVi" maxlength="2000" rows="4" aria-label="Đáp án" style="flex:1 1 100%">${esc(vi(c))}</textarea><button class="primary" id="fcSave">Lưu</button>${ST.progress.fixes[c.id]?'<button id="fcReset">Dùng lại đáp án máy</button>':""}</div>`:""}
  <p class="muted">${ST.progress.fixes[c.id]?"Đáp án do bạn sửa. ":"Đáp án do máy viết từ lời giảng, có thể sai. "}Phím tắt: ← → chuyển thẻ, Space lật, K đánh dấu đã thuộc.</p>`;
  if(edit)$("fcVi").focus();
}
// Đối chiếu số liệu: máy chỉ cảnh báo, người học quyết định
let CK={},ckSeq=0;
const needs=id=>{const k=CK[id];return !!k&&!k.confirmed&&(k.status==="conflict"||k.status==="unverified")};
async function loadChecks(){
  const seq=++ckSeq,subj=ST.subject;
  try{const r=await fetch("/api/study/check?subject="+encodeURIComponent(subj));if(!r.ok)throw 0;const j=await r.json();if(seq!==ckSeq||ST?.subject!==subj)return false;CK=j}
  catch(e){if(seq===ckSeq){CK={};$("stErr").textContent="Chưa đối chiếu được số liệu của thẻ với lời giảng."}return false}
  $("fcNumText").textContent=`chỉ thẻ cần đối chiếu số liệu (${ST.concepts.filter(c=>needs(c.id)&&!ST.hidden.has(c.id)).length})`;
  return true;
}
function numBox(c){
  const k=CK[c.id];if(!k||k.status==="none")return "";
  if(k.status==="ok")return '<p class="muted">Các số liệu trong đáp án đều xuất hiện trong đoạn lời giảng quanh câu trích.</p>';
  const s=k.source,tag={conflict:["t-bad","có thể mâu thuẫn"],unverified:["t-warn","chưa xác minh"]};
  return `<div class="numbox"><b>${k.confirmed?"✓ Bạn đã đối chiếu số liệu của thẻ này":"⚠ Số liệu cần đối chiếu"}</b>
  <ul>${k.items.map(x=>`<li><span class="tag ${tag[x.status][0]}">${tag[x.status][1]}</span><b>${esc(x.raw)}</b>: ${esc(x.reason)}${x.found.length?` (${x.found.map(esc).join(", ")})`:""}</li>`).join("")}</ul>
  ${s?`<div class="muted">Lời giảng gốc ${fmt(s.start)} – ${fmt(s.end)}</div><blockquote lang="ru">${esc(s.text)}</blockquote>`:'<p class="muted">Không định vị được câu trích trong bản phiên âm hiện tại.</p>'}
  <div class="row">${s?`<button data-log="${esc(c.refs[0].doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(s.start)}">Mở và nghe đoạn này</button>`:""}<button id="fcNumOk">${k.confirmed?"Bỏ xác nhận":"Tôi đã đối chiếu, số liệu đúng"}</button></div>
  <p class="muted" style="margin:8px 0 0">Đây là cảnh báo tự động, không phải kết luận đáp án sai. Nếu số liệu sai, bấm “Sửa đáp án”.</p></div>`;
}
let genTimer=0;
function genStatus(){
  const l=lesson(),g=ST.gen;$("genGo").disabled=!l||!!genTimer;
  if(genTimer)return;
  let m=!l?"Chọn một bài ở ô “Bài” để tạo thẻ. Ollama viết khoảng 2 câu cho mỗi 10 phút giảng.":l.concepts==null?"Bài này chưa có thẻ.":`Bài này có ${l.concepts} thẻ.`;
  if(l&&g.id===l.id){if(!g.parts)m="Lời giảng ghi được của bài này quá ngắn để tạo thẻ.";else if(g.failed)m+=` ${g.failed}/${g.parts} phần bị lỗi, bấm lại để làm tiếp.`;else if(g.added===0)m+=" Đã xử lý đủ các phần, không viết thêm thẻ nào."}
  $("genInfo").textContent=m;$("genGo").textContent=l&&l.concepts!=null?"Tạo tiếp phần còn thiếu":"Tạo thẻ cho bài này";
}
$("genGo").onclick=async()=>{
  const l=lesson();if(!l||genTimer)return;$("stErr").textContent="";
  try{const r=await fetch("/api/study/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:l.id})});const j=await r.json();if(!r.ok){$("stErr").textContent=j.error||"Không tạo được.";return}}
  catch(e){$("stErr").textContent="Không kết nối được tới app.";return}
  $("genGo").disabled=true;const t0=Date.now(),id=l.id,subj=ST.subject;
  genTimer=setInterval(async()=>{
    $("genInfo").innerHTML='<span class="spin"></span> Ollama đang viết thẻ… '+Math.round((Date.now()-t0)/1000)+" s. Hỏi đáp tạm dừng trong lúc này.";
    let j;try{j=await (await fetch("/api/status")).json()}catch(e){clearInterval(genTimer);genTimer=0;$("stErr").textContent="Mất kết nối hoặc phiên đã hết hạn. Mở lại ứng dụng để xem kết quả.";genStatus();return}
    if(j.job.running||!genTimer)return;
    clearInterval(genTimer);genTimer=0;
    if(ST.subject===subj)await loadStudy(lesson()?.id||id);
    if(j.job.ok===false)$("stErr").textContent="Tạo thẻ bị dừng. Kiểm tra Ollama rồi thử lại.";
  },2000);
};
