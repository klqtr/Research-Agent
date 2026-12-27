"use strict";
titles.subscribe="设置你的每日科研简报";
(() => {
 const form=$("sub-form"), action=$("sub-action"), code=$("sub-code"), submit=$("sub-submit");
 const inputs=[$("sub-email"),action,$("sub-topic"),$("sub-time")];
 const status=$("sub-status");
 let challenge=null;
 function sync(){
  const remove=action.value==="remove";
  $("sub-settings").hidden=remove;
  $("sub-help").hidden=remove;
  inputs.forEach((el,i)=>el.disabled=!!challenge||(remove&&i>=2));
  $("sub-check").hidden=!challenge;
  code.disabled=!challenge;
  code.required=!!challenge;
  submit.textContent=challenge?(remove?"确认退订":"确认订阅"):"发送验证码";
 }
 form.onreset=()=>{challenge=null;status.textContent="";queueMicrotask(sync)};
 action.onchange=sync;
 form.onsubmit=async e=>{
  e.preventDefault();
  if(submit.disabled)return;
  const body={email:inputs[0].value.trim(),action:action.value};
  if(action.value==="save")Object.assign(body,{topic:inputs[2].value,daily_at:inputs[3].value});
  submit.disabled=$("sub-reset").disabled=true;
  inputs.forEach(el=>el.disabled=true);
  status.textContent="正在提交…";
  try{
   if(!challenge){
    const result=await api("/api/subscriptions/request",body);
    challenge=result.challenge;
    status.textContent="验证码已提交至邮件服务器，10 分钟内有效。请检查收件箱或垃圾邮件。";
    sync();code.focus();
   }else{
    const result=await api("/api/subscriptions/confirm",{...body,challenge,code:code.value});
    form.reset();
    status.textContent=result.status==="removed"?"已退订。":"订阅已保存。下次推送 "+localTime(result.next_due_at);
   }
  }catch(err){status.textContent=err.message}
  finally{submit.disabled=$("sub-reset").disabled=false;sync()}
 };
 sync();
})();
// Reports stay in this tab. Only display explicit counts and rates from scored output.
(() => {
 const metrics = {
  answer_correctness:["回答正确率","回答"], task_success_rate:["任务成功率","任务"],
  version_consistency:["版本一致率","适用回答"], citation_precision:["引用精确率","引文"],
  citation_recall:["引用召回率","必要证据单元"], evidence_support_rate:["证据支持率","可判定事实"],
  hallucination_rate:["幻觉率","可判定事实"]
 };
 const selector = $("score-metric"), input = $("score-file");
 for (const [key,[name]] of Object.entries(metrics)) selector.add(new Option(name,key));
 let results = [];
 const count = v => Number.isSafeInteger(v) && v >= 0;
 const rate = v => Number.isFinite(v) && v >= 0 && v <= 1;
 const percent = v => v === null ? "—" : (100 * v).toFixed(1) + "%";
 const value = (r,key) => typeof r[key] === "object" && r[key] !== null ? r[key].value : r[key];
 function valid([name,r]) {
  const c = r?.review_coverage, total = r?.completed_real_endpoint, done = r?.human_reviewed_answers;
  if (!name || !c || !count(total) || !count(done) || done > total || c.pending !== total - done ||
      c.rate !== (total ? done / total : null)) return false;
  return Object.keys(metrics).every(key => {
   const n = c.denominators?.[key], v = value(r,key);
   if (!count(n) || (n > 0 ? !rate(v) : v !== null) || (!done && n)) return false;
   if (["answer_correctness","task_success_rate","version_consistency"].includes(key)) {
    return r[key]?.n === n && n <= done;
   }
   return true;
  });
 }
 function render() {
  const key = selector.value, [label,unit] = metrics[key];
  $("score-label").textContent = label;
  $("score-rows").innerHTML = results.map(([name,r]) => {
   const c = r.review_coverage;
   const bar = c.rate === null ? "" : '<progress aria-label="审阅覆盖率" max="1" value="'+c.rate+'"></progress>';
   return '<tr><td>'+esc(name)+'</td><td>'+r.human_reviewed_answers+' / '+r.completed_real_endpoint+
    '</td><td>'+c.pending+'</td><td>'+bar+percent(c.rate)+'</td><td>'+percent(value(r,key))+
    '</td><td>'+c.denominators[key]+'</td></tr>';
  }).join("");
  $("score-note").textContent = "分母单位为"+unit+"。覆盖率仅统计真实端点已完成的回答。横线表示没有适用样本。";
 }
 function clear() {
  results = [];
  $("score-result").hidden = $("score-clear").hidden = true;
  $("score-status").textContent = $("score-integrity").textContent = "";
  $("score-rows").replaceChildren();
  input.value = "";
 }
 selector.onchange = render;
 $("score-clear").onclick = clear;
 $("score-open").onclick = () => input.click();
 input.onchange = async () => {
  const file = input.files[0];
  if (!file) return;
  clear();
  $("score-open").disabled = true;
  try {
   if (file.size > 2 * 1024 * 1024) throw Error();
   const report = JSON.parse(await file.text());
   if (!report.results || Array.isArray(report.results)) throw Error();
   results = Object.entries(report.results);
   if (!results.length || !results.every(valid)) throw Error();
   render();
   $("score-status").textContent = file.name;
   $("score-integrity").textContent = report.run_integrity === "verified_v1"
    ? "报告标记为已通过批次检查。浏览器未重新核对原始记录。" : "报告未标明已通过新版批次检查。";
   $("score-result").hidden = $("score-clear").hidden = false;
  } catch {
   clear();
   $("score-status").textContent = "无法读取。请选择不超过 2 MB、包含审阅覆盖率的新版评分报告。";
  } finally {
   $("score-open").disabled = false;
  }
 };
})();
const modeLabels={deterministic_workflow:"确定性文献工作流 · 未调用 LLM",extractive_fallback:"模型流程不可用 · 仅返回原文摘录",real_llm_native_tools:"真实模型原生工具流程",real_llm_rag_compatibility:"真实模型 RAG 兼容模式 · 非原生规划"};
const supportLabels={fully_supported:"完整原文支持",partially_supported:"部分支持 · 需复核",evidence_conflict:"差异/冲突候选 · 需复核",insufficient_evidence:"缺乏证据",cannot_judge:"无法判断"};
const reasonLabels={complete_source_quotation_only:"与完整来源摘录一致",source_fragment_or_heading_not_complete_statement:"来源为片段或标题，暂不发布结论",numeric_discrepancy_candidate_not_general_contradiction_proof:"数值不同，需核对实验配置",cross_version_quantity_discrepancy_requires_review:"不同版本的数值证据需要复核",paraphrase_not_independently_verified:"改写尚未得到独立核验",no_lexical_support_signal:"未找到支持这项断言的线索",only_some_claim_atoms_are_complete_quotes:"仅部分断言可对应原文",invalid_claim_or_citation_version:"断言或引用版本不一致",unverifiable_quote:"引文无法在来源中核对",missing_claim_or_citation:"缺少断言或来源"};
let lastResearchRun=null;
let reviewField=null;
const reviewMarks=new Map();
const reviewFields={accelerators:"GPU / TPU 数量",batch_size:"批大小",measured_power:"实测功耗"};
const reviewStatuses={
 insufficient:"证据不足。当前来源未全部找到匹配的候选。",
 single_source:"当前只有一个来源，可复核原文。",
 different_units:"检测到不同单位或设备口径，请分别核对条件后再比较。",
 conditions_unconfirmed:"已找到候选，实验条件和可比性仍需人工核对。"
};
const reviewOptions={pending:"待人工复核",checked:"已人工核对来源",rejected:"不采用"};

function researchBody(useModel){
 const policy=$("research-version").value;
 return {question:$("question").value,paper_ids:[...document.querySelectorAll('input[name="paper"]:checked')].map(item=>item.value),use_model:useModel,
         version_policy:policy,explicit_version:policy==="explicit"?Number($("explicit-version").value):null,allow_network:$("research-network").checked};
}
function sourceButton(paperId,page,chunkId,label){
 return '<button type="button" data-research-paper="'+esc(paperId)+'" data-research-page="'+esc(page)+'" data-research-chunk="'+esc(chunkId)+'">'+esc(label)+' ↗</button>';
}

for(const id of ["answer","version-facts"]){
 $(id).addEventListener("click",event=>{
  const button=event.target.closest("button[data-research-paper]");
  if(!button)return;
  const {researchPaper,researchPage,researchChunk}=button.dataset;
  return busy(button,()=>read(researchPaper,Number(researchPage),researchChunk));
 });
}

function renderEvidenceReview(review,runId){
 if(!review)return;
 const panel=$("evidence-review");
 const field=reviewField||review.focus;
 const comparison=review.fields[field];
 const markKey=paperId=>field+":"+paperId;
 panel.innerHTML='<h3>证据复核卡</h3><p>从本次检索保留的原文提取条件候选。请核对指标定义、测量范围和上下文。</p>'+
  '<label>复核字段 <select id="review-field">'+Object.entries(reviewFields).map(([key,label])=>
   '<option value="'+key+'"'+(key===field?' selected':'')+'>'+esc(label)+'</option>').join("")+'</select></label>'+
  '<p role="status">'+esc(reviewStatuses[comparison.status])+'</p>'+
  '<div class="review-cards">'+comparison.sources.map(source=>{
   const version=source.version==null?"版本未知":"v"+source.version;
   const label=source.title||source.paper_id;
   const matches=source.observations.map(item=>
    '<details><summary>'+esc(item.quote)+' · 第 '+esc(item.page)+' 页</summary>'+
    '<blockquote>'+esc(item.excerpt)+'</blockquote>'+
    sourceButton(source.paper_id,item.page,item.chunk_id,"定位原文")+'</details>'
   ).join("");
   const selected=reviewMarks.get(markKey(source.paper_id))||"pending";
   return '<article class="evidence"><h4>'+esc(label)+' · '+esc(version)+'</h4>'+
    (matches||'<p>本次证据中未找到该字段。</p>')+
    '<label>人工复核 <select data-review-source="'+esc(source.paper_id)+'">'+Object.entries(reviewOptions).map(([key,name])=>
     '<option value="'+key+'"'+(key===selected?' selected':'')+'>'+esc(name)+'</option>').join("")+
    '</select></label></article>';
  }).join("")+'</div>'+
  '<button type="button" id="export-evidence-review"'+(comparison.sources.length?'':' disabled')+'>导出当前字段 CSV</button>';
 $("review-field").onchange=event=>{
  reviewField=event.target.value;
  renderEvidenceReview(review,runId);
  $("review-field").focus();
 };
 panel.querySelectorAll("[data-review-source]").forEach(select=>select.onchange=event=>{
  reviewMarks.set(markKey(select.dataset.reviewSource),event.target.value);
 });
 $("export-evidence-review").onclick=()=>{
  const rows=[["运行 ID","研究问题","字段","比较提示","论文","论文 ID","版本","物理页码","证据块 ID","提及原文","原文上下文","人工复核"]];
  for(const source of comparison.sources){
   const observations=source.observations.length?source.observations:[{}];
   for(const item of observations){
    rows.push([runId,review.question,reviewFields[field],reviewStatuses[comparison.status],
     source.title,source.paper_id,source.version,item.page,item.chunk_id,item.quote,item.excerpt,
     reviewOptions[reviewMarks.get(markKey(source.paper_id))||"pending"]]);
   }
  }
  const csv=rows.map(row=>row.map(value=>{
   const cell=String(value??"");
   const safe=/^\s*[=+@-]|^[\t\r\n]/.test(cell)?"'"+cell:cell;
   return '"'+safe.replaceAll('"','""')+'"';
  }).join(",")).join("\r\n");
  const url=URL.createObjectURL(new Blob(["\uFEFF",csv],{type:"text/csv;charset=utf-8"}));
  const link=document.createElement("a");
  link.href=url;
  link.download="researchtrace-review-"+runId+".csv";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
 };
}

function renderResearch(result){
 if(lastResearchRun!==result.run_id){
  reviewField=null;
  reviewMarks.clear();
 }
 lastResearchRun=result.run_id;
 const synthesis=result.synthesis||{claims:[],audit:[]},context=result.version_context||{},accounting=result.accounting||{};
 const evidence=result.evidence||[];
 const byChunk=new Map(evidence.map(item=>[item.id,item]));
 $("trace").textContent=`运行 ${result.run_id}\n${result.phase} · ${result.rounds||0} 轮模型 · ${result.tool_count||0} 次工具\n`+result.trace.map(item=>`${item.phase} / ${item.tool||item.round||""} / ${item.status||""}`).join("\n");
 $("answer").innerHTML=`<span class="badge">${esc(modeLabels[result.mode]||result.mode)}</span><p>${esc(result.limitations)}</p>${result.fallback_reason?`<p>${esc(result.fallback_reason)}</p>`:""}<p>版本策略 ${esc(context.policy)} · ${context.selected_ids?.length||0} 份来源 · ${context.warnings?.length||0} 份较旧版本提示</p><button id="resume-research">读取 / 恢复此工作流</button>`+
  (synthesis.claims.length?"<h2>来源表述 / 需科研人员复核</h2>":"<h2>当前未发布可核验结论</h2>")+synthesis.claims.map(claim=>{
   const links=[...new Set((claim.citations||[]).map(ref=>ref.chunk_id))].map(id=>{
    const source=byChunk.get(id);
    if(!source)return "<p>此引文在当前运行记录中没有可跳转的证据。</p>";
    const version=source.source_version==null?"版本未知":"v"+source.source_version;
    return sourceButton(source.paper_id,source.page,source.id,source.title+" · "+version+" · 第 "+source.page+" 页");
   }).join(" ");
   return '<article class="evidence"><blockquote>'+esc(claim.text)+'</blockquote>'+links+'</article>';
  }).join("")+
  `<h3>逐项支持度</h3>`+(synthesis.audit||[]).map(item=>`<p class="support-${item.release?'accepted':'review'}">${esc(supportLabels[item.status]||item.status)} · ${esc(reasonLabels[item.reason]||"需要来源复核")}</p>`).join("")+
  `<h3>证据与版本</h3>`+evidence.map(item=>`<article class="evidence"><small>${esc(item.title)} / v${esc(item.source_version||"?")} / 第${esc(item.page)}页</small><blockquote>${esc(item.text)}</blockquote>${sourceButton(item.paper_id,item.page,item.id,"定位原文")}</article>`).join("")+
  `<p>本工作流预留 ${accounting.attempts_reserved||0} 次模型请求；实际费用 ${accounting.actual_cost_usd===null||accounting.actual_cost_usd===undefined?'未知 / 未计价':esc(accounting.actual_cost_usd)+' USD'}。缺少usage/单价时不填0。</p>`;
 $("resume-research").onclick=event=>busy(event.target,async()=>renderResearch(await api(`/api/research/${lastResearchRun}/resume`,{})));
 $("answer").insertAdjacentHTML("afterbegin",'<section id="evidence-review"></section>');
 renderEvidenceReview(result.evidence_review,result.run_id);
}
$("ask-button").onclick=event=>busy(event.target,async()=>renderResearch(await api("/api/research",researchBody(false))));
$("workflow-button").onclick=event=>busy(event.target,async()=>renderResearch(await api("/api/research",researchBody($("use-model").checked))));
$("model-status").onclick=event=>busy(event.target,async()=>{$("model-details").textContent=JSON.stringify(await api("/api/model/status"),null,2);});
$("model-health").onclick=event=>busy(event.target,async()=>{$("model-details").textContent=JSON.stringify(await api("/api/model/probe",{inference:false}),null,2);});
$("model-capabilities").onclick=event=>busy(event.target,async()=>{if(!$("allow-capability-probe").checked)throw new Error("请先勾选允许两次计入预算的真实能力探测。");$("model-details").textContent=JSON.stringify(await api("/api/model/probe",{inference:true}),null,2);});
$("translate-page").onclick=event=>busy(event.target,async()=>{
 const id=currentPaper.id,page=currentPage,request=readerRequest,glossary={};
 for(const entry of $("translation-glossary").value.split(/[;；]/).filter(item=>item.trim())){
  const index=entry.indexOf("=");if(index<1)throw new Error("术语格式为英文=译文，以分号分隔。");glossary[entry.slice(0,index).trim()]=entry.slice(index+1).trim();
 }
 const result=await api(`/api/papers/${id}/pages/${page}/translation`,{target:"Chinese",glossary});
 if(readerRequest!==request||currentPaper.id!==id||currentPage!==page)return;
 $("translation").innerHTML=`<p>${esc(result.validation_scope)}</p>`+result.segments.map(segment=>`<article data-translation-block="${esc(segment.id)}"><p>${esc(segment.translation)}</p><button data-translation-source="${esc(segment.id)}">对照原段落 ↗</button></article>`).join("");
 document.querySelectorAll("[data-translation-source]").forEach(button=>button.onclick=()=>{
  const source=document.getElementById(button.dataset.translationSource);if(source){document.querySelectorAll("#original .highlight").forEach(item=>item.classList.remove("highlight"));source.classList.add("highlight");source.scrollIntoView({block:"center"});}
  $("pdf-page").src=`/api/papers/${id}/pages/${page}/image?chunk_id=${encodeURIComponent(button.dataset.translationSource)}`;
 });
 toast("译文已按段落定位并检查保护标记；真实语言质量仍需人工审阅。");
});
function renderAbstractComparison(comparison){
 if(!comparison)return "";
 const messages={
  same_document:"请选择两个不同的修订版。",
  versions_unconfirmed:"无法确认两个不同的修订版本。",
  abstract_unavailable:"未能从两个版本的 PDF 首页可靠定位摘要。可查看正文块差异。"
 };
 if(comparison.status!=="compared")return "<h3>摘要对照</h3><p>"+esc(messages[comparison.status])+"</p>";
 const sides=[comparison.old,comparison.new].map(sources=>
  '<section class="evidence"><h4>v'+esc(sources[0].version)+'</h4>'+sources.map(source=>
   "<blockquote>"+esc(source.quote)+"</blockquote>"+
   sourceButton(source.paper_id,source.page,source.chunk_id,"v"+source.version+" · 第 "+source.page+" 页 · 定位原文")
  ).join("")+"</section>"
 ).join("");
 const changes=comparison.changes.map(change=>{
  const label={insert:"新增句",delete:"移除句",replace:"表述变化"}[change.kind];
  return "<li><strong>"+esc(label)+"</strong>"+
   (change.old.length?"<p>旧版："+esc(change.old.join(" "))+"</p>":"")+
   (change.new.length?"<p>新版："+esc(change.new.join(" "))+"</p>":"")+"</li>";
 }).join("");
 return '<h3>摘要对照</h3><p>按 PDF 摘要文字比较，请对照原页核实表述及其含义。</p><div class="two-col">'+sides+"</div>"+
  (changes?"<ul>"+changes+"</ul>":"<p>可对齐的摘要文字未发现变化。</p>");
}

$("diff-button").onclick=event=>busy(event.target,async()=>{
 const first=$("version-first").value,second=$("version-second").value;
 if(!first||!second)throw new Error("请先导入并选择要比较的论文");
 $("version-facts").textContent="";
 const diff=await api(`/api/diff?first=${encodeURIComponent(first)}&second=${encodeURIComponent(second)}`);$("diff-output").textContent=diff.diff||"正文块无差异";
 try{const facts=await api(`/api/version-facts?first=${encodeURIComponent(first)}&second=${encodeURIComponent(second)}&scope=abstract`);$("version-facts").innerHTML=renderAbstractComparison(facts.abstract_comparison)+`<p>${esc(facts.limitations||"")}</p>`+facts.changes.map(change=>`<article class="evidence"><h4>数值变化候选 · 需复核</h4><div class="two-col">${[change.old,change.new].map(source=>`<section><blockquote>${esc(source.quote)}</blockquote>${sourceButton(source.paper_id,source.page,source.chunk_id,"v"+source.version+" · 第 "+source.page+" 页 · 定位原文")}</section>`).join("")}</div></article>`).join("")+(facts.changes.length?"":"<p>未发现当前规则覆盖的数值变化。</p>");}
 catch(error){$("version-facts").textContent=error.message;}
});
$("load-research-map").onclick=event=>busy(event.target,async()=>{
 const result=await api("/api/research-map");$("research-map").innerHTML=`<p>${esc(result.limitations)}</p><h3>主题候选</h3>`+result.topics.map(topic=>`<p>${topic.id}. ${esc(topic.terms.join(" / "))} · ${topic.paper_ids.length} 篇</p>`).join("")+"<h3>首发时间线</h3>"+result.timeline.map(item=>`<p><b>${esc(item.first_submitted?.slice(0,10)||'日期未知')}</b> ${esc(item.title)} / 本地 v${item.version||'?'}</p>`).join("");
});
