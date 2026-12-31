const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=t=>{t=Math.max(0,Math.floor(t||0));const h=Math.floor(t/3600),m=Math.floor(t%3600/60),s=t%60;return[h,m,s].map(x=>String(x).padStart(2,"0")).join(":")};
const KIND={lecture:"bài giảng",summary:"tóm tắt máy",board:"ảnh bảng",pdf:"PDF",table:"bảng",note:"ghi chú"};
const VERD={supported:["t-ok","có nguồn xác nhận"],partial:["t-warn","đúng một phần"],unsupported:["t-bad","nguồn không nói điều này"],
 no_citation:["t-bad","không trích nguồn"],off_topic:["t-bad","đúng nguồn nhưng lạc đề"],not_found:["t-ok","báo không tìm thấy"],unchecked:["t-warn","chưa kiểm được"],
 unverified:["t-warn","không dẫn được câu gốc"],conclusion:["t-ok","câu kết luận"]};
const STAT={SUPPORTED:["t-ok","có nguồn gốc xác nhận"],PARTIALLY_SUPPORTED:["t-warn","đúng một phần"],INFERRED:["t-warn","suy luận / chỉ có tóm tắt máy"],
 CONTRADICTED:["t-bad","nguồn nói ngược lại"],NOT_FOUND:["t-bad","không có trong nguồn"]};
let lastTask=null;
function renderTask(t){
  if(!t||!t.sections)return;
  resetReader();$("questionBox").hidden=false;
  let s=`<div class="card"><h2>Phân tích: ${esc(t.doc)}</h2><div class="muted">${t.sections.length} bước · môn ${esc(t.subject||"tất cả")} · ${t.seconds} s · bản lưu: index\\tasks\\</div></div>`;
  t.sections.forEach((x,si)=>{
    let a=esc(x.answer||"");
    for(const c of (x.claims||[])){if(["unsupported","no_citation","off_topic","partial","unverified"].includes(c.verdict)){const tt=esc(c.text),i=a.indexOf(tt);
      if(i>=0)a=a.slice(0,i)+`<span class="s-${c.verdict}" title="${esc((VERD[c.verdict]||["",c.verdict])[1])}">`+tt+"</span>"+a.slice(i+tt.length)}}
    a=md(a.replace(/\[(\d+)\]/g,(m,n)=>`<a class="cite" data-n="s${si}-${n}">${n}</a>`));
    const used=new Set(x.used||[]);
    let src="";
    for(const y of x.sources.filter(y=>used.has(y.n))){
      let act="";if(y.audio&&y.start!=null)act+=`<button data-play="${esc(y.audio)}" data-start="${y.start}" data-label="${esc(y.label)}">Nghe từ ${fmt(y.start)}</button>`;
      src+=`<div class="src" id="srcs${si}-${y.n}"><div class="h"><a class="cite" data-n="s${si}-${y.n}">${y.n}</a><span class="lbl">${esc(y.label)}</span>${y.date?`<span class="muted">${esc(y.date)}</span>`:""}<span style="flex:1"></span>${act}</div>
        <div class="txt" title="Bấm để xem đủ">${esc(y.text)}</div>${(y.images&&y.images.length)?`<div class="thumbs">${y.images.map(im=>`<a href="${esc(im.url)}" target="_blank"><img loading="lazy" src="${esc(im.url)}" alt="ảnh bảng">${fmt(im.t)}</a>`).join("")}</div>`:""}</div>`}
    s+=`<div class="card"><h2>${esc(x.id)} ${esc(x.title)}</h2><details class="all"><summary>Nội dung bước này trong file</summary><div class="quote" style="white-space:pre-wrap">${esc(x.text)}</div></details>
      <div class="answer" style="margin-top:8px">${a}</div>${src}</div>`;
  });
  $("result").innerHTML=s;
}
async function loadTask(){try{const t=await (await fetch("/api/task")).json();if(t&&t.time&&t.time!==lastTask){lastTask=t.time;renderTask(t)}}catch(e){}}
const STEP={rewrite:"dịch câu hỏi",embed:"tìm",answer:"trả lời",verify:"kiểm tra chéo",second:"ý kiến 2"};
let lastJobRunning=false;

const sound=$("audio");
let activeUrl="",cue=0,stopAt=0,originCite=null,answerQuestion="";
sound.addEventListener("timeupdate",()=>{if(stopAt&&sound.currentTime>=stopAt){sound.pause();stopAt=0}});
const stamp=t=>fmt(Number.isFinite(t)?t:0).replace(/^00:/,"");
function closeAudio(){
  sound.pause();sound.onloadedmetadata=null;sound.removeAttribute("src");sound.load();
  activeUrl="";$("player").hidden=true;document.body.classList.remove("listening");
}
function play(url,start,label){
  if(!url||!Number.isFinite(start))return;
  $("player").hidden=false;document.body.classList.add("listening");
  cue=Math.max(0,start);$("now").textContent=label+" · "+stamp(cue);
  $("soundError").textContent="";
  const go=()=>{
    sound.currentTime=Math.min(cue,Number.isFinite(sound.duration)?sound.duration:cue);
    sound.playbackRate=Number($("rate").value);
    sound.play().catch(e=>{if(e.name!=="AbortError"&&activeUrl===url)$("soundError").textContent="Không phát được âm thanh. Kiểm tra bản ghi."});
  };
  sound.onloadedmetadata=null;
  if(activeUrl===url&&sound.readyState>=1){go();return}
  sound.onloadedmetadata=go;activeUrl=url;sound.src=url;sound.load();
}
sound.onerror=()=>{if(activeUrl)$("soundError").textContent="Không mở được bản ghi."};
$("rate").onchange=()=>{sound.playbackRate=Number($("rate").value)};
$("closeAudio").onclick=closeAudio;
$("replay").onclick=()=>{sound.currentTime=cue;sound.play().catch(()=>{$("soundError").textContent="Không phát được bản ghi."})};
for(const [id,by] of [["rewind",-5],["forward",5]])$(id).onclick=()=>{
  if(Number.isFinite(sound.duration))sound.currentTime=Math.max(0,Math.min(sound.duration,sound.currentTime+by));
};
function resetReader(){
  $("reader").hidden=true;$("evidence").replaceChildren();$("sourceTabs").replaceChildren();
  document.body.classList.remove("reading");originCite=null;
}
function selectSource(n,trigger){
  const target=$("src"+n);
  if(!target||!$("evidence").contains(target))return;
  if(trigger&&!$("reader").contains(trigger))originCite=trigger;
  if(trigger&&$("reader").dataset.source!==String(n)&&!sound.paused)sound.pause();
  for(const el of $("evidence").children)el.hidden=el!==target;
  for(const b of document.querySelectorAll("#result [data-n],#sourceTabs [data-n]")){
    b.setAttribute("aria-pressed",String(b.dataset.n===String(n)));
  }
  $("reader").dataset.source=n;
  if(trigger&&!$("reader").contains(trigger)){
    if(matchMedia("(max-width:950px)").matches){
      $("reader").focus({preventScroll:true});$("reader").scrollIntoView({block:"start"});
    }else if($("reader").getBoundingClientRect().top>innerHeight-150){
      $("reader").scrollIntoView({block:"nearest"});
    }
  }
}
$("toAnswer").onclick=()=>{
  const el=originCite?.isConnected?originCite:$("result");
  el.focus({preventScroll:true});el.scrollIntoView({block:"center"});
};
$("newQuestion").onclick=()=>{
  $("questionBox").hidden=!$("questionBox").hidden;
  if(!$("questionBox").hidden){$("q").focus();$("q").select()}
  else $("result").scrollIntoView({block:"start"});
};
function citation(n){
  return '<button type="button" class="cite" data-n="'+n+'" aria-label="Xem nguồn '+n+'">'+n+'</button>';
}

function md(h){
  return h.replace(/\*\*([^*\n]+)\*\*/g,"<b>$1</b>")
          .replace(/^[-*] /gm,"• ");
}
const viDate=d=>String(d||"").split("-").reverse().join(".");
const dayWhy=(st,c)=>st==="conflict"?(c.filename&&c.recorded?`tên tệp ghi ${esc(viDate(c.filename))}, bản ghi âm ghi ${esc(viDate(c.recorded))}`:"có nhiều bài trùng tên khác ngày"):"không có thông tin ngày";
function dateNote(f){                            // bộ lọc ngày: nói rõ bài nào không được xét và vì sao
  if(!f)return "";
  const n=f.conflict.length+f.unknown.length;if(!n&&!f.other)return "";
  const li=(a,st)=>a.map(x=>`<li>${esc(x.doc)}${x.subject?` <span class="muted">(${esc(x.subject)})</span>`:""}: ${dayWhy(st,x)}</li>`).join("");
  return `<div class="check"><b>Bộ lọc ngày:</b> ${n?`${n} bài giảng không được xét vì chưa xác định được ngày (${[f.conflict.length?f.conflict.length+" bài mâu thuẫn ngày":"",f.unknown.length?f.unknown.length+" bài không có ngày":""].filter(Boolean).join(", ")}).`:"mọi bài giảng đều có ngày xác định."}${f.other?` ${f.other} tài liệu không phải bài giảng cũng không được xét vì không gắn với ngày.`:""}${n?`<details class="all"><summary>Xem các bài này</summary><ul>${li(f.conflict,"conflict")}${li(f.unknown,"unknown")}</ul></details><button data-dates>Kiểm tra và xác nhận ngày</button>`:""}</div>`;
}
// Ghi chú nằm trong thuộc tính title: mã hoá [ và * để bước tạo nút trích dẫn, chữ đậm không chèn thẻ vào đó.
const tip=s=>esc(s).replace(/\[/g,"&#91;").replace(/\*/g,"&#42;");
function answerHtml(r){
  let html=esc((r.answer||"").replace(/\s*⚠/g,""));
  for(const c of (r.claims||[])){
    if(["unsupported","no_citation","off_topic","partial","unverified"].includes(c.verdict)){
      const t=esc(c.text);const i=html.indexOf(t);
      if(i>=0)html=html.slice(0,i)+`<span class="s-${c.verdict}" title="${tip(VERD[c.verdict][1]+(c.note?": "+c.note:""))}">`+t+"</span>"+html.slice(i+t.length);
    }
  }
  html=html.replace(/\[(\d+)\]/g,(m,n)=>citation(n));
  return md(html);
}
function render(r,pending){
  const html=answerHtml(r);
  let s=`<h2 class="question">${esc(answerQuestion)}</h2><div class="card response"><div class="eyebrow">Câu trả lời <small>${(r.used||[]).length} nguồn được trích</small></div><div class="answer">${html}</div>${dateNote(r.date_filter)}`;
  const usedSubj=[...new Set((r.sources||[]).filter(x=>(r.used||[]).includes(x.n)).map(x=>x.subject||"(chung)"))];
  if(usedSubj.length>1&&$("subj").value==="__all__")
    s+=`<div class="check" style="background:var(--warn-bg)">⚠ Câu trả lời lấy nguồn từ <b>${usedSubj.length} môn</b> (${usedSubj.map(esc).join(", ")}). Nếu câu hỏi thuộc một môn, chọn ô <b>Môn</b> rồi hỏi lại để không bị lẫn khái niệm.</div>`;
  if(r.claims&&r.claims.length){
    const hasSt=r.claims.some(c=>c.status);
    const ok=r.claims.filter(c=>hasSt?c.status==="SUPPORTED":c.verdict==="supported").length;
    s+=`<div class="check"><b>Kiểm tra chéo:</b> ${ok}/${r.claims.length} câu được nguồn ${hasSt?"gốc ":""}xác nhận`;
    if(r.status_counts)s+=`<div class="muted">${Object.entries(r.status_counts).filter(([k,v])=>v).map(([k,v])=>`${(STAT[k]||["",k])[1]}: ${v}`).join(" · ")}</div>`;
    for(const c of r.claims){if(c.status==="SUPPORTED"||(!c.status&&["supported","not_found","conclusion"].includes(c.verdict))||(c.status===null&&["not_found","conclusion","task"].includes(c.verdict)))continue;
      const v=c.status?STAT[c.status]:(VERD[c.verdict]||["t-warn",c.verdict]);const why=c.status_reason||c.note;
      s+=`<div class="item"><span class="tag ${v[0]}">${v[1]}</span>${esc(c.text.replace(/\s*\[\d+\]/g,"").slice(0,140))}${why?` <span class="muted">— ${esc(why)}</span>`:""}</div>`}
    const q=r.claims.filter(c=>c.quote);
    if(q.length){s+=`<details class="all"><summary>Xem câu gốc trong nguồn cho từng câu (${q.length})</summary>`;
      for(const c of q)s+=`<div class="item"><span class="tag ${(VERD[c.verdict]||["t-warn"])[0]}">${(VERD[c.verdict]||["",c.verdict])[1]}</span>${esc(c.text.replace(/\s*\[\d+\]/g,"").slice(0,160))}<div class="quote">«${esc(c.quote)}»</div></div>`;
      s+="</details>"}
    s+="</div>";
  }else if(pending){s+=`<div class="check muted"><span class="spin"></span> Đang kiểm tra chéo từng câu với nguồn… (có thể đọc câu trả lời trước)</div>`}
  if(r.bad&&r.bad.length)s+=`<div class="muted" style="margin-top:6px">Đã gỡ trích dẫn không tồn tại: ${r.bad.join(", ")}</div>`;
  if(r.second)s+=`<div class="second"><b>Ý kiến thứ hai</b> (model khác, cùng nguồn):\n${md(esc(r.second)).replace(/\[(\d+)\]/g,(m,n)=>citation(n))}</div>`;
  const tm=Object.entries(r.timings||{}).filter(([k,v])=>v).map(([k,v])=>(STEP[k]||k)+" "+v).join(" · ");
  if(r.seconds!=null)s+='<div class="muted" title="'+esc(tm)+'">'+esc(r.seconds)+' giây</div>';
  const used=new Set(r.used||[]);
  const order=[...r.sources].sort((a,b)=>(used.has(b.n)-used.has(a.n))||a.n-b.n);
  const previous=$("reader").hidden?null:$("reader").dataset.source;
  let tabs="",quotes="",rows="";
  for(const x of order){
    const n=Number(x.n);if(!Number.isInteger(n)||n<1)continue;
    const audio=x.audio&&x.start!=null&&Number.isFinite(Number(x.start));
    const time=audio?stamp(Number(x.start)):"";
    const label=esc(x.label),kind=esc(KIND[x.kind]||x.kind);
    tabs+=citation(n);
    const meta=[x.subject,x.date||(x.date_status==="conflict"?"ngày chưa xác định":""),used.has(x.n)?"":"Không trích dẫn"].filter(Boolean).map(esc).join(" · ");
    let links="";
    if(audio)links+='<button class="primary hear" data-play="'+esc(x.audio)+'" data-start="'+Number(x.start)+'" data-label="'+label+'"><span aria-hidden="true">▶</span> Nghe từ '+time+'</button>';
    if(x.kind==="lecture"&&x.start!=null)links+='<button data-log="'+esc(x.doc)+'" data-subject="'+esc(x.subject||"")+'" data-at="'+Number(x.start)+'">Đọc cả bài</button>';
    if(x.open)links+='<a class="openFile" href="'+esc(x.open)+'" target="_blank" rel="noopener">'+(x.kind==="pdf"?"Mở trang":"Mở tệp")+'</a>';
    const images=(x.images||[]).map(im=>'<a href="'+esc(im.url)+'" target="_blank" rel="noopener"><img loading="lazy" src="'+esc(im.url)+'" alt="Ảnh bảng">'+fmt(im.t)+'</a>').join("");
    quotes+='<article id="src'+n+'" hidden><div class="sourceMeta">'+kind+(time?" · "+time:"")+'</div><h3>'+label+'</h3><div class="muted">'+meta+'</div><blockquote dir="auto">'+esc(x.text)+'</blockquote><div class="thumbs">'+images+'</div><div class="row">'+links+'</div></article>';
    rows+='<button class="sourceRow" data-n="'+n+'"><span class="num">'+n+'</span><span class="sourceName">'+label+'</span><span class="sourceTime">'+(time||kind)+'</span><span aria-hidden="true">›</span></button>';
  }
  s+='</div>';
  if(rows)s+='<div class="card references"><h2>Nguồn đối chiếu</h2>'+rows+'</div>';
  $("result").innerHTML=s;
  $("sourceTabs").innerHTML=tabs;$("evidence").innerHTML=quotes;
  $("reader").hidden=!quotes;
  if(!document.body.classList.contains("reading"))$("questionBox").hidden=true;   // lần vẽ sau kiểm tra chéo: giữ ô hỏi đang mở
  document.body.classList.add("reading");
  const first=(r.answer||"").match(/\[(\d+)\]/)?.[1];
  const chosen=[previous,first].find(n=>n&&order.some(x=>String(x.n)===n));
  if(quotes)selectSource(chosen||$("evidence").firstElementChild.id.slice(3));
  if(!pending&&$("result").getBoundingClientRect().top<0)$("result").scrollIntoView({block:"start"});
  if(r.saved && !pending && r.answer_id){
    const form=document.createElement("form");
    form.className="card";
    form.innerHTML='<b>Phản hồi trên máy</b> <select name="rating"><option value="correct">Chính xác</option><option value="wrong_content">Sai nội dung</option><option value="wrong_source">Sai nguồn</option><option value="bad_translation">Dịch sai</option><option value="wrong_formula">Sai công thức</option><option value="missing_info">Thiếu thông tin</option></select> <textarea name="correction" placeholder="Đáp án đúng (tuỳ chọn)" maxlength="5000"></textarea><label><input type="checkbox" name="candidate"> Dùng làm câu kiểm thử</label> <button type="submit">Lưu phản hồi</button> <output></output>';
    form.onsubmit=async e=>{
      e.preventDefault();
      const b=form.querySelector("button"), msg=form.querySelector("output"), f=form.elements;
      b.disabled=true;
      try{
        const resp=await fetch("/api/feedback",{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({answer_id:r.answer_id,labels:[f.rating.value],correct_answer:f.correction.value,use_as_test:f.candidate.checked})});
        if(!resp.ok)throw Error();
        msg.textContent="Đã lưu trên máy.";
      }catch{msg.textContent="Chưa lưu được phản hồi.";b.disabled=false}
    };
    $("result").append(form);
  }
}

document.addEventListener("click",e=>{
  const c=e.target.closest(".cite");
  const pick=e.target.closest("#result .sourceRow,#result button.cite,#sourceTabs button");
  if(pick){selectSource(pick.dataset.n,pick);return}
  if(c){const el=$("src"+c.dataset.n);if(el){document.querySelectorAll(".src.hl").forEach(x=>x.classList.remove("hl"));el.classList.add("hl");el.scrollIntoView({behavior:"smooth",block:"center"})}return}
  const b=e.target.closest("[data-play]");if(b){play(b.dataset.play,parseFloat(b.dataset.start),b.dataset.label);stopAt=b.dataset.end?parseFloat(b.dataset.end):0;return}
  const t=e.target.closest(".src .txt");if(t){t.classList.toggle("open");return}
  const h=e.target.closest(".hist [data-q]");if(h){showPane("ask");$("questionBox").hidden=false;$("q").value=h.dataset.q;$("q").focus()}
});

function checkFailed(msg){                       // ô hỏi đang ẩn -> báo ngay trong câu trả lời, dừng vòng xoay
  const box=$("result").querySelector(".check .spin")?.parentElement;
  if(!box)return false;
  box.setAttribute("role","alert");box.textContent="⚠ Chưa kiểm tra chéo được: "+msg+" — câu trả lời này chưa được xác nhận.";
  return true;
}
async function ask(){
  const q=$("q").value.trim();$("err").textContent="";
  if(!q){$("err").textContent="Nhập câu hỏi trước đã.";return}
  if($("ask").disabled)return;
  answerQuestion=q;resetReader();$("result").replaceChildren();
  $("ask").disabled=true;const t0=Date.now();
  const tick=setInterval(()=>{$("busy").innerHTML=`<span class="spin"></span> Đang tìm và trả lời… ${Math.round((Date.now()-t0)/1000)} s`},500);
  try{
    const r=await fetch("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:q,doc:$("doc").value,subject:$("subj").value,
      date_from:$("dfrom").value||null,date_to:$("dto").value||null,only:$("kind").value?[$("kind").value]:null,
      lang:$("lang").value,no_check:!$("check").checked,strict:$("strict").checked,second:$("second").checked,save:$("save").checked})});
    const j=await r.json();
    if(!r.ok||j.error){$("err").textContent=j.error||("Lỗi "+r.status)}
    else{render(j,!!j.check_id);
      if(j.check_id){
        const r2=await fetch("/api/check",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:j.check_id})});
        const j2=await r2.json();if(r2.ok&&!j2.error)render(j2,false);else checkFailed(j2.error||("lỗi "+r2.status));
      }
      loadHist()}
  }catch(e){const m="Không kết nối được tới app. Cửa sổ đen (app.py) còn mở không?";if(!checkFailed(m))$("err").textContent=m}
  finally{clearInterval(tick);$("busy").textContent="";$("ask").disabled=false}
}
$("ask").onclick=ask;$("q").addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.ctrlKey||!e.shiftKey)){e.preventDefault();ask()}});

let subjRestored=false;
function savedSubj(){try{return localStorage.getItem("ra_subj")}catch(e){return null}}
function filterCount(){
  const n=["doc","kind","dfrom","dto"].filter(id=>$(id).value).length;
  $("filterCount").textContent=n?"("+n+")":"";
}
$("refine").addEventListener("change",filterCount);
$("firstIndex").onclick=()=>$("btnIndex").click();
async function status(){
  try{
    const j=await (await fetch("/api/status")).json();
    $("welcome").hidden=!!j.index;
    $("docinfo").textContent=j.index?`${j.chunks} đoạn · cập nhật ${j.built_at}`+(j.excluded?` · ${j.excluded} tệp bị loại theo exclude.txt`:"")+(j.exclude_error?" · ⚠ "+j.exclude_error:""):"Chưa có chỉ mục.";
    const seen=new Set(),sel=$("doc"),cur=sel.value,ss=$("subj"),scur=ss.value;
    const subjects=[...new Set(j.docs.map(d=>d.subject||"(chung)"))];
    ss.innerHTML='<option value="__all__">tất cả các môn</option>'+subjects.map(x=>`<option>${esc(x)}</option>`).join("");
    const wantS=subjRestored?scur:(savedSubj()||scur);subjRestored=true;   // nhớ môn đã chọn lần trước
    ss.value=subjects.includes(wantS)?wantS:"__all__";
    const inSubj=d=>ss.value==="__all__"||(d.subject||"(chung)")===ss.value;
    let lastS=null;
    $("docs").innerHTML=j.docs.filter(d=>d.kind!=="summary").map(d=>{const sj=d.subject||"(chung)";const head=sj!==lastS?`<div style="border:0;font-weight:600;padding-top:8px;color:var(--text)">${esc(sj)}</div>`:"";lastS=sj;
      return head+`<div><span>${esc(d.doc)}</span><span class="muted">${KIND[d.kind]||d.kind}${d.date?" · "+esc(d.date):d.date_status==="conflict"?" · ngày chưa xác định":""}</span></div>`}).join("");
    sel.innerHTML='<option value="">tất cả tài liệu</option>'+j.docs.filter(d=>inSubj(d)&&!seen.has(d.doc)&&seen.add(d.doc)).map(d=>`<option>${esc(d.doc)}</option>`).join("");
    sel.value=[...sel.options].some(o=>o.value===cur)?cur:"";
    const L=$("log"),run=j.job.running;
    if(run||j.job.log.length){L.style.display="block";L.textContent=(run?"⏳ ":(j.job.ok?"✓ ":"✗ "))+j.job.name+"\n"+j.job.log.join("\n");L.scrollTop=L.scrollHeight}
    filterCount();
    $("firstIndex").disabled=$("btnIndex").disabled=$("btnProc").disabled=$("btnExam").disabled=run;
    if(j.auto&&document.activeElement!==$("auto"))$("auto").checked=j.auto.on;
    if(lastJobRunning&&!run){loadHist();if(j.task_time&&j.task_time!==lastTask)loadTask()}lastJobRunning=run;
  }catch(e){$("docinfo").textContent="Mất kết nối với app."}
}
async function job(url,body){await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})});status()}
$("btnIndex").onclick=()=>job("/api/index");
$("btnTask").onclick=()=>{const d=$("doc").value;$("err").textContent="";
  if(!d){$("refine").open=true;$("doc").focus();$("err").textContent="Chọn file đề ở ô “Chỉ tìm trong” trước (vd Задание_3.7.pdf), rồi bấm Phân tích đề.";return}
  resetReader();$("result").innerHTML=`<div class="card muted"><span class="spin"></span> Đang phân tích «${esc(d)}»… mỗi bước ~15–25 s, tiến độ hiện ở khung bên phải.</div>`;
  job("/api/task",{doc:d,subject:$("subj").value,check:$("check").checked})};
$("subj").onchange=()=>{try{localStorage.setItem("ra_subj",$("subj").value)}catch(e){}status()};
$("btnExam").onclick=()=>{const s=$("subj").value;if(!s||s==="__all__"||s==="(chung)"){alert("Chọn một môn ở ô “Môn” trước.");return}job("/api/exam",{subject:s})};
$("auto").onchange=async e=>{
  const box=e.target, wanted=box.checked;
  box.disabled=true;
  try{
    const r=await fetch("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({auto_process:wanted})});
    const data=await r.json();
    if(!r.ok){box.checked=!wanted;alert(data.error||"Không lưu được cài đặt.")}
    else box.checked=data.auto_process;
  }catch{box.checked=!wanted;alert("Không xác nhận được cài đặt.")}
  finally{box.disabled=false;status()}
};
$("btnProc").onclick=()=>{const s=prompt("Bài nằm trong thư mục môn sẽ tự lấy tên môn theo thư mục.\nTên môn (tiếng Nga) cho các bài nằm thẳng trong data\\lectures:","Строительная механика");if(s!==null)job("/api/process",{subject:s,lang:$("lang").value})};
async function loadHist(){try{const h=await (await fetch("/api/history")).json();
  $("hist").innerHTML=h.length?h.slice(0,15).map(x=>`<div data-q="${esc(x.question)}" title="${esc(x.time)}">${esc(x.question)}</div>`).join(""):'<span class="muted">Câu hỏi bạn chọn lưu sẽ xuất hiện ở đây.</span>'}catch(e){}}
status();loadHist();setInterval(status,3000);

// ---- v2.15: Nhiệm vụ học tập ----
const CAT={homework:"Bài tập về nhà",required_assignment:"Bài bắt buộc",optional_assignment:"Bài không bắt buộc",correction:"Sửa bài",
 submission:"Hạn nộp",exam:"Thi / kiểm tra",consultation:"Консультация",defence:"Bảo vệ (защита)",software:"Phần mềm",format:"Định dạng",grading:"Tiêu chí chấm",instruction:"Dặn dò"};
const OBL={mandatory:"bắt buộc",optional:"không bắt buộc",cancelled:"đã huỷ / không cần",unknown:"chưa rõ mức bắt buộc"};
const UST={pending:["t-warn","chưa xác nhận"],confirmed:["t-ok","đã xác nhận"],edited:["t-ok","đã sửa"],rejected:["t-bad","đã từ chối"]};
const REL={duplicate:"trùng với",deadline_changed:"đổi hạn so với",cancelled:"huỷ yêu cầu ở",supplemented:"bổ sung cho"};
let TASKS=[],REVIEWED=[];const EDIT=new Set();
function showPane(t){
  for(const [k,tab,pane] of [["ask","tabAsk","paneAsk"],["tasks","tabTasks","paneTasks"],["log","tabLog","paneLog"],["study","tabStudy","paneStudy"]]){
    $(tab).setAttribute("aria-pressed",t===k);$(tab).classList.toggle("on",t===k);$(pane).hidden=t!==k;
  }
  document.body.classList.toggle("inlog",t==="log"||t==="study");
  if(t==="tasks"){loadTasks();loadDates()}
}
$("tabAsk").onclick=()=>showPane("ask");$("tabTasks").onclick=()=>showPane("tasks");
