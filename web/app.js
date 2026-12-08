const $=id=>document.getElementById(id);
let current=null, records=[], epoch=0, examplesLoaded=false, demoExamples=[], draft=null;
let comparison=[null,null], comparisonSnapshot=null;
function invalidate(){epoch++;current=null;$('result').hidden=true;$('analysis').replaceChildren();$('note').value='';$('revised').value='';$('decision').value='pending';clearComparison();}
function claimKey(text){return String(text??'').trim();}
function clearComparison(){comparison=[null,null];comparisonSnapshot=current?current.snapshot_id:null;renderComparison();}
function clearStaleEvidence(message){epoch++;current=null;$('result').hidden=true;$('candidates').replaceChildren();$('analysis').replaceChildren();$('result-count').textContent='0 段';$('model-state').textContent='旧检索已失效，请重新检索。';clearComparison();status(`${message} 旧候选已清除，备注与修订已保留，重新检索同一句即可恢复。`,true);}
$('claim').addEventListener('input',()=>{invalidate();if($('demo-guide'))$('demo-guide').hidden=true;if(demoExamples.length)$('examples').value='';status('结论已修改，请重新查找依据。');});
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function progress(stage){document.querySelectorAll('#steps li').forEach((li,i)=>{li.classList.toggle('done',i<stage);li.classList.toggle('active',i===stage);});}
const MODE_NAME={baseline:'词项检索',numeric:'数值增强',dense:'语义检索','hybrid-base':'混合检索',hybrid:'混合检索'};
const MODE_TEXT={baseline:'BM25 词项匹配',numeric:'BM25 + 数值增强',dense:'BGE-M3 语义向量','hybrid-base':'BM25 + BGE-M3，RRF 融合',hybrid:'BM25（含数字词项） + BGE-M3，RRF 融合'};
function modeExplain(result){const mode=result.retrieval_mode,rewrite=result.query_expansion&&result.query_expansion.state==='applied';$('mode-explain').textContent=`排序：${MODE_TEXT[mode]||mode}${rewrite?'，含 Qwen 查询改写':''}`;}
async function api(path,data){const r=await fetch(path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const j=await r.json();if(!r.ok)throw Error(j.error||'请求失败');return j;}
function status(text,error=false){$('feedback').textContent=text;$('feedback').classList.toggle('error',error);}
function retrievalBadge(data){
  const box=$('retrieval-mode');
  box.replaceChildren(el('span',MODE_NAME[data.retrieval_mode]||'检索'),el('code',data.retrieval_mode));
  box.title=data.embedding?`检索模式 ${data.retrieval_mode}\n向量模型 ${data.embedding.name}\n${data.embedding.digest||''}`:`检索模式 ${data.retrieval_mode}，未使用向量模型`;
}
function queryDetails(result){
  const panel=$('query-expansion');
  const plan=result.query_expansion;
  panel.hidden=!plan||plan.state==='disabled';
  $('rewrite-list').replaceChildren();
  if(panel.hidden)return;
  $('rewrite-list').append(el('p',plan.queries.length?'只用来扩大检索范围，不算作证据。':'这次没有改写，只检索了原句。','muted'));
  plan.queries.forEach((query,i)=>{const p=el('p',undefined,'rewrite');p.append(el('b',`改写 ${i+1}`),document.createTextNode(' '+query));$('rewrite-list').append(p);});
}
function candidateRanks(row){
  const note=el('p',undefined,'rank-note');
  const add=(text,cls,title)=>{const chip=el('span',text,'chip '+cls);if(title)chip.title=title;note.append(chip);};
  add(`${row.rrf_score==null?'最终':'融合'} 第${row.final_rank}`,'fused',row.rrf_score==null?'':`RRF 融合分 ${row.rrf_score}`);
  if(row.bm25_rank!=null)add(`BM25 第${row.bm25_rank}`,'bm25','词项检索的名次');
  if(row.dense_rank!=null)add(`语义 第${row.dense_rank}`,'dense','BGE-M3 向量检索的名次');
  if(row.query_matches?.length){
    const labels=row.query_matches.map(item=>item.query_index===0?'原句':`改写 ${item.query_index}`);
    const original=labels.includes('原句');
    const rewrite=labels.some(label=>label!=='原句');
    add(rewrite?(original?'原句及改写召回':'仅改写召回'):'原句召回','query',labels.join('、')+' 召回了这一段');
  }
  return note;
}
function versionLabel(version){return String(version??'').length>16?String(version).slice(0,12)+'…':String(version??'');}
function pageLabel(page){return page?'第'+page+'页':'文本材料';}
function demoGuide(claim){
  const item=demoExamples.find(x=>x.claim===claim);
  if(!item)return;
  let guide=$('demo-guide');
  if(!guide){guide=el('details',undefined,'demo-guide');guide.id='demo-guide';$('feedback').after(guide);}
  guide.replaceChildren(el('summary','预先整理的观察点，不是模型回复','demo-label'),el('p',item.focus,'demo-focus'));
  if(item.suggested_revision)guide.append(el('p','建议改为：'+item.suggested_revision,'demo-fix'));
  guide.open=false;
  guide.hidden=false;
}
function titleNodes(title){const box=el('span',undefined,'doc-name');const cut=title.lastIndexOf('/');if(cut>0&&cut<title.length-1){box.append(el('span',title.slice(0,cut+1),'doc-dir'),document.createTextNode(title.slice(cut+1)));}else box.textContent=title;return box;}
function docRow(d){const n=el('div',undefined,d.role==='claim'?'doc claim':'doc');n.title=`${d.title}\n版本 ${d.version}${d.role==='claim'?'\n待核查材料，不参与证据检索':''}`;const t=el('div',undefined,'doc-title');t.append(titleNodes(d.title));n.append(t);if(d.role==='claim')n.append(el('span','待核查','doc-tag'));return n;}
async function docs(){const data=await api('/api/state');retrievalBadge(data);const cloud=data.model_provider==='openai';$('analyze').textContent=cloud?'使用云端模型分析':'让本地模型分析';$('cloud-disclosure').hidden=!cloud;$('documents').replaceChildren();$('doc-count').textContent=`${data.documents.length} 份`;for(const d of data.documents)$('documents').append(docRow(d));if(!examplesLoaded&&data.examples?.length){examplesLoaded=true;demoExamples=data.examples;const select=$('examples'),placeholder=el('option','选择演示例句');placeholder.value='';select.replaceChildren(placeholder);for(const item of demoExamples){const option=el('option',item.label||item.claim);option.value=item.claim;select.append(option);}select.value=demoExamples[0].claim;$('claim').value=demoExamples[0].claim;demoGuide(demoExamples[0].claim);status('已载入演示资料，可以直接检索。');}}
$('examples').onchange=e=>{if(e.target.value){$('claim').value=e.target.value;invalidate();if($('demo-guide'))$('demo-guide').hidden=true;demoGuide(e.target.value);status('已切换例句。');}};
function fieldSection(c,quote,hint){
  const section=el('section',undefined,'field-hints');section.setAttribute('aria-label','原文字段');
  let group=null,currentRecord=null;
  for(const f of hint.fields){
    const key=f.record===null?'本段':`[${f.record}]`;
    if(!group||currentRecord!==key){group=el('div',undefined,'field-record');group.append(el('p',f.record===null?'本段字段':`记录 [${f.record}]${f.label?` · ${f.label}`:''}`,f.record===null?'field-record-head plain':'field-record-head'));section.append(group);currentRecord=key;}
    const row=el('div',undefined,'field-row');row.append(el('code',f.line,'field-key'));
    const actions=el('div',undefined,'field-actions');
    const button=el('button','定位','field-locate');button.type='button';button.setAttribute('aria-label',`定位字段 ${f.key}`);button.onclick=()=>locateField(c,quote,f);
    const compare=el('button','加入对照','field-compare');compare.type='button';compare.dataset.fieldId=f.field_id;compare.setAttribute('aria-label',`选入对照 ${f.key}`);
    compare.onclick=()=>{
      const keepFocus=compare.matches(':focus-visible');
      selectCompareField(c,f);
      if(keepFocus&&compare.disabled)button.focus({preventScroll:true});
    };
    actions.append(button,compare);row.append(actions);group.append(row);
  }
  if(hint.truncated)section.append(el('p',`另有 ${hint.omitted} 条字段未显示`,'muted'));
  return section;
}
function utf16Offset(text,cpIndex){if(cpIndex<0)return -1;let cp=0,u16=0;for(const ch of text){if(cp>=cpIndex)break;cp++;u16+=ch.length;}return cp===cpIndex?u16:-1;}
function setQuoteExpanded(quote,toggle,expanded){
  quote.classList.toggle('clamp',!expanded);
  toggle.textContent=expanded?'收起':'展开全文';
  toggle.setAttribute('aria-expanded',String(expanded));
}
function locateField(c,quote,field){const card=quote.closest('.candidate');if(!card)return;if(quote.classList.contains('clamp')){const toggle=card.querySelector('.expand-btn');if(toggle)setQuoteExpanded(quote,toggle,true);}card.querySelectorAll('mark.field-hit').forEach(mark=>mark.replaceWith(document.createTextNode(mark.textContent)));quote.normalize();const text=quote.textContent,start=utf16Offset(text,field.start-c.start),end=utf16Offset(text,field.end-c.start);if(start<0||end<0||end<=start||text.slice(start,end)!==field.line){status('字段位置与页面文本不一致，未高亮；请重新检索后再试。',true);return;}const walker=document.createTreeWalker(quote,NodeFilter.SHOW_TEXT);let node,offset=0,range=null;while((node=walker.nextNode())){const next=offset+node.textContent.length;if(!range&&start>=offset&&start<=next){range=document.createRange();range.setStart(node,start-offset);}if(range&&end>=offset&&end<=next){range.setEnd(node,end-offset);break;}offset=next;}if(!range||range.collapsed){status('字段位置无效，未高亮；请重新检索后再试。',true);return;}const mark=document.createElement('mark');mark.className='field-hit';try{range.surroundContents(mark);}catch(e){status('字段位置无法高亮，请直接核对原文。',true);return;}const behavior=matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth';mark.scrollIntoView({behavior,block:'center'});}
function syncCompareButtons(){const chosen=new Set(comparison.filter(Boolean).map(entry=>entry.field.field_id));const full=chosen.size>=2;document.querySelectorAll('button.field-compare').forEach(button=>{const id=button.dataset.fieldId;button.disabled=full||chosen.has(id);button.textContent=chosen.has(id)?'已加入':'加入对照';button.closest('.field-row')?.classList.toggle('chosen',chosen.has(id));});}
function selectCompareField(c,f){if(!current){status('请先完成一次检索，再选择字段。',true);return;}if(comparisonSnapshot!==current.snapshot_id)clearComparison();if(comparison.some(entry=>entry&&entry.field.field_id===f.field_id)){status('该字段已在对照中。',true);return;}const index=comparison.findIndex(entry=>!entry);if(index<0){status('最多对照两条字段，请先移除一条。',true);return;}comparison[index]={candidate:c,field:f};comparisonSnapshot=current.snapshot_id;renderComparison();status(`已加入对照 ${index?'B':'A'}：${f.line}`);}
function locateCompareField(entry){const card=document.getElementById(entry.candidate.id),quote=card&&card.querySelector('blockquote');if(!card||!quote){status('当前页面找不到这段原文，请重新检索。',true);return;}locateField(entry.candidate,quote,entry.field);}
function renderComparison(){
  const body=$('comparison-body');if(!body)return;
  if(current&&comparisonSnapshot&&comparisonSnapshot!==current.snapshot_id){comparison=[null,null];comparisonSnapshot=current.snapshot_id;}
  const grid=el('div',undefined,'compare-grid');
  for(const [index,name] of ['A','B'].entries()){
    const slot=el('article',undefined,'compare-slot');slot.append(el('h3',name));
    const entry=comparison[index];
    if(!entry){slot.classList.add('empty');slot.append(el('p','未选择','compare-empty'));}
    else{
      const f=entry.field,c=entry.candidate;
      slot.append(el('p',`口径：${f.scope_text}`,f.scope_status==='unknown'?'compare-scope unknown':'compare-scope'));
      slot.append(el('code',f.line,'compare-line'));
      const src=el('p',undefined,'compare-meta compare-src');src.append(el('span',`来源：${c.title}`),el('span',`段落 ${c.paragraph}`),el('span',`字符 ${f.start}–${f.end}`));slot.append(src);
      if(f.group&&f.group!=='本段')slot.append(el('p',`分组：${f.group}`,'compare-meta compare-group'));
      const more=el('details',undefined,'compare-more');more.append(el('summary','详情'),el('p',`原始键值 ${f.key} = ${f.value}`,'compare-meta'),el('p',`版本 ${versionLabel(c.version)}，${pageLabel(c.page)}`,'compare-meta'),el('p',`候选 ID ${c.id}`,'compare-meta'));slot.append(more);
      const actions=el('div',undefined,'compare-actions');
      const locate=el('button','定位','compare-locate');locate.type='button';locate.onclick=()=>locateCompareField(entry);
      const cancel=el('button','移除','compare-clear-slot');cancel.type='button';
      cancel.onclick=()=>{
        const keepFocus=cancel.matches(':focus-visible');
        comparison[index]=null;
        renderComparison();
        if(keepFocus)focusFieldCompare(f.field_id);
        status('已移除一条对照字段。');
      };
      actions.append(locate,cancel);slot.append(actions);
    }
    grid.append(slot);
  }
  body.replaceChildren(grid);
  const count=comparison.filter(Boolean).length;
  $('comparison-count').textContent=`已选 ${count}/2 条字段`;
  const note=$('comparison-note');note.replaceChildren();
  if(count===2){
    note.append(el('span','两条是否同口径，需要人工确认。'));
    const [a,b]=comparison,fa=a.field,fb=b.field,reasons=[];
    if(a.candidate.id!==b.candidate.id)reasons.push('两条字段来自不同候选/段落');else if(fa.group!==fb.group)reasons.push('两条字段属于同段不同记录');
    if(a.candidate.document_id!==b.candidate.document_id||a.candidate.version!==b.candidate.version)reasons.push('两条字段来源或版本不同');
    if(fa.scope_status==='unknown'||fb.scope_status==='unknown')reasons.push('至少一条字段范围表达不明确');
    if(reasons.length)note.append(el('span',` 注意：${reasons.join('；')}。`,'compare-warn'));
  }
  $('comparison-clear').hidden=count===0;syncCompareButtons();progress(current?(count===2?3:2):0);
}
function updatePicked(){const p=$('review-picked');if(!p)return;const n=document.querySelectorAll('input[name=candidate]:checked').length;p.textContent=n?`已勾选 ${n} 段候选，保存时一并作为依据`:'已勾选 0 段候选';p.classList.toggle('on',n>0);}
function focusFieldCompare(id){
  document.querySelector(`button.field-compare[data-field-id="${CSS.escape(id)}"]`)?.focus();
}
$('comparison-clear').onclick=()=>{
  const first=comparison.find(Boolean);
  const keepFocus=$('comparison-clear').matches(':focus-visible');
  comparison=[null,null];
  renderComparison();
  if(keepFocus&&first)focusFieldCompare(first.field.field_id);
  status('已清空对照。');
};
function candidateCard(c,result){
  const n=el('article',undefined,'candidate'),head=el('div',undefined,'candidate-head'),label=el('label');
  const box=el('input');box.type='checkbox';box.value=c.id;box.name='candidate';box.addEventListener('change',updatePicked);n.id=c.id;
  label.append(box,titleNodes(c.title));
  const titleWrap=el('div',undefined,'candidate-title');titleWrap.append(el('span',String(c.final_rank??(result.candidates.indexOf(c)+1)),'rank-badge'),label);
  const state=el('span',c.quote_verified?'原文位置已核验':'位置待核对',c.quote_verified?'quote-state':'quote-state pending');state.title=c.quote_verified?'原文、版本和字符位置已与资料逐字核对':'原文位置没有通过核对，请人工检查';
  head.append(titleWrap,state);n.append(head);
  if(c.final_rank!=null)n.append(candidateRanks(c));
  const quote=el('blockquote',c.text);const lines=c.text.split('\n').filter(x=>x.trim());
  const kv=lines.length>=2&&lines.filter(x=>/^\s*[\w.\[\]]+\s*=/.test(x)).length>=lines.length*0.6;
  if(kv){quote.classList.add('kv');if(lines.length>=10&&lines.every(x=>x.length<=64))quote.classList.add('kv-cols');}
  const long=kv?lines.length>12:(c.text.length>280||lines.length>6);if(long)quote.classList.add('clamp');
  n.append(quote);
  const foot=el('div',undefined,'candidate-foot');const pos=el('span',`段落 ${c.paragraph}，字符 ${c.start}–${c.end}`,'position');pos.title=`版本 ${c.version}，${pageLabel(c.page)}`;foot.append(pos);
  if(c.source_url){const link=el('a','官方出处','source-link');link.href=c.source_url;link.target='_blank';link.rel='noopener noreferrer';foot.append(link);}
  if(long){
    const t=el('button','展开全文','text-btn expand-btn');
    t.type='button';
    quote.id=`${c.id}-quote`;
    t.setAttribute('aria-controls',quote.id);
    t.setAttribute('aria-expanded','false');
    t.onclick=()=>setQuoteExpanded(quote,t,quote.classList.contains('clamp'));
    foot.append(t);
  }
  n.append(foot);
  const hint=result.field_hints&&result.field_hints[c.id];
  if(c.quote_verified&&hint&&hint.fields&&hint.fields.length)n.append(fieldSection(c,quote,hint));
  return n;
}
function startLoading(button){
  const keepFocus=button.matches(':focus-visible');
  button.disabled=true;
  button.classList.add('is-loading');
  return ()=>{
    button.disabled=false;
    button.classList.remove('is-loading');
    if(keepFocus&&document.activeElement===document.body)
      (button.closest('[hidden]')?$('claim'):button).focus({preventScroll:true});
  };
}
$('search').onclick=async()=>{const b=$('search');invalidate();const requestEpoch=epoch;const finishLoading=startLoading(b);status('正在检索…');try{const result=await api('/api/search',{claim:$('claim').value,top_k:5});if(requestEpoch!==epoch)return;current=result;retrievalBadge(result);modeExplain(result);queryDetails(result);comparison=[null,null];comparisonSnapshot=result.snapshot_id;const restored=draft&&draft.claim===claimKey(result.claim);if(restored){$('note').value=draft.note;$('revised').value=draft.revised;}else if(draft){draft=null;}$('result').hidden=false;$('candidates').replaceChildren();$('result-count').textContent=`${result.candidates.length} 段`;for(const c of result.candidates)$('candidates').append(candidateCard(c,result));if(!result.candidates.length)$('candidates').append(el('p','没有找到候选段落，请换个说法再试。','empty-state'));$('hints').replaceChildren(...result.rule_hints.map(x=>el('li',x)));$('analysis').replaceChildren();$('model-state').textContent='';renderComparison();updatePicked();status(restored?'检索完成，已恢复这句结论的备注与修订。':`检索完成，找到 ${result.candidates.length} 段候选。`);}catch(e){if(requestEpoch===epoch)status(e.message,true);}finally{finishLoading();}};
$('add-doc').onclick=async()=>{try{await api('/api/documents',{title:$('doc-title').value||'粘贴资料',content:$('doc-text').value,role:$('doc-role').value});await docs();invalidate();$('doc-text').value='';status('已加入资料架。');}catch(e){status(e.message,true);}};
$('file').onchange=async e=>{const f=e.target.files[0];if(!f)return;if(f.size>5000000){status('文件超过 5 MB。',true);return;}try{const data=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(f);});const imported=await api('/api/upload',{name:f.name,base64:data,role:$('doc-role').value});await docs();invalidate();status(imported.message||'文件导入完成，请重新检索。');}catch(err){status(err.message,true);}finally{e.target.value='';}};
$('analyze').onclick = async () => {
  if (!current) return;
  const requestEpoch = epoch;
  const finishLoading = startLoading($('analyze'));
  $('model-state').textContent = '正在生成模型建议…';
  try {
    const data = await api('/api/analyze', {
      claim: current.claim, snapshot_id: current.snapshot_id, top_k: current.top_k
    });
    if (requestEpoch !== epoch) return;
    let stale = data.stale || !current || data.snapshot_id !== current.snapshot_id ||
      (data.documents_revision && current.documents_revision && data.documents_revision !== current.documents_revision);
    if (!stale && data.available) {
      const live = await api('/api/state');
      if (requestEpoch !== epoch) return;
      stale = !current || live.documents_revision !== current.documents_revision;
    }
    const analysis = $('analysis');
    analysis.replaceChildren();
    if (stale) {
      const message = data.message || '资料已更新，本次建议已作废，请重新检索。';
      invalidate();
      $('model-state').textContent = message;
      status(message, true);
      await docs();
      return;
    }
    if (!data.available) {
      $('model-state').textContent = data.message;
      return;
    }
    const provider = data.mode === 'openai' ? '云端模型' : '本地模型';
    $('model-state').textContent = provider + ' ' + data.model + '，用时 ' + data.elapsed_seconds + ' 秒。建议仅供参考。';
    const verdicts = {supports:'资料支持', does_not_support:'资料不支持', insufficient:'资料不足'};
    if (data.verdict) analysis.append(el('p', '建议判定：' + verdicts[data.verdict], 'analysis-main'));
    analysis.append(el('p', data.analysis, 'analysis-main'));
    for (const gap of data.gaps) analysis.append(el('p', '待核对：' + gap, 'analysis-gap'));
    if (data.followup) analysis.append(el('p', '追问：' + data.followup, 'analysis-gap'));
    const references = data.citations || (data.source_ids || []).map(candidate_id => ({candidate_id}));
    for (const reference of references) {
      const candidate = current.candidates.find(item => item.id === reference.candidate_id);
      if (!candidate) continue;
      const line = el('p', '引用：', 'analysis-refs');
      const link = el('a', candidate.title + '（段落 ' + candidate.paragraph + '）');
      link.href = '#' + reference.candidate_id;
      line.append(link);
      if (reference.quote) line.append(document.createTextNode('「' + reference.quote + '」'));
      analysis.append(line);
    }
  } catch (error) {
    if (requestEpoch === epoch) $('model-state').textContent = error.message;
  } finally {
    finishLoading();
  }
};
$('save-review').onclick=async()=>{
  if(!current){status('请先完成一次检索，再保存核对记录。',true);return;}
  const submittedEpoch=epoch, submittedSnapshot=current.snapshot_id, submittedClaim=current.claim;
  const isCurrent=()=>epoch===submittedEpoch&&current?.snapshot_id===submittedSnapshot;
  const complete=comparison.filter(Boolean).length===2&&comparisonSnapshot===submittedSnapshot;
  const payload={claim:submittedClaim,snapshot_id:submittedSnapshot,top_k:current.top_k,
    decision:$('decision').value,note:$('note').value,revised_claim:$('revised').value,
    candidate_ids:[...document.querySelectorAll('input[name=candidate]:checked')].map(box=>box.value)};
  if(complete){
    payload.field_comparison={fields:comparison.map(({candidate,field})=>({
      candidate_id:candidate.id,start:field.start,end:field.end,line:field.line
    }))};
  }
  try{
    await api('/api/reviews',payload);
    if(!isCurrent())return;
    draft=null;
    progress(4);
    status('核对记录已保存。'+(complete?'两条对照字段已一并留存。':''));
  }catch(error){
    if(!isCurrent())return;
    if(String(error.message||'').includes('过期')){
      const keepFocus=$('save-review').matches(':focus-visible');
      draft={claim:submittedClaim,note:$('note').value,revised:$('revised').value};
      clearStaleEvidence(error.message);
      if(keepFocus)$('claim').focus();
      await docs();
      return;
    }
    status(error.message,true);
  }
};
async function history(){
  const data=await api('/api/records');records=data.records;$('record-list').replaceChildren();
  if(!records.length)$('record-list').append(el('p','还没有记录。完成一次检索并保存后，会出现在这里。','empty-state'));
  const labels={pending:'待核对',supports:'用户确认支持',partial:'用户确认部分支持',does_not_support:'用户认为不能支持'};
  for(const r of [...records].reverse()){
    const n=el('article',undefined,'record decision-'+r.decision);
    const meta=el('p',undefined,'record-meta');meta.append(el('span',labels[r.decision]||r.decision,'decision-badge'),el('time',new Date(r.created_at).toLocaleString()));
    n.append(meta,el('h2',r.claim));
    if(r.revised_claim){const p=el('p',undefined,'record-revised');p.append(el('span','修改后','record-k'),document.createTextNode(r.revised_claim));n.append(p);}
    if(r.note)n.append(el('p',r.note,'record-note'));
    if(r.field_comparison&&r.field_comparison.fields){
      const box=el('div',undefined,'record-comparison');box.append(el('p','口径对照留痕','record-k'));
      for(const f of r.field_comparison.fields){const row=el('div',undefined,'record-field');row.append(el('span',f.scope_text,'record-scope'),el('code',f.line));box.append(row);box.append(el('p',`出处：${f.title}，段落 ${f.paragraph}，字符 ${f.start}–${f.end}${f.group&&f.group!=='本段'?`，${f.group}`:''}`,'record-src'));}
      n.append(box);
    }
    n.append(el('p',`${(r.candidate_snapshots||[]).length} 段依据快照`,'record-foot'));
    $('record-list').append(n);
  }
}
$('records-tab').onclick=async()=>{$('workspace').hidden=true;$('history').hidden=false;$('records-tab').classList.add('active');$('work-tab').classList.remove('active');try{await history();}catch(e){$('record-list').textContent=e.message;}};
$('work-tab').onclick=()=>{$('workspace').hidden=false;$('history').hidden=true;$('work-tab').classList.add('active');$('records-tab').classList.remove('active');};
$('export').onclick=()=>{const blob=new Blob([JSON.stringify(records,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download='证据核对记录.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
$('claim').addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();if(!$('search').disabled)$('search').click();}});
renderComparison();
updatePicked();
docs().catch(e=>status(e.message,true));
