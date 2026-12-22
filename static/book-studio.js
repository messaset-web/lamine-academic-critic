(()=>{"use strict";
const $=id=>document.getElementById(id),root=$("bookStudio");if(!root||root.dataset.pro==="1")return;root.dataset.pro="1";
let step=1,doc=null,busy=false,activeStage=null,generatedCover="";const input=$("bookManuscript"),preview=$("bookPreview"),error=$("bookError");
const val=id=>(($(id)||{}).value||"").trim(),esc=s=>String(s||"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const sizes={A5:[148,210],A4:[210,297],B5:[176,250]},fonts={Amiri:'"Amiri","Noto Naskh Arabic",serif',"Noto Naskh Arabic":'"Noto Naskh Arabic","Amiri",serif',serif:'Georgia,"Times New Roman",serif'};
const txt=()=>input.value.replace(/\r\n?/g,"\n"),fail=s=>error.textContent=s||"";
function count(){ $("bookCharCount").textContent=input.value.length.toLocaleString("ar")+" حرف";if($("bookWordCount"))$("bookWordCount").textContent=(txt()?txt().split(/\s+/u).length:0).toLocaleString("ar")+" كلمة"}
function go(n){step=Math.max(1,Math.min(4,n));root.querySelectorAll("[data-book-panel]").forEach(p=>p.classList.toggle("hidden",+p.dataset.bookPanel!==step));root.querySelectorAll("[data-book-step]").forEach(p=>{let k=+p.dataset.bookStep;p.classList.toggle("active",k===step);p.classList.toggle("complete",k<step);if(p.tagName==="BUTTON")p.disabled=k>step});$("bookBack").disabled=step===1;$("bookNext").classList.toggle("hidden",step===4);$("bookStepStatus").textContent="المرحلة "+step.toLocaleString("ar")+" من ٤";fail("");if(step===4)render()}
function parse(s){let out=[],lines=[];function flush(){if(lines.length){out.push({type:"p",text:lines.join("\n")});lines=[]}}s.split("\n").forEach(line=>{let t=line.trim(),h=t.match(/^#{1,3}\s+(.+)$/u);if(!t){flush();return}if(h||/^(الفصل|الباب|المبحث|المطلب|القسم|الجزء|تمهيد|مقدمة|خاتمة|ملحق|chapter|part)(\s|:|$)/u.test(t)){flush();out.push({type:"h",text:h?h[1]:t})}else lines.push(line)});flush();return out}
function config(){let z=val("bookSize")||"A5",wh=sizes[z]||sizes.A5,m=val("bookMargins");return{size:z,w:wh[0],h:wh[1],m:m==="wide"?[25,24,27,20]:m==="research"?[28,26,30,23]:[22,21,25,18],font:fonts[val("bookFont")]||fonts.Amiri,fs:+val("bookFontSize")||16,line:+val("bookLeading")||1.9,paper:val("bookPaper")||"#f3ead7",align:val("bookTextAlign")||"justify",indent:val("bookIndent")!=="off",nums:val("bookNumbering")||"roman",toc:$("bookToc")?$("bookToc").checked:true,header:$("bookRunningHeader")?$("bookRunningHeader").checked:true,cover:val("bookCover")||"classic"}}
function pageCss(c){let a=c.m;return '@page{size:'+c.w+'mm '+c.h+'mm;margin:0}*{box-sizing:border-box}body{margin:0;background:'+c.paper+';color:#29251e;direction:rtl;font-family:'+c.font+';font-size:'+c.fs+'pt;line-height:'+c.line+';-webkit-print-color-adjust:exact;print-color-adjust:exact}.book-sheet{position:relative;width:'+c.w+'mm;height:'+c.h+'mm;overflow:hidden;background:'+c.paper+';margin:0 auto 8mm;page-break-after:always;break-after:page;box-shadow:0 2mm 7mm #0002}.book-sheet-inner{position:absolute;inset:0;padding:'+a[0]+'mm '+a[3]+'mm '+a[1]+'mm '+a[2]+'mm}.book-sheet:nth-of-type(even) .book-sheet-inner{padding-left:'+a[3]+'mm;padding-right:'+a[2]+'mm}.book-running{position:absolute;top:'+Math.max(8,a[0]-10)+'mm;left:'+a[3]+'mm;right:'+a[2]+'mm;display:flex;justify-content:space-between;border-bottom:.2mm solid #c9bda6;padding-bottom:2mm;color:#88785f;font-size:8pt}.book-content{height:100%;overflow:hidden;padding-top:'+(c.header?5:0)+'mm;padding-bottom:7mm}.book-content p{margin:0 0 .95em;text-align:'+c.align+';text-indent:'+(c.indent?'1.1em':'0')+';white-space:pre-wrap;overflow-wrap:break-word;orphans:3;widows:3;break-inside:avoid}.book-content p.book-continuation{text-indent:0}.book-content h2{text-align:center;color:#695337;font-size:22pt;margin:0 0 12mm;border-bottom:.25mm solid #bca77f;padding-bottom:5mm}.book-footer{position:absolute;bottom:'+Math.max(8,a[1]-9)+'mm;left:'+a[3]+'mm;right:'+a[2]+'mm;text-align:center;color:#75664f;font-size:9pt}.book-cover .book-sheet-inner{display:flex;align-items:center;justify-content:center;padding:17mm}.book-frame{width:100%;height:100%;border:1mm double #9b7744;outline:.25mm solid #9b7744;outline-offset:2mm;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center;padding:14mm}.book-cover-minimal .book-frame{border:0;outline:0}.book-cover h1{font-size:34pt;line-height:1.55;color:#493923;margin:0 0 8mm}.book-cover .subtitle{font-size:18pt;color:#786343}.book-cover .author{font-size:16pt;color:#604a2c;margin-top:8mm}.book-front .book-content{display:flex;flex-direction:column;justify-content:center}.book-front h2{text-align:center;font-size:22pt;color:#695337;margin:0 0 18mm}.book-dedication .book-content{align-items:center;text-align:center}.book-dedication p{font-size:17pt;text-indent:0!important}.book-copy .book-content{justify-content:flex-end;font-size:9pt;color:#6f6555}.book-toc-title{text-align:center;color:#695337;font-size:22pt;margin:0 0 12mm}.book-toc-row{display:flex;gap:3mm;align-items:baseline;margin-bottom:4mm;font-size:11pt}.book-toc-name{flex:0 1 auto}.book-dots{flex:1;border-bottom:.25mm dotted #9b8a6e}.book-toc-num{min-width:8mm;text-align:center}.book-cover-art{background:#f2eadb!important;padding:0!important;overflow:hidden}.book-cover-art .book-sheet-inner{padding:0!important}.book-cover-art .book-content{position:relative;width:100%;height:100%;overflow:hidden;padding:0!important}.book-cover-art-image{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.book-cover-art-type{position:absolute;inset:0 0 auto;min-height:29%;padding:13% 10% 4%;text-align:center;background:linear-gradient(180deg,#f3eadbdc 0%,#f3eadb9c 58%,transparent 100%);color:#241f1a}.book-cover-art-type.book-cover-type-top{top:0;bottom:auto;inset-inline:0;padding:13% 10% 4%;background:linear-gradient(180deg,#f3eadbf0 0%,#f3eadbb8 62%,transparent 100%)}.book-cover-art-type.book-cover-type-bottom{top:auto;bottom:0;inset-inline:0;padding:4% 10% 13%;background:linear-gradient(0deg,#f3eadbf0 0%,#f3eadbb8 62%,transparent 100%)}.book-cover-art-type h1{margin:0 auto 2mm;max-width:90%;font-size:30pt;line-height:1.45;color:#201d19}.book-cover-art-type .subtitle{font-size:13pt;color:#514638;margin:1mm 0}.book-cover-art-type .author{font-size:13pt;color:#332a20;margin:2mm 0 0}.book-cover-art-type.book-cover-type-bottom{inset:auto 0 0;min-height:26%;padding:5% 10% 13%;background:linear-gradient(0deg,#f3eadbf0 0%,#f3eadbbd 58%,transparent 100%)}.book-cover-art-type h1{max-width:90%;text-wrap:balance}.book-cover-art-type.book-cover-size-compact h1{font-size:32pt;line-height:1.4}.book-cover-art-type.book-cover-size-medium h1{max-width:86%;font-size:27pt;line-height:1.38}.book-cover-art-type.book-cover-size-long h1{max-width:82%;font-size:22pt;line-height:1.32}.book-cover-art-type .subtitle{max-width:88%;font-size:13pt;color:#514638;margin:1mm auto}.book-cover-art-type .author{font-size:13pt;color:#332a20;margin:2mm auto 0}@media print{body{width:'+c.w+'mm!important;margin:0!important;padding:0!important}.book-sheet{width:'+c.w+'mm!important;height:'+c.h+'mm!important;margin:0!important;box-shadow:none!important;overflow:hidden!important}*{-webkit-print-color-adjust:exact!important;print-color-adjust:exact!important}}'}
function makePage(kind,title,c,noHead){let s=document.createElement("section");s.className="book-sheet "+kind;let inner=document.createElement("div");inner.className="book-sheet-inner";if(!kind.includes("cover")&&!kind.includes("copy")&&c.header&&!noHead){let h=document.createElement("div");h.className="book-running";h.innerHTML="<span>"+esc(val("bookTitle"))+"</span><span>"+esc(title||val("bookAuthor"))+"</span>";s.append(h)}let content=document.createElement("div");content.className="book-content";inner.append(content);s.append(inner);if(!kind.includes("cover")){let f=document.createElement("div");f.className="book-footer";s.append(f)}return{sheet:s,content}}
const paragraph=(t,continuation=false)=>{let p=document.createElement("p");p.textContent=t;if(continuation)p.classList.add("book-continuation");return p};
function compose(){if(txt().trim().length<30)throw Error("أضف مخطوطاً لا يقل عن ٣٠ حرفاً.");if(!val("bookTitle"))throw Error("أدخل عنوان الكتاب.");let c=config(),stage=document.createElement("div"),style=document.createElement("style");style.textContent=pageCss(c);stage.style.cssText="position:fixed;left:-20000px;top:0;width:"+c.w+"mm;visibility:hidden";stage.append(style);document.body.append(stage);activeStage=stage;
let front=[],body=[],chapters=[],current=null,chapter="";function frontPage(kind,title,html){let p=makePage(kind,title,c,true);p.content.innerHTML=html;stage.append(p.sheet);front.push(p)}
let title=val("bookTitle"),author=val("bookAuthor"),meta=[val("bookGenre"),val("bookPublisher"),val("bookYear")].filter(Boolean).join(" · ");
frontPage("book-cover "+(generatedCover?"book-cover-art":"book-cover-"+c.cover),"",generatedCover?'<img class="book-cover-art-image" src="'+generatedCover+'" alt=""><div class="book-cover-art-type '+coverTypeClasses(selectedCoverOption,title)+'"><h1>'+esc(title)+'</h1>'+(val("bookSubtitle")?'<p class="subtitle">'+esc(val("bookSubtitle"))+'</p>':'')+(author?'<p class="author">'+esc(author)+'</p>':'')+'</div>':'<div class="book-frame"><h1>'+esc(title)+'</h1>'+(val("bookSubtitle")?'<p class="subtitle">'+esc(val("bookSubtitle"))+'</p>':'')+(author?'<p class="author">'+esc(author)+'</p>':'')+(meta?'<p>'+esc(meta)+'</p>':'')+'</div>');
frontPage("book-front book-copy","",'<p>© '+new Date().getFullYear()+' '+esc(author)+'</p><p>جميع الحقوق محفوظة للمؤلف ما لم يذكر خلاف ذلك.</p><p>LAMINE ACADEMIC CRITIC · استوديو تنسيق الكتب</p>');
if(val("bookDedication"))frontPage("book-front book-dedication","إهداء",'<h2>إهداء</h2><p>'+esc(val("bookDedication"))+'</p>');
if(val("bookIntro"))frontPage("book-front","مقدمة",'<h2>مقدمة</h2><p>'+esc(val("bookIntro"))+'</p>');
function newPage(){current=makePage("book-body",chapter,c,false);stage.append(current.sheet);body.push(current);return current}
function splitParagraph(t){let leading=(t.match(/^\s*/u)||[""])[0],words=Array.from(t.slice(leading.length).matchAll(/\S+\s*/gu),m=>m[0]),i=0;while(i<words.length){let p=current||newPage(),lo=1,hi=words.length-i,best=0;while(lo<=hi){let mid=Math.floor((lo+hi)/2),part=(i===0?leading:"")+words.slice(i,i+mid).join(""),x=paragraph(part,i>0);p.content.append(x);let fits=p.content.scrollHeight<=p.content.clientHeight+2;x.remove();if(fits){best=mid;lo=mid+1}else hi=mid-1}if(!best){if(p.content.children.length){newPage();continue}throw Error("تعذر احتواء مقطع نصي داخل مساحة الصفحة. أوقفنا الإخراج بدلاً من قصّ النص أو إخفائه؛ جرّب مقاس صفحة أو خطاً أو تباعداً مختلفاً.");}p.content.append(paragraph((i===0?leading:"")+words.slice(i,i+best).join(""),i>0));i+=best;if(i<words.length)newPage()}}
let source=parse(txt());for(let i=0;i<source.length;i++){let b=source[i];if(b.type==="h"){chapter=b.text;if(current&&current.content.children.length)newPage();else if(!current)newPage();let h=document.createElement("h2");h.textContent=chapter;current.content.append(h);let next=source[i+1];if(next&&next.type==="p"){let test=paragraph(next.text);current.content.append(test);let fits=current.content.scrollHeight<=current.content.clientHeight+2;test.remove();if(!fits&&current.content.children.length===1){h.remove();newPage();current.content.append(h)}}chapters.push({title:chapter,index:body.length-1})}else{let p=paragraph(b.text),page=current||newPage();page.content.append(p);if(page.content.scrollHeight>page.content.clientHeight+2){p.remove();splitParagraph(b.text)}}}
if(!body.length)newPage();let toc=[];if(c.toc&&chapters.length){const tocRows={A5:10,A4:16,B5:12}[c.size]||10;for(let start=0;start<chapters.length;start+=tocRows){let p=makePage("book-front book-toc","الفهرس",c,true),h=document.createElement("h2");h.className="book-toc-title";h.textContent="فهرس المحتويات";p.content.append(h);chapters.slice(start,start+tocRows).forEach(ch=>{let row=document.createElement("div");row.className="book-toc-row";row.innerHTML='<span class="book-toc-name">'+esc(ch.title)+'</span><span class="book-dots"></span><span class="book-toc-num">'+((c.nums==="all"?front.length+Math.ceil(chapters.length/tocRows):0)+ch.index+1).toLocaleString("ar")+'</span>';p.content.append(row)});stage.append(p.sheet);toc.push(p)}}
let overflowing=front.concat(toc,body).find(p=>{let area=p.content;return area&&area.scrollHeight>area.clientHeight+2});if(overflowing){stage.remove();activeStage=null;throw Error("فشل فحص حدود الصفحة: يوجد محتوى يتجاوز المساحة القابلة للطباعة. لم نعتمد الكتاب حتى لا يُقصّ أي جزء؛ راجع حجم الخط أو التباعد أو الهوامش.");}let sourceSequence=source.map(x=>x.text).join("\n").replace(/\s+/gu,"");let renderedSequence=body.map(p=>p.content.textContent).join("\n").replace(/\s+/gu,"");if(sourceSequence!==renderedSequence){stage.remove();activeStage=null;throw Error("توقف الإنتاج: فشل فحص مطابقة محتوى المخطوطة. لم يتم اعتماد الصفحات.");}let all=front.concat(toc,body),roman=n=>{let pairs=[[1000,"m"],[900,"cm"],[500,"d"],[400,"cd"],[100,"c"],[90,"xc"],[50,"l"],[40,"xl"],[10,"x"],[9,"ix"],[5,"v"],[4,"iv"],[1,"i"]],out="";pairs.forEach(([v,s])=>{while(n>=v){out+=s;n-=v}});return out};
all.forEach((p,i)=>{let f=p.sheet.querySelector(".book-footer");if(!f)return;let frontCount=front.length+toc.length;if(c.nums==="all")f.textContent=(i+1).toLocaleString("ar");else if(c.nums==="roman")f.textContent=i<frontCount?roman(i+1):(i-frontCount+1).toLocaleString("ar");else if(c.nums==="arabic")f.textContent=i<frontCount?"":(i-frontCount+1).toLocaleString("ar")});
stage.remove();activeStage=null;return{all,c,css:pageCss(c),title,chapters:chapters.length}}
async function render(){if(busy)return;busy=true;fail("");preview.innerHTML='<p class="book-preview-loading">يجري قياس الصفحات والخطوط...</p>';setTimeout(async()=>{try{if(document.fonts&&document.fonts.ready)await document.fonts.ready;doc=compose();preview.innerHTML="";let st=document.createElement("style");st.textContent=doc.css.replace(/body\{[^}]*\}/,"#bookPreview{font-family:"+doc.c.font+";font-size:"+doc.c.fs+"pt;line-height:"+doc.c.line+";color:#29251e}");preview.append(st);let summary=document.createElement("div");summary.className="book-preview-summary";summary.textContent=doc.all.length.toLocaleString("ar")+" صفحة · "+doc.chapters.toLocaleString("ar")+" عنواناً · "+doc.c.size;preview.append(summary);let audit=document.createElement("p");audit.className="book-quality-note";audit.textContent="فحص التنضيد: لم يُرصد حذف أو تبديل في تسلسل محتوى المخطوطة أثناء توزيعها على الصفحات بعد التطبيع الطباعي للمسافات. قد يختلف النص المستورد عن الملف الأصلي بسبب طريقة استخراج DOCX أو PDF؛ راجع النص المستخرج قبل اعتماد الكتاب.";preview.append(audit);let grid=document.createElement("div");grid.className="book-preview-grid";doc.all.forEach((p,i)=>{let card=document.createElement("button");card.type="button";card.className="book-preview-card";let clone=p.sheet.cloneNode(true);clone.classList.add("book-preview-sheet");clone.style.aspectRatio=doc.c.w+"/"+doc.c.h;card.append(clone);let label=document.createElement("span");label.textContent="الورقة "+(i+1).toLocaleString("ar");card.append(label);card.onclick=()=>{card.classList.toggle("book-preview-enlarged");card.scrollIntoView({block:"center",behavior:"smooth"})};grid.append(card)});preview.append(grid);$("bookExportNote").textContent="تم إنشاء "+doc.all.length.toLocaleString("ar")+" صفحة منفصلة. راجعها قبل الإخراج."}catch(e){if(activeStage){activeStage.remove();activeStage=null}doc=null;preview.innerHTML="";fail(e.message)}finally{busy=false}},60)}
function printBook(){if(!doc){render();fail("انتظر اكتمال المعاينة ثم أعد الإخراج.");return}let w=window.open("","_blank");if(!w){fail("اسمح بالنوافذ المنبثقة ثم أعد المحاولة.");return}let pages=doc.all.map((p,i)=>{let sheet=p.sheet.cloneNode(true);if(i===doc.all.length-1){sheet.style.pageBreakAfter="auto";sheet.style.breakAfter="auto"}return sheet.outerHTML}).join(""),font="https://fonts.googleapis.com/css2?family=Amiri:wght@400;700&family=Noto+Naskh+Arabic:wght@400;500;600;700&display=swap";w.document.open();w.document.write('<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(doc.title)+'</title><link rel="stylesheet" href="'+font+'"><style>'+doc.css+'@media screen{body{padding:10mm 0}}@media print{.book-sheet{margin:0!important;box-shadow:none!important}}</style></head><body>'+pages+'<script>window.addEventListener("load",async()=>{try{if(document.fonts&&document.fonts.ready)await document.fonts.ready}catch(e){}try{const images=Array.from(document.images);await Promise.all(images.map(img=>{if(img.decode)return img.decode();if(img.complete)return img.naturalWidth?Promise.resolve():Promise.reject(new Error("image"));return new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=reject})}));if(images.some(img=>!img.naturalWidth))throw new Error("image")}catch(e){document.body.textContent="تعذر تجهيز صورة الغلاف للطباعة. ارجع إلى الاستوديو وأعد استيراد الصورة ثم حاول مجدداً.";document.body.dir="rtl";document.body.style.cssText="font:18px sans-serif;padding:24px";return}setTimeout(()=>window.print(),350)});<\/script></body></html>');w.document.close();$("bookExportNote").textContent="في نافذة الطباعة اختر مقاس الورق نفسه، ومقياس ١٠٠٪، وهوامش بلا هوامش، وعطّل رؤوس وتذييلات المتصفح."}

const coverButton=$("bookGenerateCover");
let coverOptions=[],selectedCoverOption=null;
function coverTypeClasses(option,title){const composition=option&&option.composition;const place=composition==="lower"?"top":composition==="upper"?"bottom":Array.from(title||"").length>30?"bottom":"top";const length=Array.from(title||"").length;const size=length>44?"long":length>24?"medium":"compact";return "book-cover-type-"+place+" book-cover-size-"+size;}
function selectCoverOption(index){
 const option=coverOptions[index];if(!option)return;
 selectedCoverOption=option;generatedCover=option.image;doc=null;
 $("bookCoverImage").src=generatedCover;
 const layoutNames={centred:"تكوين متمركز",upper:"تكوين مرتفع",lower:"تكوين منخفض"};
 $("bookCoverConcept").textContent=(option.reading_label?option.reading_label+" — ":"")+option.reading_description+(option.visual_tension?" محور التوتر المستخرج: "+option.visual_tension+". ":" " )+(option.structural_treatment&&option.structural_treatment!=="توازن"?" المعالجة البنيوية: "+option.structural_treatment+". ":" " )+"الرمز: "+option.motif+"؛ "+option.concept+(layoutNames[option.composition]?" · "+layoutNames[option.composition]:"");
 $("bookCoverResult").classList.remove("hidden");
 $("bookCoverChoices").querySelectorAll("[data-cover-choice]").forEach((button,i)=>button.classList.toggle("selected",i===index));
 $("bookCoverStatus").textContent="اخترت التصور "+(index+1).toLocaleString("ar")+"؛ يمكنك اختيار تصور آخر قبل الطباعة.";
}
if(coverButton)coverButton.addEventListener("click",async()=>{
 const manuscript=txt();
 if(manuscript.trim().length<120){$("bookCoverStatus").textContent="أضف جزءاً كافياً من المخطوطة حتى نستخرج منها رموزاً بصرية.";return}
 if(!val("bookTitle")){$("bookCoverStatus").textContent="أدخل عنوان الكتاب أولاً.";return}
 coverButton.disabled=true;$("bookCoverChoices").classList.add("hidden");$("bookCoverResult").classList.add("hidden");
 $("bookCoverStatus").textContent="يجري فحص المخطوطة وترتيب ثلاثة اتجاهات رمزية مختلفة...";
 try{
  const response=await fetch("/api/generate-literary-cover",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({manuscript,title:val("bookTitle"),author:val("bookAuthor"),subtitle:val("bookSubtitle"),genre:val("bookGenre")})});
  const result=await response.json();if(!response.ok)throw Error(result.error||"تعذر بناء التصورات الفنية.");
  if(!Array.isArray(result.options)||result.options.length!==3||result.options.some(item=>!item.image||!/^data:image\/svg\+xml;base64,/i.test(item.image)))throw Error("لم تصل التصورات المتجهية الثلاثة بصورة سليمة.");
  coverOptions=result.options;
  const choices=$("bookCoverChoices");choices.replaceChildren();
  coverOptions.forEach((option,index)=>{
   const button=document.createElement("button");button.type="button";button.className="book-cover-choice";button.dataset.coverChoice=String(index);
   const image=document.createElement("img");image.src=option.image;image.alt="التصور الفني "+(index+1).toLocaleString("ar");
   const title=document.createElement("strong");title.textContent=option.motif;
   const role=document.createElement("span");role.className="book-cover-reading-role";role.textContent=option.reading_label||"قراءة فنية";const note=document.createElement("span");note.textContent=(option.reading_description?option.reading_description+" ":"")+option.concept;
   button.append(image,role,title,note);button.addEventListener("click",()=>selectCoverOption(index));choices.append(button);
  });
  choices.classList.remove("hidden");selectCoverOption(0);
 }catch(e){$("bookCoverStatus").textContent=e.message}
 finally{coverButton.disabled=false}
});

/* ChatGPT-assisted original cover artwork: the manuscript stays in this browser. */
const artBriefInput=$("bookArtBrief"),artDirectionInput=$("bookArtDirection"),artPromptField=$("bookArtPrompt");
const artDirections={
 conceptual:"Conceptual surreal fine art: build one intellectually charged visual metaphor through an impossible but coherent spatial relationship, restrained forms, tactile materials and meaningful negative space. Avoid literal illustration and familiar stock symbols.",
 cinematic:"Fine-art cinematic photography: create a singular atmospheric scene with sophisticated lensing, natural material detail, controlled chiaroscuro, subtle film grain and an unexpected visual metaphor. It must feel like an authored art photograph, never a stock image.",
 engraving:"Contemporary fine-art printmaking: combine expressive hand-engraved linework, layered etching, drypoint textures and selective pigment fields. Use asymmetry, irregular organic marks and deliberate empty space; avoid decorative clip-art."
};
function buildArtPrompt(){
 const brief=val("bookArtBrief");
 if(brief.length<24)throw Error("اكتب خلاصة فكرية موجزة لا تقل عن ٢٤ حرفاً حتى نبني وصفاً فنياً دقيقاً.");
 const direction=val("bookArtDirection")||"conceptual";
 return [
  "Create ONE exceptional, original, publication-quality artwork for a literary book cover. Generate the image itself now; do not respond with an explanation or a list of ideas.",
  "ART DIRECTION: "+(artDirections[direction]||artDirections.conceptual),
  "THE BOOK'S CORE: "+brief,
  "Interpret the core as an indirect philosophical symbol. Do not depict the subject, plot, argument, or objects literally. Find a surprising visual analogy with emotional restraint, conceptual depth and room for the reader's interpretation. Avoid clichés, obvious metaphors, generic book-cover templates, repeated symmetry, decorative geometry and predictable split-image compositions.",
  "COMPOSITION: vertical 2:3 portrait artwork, full bleed, carefully balanced asymmetry, sophisticated depth and material presence, a deliberate calm negative-space zone near the upper or lower edge for Arabic title typography to be added later by the publishing studio. The image must remain visually complete without any typography.",
  "STRICT EXCLUSIONS: absolutely no letters, words, numbers, Arabic calligraphy, typography, logos, signatures, watermarks, frames, mockups, book objects or readable marks. Do not invent or write the book title or author's name.",
  "QUALITY: museum-grade art direction, original visual idea, nuanced lighting, rich but disciplined palette, refined details, print-friendly clarity, no cheap effects, no stock-photo feeling. Produce one finished image, not a contact sheet."
 ].join("\n\n");
}
function copyArtPrompt(){
 try{
  const prompt=buildArtPrompt();
  artPromptField.value=prompt;artPromptField.hidden=false;
  if(navigator.clipboard&&navigator.clipboard.writeText){
   navigator.clipboard.writeText(prompt).then(()=>{$("bookArtStatus").textContent="نُسخ الوصف الفني. افتح ChatGPT والصقه لتوليد الصورة؛ لم تُرسل المخطوطة أو الخلاصة تلقائياً."}).catch(()=>{artPromptField.focus();artPromptField.select();$("bookArtStatus").textContent="حدّد الوصف الظاهر وانسخه يدوياً، ثم الصقه في ChatGPT."});
  }else{artPromptField.focus();artPromptField.select();$("bookArtStatus").textContent="حدّد الوصف الظاهر وانسخه يدوياً، ثم الصقه في ChatGPT."}
 }catch(e){$("bookArtStatus").textContent=e.message;return false}
 return true;
}
const artCopyButton=$("bookArtCopyPrompt"),artOpenButton=$("bookArtOpenChatGPT"),artImportButton=$("bookArtImport"),artFileInput=$("bookArtImageFile");
if(artCopyButton)artCopyButton.addEventListener("click",copyArtPrompt);
if(artOpenButton)artOpenButton.addEventListener("click",()=>{
 let prompt;
 try{prompt=buildArtPrompt();artPromptField.value=prompt;artPromptField.hidden=false}
 catch(e){$("bookArtStatus").textContent=e.message;return}
 const opened=window.open("about:blank","_blank");
 if(!opened){$("bookArtStatus").textContent="منع المتصفح فتح نافذة جديدة. انسخ الوصف أولاً ثم افتح chatgpt.com يدوياً.";artPromptField.focus();artPromptField.select();return}
 opened.opener=null;
 if(!navigator.clipboard||!navigator.clipboard.writeText){
  opened.close();artPromptField.focus();artPromptField.select();
  $("bookArtStatus").textContent="تعذر النسخ التلقائي في هذا المتصفح. انسخ الوصف المحدد أولاً، ثم افتح ChatGPT يدوياً.";
  return;
 }
 navigator.clipboard.writeText(prompt).then(()=>{
  $("bookArtStatus").textContent="نُسخ الوصف الفني بنجاح. فُتحت صفحة ChatGPT؛ الصقه هناك لتوليد الصورة.";
  opened.location.replace("https://chatgpt.com/");
 }).catch(()=>{
  opened.close();artPromptField.focus();artPromptField.select();
  $("bookArtStatus").textContent="لم يكتمل النسخ التلقائي. انسخ الوصف المحدد يدوياً، ثم افتح ChatGPT.";
 });
});
if(artImportButton&&artFileInput)artImportButton.addEventListener("click",()=>artFileInput.click());
if(artFileInput)artFileInput.addEventListener("change",()=>{
 const file=artFileInput.files&&artFileInput.files[0];if(!file)return;
 artFileInput.value="";
 if(!/^image\/(png|jpeg|webp)$/i.test(file.type)){$("bookArtStatus").textContent="الصيغ المدعومة: PNG وJPG وWebP.";artFileInput.value="";return}
 if(file.size>15*1024*1024){$("bookArtStatus").textContent="حجم الصورة يتجاوز ١٥ ميغابايت. اختر صورة أصغر.";artFileInput.value="";return}
 const reader=new FileReader();
 reader.onload=()=>{
  const data=String(reader.result||"");
  if(!/^data:image\/(png|jpeg|webp);base64,/i.test(data)){$("bookArtStatus").textContent="تعذر قراءة الصورة. جرّب ملف PNG أو JPG أو WebP آخر.";return}
  const probe=new Image();
  probe.onload=()=>{
   const ratio=probe.naturalWidth/probe.naturalHeight;
   if(probe.naturalWidth<900||probe.naturalHeight<1350){$("bookArtStatus").textContent="دقة الصورة منخفضة للطباعة. اختر صورة لا يقل عرضها عن ٩٠٠ بكسل وارتفاعها عن ١٣٥٠ بكسل؛ وتكون الدقة الأعلى أفضل عند اختيار A4.";return}
   if(ratio<0.62||ratio>0.78){$("bookArtStatus").textContent="نسبة الصورة بعيدة عن مقاس الغلاف؛ اختر صورة عمودية أقرب إلى ٢:٣ لتقليل القص عند تركيبها على صفحة الكتاب.";return}
   if(probe.naturalWidth*probe.naturalHeight>12000000){$("bookArtStatus").textContent="حجم أبعاد الصورة يتجاوز الحد الآمن للهاتف (١٢ ميغابكسل). أعد تصديرها بدقة أقل مع الحفاظ على جودة الطباعة.";return}
   generatedCover=data;selectedCoverOption={composition:"centred"};coverOptions=[];doc=null;
   $("bookCoverImage").src=data;$("bookCoverConcept").textContent="صورة فنية مستوردة. سيضيف الاستوديو العنوان واسم المؤلف بخط عربي مستقل، دون تعديل الصورة الأصلية.";
   $("bookCoverChoices").classList.add("hidden");$("bookCoverResult").classList.remove("hidden");
   $("bookArtStatus").textContent="تم استيراد الصورة إلى استوديو الكتاب. راجع موضع العنوان في المعاينة قبل الإخراج.";
   $("bookCoverStatus").textContent="الصورة الفنية المختارة جاهزة للتركيب الطباعي.";
  };
  probe.onerror=()=>{$("bookArtStatus").textContent="ملف الصورة تالف أو غير مدعوم في هذا المتصفح."};
  probe.src=data;
 };
 reader.onerror=()=>$("bookArtStatus").textContent="تعذرت قراءة الملف على هذا الجهاز.";
 reader.readAsDataURL(file);
});

const removeCover=$("bookCoverRemove");
if(removeCover)removeCover.addEventListener("click",()=>{generatedCover="";coverOptions=[];doc=null;$("bookCoverImage").removeAttribute("src");$("bookCoverResult").classList.add("hidden");$("bookCoverChoices").classList.add("hidden");$("bookCoverStatus").textContent="أُزيل الرسم الفني؛ سيستخدم الاستوديو الغلاف الطباعي البسيط."});

input.addEventListener("input",()=>{count();doc=null;if(generatedCover){generatedCover="";$("bookCoverResult").classList.add("hidden");$("bookCoverStatus").textContent="تغيّرت المخطوطة؛ أعد توليد الغلاف ليعكس النسخة الحالية."}});
["bookTitle","bookAuthor","bookSubtitle","bookPublisher","bookYear","bookGenre","bookSize","bookFont","bookFontSize","bookLeading","bookPaper","bookCover","bookMargins","bookTextAlign","bookIndent","bookNumbering","bookToc","bookRunningHeader","bookDedication","bookIntro"].forEach(id=>{if($(id)){$(id).addEventListener("change",()=>{doc=null;if(["bookTitle","bookAuthor","bookSubtitle","bookGenre"].includes(id)&&generatedCover){generatedCover="";$("bookCoverResult").classList.add("hidden");$("bookCoverStatus").textContent="تغيّرت بيانات الكتاب؛ أعد توليد الغلاف ليعكسها."}if(step===4)render()});$(id).addEventListener("input",()=>doc=null)}});
$("bookQuickPreview").onclick=()=>{if(!val("bookTitle"))return fail("اكتب عنوان الكتاب أولاً.");if(txt().length<30)return fail("أضف نص الكتاب أولاً (٣٠ حرفاً على الأقل).");go(4)};
root.querySelectorAll("button[data-book-step]").forEach(p=>p.addEventListener("click",()=>{let n=+p.dataset.bookStep;if(n<step)go(n)}));root.querySelectorAll("[data-book-return]").forEach(p=>p.addEventListener("click",()=>go(+p.dataset.bookReturn)));$("bookBack").onclick=()=>go(step-1);$("bookNext").onclick=()=>{if(step===1&&!val("bookTitle"))return fail("اكتب عنوان الكتاب أولاً.");if(step===1&&txt().length<30)return fail("أضف مخطوطاً لا يقل عن ٣٠ حرفاً.");go(step+1)};$("bookPrint").onclick=printBook;
let file=$("bookFile");$("bookChooseFile").onclick=()=>file.click();file.onchange=async()=>{let f=file.files&&file.files[0];if(!f)return;let btn=$("bookChooseFile");btn.disabled=true;$("bookFileStatus").textContent="جارٍ استخراج النص...";try{if(f.size>20*1024*1024)throw Error("حجم الملف يتجاوز ٢٠ ميغابايت.");let fd=new FormData();fd.append("file",f,f.name);let r=await fetch("/api/extract-document",{method:"POST",body:fd}),d=await r.json();if(!r.ok)throw Error(d.error||"تعذر استخراج النص.");const extracted=String(d.text||"");if(input.value.trim()&&input.value!==extracted&&!window.confirm("سيحل النص المستخرج محل المخطوطة الموجودة في الحقل. هل تريد المتابعة؟")){$("bookFileStatus").textContent="أُلغِي الاستيراد؛ بقيت المخطوطة الحالية دون تغيير.";return}input.value=extracted;count();doc=null;$("bookFileStatus").textContent="استُخرج "+(Number(d.characters)||extracted.length).toLocaleString("ar")+" حرفاً من "+f.name+". راجع النص المستخرج مقابل الملف الأصلي قبل التنسيق؛ الاستخراج لا يضمن حفظ تنسيق Word أو PDF."}catch(e){fail(e.message);$("bookFileStatus").textContent="لم يتغير المخطوط الحالي."}finally{btn.disabled=false;file.value=""}};
count();go(1)})();
