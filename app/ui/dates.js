// ---- Ngày bài giảng: xem, đối chiếu, xác nhận ----
let DAYS=[];
const BASIS={declared:"bạn đã xác nhận",filename:"theo tên tệp",recorded:"theo bản ghi âm","filename+recorded":"tên tệp và bản ghi khớp nhau"};
async function loadDates(){
  try{const r=await fetch("/api/dates");if(!r.ok)throw 0;DAYS=await r.json()}catch(e){$("dateErr").textContent="Không tải được danh sách ngày.";return}
  const bad=DAYS.filter(d=>d.status!=="ok").length,rank=d=>d.status==="conflict"?0:d.status==="unknown"?1:d.year_inferred?2:3;
  $("dateSum").textContent=bad?` · ${bad} bài cần xác nhận`:` · ${DAYS.length} bài, không có mâu thuẫn`;
  $("tDates").innerHTML=DAYS.map((d,i)=>({d,i})).sort((a,b)=>rank(a.d)-rank(b.d)||a.i-b.i).map(({d,i})=>{
    const c=d.candidates||{},use=(v,t)=>v&&v!==d.date?`<button data-day="${esc(v)}">${t} ${esc(viDate(v))}</button>`:"";
    return `<div class="dayrow" data-i="${i}"><div><b>${esc(d.doc)}</b> <span class="muted">${esc(d.subject||"(chung)")}</span><br>${d.status==="ok"?`${esc(viDate(d.date))} <span class="muted">${esc(BASIS[d.basis]||"")}${d.year_inferred?", năm do máy suy ra":""}</span>`:`<span class="tag t-warn">ngày chưa xác định</span>${dayWhy(d.status,c)}`}</div>
      ${use(c.filename,"Dùng ngày tên tệp")}${use(c.recorded,"Dùng ngày ghi âm")}<input type="date" value="${esc(d.date||"")}" aria-label="Ngày của bài ${esc(d.doc)}"><button data-save>Lưu ngày</button>${d.basis==="declared"?"<button data-undo>Bỏ xác nhận</button>":""}<button data-log="${esc(d.doc)}" data-subject="${esc(d.subject)}" data-at="0">Mở bài</button></div>`}).join("")||'<span class="muted">Chưa có bài nào.</span>';
}
$("tDates").addEventListener("click",async e=>{
  const b=e.target.closest("button"),row=b?.closest(".dayrow");if(!row||b.dataset.log!=null)return;
  const day="undo" in b.dataset?null:b.dataset.day||row.querySelector("input").value;
  $("dateErr").textContent=$("dateMsg").textContent="";
  if(day===""){$("dateErr").textContent="Chọn ngày trước khi lưu.";return}
  b.disabled=true;
  try{const r=await fetch("/api/dates",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:DAYS[row.dataset.i].id,date:day})});const j=await r.json();
    if(!r.ok){$("dateErr").textContent=j.error||"Không lưu được.";b.disabled=false;return}
    if(!genTimer)ST=null;
    status();await loadDates();$("dateMsg").textContent="Đã lưu. Bộ lọc và trích dẫn dùng ngày mới ngay. Bấm “Quét lại bài giảng” để tính lại hạn của nhiệm vụ.";
  }catch(err){$("dateErr").textContent="Không kết nối được tới app.";b.disabled=false}
});
document.addEventListener("click",e=>{if(e.target.closest("[data-dates]")){showPane("tasks");$("dateBox").open=true;$("dateBox").scrollIntoView({block:"start"})}});
function renderTasks(){
  if(!TASKS.length){$("tList").innerHTML='<span class="muted">Chưa có nhiệm vụ nào. Bấm “Quét lại bài giảng”.</span>';return}
  const byLec={};for(const t of TASKS)(byLec[t.lecture_id||"(không rõ bài)"]??=[]).push(t);
  let s="";
  for(const [lec,ts] of Object.entries(byLec)){
    const rv=REVIEWED.includes(lec);
    s+=`<div style="margin:14px 0 4px;font-weight:600">${esc(lec)} <span class="muted">${esc(ts[0].subject||"")} · ngày bài ${esc(ts[0].lecture_date||"?")}</span>
      <button data-rev="${esc(lec)}" data-on="${rv?0:1}" style="font-size:12px;padding:2px 8px;margin-left:6px">${rv?"✓ đã duyệt xong bài này":"Đánh dấu đã duyệt xong bài"}</button></div>`;
    for(const t of ts){
      const u=UST[t.user_status]||["",t.user_status];
      const due=t.deadline_date?(t.deadline_precision==="week"&&t.deadline_end?`tuần ${esc(t.deadline_date)} → ${esc(t.deadline_end)}`:esc(t.deadline_date)):(t.deadline_raw?`chưa quy đổi «${esc(t.deadline_raw)}»`:"không nêu hạn");
      const links=(t.links||[]).map(l=>`${REL[l.relation]||l.relation} một mục khác${l.detail&&l.detail.from?` (${esc(l.detail.from)} → ${esc(l.detail.to)})`:""}`).join("; ");
      s+=`<div class="task ${t.completion==="done"?"done":""} ${t.user_status==="rejected"?"rejected":""}" data-id="${esc(t.id)}">
        <h3><span class="tag ${u[0]}">${u[1]}</span>${esc(t.title)}</h3>
        <div class="meta">${esc(CAT[t.category]||t.category||"")} · ${esc(OBL[t.obligation]||"")} · hạn: <b>${due}</b>${t.deadline_basis?` <span title="${esc(t.deadline_basis)}">ⓘ</span>`:""} · bằng chứng: ${esc(t.evidence_status||"")}${t.origin==="manual"?" · bạn tự thêm":""}</div>
        <div style="margin-top:4px">${esc(t.description_vi||"")}</div>
        ${t.quote_ru?`<div class="ru">«${esc(t.quote_ru)}»</div>`:""}
        ${links?`<div class="meta" style="margin-top:4px">⚠ ${links}</div>`:""}
        ${EDIT.has(t.id)?`<div class="edit"><input data-f="title" value="${esc(t.title)}"><textarea data-f="description_vi">${esc(t.description_vi||"")}</textarea>
          <label>Hạn <input type="date" data-f="deadline_date" value="${esc(t.deadline_date||"")}"></label>
          <label>Mức <select data-f="obligation">${Object.entries(OBL).map(([k,v])=>`<option value="${k}" ${k===t.obligation?"selected":""}>${v}</option>`).join("")}</select></label>
          <button data-act="save">Lưu sửa</button><button data-act="cancel">Huỷ</button></div>`:""}
        <div class="acts">${t.audio&&t.ts_start!=null?`<button data-play="${esc(t.audio)}" data-start="${t.ts_start}" data-label="${esc(lec)}">Nghe từ ${fmt(t.ts_start)}</button>`:""}
          ${t.user_status!=="confirmed"&&t.user_status!=="edited"?`<button data-act="confirm">Xác nhận</button>`:""}
          ${t.user_status!=="rejected"?`<button data-act="reject">Từ chối</button>`:`<button data-act="reset">Bỏ từ chối</button>`}
          <button data-act="edit">Sửa</button>
          ${t.completion==="done"?`<button data-act="reopen">Mở lại</button>`:`<button data-act="done">Đánh dấu hoàn thành</button>`}
          <button data-act="hist">Lịch sử</button></div><div class="hist-out muted"></div></div>`}}
  $("tList").innerHTML=s}
async function tPost(path,body){const r=await fetch("/api/assignments/"+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const j=await r.json().catch(()=>({}));if(!r.ok||j.error){$("tErr").textContent=j.error||("Lỗi "+r.status);return null}$("tErr").textContent="";return j}
$("tList").addEventListener("click",async e=>{
  const rv=e.target.closest("[data-rev]");if(rv){if(await tPost("reviewed",{lecture_id:rv.dataset.rev,reviewed:rv.dataset.on==="1"}))loadTasks();return}
  const b=e.target.closest("[data-act]");if(!b)return;const card=b.closest(".task"),id=card.dataset.id,a=b.dataset.act;
  if(a==="edit"){EDIT.add(id);renderTasks();return}if(a==="cancel"){EDIT.delete(id);renderTasks();return}
  if(a==="hist"){const h=await (await fetch("/api/assignments/history?id="+id)).json();card.querySelector(".hist-out").innerHTML=(Array.isArray(h)?h:[]).map(x=>`${esc(x.time)} · ${esc(x.kind)}`).join("<br>");return}
  if(a==="save"){const f={};card.querySelectorAll("[data-f]").forEach(x=>f[x.dataset.f]=x.value);if(!f.deadline_date)delete f.deadline_date;
    if(await tPost("update",{id,action:"edit",fields:f})){EDIT.delete(id);loadTasks()}return}
  if(await tPost("update",{id,action:a}))loadTasks()});
["tSubj","tStatus","tDue","tComp"].forEach(k=>$(k).onchange=loadTasks);
$("tScan").onclick=async()=>{await tPost("scan",{});$("tList").innerHTML='<span class="spin"></span> Đang quét… (tiến độ ở khung bên phải)';setTimeout(loadTasks,4000)};
$("tAddOpen").onclick=()=>{$("tAdd").hidden=!$("tAdd").hidden};
$("tAddSave").onclick=async()=>{const s=$("tSubj").value;
  if(await tPost("add",{title:$("tAddTitle").value,lecture_id:$("tAddLec").value,deadline_date:$("tAddDue").value||null,description_vi:$("tAddDesc").value,subject:s==="__all__"?"":s})){$("tAdd").hidden=true;$("tAddTitle").value="";loadTasks()}};
