"use strict";
const modeLabels={deterministic_workflow:"确定性文献工作流 · 未调用 LLM",extractive_fallback:"模型流程不可用 · 仅返回原文摘录",real_llm_native_tools:"真实模型原生工具流程",real_llm_rag_compatibility:"真实模型 RAG 兼容模式 · 非原生规划"};
const supportLabels={fully_supported:"完整原文支持",partially_supported:"部分支持 · 需复核",evidence_conflict:"差异/冲突候选 · 需复核",insufficient_evidence:"缺乏证据",cannot_judge:"无法判断"};
const reasonLabels={complete_source_quotation_only:"与完整来源摘录一致",source_fragment_or_heading_not_complete_statement:"来源为片段或标题，暂不发布结论",numeric_discrepancy_candidate_not_general_contradiction_proof:"数值不同，需核对实验配置",cross_version_quantity_discrepancy_requires_review:"不同版本的数值证据需要复核",paraphrase_not_independently_verified:"改写尚未得到独立核验",no_lexical_support_signal:"未找到支持这项断言的线索",only_some_claim_atoms_are_complete_quotes:"仅部分断言可对应原文",invalid_claim_or_citation_version:"断言或引用版本不一致",unverifiable_quote:"引文无法在来源中核对",missing_claim_or_citation:"缺少断言或来源"};
let lastResearchRun=null;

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

function renderResearch(result){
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
