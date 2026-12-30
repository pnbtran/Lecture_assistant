// ---- Quiz: 4 lựa chọn, đáp án nhiễu lấy từ thẻ khác cùng môn ----
let QZ=null;
const words=s=>s.normalize("NFC").toLowerCase().match(/[\p{L}\d]+/gu)||[];
const same=(a,b)=>{const x=[...new Set(words(a))],y=[...new Set(words(b))];return !x.length||!y.length||x.every(w=>y.includes(w))||y.every(w=>x.includes(w))};
function shuffle(a){a=[...a];for(let i=a.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]]}return a}
function quizPool(src){const l=lesson();return src==="deep"?ST.concepts.filter(c=>ST.ok.has(c.id)&&!ST.hidden.has(c.id)&&(!l||c.refs[0].id===l.id)):ST.cards.filter(c=>!ST.hidden.has(c.id)&&(!l||lessonIds(l).has(c.id)))}
const quizAll=src=>src==="deep"?ST.concepts.filter(c=>ST.ok.has(c.id)&&!ST.hidden.has(c.id)):ST.cards.filter(c=>!ST.hidden.has(c.id));
function choices(c,all,src){
  const rw=new Set(words(c.ru)),len=vi(c).length,out=[c];
  const cand=shuffle(all).filter(x=>x.id!==c.id).map(x=>({x,s:(src==="deep"?0:words(x.ru).filter(w=>rw.has(w)).length)-Math.abs(vi(x).length-len)/Math.max(len,vi(x).length)})).sort((a,b)=>b.s-a.s);
  for(const {x} of cand){if(out.length===4)break;if(!out.some(o=>same(vi(o),vi(x))))out.push(x)}
  return out.length===4?shuffle(out):null;
}
function quizSetup(){
  QZ=null;const v=quizPool("vocab").length,d=quizPool("deep").length,w=ST.concepts.filter(c=>!ST.ok.has(c.id)&&!ST.hidden.has(c.id)).length;
  $("stQuiz").innerHTML=`<div class="card"><h3 style="margin-top:0">Chọn bộ câu hỏi</h3><div class="row">
  <button class="primary" data-start="ru" ${v?"":"disabled"}>Từ vựng Nga → Việt (${v})</button><button class="primary" data-start="vi" ${v?"":"disabled"}>Từ vựng Việt → Nga (${v})</button><button class="primary" data-start="deep" ${d?"":"disabled"}>Khái niệm đã duyệt (${d})</button>
  <label>Số câu <select id="qzN"><option>10</option><option>20</option><option value="999">tất cả</option></select></label></div>
  <p class="muted">Từ vựng dùng nghĩa máy viết, trừ thẻ bạn đã ẩn hoặc sửa. Khái niệm chỉ dùng thẻ bạn đã duyệt${w?`, còn ${w} thẻ chờ duyệt`:""}. Cần ít nhất 4 đáp án khác nhau trong môn.</p></div>`;
}
function startQuiz(kind,cards){
  const src=kind==="deep"?"deep":"vocab",all=quizAll(src),n=Number($("qzN")?.value||999);
  const qs=shuffle(cards||quizPool(src)).map(c=>({c,opts:choices(c,all,src),pick:-1})).filter(q=>q.opts).slice(0,n);
  if(!qs.length){$("stErr").textContent="Chưa đủ đáp án khác nhau để ra câu hỏi. Cần ít nhất 4 thẻ khác nghĩa trong môn.";return}
  $("stErr").textContent="";QZ={kind,qs,i:0};drawQuiz();
}
function drawQuiz(){
  const {kind,qs,i}=QZ,right=qs.filter(q=>q.pick>=0&&q.opts[q.pick].id===q.c.id).length;
  if(i>=qs.length){
    const miss=qs.filter(q=>q.opts[q.pick].id!==q.c.id);
    $("stQuiz").innerHTML=`<div class="card quiz"><h3>Đúng ${right}/${qs.length} câu</h3>${miss.map(q=>`<div class="miss"><b lang="ru">${esc(q.c.ru)}</b><br>${esc(vi(q.c))}</div>`).join("")}<div class="row" style="margin-top:16px">${miss.length?'<button class="primary" data-again>Làm lại câu sai</button>':""}<button data-setup>Chọn bộ khác</button></div></div>`;return}
  const q=qs[i],done=q.pick>=0,ask=kind==="vi"?vi(q.c):q.c.ru,r=q.c.refs[0];
  $("stQuiz").innerHTML=`<div class="meter"><i style="width:${i/qs.length*100}%"></i></div><div class="fcinfo"><span>Câu ${i+1}/${qs.length}</span><span>Đúng ${right}</span></div>
  <div class="card quiz" style="margin-top:14px"><h3 lang="${kind==="vi"?"vi":"ru"}">${esc(ask)}</h3>${kind==="deep"&&q.c.q_vi?`<p class="muted">${esc(q.c.q_vi)}</p>`:""}
  ${q.opts.map((o,k)=>`<button class="opt${done?(o.id===q.c.id?" good":k===q.pick?" bad":""):""}" data-opt="${k}" ${done?"disabled":""}><i>${k+1}</i><span>${esc(kind==="vi"?o.ru:vi(o))}</span></button>`).join("")}
  ${done?`<p role="status">${q.opts[q.pick].id===q.c.id?"✓ Đúng.":"✗ Chưa đúng. Đáp án đúng được tô xanh."} ${kind!=="deep"&&q.c.more&&!ST.progress.fixes[q.c.id]?esc(q.c.more):""}</p>${q.c.quote?`<p class="muted" lang="ru">«${esc(q.c.quote)}»</p>`:""}${needs(q.c.id)?'<p class="muted">⚠ Đáp án này có số liệu bạn chưa đối chiếu với lời giảng. Xem ở Thẻ khái niệm.</p>':""}<div class="row"><button class="primary" data-next>${i+1<qs.length?"Câu sau →":"Xem kết quả"}</button><button data-log="${esc(r.doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(r.start)}">Lời giảng ${fmt(r.start)}</button><button data-wrong>Đáp án máy sai: ẩn thẻ</button></div>`:""}</div>`;
}
$("stQuiz").onclick=async e=>{
  const b=e.target.closest("button");if(!b)return;const d=b.dataset;
  if(d.start)startQuiz(d.start);else if("setup" in d)quizSetup();
  else if("again" in d)startQuiz(QZ.kind,QZ.qs.filter(q=>q.opts[q.pick].id!==q.c.id).map(q=>q.c));
  else if(d.opt!=null&&QZ){QZ.qs[QZ.i].pick=Number(d.opt);drawQuiz()}
  else if("next" in d&&QZ){QZ.i++;drawQuiz()}
  else if("wrong" in d&&QZ){const z=QZ;if(await mark(z.qs[z.i].c.id,"hide")&&QZ===z){z.qs.splice(z.i,1);if(z.qs.length)drawQuiz();else quizSetup()}}
};
document.addEventListener("keydown",e=>{
  if($("paneStudy").hidden||stView!=="quiz"||!QZ||QZ.i>=QZ.qs.length||e.ctrlKey||e.altKey||e.metaKey||e.target.closest("input,select,textarea,dialog"))return;
  const q=QZ.qs[QZ.i];
  if(q.pick<0&&"1234".includes(e.key)&&e.key){q.pick=Number(e.key)-1;drawQuiz()}
  else if(q.pick>=0&&e.key==="Enter"&&!e.target.closest("button")){QZ.i++;drawQuiz()}
});
async function mark(id,action,vi){
  $("stErr").textContent="";
  try{const r=await fetch("/api/study/mark",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id,action,vi:vi||""})});const j=await r.json();
    if(!r.ok){$("stErr").textContent=j.error||"Không lưu được.";return false}
    ST.progress=j;ST.known=new Set(j.known);ST.hidden=new Set(j.hidden);ST.ok=new Set(j.approved);return true;
  }catch(e){$("stErr").textContent="Không lưu được: mất kết nối hoặc phiên đã hết hạn.";return false}
}
const go=n=>{if(deck.length){pos=(pos+n+deck.length)%deck.length;flipped=edit=false;drawCard()}};
const flip=()=>{if(deck.length){flipped=!flipped;drawCard()}};
async function know(){const c=deck[pos];if(c&&await mark(c.id,ST.known.has(c.id)?"unknown":"known"))drawCard()}
$("fcBox").onclick=async e=>{
  const c=deck[pos],id=e.target.closest("button")?.id;if(!c||!id)return;
  if(id==="fcCard"||id==="fcFlip")flip();else if(id==="fcPrev")go(-1);else if(id==="fcNext")go(1);else if(id==="fcKnow")know();
  else if(id==="fcOk"){if(await mark(c.id,ST.ok.has(c.id)?"unapprove":"approve"))drawCard()}
  else if(id==="fcNumOk"){const k=CK[c.id];if(await mark(c.id,k.confirmed?"numundo":"numok",k.confirmed?"":k.key)){await loadChecks();drawCard()}}
  else if(id==="fcEdit"){edit=!edit;drawCard()}
  else if(id==="fcSave"){const v=$("fcVi").value;if(await mark(c.id,"fix",v)){edit=false;flipped=true;drawCard();if(stView==="deep"&&await loadChecks())drawCard()}}
  else if(id==="fcReset"){if(await mark(c.id,"fix","")){edit=false;drawCard();if(stView==="deep"&&await loadChecks())drawCard()}}
  else if(id==="fcHide"&&await mark(c.id,"hide")){deck.splice(pos,1);if(pos>=deck.length)pos=0;flipped=edit=false;drawCard()}
};
document.addEventListener("keydown",e=>{
  if($("paneStudy").hidden||(stView!=="cards"&&stView!=="deep")||!ST||e.ctrlKey||e.altKey||e.metaKey||e.target.closest("input,select,textarea,dialog"))return;
  const f={ArrowLeft:()=>go(-1),ArrowRight:()=>go(1)," ":flip,k:know,K:know}[e.key];
  if(f&&!(e.key===" "&&e.target.closest("#fcBox button")&&e.target.id!=="fcCard")){e.preventDefault();f()}
});
function drawList(){
  const v=pool();
  $("stList").innerHTML=`<div class="fcinfo" style="margin-bottom:8px"><span>${v.length} từ · ${v.filter(c=>ST.hidden.has(c.id)).length} đang ẩn</span></div><div class="vlist">`+v.map(c=>{const h=ST.hidden.has(c.id);return `<b lang="ru"${h?' class="muted"':""}>${ST.known.has(c.id)?"✓ ":""}${esc(c.ru)}</b><span${h?' class="muted"':""}>${esc(vi(c))}</span><span><button data-vis="${c.id}">${h?"Hiện lại":"Ẩn"}</button></span>`}).join("")+"</div>";
}
$("stList").onclick=async e=>{const id=e.target.dataset.vis;if(id&&await mark(id,ST.hidden.has(id)?"show":"hide"))drawList()};
$("stView").onclick=e=>{const v=e.target.dataset.v;if(v&&ST){stView=v;only=null;drawStudy()}};
$("stSubj").onchange=()=>{$("stLesson").value="";QZ=null;loadStudy()};
$("stLesson").onchange=()=>{only=null;drawStudy()};
$("stMap").onclick=e=>{
  const o=e.target.dataset.open,n=e.target.dataset.learn;
  if(o!=null){$("stLesson").value=o;drawMap();$("paneStudy").scrollIntoView()}
  if(n!=null){const s=lesson().sections[n];only={ids:new Set(s.terms),name:s.title};stView="cards";drawStudy();$("paneStudy").scrollIntoView()}
};
$("fcDir").onclick=e=>{const d=e.target.dataset.d;if(!d)return;dir=d;for(const b of $("fcDir").children)b.setAttribute("aria-pressed",b===e.target);flipped=false;drawCard()};
$("fcMix").onclick=()=>newDeck(true);$("fcNew").onchange=()=>newDeck(false);$("fcNum").onchange=()=>newDeck(false);$("fcAll").onclick=()=>{only=null;newDeck(false)};
async function loadTasks(){
  const p=new URLSearchParams({subject:$("tSubj").value,status:$("tStatus").value,due:$("tDue").value,completion:$("tComp").value});
  try{const j=await (await fetch("/api/assignments?"+p)).json();TASKS=j.tasks||[];REVIEWED=j.reviewed||[];
    const subs=[...new Set($("subj").innerHTML.match(/<option>([^<]*)<\/option>/g)?.map(x=>x.replace(/<\/?option>/g,""))||[])],cur=$("tSubj").value;
    $("tSubj").innerHTML='<option value="__all__">tất cả các môn</option>'+subs.map(x=>`<option>${x}</option>`).join("");$("tSubj").value=[...$("tSubj").options].some(o=>o.value===cur)?cur:"__all__";
    renderTasks()}catch(e){$("tList").textContent="Không tải được danh sách."}}
