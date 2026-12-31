// ---- Công thức LaTeX -> MathML (trình duyệt tự vẽ, không thư viện, không mạng) ----
// Chỉ tạo nút bằng createElementNS + textContent: nội dung công thức không bao giờ thành HTML.
const MNS="http://www.w3.org/1998/Math/MathML";
const mel=(t,kids,at)=>{const e=document.createElementNS(MNS,t);if(typeof kids==="string")e.textContent=kids;else for(const k of kids||[])e.appendChild(k);for(const k in at||{})e.setAttribute(k,at[k]);return e};
const GREEK={alpha:"α",beta:"β",gamma:"γ",delta:"δ",epsilon:"ε",varepsilon:"ε",zeta:"ζ",eta:"η",theta:"θ",vartheta:"ϑ",iota:"ι",kappa:"κ",lambda:"λ",mu:"μ",nu:"ν",xi:"ξ",pi:"π",rho:"ρ",sigma:"σ",tau:"τ",upsilon:"υ",phi:"φ",varphi:"φ",chi:"χ",psi:"ψ",omega:"ω",Gamma:"Γ",Delta:"Δ",Theta:"Θ",Lambda:"Λ",Xi:"Ξ",Pi:"Π",Sigma:"Σ",Phi:"Φ",Psi:"Ψ",Omega:"Ω",ell:"ℓ",hbar:"ℏ",infty:"∞",partial:"∂",nabla:"∇",emptyset:"∅"};
const MOPS={cdot:"·",times:"×",div:"÷",pm:"±",mp:"∓",le:"≤",leq:"≤",ge:"≥",geq:"≥",ne:"≠",neq:"≠",approx:"≈",sim:"∼",equiv:"≡",propto:"∝",to:"→",rightarrow:"→",leftarrow:"←",Rightarrow:"⇒",Leftrightarrow:"⇔",mapsto:"↦",ll:"≪",gg:"≫",in:"∈",notin:"∉",subset:"⊂",cup:"∪",cap:"∩",forall:"∀",exists:"∃",ldots:"…",dots:"…",cdots:"⋯",vdots:"⋮",ddots:"⋱",circ:"∘",prime:"′",perp:"⊥",parallel:"∥",angle:"∠",mid:"|",vert:"|",Vert:"‖",langle:"⟨",rangle:"⟩",lbrace:"{",rbrace:"}",ast:"∗",star:"⋆",bullet:"•"};
const MBIG={sum:"∑",prod:"∏",int:"∫",iint:"∬",oint:"∮"};
const MFUN=new Set("sin cos tan cot tg ctg arcsin arccos arctan arctg sinh cosh tanh exp ln log lg max min lim det sup inf rank diag sgn".split(" "));
const MACC={dot:"˙",ddot:"¨",bar:"¯",overline:"¯",hat:"^",widehat:"^",tilde:"˜",widetilde:"˜",vec:"→"};
function texTokens(s){return s.match(/\\[a-zA-Z]+|\\[^]|\d+(?:[.,]\d+)?|\s+|[^]/g)||[]}
function texToMath(src,block){
  const T=texTokens(src);let i=0,depth=0;
  const ws=()=>{while(i<T.length&&/^\s+$/.test(T[i]))i++};
  const row=k=>k.length===1?k[0]:mel("mrow",k);
  const raw=()=>{ws();if(T[i]!=="{")return T[i++]||"";let d=1,o="";i++;while(i<T.length){if(T[i]==="{")d++;if(T[i]==="}"&&!--d){i++;return o}o+=T[i++]}throw Error("thiếu }")};
  const arg=()=>{ws();if(i>=T.length)throw Error("thiếu đối số");if(T[i]==="{"){i++;const k=list(t=>t==="}");if(T[i]!=="}")throw Error("thiếu }");i++;return row(k)}return atom()};
  const word=w=>{w=w.trim();return GREEK[w]?mel("mi",GREEK[w]):MFUN.has(w)?mel("mi",w):null};
  function delim(){ws();let d=T[i++]||"";if(d[0]==="\\")d=MOPS[d.slice(1)]||({"\\{":"{","\\}":"}","\\|":"‖"})[d]||"";return d==="."?"":d}
  function table(env,name){
    const rows=[[]];
    for(;;){
      const k=list(t=>t==="&"||t==="\\\\"||t==="\\end");rows[rows.length-1].push(mel("mtd",k));
      const t=T[i++];if(t==="&")continue;if(t==="\\\\"){rows.push([]);continue}
      if(t==="\\end"){if(raw()!==name)throw Error("sai tên môi trường");break}throw Error("thiếu \\end");
    }
    const last=rows[rows.length-1];if(rows.length>1&&last.length===1&&!last[0].childNodes.length)rows.pop();
    const tb=mel("mtable",rows.map(r=>mel("mtr",r)),env==="cases"||env.startsWith("align")?{columnalign:"left"}:{});
    const [a,b]={pmatrix:["(",")"],bmatrix:["[","]"],vmatrix:["|","|"],Bmatrix:["{","}"],cases:["{",""]}[env]||["",""];
    return mel("mrow",[...(a?[mel("mo",a,{stretchy:"true"})]:[]),tb,...(b?[mel("mo",b,{stretchy:"true"})]:[])]);
  }
  function atom(){
    ws();const t=T[i++];if(t===undefined)throw Error("hết sớm");
    if(t==="{"){const k=list(x=>x==="}");if(T[i]!=="}")throw Error("thiếu }");i++;return row(k)}
    if(t==="}"||t==="&")throw Error("thừa "+t);
    if(t[0]==="\\"){
      const c=t.slice(1);
      if(GREEK[c])return mel("mi",GREEK[c]);
      if(MBIG[c])return mel("mo",MBIG[c],{largeop:"true",movablelimits:"false"});
      if(MOPS[c])return mel("mo",MOPS[c],"|‖⟨⟩{}".includes(MOPS[c])?{stretchy:"false"}:{});
      if(MFUN.has(c))return mel("mi",c);
      if(/^[dtc]?frac$/.test(c)){const a=arg();return mel("mfrac",[a,arg()])}
      if(c==="binom"){const a=arg();return mel("mrow",[mel("mo","("),mel("mfrac",[a,arg()],{linethickness:"0"}),mel("mo",")")])}
      if(c==="sqrt"){ws();if(T[i]==="["){i++;const n=list(x=>x==="]");i++;const b=arg();return mel("mroot",[b,row(n)])}return mel("msqrt",[arg()])}
      if(MACC[c]){const a=arg();return mel("mover",[a,mel("mo",MACC[c],{stretchy:c==="overline"||c.startsWith("wide")?"true":"false"})],{accent:"true"})}
      if(["text","mathrm","textbf","textit","mbox","operatorname","textrm"].includes(c)){const w=raw(),g=word(w);if(g)return g;return c==="mathrm"||c==="operatorname"?mel("mi",w.trim(),{mathvariant:"normal"}):mel("mtext",w.replace(/^ | $/g,"\u00a0"))}
      if(["mathbf","boldsymbol","bm"].includes(c))return mel("mstyle",[arg()],{style:"font-weight:bold"});
      if(["mathit","mathcal","mathbb","displaystyle","textstyle","limits","nolimits","big","Big","bigg","Bigg"].includes(c))return c.startsWith("math")?arg():mel("mrow",[]);
      if(c==="left"){
        const a=delim(),k=list(x=>x==="\\right");if(T[i]!=="\\right")throw Error("thiếu \\right");i++;const b=delim(),o={stretchy:"true"};
        return mel("mrow",[...(a?[mel("mo",a,o)]:[]),...k,...(b?[mel("mo",b,o)]:[])]);
      }
      if(c==="begin"){
        const name=raw();
        const match=/^([A-Za-z]+)\*?$/.exec(name);
        if(!match||match[0]!==name)throw Error("tên môi trường không hợp lệ");
        const env=match[1];
        if(env==="array"){ws();if(T[i]==="{")raw()}
        return table(env,name);
      }
      if(c==="quad"||c==="qquad")return mel("mspace",[],{width:c==="quad"?"1em":"2em"});
      if(",:; ".includes(c))return mel("mspace",[],{width:".2em"});
      if(c==="!")return mel("mrow",[]);
      if("{}%$#&_|".includes(c))return mel("mo",c==="|"?"‖":c,{stretchy:"false"});
      if(c==="\\")return mel("mspace",[],{width:"1em"});
      throw Error("lệnh lạ "+c);
    }
    if(/^\d/.test(t))return mel("mn",t);
    if(/^\p{L}$/u.test(t)){
      if(/[а-яё]/i.test(t)){let w=t;while(i<T.length&&/^[а-яё]$/i.test(T[i]))w+=T[i++];return mel("mtext",w)}
      let w=t,j=i;while(j<T.length&&/^[a-z]$/i.test(T[j]))w+=T[j++];                    // sin(x) viết thiếu dấu \
      if(MFUN.has(w)){i=j;return mel("mi",w)}
      return mel("mi",t);
    }
    if(t==="'")return mel("mo","′");
    if(t==="-")return mel("mo","−");
    return mel("mo",t,"()[]|".includes(t)?{stretchy:"false"}:t==="/"?{lspace:"0",rspace:"0"}:{});
  }
  function list(end){
    if(++depth>40)throw Error("lồng quá sâu");
    const out=[];
    for(ws();i<T.length&&!end(T[i]);ws()){
      let b,big=false;
      if(T[i]==="^"||T[i]==="_")b=mel("mrow",[]);
      else{big=["\\sum","\\prod","\\lim","\\max","\\min"].includes(T[i]);b=atom()}
      let sub=null,sup=null;
      for(ws();i<T.length;ws()){
        if(T[i]==="_"&&!sub){i++;sub=arg()}
        else if(T[i]==="^"&&!sup){i++;sup=arg()}
        else if(T[i]==="'"&&!sup){let p="";while(T[i]==="'"){p+="′";i++}sup=mel("mo",p)}
        else break;
      }
      if(sub||sup)b=mel(sub&&sup?(big?"munderover":"msubsup"):sub?(big?"munder":"msub"):big?"mover":"msup",[b,...(sub?[sub]:[]),...(sup?[sup]:[])]);
      const base=sub||sup?b.firstChild:b,fn=base.localName==="mi"&&MFUN.has(base.textContent);
      if(fn&&out.length&&out[out.length-1].localName!=="mo")out.push(mel("mspace",[],{width:".17em"}));
      out.push(b);
      if(fn&&i<T.length&&!"()[],^_".includes(T[i])&&T[i]!=="\\left")out.push(mel("mspace",[],{width:".17em"}));
    }
    depth--;return out;
  }
  const k=list(()=>false);
  const m=mel("math",[mel("mrow",k)],{display:block?"block":"inline",displaystyle:"true"});m.setAttribute("aria-label",src.trim());return m;
}
const TEX=/\$\$([^$]{1,600})\$\$|\\\[([^]{1,600}?)\\\]|\\\(([^]{1,400}?)\\\)|\$([^$\n]{1,400})\$/g;
const isTex=s=>/[\\^_=<>']/.test(s)||/^\s*[\p{L}\d.,+\-*/()|\s]{1,12}\s*$/u.test(s)&&!/\s\p{L}{2,}|\p{L}{4,}/u.test(s);      // "5$ và 7$" không phải công thức
function mathify(root){
  if(typeof MathMLElement==="undefined")return;
  const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,{acceptNode:n=>/\$|\\[(\[]/.test(n.data)&&!n.parentElement?.closest("script,style,textarea,input,select,pre,code,math")?NodeFilter.FILTER_ACCEPT:NodeFilter.FILTER_REJECT});
  const found=[];while(w.nextNode())found.push(w.currentNode);
  for(const n of found){
    const s=n.data,out=document.createDocumentFragment();let last=0,hit=false;
    for(const m of s.matchAll(TEX)){
      const src=m[1]??m[2]??m[3]??m[4];
      if(m[4]!=null&&!isTex(src))continue;
      let e;try{e=texToMath(src,m[1]!=null||m[2]!=null)}catch(err){continue}
      out.append(s.slice(last,m.index),e);last=m.index+m[0].length;hit=true;
    }
    if(hit){const box=n.parentElement;out.append(s.slice(last));n.replaceWith(out);fitMath(box)}
  }
}
function fitMath(box){                          // công thức dài hơn khung: cuộn ngang riêng, không tràn trang
  requestAnimationFrame(()=>{
    const block=box?.closest(".opt span,p,li,div,article,section,button,dd,blockquote");if(!block?.isConnected)return;
    for(const e of box.querySelectorAll("math"))if(!e.closest(".mwide")&&e.getBoundingClientRect().width>block.clientWidth-8){const s=document.createElement("span");s.className="mwide";e.replaceWith(s);s.append(e)}
  });
}
new MutationObserver(L=>{for(const m of L)for(const n of m.addedNodes){if(n.nodeType===1)mathify(n);else if(n.nodeType===3&&n.parentElement)mathify(n.parentElement)}}).observe(document.body,{childList:true,subtree:true});
