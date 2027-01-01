'use strict'
const $=id=>document.getElementById(id)
const clone=structuredClone
function el(tag,text,cls){
  const n=document.createElement(tag)
  if(text!=null)n.textContent=text
  if(cls)n.className=cls
  return n
}
function button(text,click,cls){
  const b=el('button',text,cls)
  b.onclick=click
  return b
}
let timer
function tell(t,undo=false){
  const toast=$('toast')
  toast.replaceChildren(el('span',t))
  if(undo)toast.append(button('撤销',()=>$('undo').click()))
  $('toast').hidden=false
  clearTimeout(timer)
  timer=setTimeout(()=>$('toast').hidden=true,3000)
}
window.onunhandledrejection=e=>tell(e.reason.message)
async function api(action,args={},purpose=''){
  const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json',
    ...(purpose?{'X-Preview':purpose}:{}),'X-Token':document.querySelector('[name=token]').content},body:JSON.stringify({action,...args})})
  const data=await r.json()
  if(!r.ok)throw Error(data.error||'本机服务未响应')
  return data
}
let blueprintId=null,savedDoc=null,jobTimer,currentJob={}
let init,state,active='wing/_WINGS_V/upper',fixed=new Set(),past=[],future=[]
const rows=s=>init.rows.filter(r=>Object.entries(r.requires).every(([p,v])=>s.selected[p]===v))
const current=(s,r)=>r.options.find(o=>o.optionId===s.selected[r.path])
const cam=camera()
let frame
function refresh(){
  if(!frame)frame=requestAnimationFrame(()=>{frame=null;scene.draw()})
}
const scene=new Scene($('model'),cam,refresh,focusPart)
const pose=button('停泊',()=>{
  const doc=clone(state.doc)
  doc.design.pose=doc.design.pose==='flight'?'parked':'flight'
  apply('check',{doc})
})
document.querySelector('.camTools').append(pose,button('中性光',e=>{
  cam.neutral=!cam.neutral;e.target.classList.toggle('on',cam.neutral);refresh()
}),button('适应窗口',()=>scene.transition(scene.framing())),button('复位',()=>{
  scene.emitter=null
  scene.transition({...defaultView(),...(nativeReady()?scene.framing():{})})
  if(jets.length)$('jetCheck').textContent=(nativeReady()?'飞行 ':'草图 ')+jets.length+' 喷 · 逐个查看'
}))
for(const [name,[yaw,pitch]] of Object.entries(views)){
  $('views').append(button(name,()=>scene.transition({yaw,pitch})))
}
const meshCache=new Map()
let displaying=0,firstModel=true,shownDesign='',framedParts='',framedZoom=0
const nativeReady=()=>init.source.modelReady
function defaultView(){
  const c=camera()
  if(nativeReady()){c.target=[0,1.25,0];c.zoom=.82}
  return c
}
function packet(s,purpose=''){
  if(!nativeReady())return Promise.resolve(s)
  if(s.invalid?.length)throw Error('请先处理失效部件或构建差异')
  // The catalogue adds auto:false to explicit selections. Keep the complete
  // binding, pose and build while normalizing object field order across views.
  const key=JSON.stringify(s.doc.design,(name,value)=>{
    if(name==='auto'&&value===false)return undefined
    if(value&&typeof value==='object'&&!Array.isArray(value))
      return Object.fromEntries(Object.keys(value).sort().map(k=>[k,value[k]]))
    return value
  })
  let pending=meshCache.get(key)
  if(pending)meshCache.delete(key)
  else pending=api('mesh',{doc:s.doc},purpose).catch(e=>{
    if(meshCache.get(key)===pending)meshCache.delete(key)
    throw e
  })
  meshCache.set(key,pending)
  if(meshCache.size>4)meshCache.delete(meshCache.keys().next().value)
  return pending.then(mesh=>({...s,mesh}))
}
let jets=[]
async function preview(s){
  const key=JSON.stringify(s.doc.design)
  if(key===shownDesign&&!firstModel&&!s.invalid.length){updateConditionCount();return}
  const serial=++displaying
  shownDesign=key
  pose.textContent=s.doc.design.pose==='flight'?'切到停泊':'切到飞行'
  $('readout').textContent=''
  $('jetCheck').hidden=true
  jets=[]
  try{
    const data=await packet(s)
    if(serial!==displaying)return
    scene.display(data)
    const parts=s.doc.design.previewParts.join('/')
    if(nativeReady()&&scene.faces.length&&(firstModel||parts!==framedParts)){
      const fit=scene.framing()
      // The bare hull fills the view. Newly added wings can land entirely
      // outside that crop. Keep the orbit, and leave paint/pose edits alone.
      if(firstModel)scene.snap({...defaultView(),...fit,zoom:fit.zoom*1.2})
      else if(fit.zoom<framedZoom*.92&&cam.zoom>fit.zoom*1.18)
        scene.transition({...fit,zoom:fit.zoom*1.1})
      framedParts=parts
      framedZoom=fit.zoom
    }else if(firstModel&&scene.faces.length)scene.snap(defaultView())
    firstModel=false
    jets=flightIds(data)
    updateConditionCount()
    $('readout').textContent=s.doc.design.previewParts.length?'':'从右侧选择驾驶舱，开始拼装'
    $('jetCheck').hidden=!jets.length
    $('jetCheck').disabled=nativeReady()&&s.doc.design.pose!=='flight'
    $('jetCheck').textContent=(nativeReady()?'飞行 ':'草图 ')+jets.length+' 喷 · '+
      ($('jetCheck').disabled?'切到飞行后可定位':'逐个查看')
  }catch(e){
    if(serial!==displaying)return
    shownDesign=''
    scene.display({mesh:{batches:[],centers:[],flightEmitters:[]}},[])
    $('readout').textContent=e.message
  }
}
$('jetCheck').onclick=()=>{
  if(!jets.length)return
  scene.transition({...defaultView(),...(nativeReady()?scene.framing():{}),yaw:Math.PI,pitch:0})
  const i=(jets.indexOf(scene.emitter)+1)%jets.length
  scene.emitter=jets[i]
  $('jetCheck').textContent=(nativeReady()?'飞行喷口 ':'草图喷口 ')+(i+1)+' / '+jets.length+' · 下一个'
  refresh()
}
const unfinished=job=>['running','paused','blocked'].includes(job?.status)
const steps=['驾驶舱与眼型','主翼与上翼','下翼与起落架','侧裙与机鼻','背脊与顶部小翼','涂装与材质','总览与保存目标']
let step=1
document.addEventListener('click',e=>{
  if(!e.target.closest('#tools')||e.target.closest('.toolMenu button'))$('tools').open=false
})
$('finalName').onchange=()=>{
  $('projectName').value=$('finalName').value
  $('projectName').onchange()
}
function dirty(){return savedDoc!==JSON.stringify(state.doc)}
function editorStatus(){
  $('finalName').value=$('projectName').value=state.doc.name
  $('projectName').style.width=Math.max(110,Math.min(370,20+[...state.doc.name].reduce((n,c)=>n+(c.charCodeAt(0)>255?20:10),0)))+'px'
  $('draftState').textContent=blueprintId?(dirty()?'未保存':'已保存'):'草稿'
  $('copy').hidden=!blueprintId
  $('projectSave').textContent=blueprintId?'保存修改':'保存蓝图'
}
$('rename').onclick=()=>{$('projectName').focus();$('projectName').select()}
$('projectName').onchange=()=>{
  const name=$('projectName').value.trim()
  if(name)state.doc.name=name
  editorStatus()
}
let draftTurn=0
async function freshDraft(doc=init.skeleton,id=null){
  const serial=++draftTurn
  const next=await api('check',{doc})
  if(serial!==draftTurn)return
  past=[];future=[];fixed.clear();paintDraft.clear()
  blueprintId=id
  savedDoc=id?JSON.stringify(next.doc):null
  $('preset').value=''
  firstModel=true
  state=next
  step=1
  active=null
  $('toast').hidden=true
  switchPage('editor','work')
  render()
}
$('newDraft').onclick=()=>freshDraft()
$('guideOpen').onclick=()=>$('guideDialog').showModal()
$('riskJump').onclick=()=>{
  if(step!==7)switchStep(7)
  $('right').firstElementChild.scrollTop=0
}
$('relaxQuick').onclick=$('relax').onclick=async()=>{
  if(!state?.guidance?.canRelax)return
  const previous=state
  $('relaxQuick').disabled=$('relax').disabled=true
  try{
    await apply('relax')
    if(past.at(-1)===previous)tell('已放宽寻船条件，飞船外观保持不变',true)
  }finally{
    $('relaxQuick').disabled=$('relax').disabled=false
  }
}
$('excludeOrange').onclick=async()=>{
  if(!state?.guidance.paint?.canExcludeOrange)return
  const previous=state
  $('excludeOrange').disabled=true
  try{
    await apply('excludeOrange')
    if(past.at(-1)===previous)tell('已排除固定橙，预览造型保持不变',true)
  }finally{
    $('excludeOrange').disabled=false
  }
}
$('allSlots').onchange=()=>render()
function ruleKey(r,o){
  return o.lockKey||(r.kind==='part'?'part:':'')+r.path+'='+o.optionId
}
const paintModes=['选某个','选某类','多选几个']
// Preserve old documents until the player explicitly edits the rules.
const retiredRule=item=>/^jets\.[0-9]+$/.test(item.id||item)
const visibleRules=items=>items.filter(item=>!retiredRule(item))
const legacyJets=f=>Object.keys(labels).some(k=>f[k].some(retiredRule))
const prefers=f=>!!(visibleRules(f.prefer).length||f.paint?.some(g=>g.mode==='prefer'))
function fillStop(field,s,filter){
  const hasPreference=prefers(filter)
  const rainbow=field.querySelector('[value=rainbow]')
  rainbow.disabled=!hasPreference
  rainbow.textContent=hasPreference?'出炫彩毕业船即停':'出炫彩即停（需先设偏好）'
  field.value=!hasPreference&&s.stopRule==='rainbow'?'gold':s.stopRule||(s.stopOnMatch?'any':'none')
}
const paintDraft=new Map()
const emptyOption=o=>o.empty===true||(!o.linked&&o.optionId.includes('_NULL'))
const paintOrder=['SENTINELPROC.OVERLAY','Paint.Primary','Paint.Alternative1','SENTINELPROC.FIXED','SENTINELPROC.BASE']
// Preview and search can target different layers, especially after an exclusion.
let preparingPaint=null
function paintAvailability(path){
  const [overlay,main,secondary]=paintOrder
  if(path!==main&&path!==secondary)return {}
  const allowed=state.guidance?.paint?.allowedOverlays
  if(!allowed?.length||!init.rows.find(r=>r.path===overlay)?.options.some(o=>o.effect))return {}
  const draft=paintDraft.get(overlay)
  const rule=state.doc.filter.paint?.find(g=>g.path===overlay)
  const picked=draft?.values||[state.selected[overlay]].filter(Boolean)
  const mode=draft?.mode||rule?.mode||'any'
  const layers=allowed.length===4&&mode==='any'&&picked.length?picked:allowed
  const options=init.rows.find(r=>r.path===overlay).options
  const states=layers.map(id=>options.find(o=>o.optionId===id)?.paintVisibility?.[path])
  if(states.includes('显示')||states.includes(undefined))return {}
  if(states.every(s=>s==='隐藏')){
    const noPaint=layers.every(id=>options.find(o=>o.optionId===id)?.paintVisibility?.[main]==='隐藏')
    return {muted:true,tip:noPaint?'固定哨兵橙不显示主副漆':'当前样式不显示副漆'}
  }
  if(states.includes('局部'))return {tip:'仅影响局部细节'}
  return {}
}
function switchStep(n){
  step=n
  active=null
  $('right').firstElementChild.scrollTop=0
  render()
}
function render(){
  editorStatus()
  $('undo').disabled=!past.length
  $('redo').disabled=!future.length
  const raw=$('allSlots').checked
  const slots=rows(state).filter(r=>r.stage===step&&(raw||!r.fixed))
  if(step===5)slots.sort((a,b)=>Number(b.id==='_ENGINE_')-Number(a.id==='_ENGINE_'))
  if(step===6){
    const order=r=>paintOrder.includes(r.path)?paintOrder.indexOf(r.path):paintOrder.length
    slots.sort((a,b)=>order(a)-order(b))
  }
  const r=slots.find(row=>row.path===active)||slots[0]
  active=r?.path
  if(active!==preparingPaint||!paintAvailability(active).muted)preparingPaint=null
  const tree=$('tree'),rail=$('steps')
  const wasVisible=new Set([...tree.children].map(n=>n.dataset.slot))
  tree.replaceChildren()
  tree.hidden=step===7
  rail.replaceChildren()
  $('count').textContent=state.doc.design.previewParts.length+' 个部件'
  $('stepCount').textContent='0'+step+'　/　07'
  $('stepTitle').textContent=steps[step-1]
  steps.forEach((name,i)=>{
    const n=i+1
    const b=button('',()=>switchStep(n),'step'+(n===step?' on':n<step?' done':''))
    b.dataset.step=n
    if(n===step)b.setAttribute('aria-current','step')
    b.append(el('b','0'+n),el('span',name))
    rail.append(b)
  })
  for(const row of slots){
    const key=row.path,option=current(state,row)
    const b=button('',()=>focusPart(key),key===active?'on':'')
    const label=el('span',(fixed.has(key)?'◆ ':'')+row.name)
    b.dataset.fixed=!!row.fixed
    b.dataset.required=!!row.required
    b.dataset.slot=key
    if(!wasVisible.has(key))b.classList.add('unfold')
    if(row.required)label.append(el('em','必选'))
    const {muted,tip}=paintAvailability(key)
    const fallback=key===paintOrder[0]&&row.options[0].effect?'默认 · 固定哨兵橙':'默认'
    const name=option?.name||(row.kind==='colour'?fallback:'未装')
    if(key===paintOrder[0])b.classList.add('overlaySlot')
    if(muted)b.classList.add('dormant')
    if(tip&&!muted)label.append(el('em',tip))
    b.append(label,el('small',muted?tip:name))
    b.title=tip?tip+' · 已选 '+name:key+' · '+(option?.optionId||'未装')
    tree.append(b)
  }
  if(step===5&&nativeReady()&&!slots.some(row=>row.id==='_ENGINE_')){
    const link=button('',()=>focusPart('_SKIRT_'),'branchLink')
    link.append(el('span','背脊　↗'),el('small','先在第 4 步选轻装侧裙'))
    tree.append(link)
  }
  const pane=$('options'),last=step===7
  pane.hidden=last
  $('filterPanel').hidden=!last
  const s=state.doc.search
  $('defaultMode').value=s.mode
  $('defaultSize').value=s.batchSize
  fillStop($('defaultFirst'),s,state.doc.filter)
  $('prevStep').disabled=step===1
  $('finalSave').hidden=!last
  $('nextStep').textContent=last?'保存并去抽卡 →':'下一步 →'
  if(r)renderOptions(r,pane)
  else pane.replaceChildren(el('p','当前结构没有这类部件。可返回第 2 步，选择上下分体翼，或直接继续。'))
  renderRules()
  renderGuidance()
  preview(state)
}
$('prevStep').onclick=()=>switchStep(step-1)
$('nextStep').onclick=async()=>{
  if(step<7)return switchStep(step+1)
  if(await saveBlueprint(false))await showDesign(state.doc)
}
$('finalSave').onclick=()=>saveBlueprint(false)
$('conditionCount').onclick=()=>step===7?$('editRules').click():switchStep(7)
for(const key of ['defaultMode','defaultSize','defaultFirst'])$(key).onchange=async()=>{
  const doc=clone(state.doc),stopRule=$('defaultFirst').value
  Object.assign(doc.search,{mode:$('defaultMode').value,batchSize:$('defaultSize').valueAsNumber,stopRule,stopOnMatch:stopRule==='any'})
  try{await apply('check',{doc})}catch(e){render();tell(e.message)}
}
function renderOptions(r,pane){
  const path=r.path,raw=$('allSlots').checked
  const head=el('div',null,'optionTitle')
  head.append(el('h4',r.name))
  if(!r.fixed){
    const pin=el('label'),cb=el('input')
    cb.type='checkbox'
    cb.checked=fixed.has(path)
    cb.onchange=()=>{cb.checked?fixed.add(path):fixed.delete(path);render()}
    pin.append(cb,' 随机时固定')
    head.append(pin)
  }
  pane.replaceChildren(head)
  if(raw)pane.append(el('small',path,'tech'))
  if(r.kind==='colour')return renderPaint(r,pane)
  const grid=el('div',null,'optionGrid')
  pane.append(grid)
  const empty=r.options.find(emptyOption)
  if(!r.required&&!r.fixed&&!empty){
    const clear=button('留空（卸下附加件）',()=>apply('attitude',{path,value:null,mode:'any'}),'clearChoice')
    clear.disabled=!current(state,r)
    grid.append(clear)
  }
  for(const o of empty?[empty,...r.options.filter(x=>!emptyOption(x))]:r.options){
    const value=o.optionId,selected=o===current(state,r)
    const card=el('div',null,'partCard'+(selected?' selected':'')+(o===empty?' vacant':''))
    const choice=state.attitudes?.[path]
    const mode=choice?.value===value?choice.mode:'any'
    const equip=next=>apply('attitude',{path,value,mode:next})
    const b=button(o===empty?'留空（不装此部位）':o.name,()=>selected?undefined:equip(mode),'choice'+(selected?' on':'')+(o===empty?' emptyChoice':''))
    if(o===empty)b.append(el('small',o.name))
    b.setAttribute('aria-pressed',String(selected))
    if(raw)b.append(el('small',value))
    b.title=value
    const actions=el('div',null,'quick')
    for(const [key,label] of [['must',o===empty?'必须留空':'必须有'],['prefer',o===empty?'最好留空':'最好有'],['any','无所谓']]){
      const checked=selected&&key===mode
      const a=button(label,()=>equip(key),checked?'on':'')
      a.dataset.kind=key
      a.setAttribute('aria-pressed',String(checked))
      actions.append(a)
    }
    card.append(b,actions)
    grid.append(card)
  }
}
function families(r){
  const groups=new Map()
  for(const o of r.options){
    if(!o.family)continue
    if(!groups.has(o.family))groups.set(o.family,[])
    groups.get(o.family).push(o)
  }
  return groups
}
function getPaintLabel(keys){
  const r=init.rows.find(row=>row.kind==='colour'&&row.options.some(o=>keys.includes(ruleKey(row,o))))
  if(!r)return '旧版材质（需重新选择）'
  const options=r.options.filter(o=>keys.includes(ruleKey(r,o)))
  const group=[...families(r)].find(([,items])=>items.length===keys.length&&items.every(o=>options.includes(o)))
  return r.name+' · '+(group&&keys.length>1?group[0]:options.map(o=>o.name).join(' 或 '))
}
function paintLegend(r){
  if(!nativeReady())return '离线示意，未接入本机色板。'
  const path=r.path,overlay=init.rows.find(row=>row.path==='SENTINELPROC.OVERLAY')
  if(path==='Paint.Alternative1'&&state.inactive?.includes(path))
    return '当前覆盖层不显示副漆。可以先选颜色，切到覆盖层 4 就能看到。'
  if(overlay&&(r===overlay||path==='Paint.Primary')){
    const eligible=state.guidance?.paint?.allowedOverlays
    if(eligible?.length&&!eligible.includes(state.selected[overlay.path]||overlay.options[0].optionId))
      return '左侧保留原来的预览。当前预览的覆盖层已被寻船条件排除。'
    const selected=state.selected[overlay.path]
    // The renderer uses the first material option when no layer is specified.
    const layer=selected?current(state,overlay):overlay.options[0]
    if(layer?.effect){
      const primary=init.rows.find(row=>row.path==='Paint.Primary')
      const swatch=primary&&current(state,primary)
      const unpainted=layer.optionId==='4'&&!state.selected['Paint.Alternative1']
      if(selected&&r===overlay&&swatch)
        return '主漆仍是「'+swatch.name+'」。'+(unpainted?'未选副漆，预览沿用贴图底色。':'切换覆盖层会保留色号。')
      const tip=unpainted?'未选副漆，预览沿用贴图底色。':
        layer.optionId==='1'||layer.optionId==='3'?'想突出主漆，试试覆盖层 2。':''
      return (selected?'当前':'默认')+'预览用覆盖层 '+layer.optionId+'，'+layer.effect+'。'+tip
    }
  }
  return r.options[0]?.hex?'按原生色板分类，光照、材质会影响实景颜色。':'按原生材质层筛选。'
}
function renderPaint(r,pane){
  const path=r.path,groups=families(r)
  const rule=state.doc.filter.paint?.find(item=>item.path===path)
  const group=rule&&[...groups.values()].some(arr=>arr.length===rule.keys.length&&arr.every(o=>rule.keys.includes(ruleKey(r,o))))
  const values=rule?r.options.filter(o=>rule.keys.includes(ruleKey(r,o))).map(o=>o.optionId):[state.selected[path]].filter(Boolean)
  const model=paintDraft.get(path)||{values,mode:rule?.mode||'any',type:group?1:values.length>1?2:0}
  const {muted,tip}=paintAvailability(path)
  const controls=el('fieldset',null,'paintControls')
  controls.setAttribute('aria-label',r.name)
  controls.disabled=!!muted&&preparingPaint!==path
  if(muted){
    const note=el('div',null,'paintDormant')
    note.append(el('span',tip+(controls.disabled?'':'，已选颜色会保留。')))
    if(controls.disabled){
      const prepare=button('提前选色',()=>{
        preparingPaint=path
        renderOptions(r,pane)
        pane.querySelector('.paintTabs .on').focus()
      })
      prepare.id='preparePaint'
      prepare.title='先选颜色和筛选条件，切换到支持它的覆盖层后显色。'
      note.append(prepare)
    }
    pane.append(note)
  }
  pane.append(controls)
  const tabs=el('div',null,'paintTabs')
  paintModes.forEach((name,i)=>{
    const b=button(name,()=>{
      paintDraft.set(path,{...model,type:i})
      renderOptions(r,pane)
    },model.type===i?'on':'')
    b.disabled=i===1&&(!nativeReady()||groups.size<2)
    tabs.append(b)
  })
  controls.append(tabs)
  const overlays=r.options.some(o=>o.effect)
  const legend=el('small',paintLegend(r),'legend')
  if(!muted&&!overlays)controls.append(legend)
  const commit=(next,preview=false)=>apply('paint',{path,values:next.values,mode:next.mode,preview},next)
  const attitudes=el('div',null,'paintModes')
  for(const [mode,label] of [['must','一定'],['prefer','最好'],['any','无所谓'],['exclude','排除']]){
    const b=button(label,()=>commit({...model,mode}),mode===model.mode?'on':'')
    b.dataset.mode=mode
    b.disabled=!model.values.length&&mode!=='any'
    attitudes.append(b)
  }
  controls.append(attitudes,el('small','已选 '+model.values.length+' 项　·　'+(model.mode==='any'?'仅预览，不限涂装':model.mode==='exclude'?'命中任意一项即排除':'任选其一即可'),'legend'))
  const grid=el('div',null,'paintGrid'+(model.type===1?' groups':'')+(overlays?' overlays':''))
  const items=model.type===1?[...groups.entries()]:r.options.map(o=>[o.name,[o]])
  for(const [label,options] of items){
    const ids=options.map(o=>o.optionId)
    const on=ids.every(id=>model.values.includes(id))&&(model.type===2||ids.length===model.values.length)
    const b=button('',()=>{
      const values=model.type!==2?ids:on?model.values.filter(id=>!ids.includes(id)):[...model.values,...ids]
      commit({...model,values,mode:values.length?model.mode:'any'},true)
    },'choice'+(on?' on':''))
    b.title=options.map(o=>o.name+' '+(o.hex||o.optionId)).join('、')
    b.setAttribute('aria-pressed',String(on))
    const strip=el('span',null,'strip')
    for(const o of options.filter(o=>o.hex)){
      const swatch=el('i')
      swatch.style.background=o.hex
      strip.append(swatch)
    }
    if(strip.childElementCount)b.append(strip)
    b.append(el('span',label+(model.type===1?' · '+ids.length:'')))
    for(const o of options)if(o.effect)
      b.append(el('small',(model.type===1?o.name+' · ':'')+o.effect))
    grid.append(b)
  }
  if(overlays)tabs.after(grid,legend)
  else controls.append(grid)
  const restore=button('恢复默认并取消此通道条件',()=>
    apply('paint',{path,mode:'any',values:[],preview:true}),'clearChoice')
  if(!r.required&&!r.fixed)controls.append(restore)
}
function renderRules(){
  updateConditionCount()
  const rules=$('rules')
  rules.replaceChildren()
  for(const [k,title] of Object.entries({must:'必须',absentGroups:'为空',exclude:'排除',prefer:'偏好'})){
    for(const item of visibleRules(state.doc.filter[k])){
      const name=item.id||item
      const line=el('div',null,'rule')
      line.append(el('b',title),el('span',featureName(name)+(item.weight?' ×'+item.weight:'')))
      rules.append(line)
    }
  }
  paintLines(state.doc.filter,rules)
  if(state.doc.filter.matchMode==='exact')rules.prepend(el('small','已按完整路径锁定'))
  if(!rules.childElementCount)rules.append(el('small','未限定外形'))
  const details=[...state.invalid.map(k=>'失效 · '+k),...state.errors]
  const warnings=$('allSlots').checked?details:state.errors
    .filter(t=>!/[A-Za-z_]/.test(t)&&!state.guidance?.conflicts.includes(t))
  if(!$('allSlots').checked&&state.invalid.length)warnings.unshift('有部件已失效，请核对游戏版本或重新选择。')
  $('riskMessages').title=details.join(' / ')
  $('warnings').hidden=!warnings.length
  $('warnings').textContent=warnings.join(' / ')
}
function renderGuidance(){
  const guide=state.guidance
  $('paintTip').hidden=step!==6
  $('riskReview').hidden=$('riskJump').hidden=!guide
  if(!guide)return
  const {level,estimate,factors,conflicts,hardCount,canRelax}=guide
  const {orangeHint,canExcludeOrange}=guide.paint||{}
  const showOrange=!!orangeHint&&(step===6||step===7)
  $('orangeAdvice').hidden=!showOrange
  $('excludeOrange').hidden=!showOrange||!canExcludeOrange
  put($('orangeHint'),showOrange?orangeHint:'')
  const warnings=guide.warnings.filter(t=>!showOrange||t!==orangeHint)
  const summary=$('riskSummary'),review=$('riskReview')
  summary.dataset.level=review.dataset.level=level
  put($('riskJump').querySelector('b'),level)
  $('riskJump').title=[estimate,...conflicts,orangeHint,...warnings,...factors].filter(Boolean).join('\n')
  put($('riskLevel'),level)
  put($('riskCount'),'硬条件 '+hardCount+' 项')
  put($('riskEstimate'),estimate)
  const basis=nativeReady()?'按部件分支和色板估算。':'仅按内置选项估算，接入本机游戏后更完整。'
  put($('riskNotes'),basis+(guide.notes||[]).join('')+'实际用时还看电脑速度和运气。')
  $('riskMessages').replaceChildren(
    ...conflicts.map(t=>el('p',t,'riskConflict')),
    ...warnings.map(t=>el('p',t,'riskWarning')))
  $('factorTitle').hidden=!factors.length
  $('riskFactors').replaceChildren(...factors.map(t=>el('li',t)))
  $('relax').hidden=!canRelax
  $('relaxQuick').hidden=step===7||!canRelax
  const hint=conflicts[0]||(!showOrange&&warnings[0])||''
  $('riskNotice').hidden=step===7||!hint
  $('riskNotice').className=conflicts.length?'riskConflict':'riskWarning'
  put($('riskNotice'),hint)
}
function paintLines(f,pane,editing=false){
  ;(f.paint||[]).forEach(({keys,mode},index)=>{
    const line=el('div',null,'rule')
    line.append(el('b',labels[mode]),el('span',getPaintLabel(keys)))
    if(editing)line.append(button('移除',()=>{f.paint.splice(index,1);drawRules()}))
    pane.append(line)
  })
}
const hardCount=f=>['must','absentGroups','exclude'].reduce((sum,k)=>sum+visibleRules(f[k]).length,0)+
  (f.paint||[]).filter(p=>p.mode!=='prefer').length
async function lockedDesign(doc){
  const checked=await api('shape',{doc})
  if(checked.errors.length)throw Error(checked.errors.join(' / '))
  return checked.doc
}
$('lockShape').onclick=async()=>{
  const original=state
  const doc=await lockedDesign(original.doc)
  if(state!==original)return
  await apply('check',{doc})
  switchStep(7)
  tell('已按造型生成条件',true)
}
function updateConditionCount(){
  const f=state.doc.filter
  const n=hardCount(f)+visibleRules(f.prefer).length+(f.paint||[]).filter(p=>p.mode==='prefer').length
  $('shapeAdvice').hidden=hardCount(f)>0
  $('legacyJets').hidden=!legacyJets(f)
  const box=$('conditionCount')
  box.title='查看寻船条件'
  box.textContent=(step===7?'调整条件':'寻船条件')+'　'+n+' 项　›'
}
function focusPart(path){
  const visible=rows(state).filter(r=>$('allSlots').checked||!r.fixed)
  const slot=visible.find(r=>r.path===path)||visible.filter(r=>path?.startsWith(r.path+'/')).at(-1)||
    visible.find(r=>r.kind==='colour')
  if(!slot)return
  step=slot.stage
  active=slot.path
  render()
  $('tree').querySelector('.on')?.scrollIntoView({block:'nearest'})
  $('right').firstElementChild.scrollTop=0
  $('options').querySelector('.selected')?.scrollIntoView({block:'nearest'})
}
async function apply(action,args={},paintModel){
  const previous=state
  const assemble=['choose','random','fill','attitude'].includes(action)
  const next=await api(action,{doc:state?.doc,...args,...(assemble?{assembly:true}:{})})
  if(state!==previous)return
  if(state){
    past.push(state)
    if(past.length>80)past.shift()
    future=[]
  }
  const resetStop=!prefers(next.doc.filter)&&next.doc.search.stopRule==='rainbow'
  if(resetStop)next.doc.search.stopRule='gold'
  if(action!=='paint')paintDraft.clear()
  else if(paintModel)paintDraft.set(args.path,paintModel)
  else paintDraft.delete(args.path)
  state=next
  render()
  if(resetStop)tell('没有偏好时只出标准金卡，现已改成金卡即停',true)
  else if(previous&&assemble)tell(next.removed.length?'已卸下 '+next.removed.length+' 个不兼容选项':'装配已更新',true)
  else if(previous)$('toast').hidden=true
}
function move(from,to){
  $('toast').hidden=true
  if(from.length){to.push(state);state=from.pop();paintDraft.clear();render()}
}
$('undo').onclick=()=>move(past,future)
$('redo').onclick=()=>move(future,past)
$('fill').onclick=()=>apply('fill')
$('random').onclick=()=>apply('random',{fixed:[...fixed]})
let updateSetupVisibility=()=>{}
function firstUse(initial){
  if(!initial)return
  const github=$('openGithub'),about=$('aboutGithub')
  github.hidden=$('freeNotice').hidden=$('qqGroup').hidden=false
  $('qqGroup').onclick=async()=>{
    const number=$('qqGroup').querySelector('span').textContent
    try{
      await navigator.clipboard.writeText(number)
      tell('已复制群号 '+number)
    }catch{tell('复制失败，请手动输入群号 '+number)}
  }
  github.title=initial.repository+' · v'+initial.version+' · 使用系统浏览器打开'
  $('aboutVersion').textContent='Interceptor Finder   /   v'+initial.version
  about.textContent=initial.repository
  $('freeNotice').onclick=()=>{
    $('developerTerms').open=false
    $('aboutDialog').showModal()
    $('aboutDialog').scrollTop=0
  }
  github.onclick=about.onclick=async()=>{
    github.disabled=about.disabled=true
    try{
      const result=await api('openGithub')
      if(!result.opened)tell('无法打开系统浏览器，请检查默认浏览器设置。')
    }catch{tell('打开 GitHub 失败，请稍后重试。')}
    finally{github.disabled=about.disabled=false}
  }
  if(!initial.available||initial.ready)return
  const panel=$('setupPanel'),choose=$('setupChoose'),install=$('setupInstall')
  const dialog=$('setupDialog'),help=$('setupHelp'),offline=$('setupImport')
  const component=$('setupComponent'),feedback=$('setupFeedback'),manual=$('setupManualCopy')
  let checking=false,last=initial,timerId
  updateSetupVisibility=()=>{
    const computing=['searchPage','scPage','bioSearch','bioLocator'].some(id=>!$(id).hidden)
    panel.hidden=!!last.game&&!last.busy&&!computing
  }
  async function copy(text,message){
    try{
      await navigator.clipboard.writeText(text)
      manual.hidden=true
      put(feedback,message)
    }catch{
      manual.value=text
      manual.hidden=false
      manual.focus()
      manual.select()
      put(feedback,'已选中内容，请按 Ctrl + C 复制。')
    }
  }
  function guide(){
    const missing=last.missing||[],components=last.components||[]
    const canImport=!last.engine&&!checking
    put($('setupDialogTitle'),last.failed?'寻船引擎配置未完成':'离线安装说明')
    put($('setupProblem'),last.message)
    $('setupProblem').hidden=!last.failed
    $('setupInstructions').hidden=$('setupDialogImport').hidden=!canImport
    $('setupDownloads').hidden=!components.length
    component.replaceChildren(...components.map(c=>new Option(c.name+' · '+c.filename,c.filename)))
    if(missing.length)component.value=missing[0]
    const names=missing.map(file=>components.find(c=>c.filename===file)?.name||file)
    put($('setupMissing'),'还缺 '+names.length+' 个组件 · '+names.join('、'))
    $('setupMissing').hidden=!canImport||!names.length
    $('setupDetails').hidden=!last.failed
    $('setupDetails').open=false
    const report=['拦截机寻找器 v'+initial.version,last.message]
    const diagnostics=last.diagnostics||[]
    if(diagnostics.some(line=>line.includes('默认网络')||line.includes('直连'))){
      report.push(diagnostics.some(line=>line.includes('直连'))?'已尝试直连':'未触发直连回退')
    }
    put($('setupReport'),report.concat(diagnostics).join('\n'))
    $('setupRetry').hidden=!last.failed&&!missing.length
    put($('setupRetry'),last.failed?'重试':'联网补齐')
    manual.hidden=true
    put(feedback,'')
    dialog.showModal()
    dialog.scrollTop=0
  }
  help.onclick=guide
  $('setupClose').onclick=()=>dialog.close()
  $('setupCopyLink').onclick=()=>{
    const selected=last.components[component.selectedIndex]
    if(selected)copy(selected.url,'已复制下载链接，请粘贴到浏览器中打开。')
  }
  $('setupCopyFile').onclick=()=>copy(component.value,'已复制文件名，可粘贴到浏览器的查找框。')
  $('setupCopyError').onclick=()=>copy($('setupReport').textContent,'已复制报错信息。')
  function pending(busy){
    choose.disabled=install.disabled=offline.disabled=help.disabled=busy
    panel.setAttribute('aria-busy',String(busy))
  }
  function show(next){
    last=next
    updateSetupVisibility()
    const activated=next.revision>initial.revision
    const busy=next.busy||activated
    pending(busy)
    panel.classList.toggle('failed',next.failed)
    const title=activated?'配置完成':busy?'正在配置寻船引擎':
      next.failed?'配置未完成':!next.engine?'配置独立寻船引擎':
      !next.game?'请选择游戏文件夹':'检查游戏版本'
    const hint=!next.engine?'仅搜索和定位需要引擎，可联网配置或导入独立引擎 ZIP。':
      !next.game?'请选择包含 Binaries 和 GAMEDATA 的游戏安装目录。':
      '当前游戏版本可能不兼容，请到 GitHub 查看更新。'
    const downloading=next.busy&&next.message?.startsWith('正在从 GitHub')
    put($('setupTitle'),downloading?next.message:title)
    const message=downloading?'下载慢？可从 Q 群 1136223291 取引擎 ZIP，放在 EXE 旁重启。':
      activated?'正在打开真实寻船功能…':next.message||hint
    put($('setupMessage'),message)
    $('setupMessage').title=message
    offline.hidden=busy||next.engine||checking
    help.hidden=busy||(next.engine&&!next.failed)
    put(help,next.failed?'查看报错详情':next.missing?.length?'查看缺少的组件':'离线安装说明')
    const percent=Math.max(0,Math.min(100,Math.round(next.progress||0)))
    $('setupMeter').hidden=!busy
    $('setupProgress').value=percent
    put($('setupPercent'),percent+'%')
    install.hidden=next.engine&&!busy&&!next.failed
    put(install,next.failed?'重试':busy?'配置中…':next.missing?.length?'联网补齐':'一键配置寻船引擎')
    choose.classList.toggle('primary',install.hidden)
    if(activated){
      // Only a newly activated reader refreshes this page. Subsequent loads
      // see the new revision in init and do not start a reload loop.
      setTimeout(()=>location.reload(),450)
    }else if(next.busy){
      timerId=setTimeout(()=>request('setupStatus'),300)
    }else if(next.failed&&!panel.hidden){
      guide()
    }
  }
  async function request(action){
    if(dialog.open)dialog.close()
    clearTimeout(timerId)
    pending(true)
    if(action==='setupChoose')put($('setupMessage'),'请在弹出的窗口中选择游戏安装目录。')
    if(action==='setupInstall')put($('setupMessage'),'正在准备环境…')
    if(action==='setupImport')put($('setupMessage'),'请选择 NMS-Engine-CLI-win64.zip，无需解压。')
    try{
      const response=await api(action)
      checking=false
      show(response)
    }catch{
      // A lost response does not imply a failed download. Reconnect to the
      // same job before offering another install.
      checking=true
      show({...last,engine:false,busy:false,failed:true,message:'暂时联系不上本机服务，请点击重试。'})
    }
  }
  choose.onclick=()=>request('setupChoose')
  offline.onclick=$('setupDialogImport').onclick=()=>request('setupImport')
  install.onclick=$('setupRetry').onclick=()=>request(checking?'setupStatus':'setupInstall')
  show(initial)
}
async function start(){
  init=await api('init')
  firstUse(init.setup)
  init.source=await api('capabilities')
  const load=$('engineLoad')
  load.value=init.source.load||'balanced'
  load.disabled=init.source.status!=='ready'
  load.onchange=async()=>{
    load.disabled=true
    pendingLoad=activeCount()?load.value:''
    if(currentJob.status==='running')paintJob()
    try{
      const res=await api('setLoad',{load:load.value})
      init.source.load=res.load
      if(activeCount()&&!$('searchPage').hidden)pollJob()
      else tell('计算负载已设置，将用于下次搜索或定位。')
    }catch(e){
      pendingLoad=''
      load.value=init.source.load||'balanced'
      if(currentJob.status==='running')paintJob()
      tell(e.message)
    }
    finally{load.disabled=false}
  }
  setupCards()
  supercharge.setup()
  living.setup()
  if(init.source.status==='ready'){
    const baseline=await api('reveals',{since:0,wait:false})
    observeHits(baseline.seq)
  }
  const status=document.querySelector('.badge')
  status.classList.toggle('ready',init.source.status==='ready')
  status.title=init.source.reason||init.source.name
  status.textContent='●　'+({offline:'离线模式',resources:'仅原生资源',incompatible:'构建不符',
    unverified:'来源待核验',ready:'可查询星系'})[init.source.status]
  status.onclick=()=>tell([init.source.reason,init.source.name,init.source.build,init.source.environment,init.source.domain,init.source.modelReady?'原生模型可用':'原生模型未就绪'].filter(Boolean).join(' · '))
  if(nativeReady()){
    Object.assign(cam,defaultView())
    $('modelSource').textContent='原生模型 · 本机只读　/　光照、混色和副色为近似预览'
    $('compareSource').textContent='原生模型 · 同步视角与姿态，按材质和色板比较。覆盖层 2 的实景副色暂未还原。'
    $('jetCheck').title='背面逐个查看飞行姿态可见的独立喷口'
  }
  $('locate').hidden=init.source.status!=='ready'
  const list=init.presets
  const preset=$('preset')
  preset.add(new Option('预设模板',''))
  list.forEach((doc,i)=>preset.add(new Option(doc.name,i)))
  preset.onchange=async()=>{
    if(preset.value==='')return
    $('tools').open=false
    fixed.clear();firstModel=true
    const doc=clone(list[preset.value])
    if(blueprintId)doc.name=state.doc.name
    preset.value=''
    step=1
    await apply('check',{doc})
    tell('已套用预设',true)
  }
  step=Math.min(7,...init.rows.filter(r=>!r.fixed).map(r=>r.stage))
  await apply('check',{doc:list[0]})
  if(nativeReady())packet({doc:init.skeleton}).catch(()=>{})
}
function featureName(k){
  if(k.startsWith('empty:')||k.startsWith('slot:')){
    const row=init.rows.find(r=>r.path===k.slice(k.indexOf(':')+1))
    if(row)return row.name+(k.startsWith('empty:')?'留空':'')
  }
  if(k.startsWith('part:')){
    const [path,value]=k.slice(5).split('=')
    const row=init.rows.find(r=>r.path===path),o=row?.options.find(o=>o.optionId===value)
    if(o)return row.name+' · '+o.name
  }
  return init.features[k]||k
}
let draft
const labels={must:'必须',absentGroups:'为空',exclude:'排除',prefer:'偏好'}
function drawRules(){
  const pane=$('draft')
  pane.replaceChildren()
  for(const [k,title] of Object.entries(labels))draft[k].forEach((x,i)=>{
    const line=el('div',null,'rule')
    line.append(el('b',title),el('span',featureName(x.id||x)+(x.weight?' ×'+x.weight:'')),
      button('移除',()=>{draft[k].splice(i,1);drawRules()}))
    pane.append(line)
  })
  paintLines(draft,pane,true)
}
$('editRules').onclick=()=>{
  draft=clone(state.doc.filter)
  for(const key of Object.keys(labels))draft[key]=visibleRules(draft[key])
  const feature=$('feature')
  feature.replaceChildren()
  const keys=visibleRules(Object.keys(init.features))
  for(const k of keys)feature.add(new Option(featureName(k),k))
  const r=rows(state).find(r=>r.path===active)
  const key=r&&current(state,r)?ruleKey(r,current(state,r)):null
  $('ruleError').textContent=''
  if(keys.includes(key))feature.value=key
  drawRules()
  $('conditions').showModal()
}
$('kind').onchange=()=>{$('weight').hidden=$('kind').value!=='prefer'}
$('add').onclick=()=>{
  const id=$('feature').value,k=$('kind').value,weight=$('weight').valueAsNumber
  if(k==='prefer'&&!(weight>0))return $('ruleError').textContent='请输入大于零的权重'
  if(k==='absentGroups'&&id.includes('='))return $('ruleError').textContent='请选可见部位，指定款式可用“排除这款”。'
  $('ruleError').textContent=''
  for(const j in labels)draft[j]=draft[j].filter(x=>(x.id||x)!==id)
  if(k)draft[k].push(k==='prefer'?{id,weight}:id)
  drawRules()
}
$('cancel').onclick=()=>$('conditions').close()
$('commit').onclick=async()=>{
  draft.matchMode='constraints'
  await apply('check',{doc:{...state.doc,filter:draft}})
  $('conditions').close()
  if(step===7)$('right').firstElementChild.scrollTop=0
}
$('exact').onclick=async()=>{
  const doc=clone(state.doc)
  const original=state
  const {locks,skipped}=await api('exact',{doc})
  if(original!==state)return
  if(!locks.length)return tell('请先手动选择要锁定的部件')
  const paint=doc.filter.paint||[]
  const covered=new Set(paint.map(group=>group.path))
  const skip=new Set(init.rows.filter(r=>covered.has(r.path)).flatMap(r=>r.options.map(o=>ruleKey(r,o))))
  const must=locks.filter(k=>!skip.has(k))
  doc.filter={must,absentGroups:[],exclude:[],prefer:[],matchMode:'exact',...(paint.length?{paint}:{})}
  await apply('check',{doc})
  if(step===7)$('right').firstElementChild.scrollTop=0
  tell('已精确锁定 '+must.length+' 项'+(skipped.length?'，自动或未选项保持不限':''),true)
}
$('load').onclick=()=>$('file').click()
$('file').onchange=async e=>{
  const file=e.target.files[0]
  e.target.value=''
  if(!file)return
  if(file.size>1048576)return tell('设计文件超过 1 MiB')
  try{await freshDraft(JSON.parse((await file.text()).replace(/^\uFEFF/,'')))}
  catch(err){tell(err instanceof SyntaxError?'设计文件格式错误':err.message)}
}
$('save').onclick=()=>{
  $('name').value=state.doc.name
  $('withCenter').checked=false
  $('exportError').textContent=''
  $('export').showModal()
}
$('back').onclick=()=>$('export').close()
$('download').onclick=async()=>{
  try{
    const doc=await api('export',{doc:{...state.doc,name:$('name').value},center:$('withCenter').checked})
    const a=el('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)],{type:'application/json'}))
    a.download=doc.name+'.nmsdesign.json'
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),10000)
    $('export').close()
  }catch(err){$('exportError').textContent=err.message}
}
// The badge counts committed hits, not the contents or length of the last
// 100 cards. The server cursor only advances, even across new task rounds.
const pendingReveals=new Map(),viewedHits=new Set()
function retireCards(){
  for(const node of $('hits').children)if(node.dataset.key)viewedHits.add(node.dataset.key)
  while(viewedHits.size>800)viewedHits.delete(viewedHits.values().next().value)
  clearGold()
}
const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)')
const animateDraw=()=>!$('fastDraw').checked&&!reducedMotion.matches
let awaySince=Date.now(),unreadCount=0
function badge(count){
  unreadCount=count
  const mark=$('unread')
  mark.hidden=!count
  put(mark,count)
  mark.setAttribute('aria-label',count+' 艘新命中')
}
function clearGold(){
  for(const node of $('hits').querySelectorAll('.newHit'))node.classList.remove('newHit','reveal')
}
function markTasks(){
  const fresh=new Set([...pendingReveals.keys()].map(k=>k.split('/')[0]))
  for(const [id,node] of railNodes)node.classList.toggle('fresh',fresh.has(id))
}
function revealCards(){
  if($('searchPage').hidden||!pendingReveals.size)return
  for(const node of $('hits').children){
    const key=node.dataset.key
    if(!pendingReveals.has(key))continue
    pendingReveals.delete(key)
    node.classList.add('newHit')
    if(animateDraw()){
      node.addEventListener('animationend',()=>node.classList.remove('reveal'),{once:true})
      node.classList.add('reveal')
    }
  }
  markTasks()
}
async function observeHits(since){
  while(true){
    try{
      const update=await api('reveals',{since,wait:true})
      if(update.seq<=since)continue
      let unseen=0
      for(const event of update.events){
        if(event.seq<=since)continue
        const key=event.id+'/'+event.portal
        if(viewedHits.has(key))continue
        pendingReveals.set(key,event.seq)
        // Ignore a late response for a settlement made before the most
        // recent departure. Returning to Search clears the badge in sync.
        if($('searchPage').hidden&&event.at>=awaySince)unseen++
      }
      // If a suspended window missed the entire event buffer, the count
      // still comes from the monotonic sequence, not just the surviving cards.
      if(unseen===update.events.length&&unseen)unseen=update.seq-since
      since=update.seq
      while(pendingReveals.size>800)pendingReveals.delete(pendingReveals.keys().next().value)
      if(unseen)badge(unreadCount+unseen)
      revealCards()
    }catch{
      await new Promise(resolve=>setTimeout(resolve,2000))
    }
  }
}
$('fastDraw').onchange=()=>{
  document.body.classList.toggle('fast',$('fastDraw').checked)
  for(const node of $('hits').querySelectorAll('.reveal'))node.classList.remove('reveal')
  for(const node of document.querySelectorAll('.metrics strong'))node.getAnimations().forEach(a=>a.cancel())
}
function switchPage(page,tab){
  if(page==='searchPage')badge(0)
  else if(!$('searchPage').hidden){
    awaySince=Date.now()
    retireCards()
  }
  clearTimeout(jobTimer)
  ++refreshToken
  ++searchTurn
  ++rangeRevision
  for(const elem of document.querySelectorAll('main,.page'))elem.hidden=elem.id!==page
  for(const b of document.querySelectorAll('nav button'))b.classList.toggle('active',b.id===tab)
  updateSetupVisibility()
}
$('work').onclick=()=>switchPage('editor','work')
let searchId=null,searchState=null,searchTurn=0,refreshToken=0,poseTurn=0
let lastSignature=null,rangeRevision=0,rangeCount=0,rangeProblem='',syncRange=true,starting=false,pendingLoad=''
let targetPose='flight',targetFrame=0,latestHit=null,previewHit=null
function stageLabel(){
  const latest=$('showLatest')
  latest.disabled=!previewHit&&!latestHit
  latest.setAttribute('aria-pressed',String(!!previewHit))
  put(latest,previewHit?'返回目标飞船':'查看最新命中')
  put($('targetOrigin'),previewHit?'命中 · '+previewHit.portal:(nativeReady()?'原生模型':'离线草图'))
}
$('showLatest').onclick=()=>{
  previewHit=previewHit?null:latestHit
  stageLabel()
  drawTarget(true)
}
const jobNames={running:'搜索中',paused:'已暂停',stopped:'已停止',blocked:'核验受阻',done:'已完成',exhausted:'范围已查尽'}
const projects=new Map()
const railNodes=new Map()
const modes=[...document.querySelectorAll('#modes button')]
const targetCam=camera()
const targetScene=new Scene($('targetModel'),targetCam,()=>{
  if(!targetFrame)targetFrame=requestAnimationFrame(()=>{targetFrame=0;targetScene.draw()})
},()=>{})
const number=n=>(n??0).toLocaleString('zh-CN')
function put(node,text){
  const value=String(text)
  if(node.textContent!==value)node.textContent=value
}
function activeCount(){
  let n=0
  for(const p of projects.values())if(p.job.status==='running')n++
  return n
}
function frameTarget(smooth=false){
  const view={...defaultView(),...targetScene.framing()}
  view.zoom*=1.16
  if(smooth)targetScene.transition(view)
  else targetScene.snap(view)
}
$('targetReset').onclick=()=>frameTarget(true)
$('targetPose').onclick=()=>{
  targetPose=targetPose==='flight'?'parked':'flight'
  drawTarget(false)
}
async function drawTarget(reset){
  const ticket=++poseTurn,hit=previewHit
  $('targetPose').textContent=targetPose==='flight'?'预览停泊':'预览飞行'
  if(reset){
    targetScene.display({mesh:{batches:[],centers:[],flightEmitters:[]}})
    $('stageMessage').textContent=''
  }
  try{
    const subject=hit?await api('check',{doc:candidate(hit,targetPose)}):searchState
    if(ticket!==poseTurn)return
    const doc={...subject.doc,design:{...subject.doc.design,pose:targetPose}}
    const data=await packet({...subject,doc})
    if(ticket!==poseTurn)return
    targetScene.display(data)
    if(reset||targetCam.unframed){frameTarget();targetCam.unframed=false}
    $('stageMessage').textContent=targetScene.faces.length?'':'未选择部件'
  }catch(e){
    if(ticket===poseTurn)$('stageMessage').textContent=e.message
  }
}
function controls(box,id,job,mini=false){
  const key=id+'-'+job.status
  if(box.dataset.control===key)return
  box.dataset.control=key
  box.replaceChildren()
  const add=(action,text)=>{
    const b=button(text,()=>operate(id,action),action)
    b.dataset.action=action
    b.disabled=action==='resume'&&init.source.status!=='ready'
    box.append(b)
  }
  if(job.status==='running')add('pause','暂停')
  if(['paused','blocked'].includes(job.status))add('resume',mini?'恢复':'恢复上次任务')
  if(unfinished(job))add('stop','停止')
}
function patchTask(info){
  const {id,name,job}=info
  let node=railNodes.get(id)
  if(!node){
    node=el('div',null,'taskCard')
    node.dataset.pid=id
    const choose=button('',()=>selectSearch(id),'taskSelect')
    choose.append(el('strong',name),el('span',null,'taskLabel'),el('small',null,'taskMeta'))
    const advice=el('small','条件较严，可改用偏好','taskAdvice')
    advice.title='在工坊把小部件改成「最好有」，保存后发起新任务。'
    choose.append(advice)
    node.append(choose,el('div',null,'taskActions'))
    railNodes.set(id,node)
    $('taskRail').append(node)
  }
  if(node.dataset.status!==job.status)node.dataset.status=job.status||'idle'
  node.classList.toggle('selected',id===searchId)
  const title=node.querySelector('strong')
  put(title,name)
  if(title.title!==name)title.title=name
  put(node.querySelector('.taskLabel'),jobNames[job.status]||'未开始')
  put(node.querySelector('.taskMeta'),'均速 '+Number(job.speed||0).toFixed(1)+' / 秒　·　命中 '+number(job.hits))
  const advice=node.querySelector('.taskAdvice'),hideAdvice=!(info.hardCount>5)
  if(advice.hidden!==hideAdvice)advice.hidden=hideAdvice
  controls(node.lastElementChild,id,job,true)
}
function syncRail(){
  for(const [id,node] of railNodes)if(!projects.has(id)){node.remove();railNodes.delete(id)}
  for(const item of projects.values())patchTask(item)
  markTasks()
  put($('runCount'),activeCount()+' / 8')
}
async function reloadList(){
  const data=await api('list')
  projects.clear()
  for(const item of data.items.sort((a,b)=>Number(b.job.status==='running')-Number(a.job.status==='running')))projects.set(item.id,item)
  syncRail()
}
function conditions(subject){
  const list=$('details')
  list.replaceChildren()
  for(const [field,title] of Object.entries(labels)){
    for(const item of visibleRules(subject.doc.filter[field])){
      const tag=el('span',title+' · '+featureName(item.id||item)+(item.weight?' ×'+item.weight:''),field)
      tag.title=tag.textContent
      list.append(tag)
    }
  }
  for(const {keys,mode} of subject.doc.filter.paint||[]){
    const tag=el('span',labels[mode]+' · '+getPaintLabel(keys),mode)
    tag.title=tag.textContent
    list.append(tag)
  }
  if(legacyJets(subject.doc.filter))list.prepend(el('small','旧版喷口条件已忽略','warn'))
  if(!hardCount(subject.doc.filter))list.prepend(el('small','未设硬条件 · 可匹配任意拦截机','warn'))
}
function settings(){
  const kind=$('scope').value
  const scope=kind==='randomCenter'?{kind,radius:1}:
    {kind,radius:$('radius').valueAsNumber,center:['x','y','z'].map(k=>$(k).valueAsNumber)}
  return {...searchState.doc.search,batchSize:$('size').valueAsNumber,stopRule:$('first').value,stopOnMatch:$('first').value==='any',scope}
}
function showRange(){
  const size=$('size').valueAsNumber
  const n=rangeCount
  put($('range'),rangeProblem||('尚余 '+number(n)+' 个候选地址　·　单抽最多 '+number(Math.min(n,size))+
    ' 个　·　十连抽最多 '+number(Math.min(n,10*size))+' 个'))
}
function readiness(){
  const f=searchState.doc.filter
  const hard=visibleRules([...f.must,...f.exclude,...f.absentGroups])
  const missing=init.source.unsupported.filter(x=>hard.includes(x)).map(x=>'无法核验 · '+featureName(x))
  const errors=searchState.errors.length&&searchState.guidance?.conflicts.length?searchState.guidance.conflicts:searchState.errors
  return [init.source.reason,...errors,...searchState.invalid,...missing,rangeProblem].filter(Boolean).join(' / ')
}
function actionState(){
  const running=currentJob.status==='running'
  const reason=readiness()
  const full=activeCount()>=8
  shipCards.setSearching(starting||activeCount()>0||living.searching())
  const disabled=running||starting||!!reason||!rangeCount||full||init.source.status!=='ready'
  for(const b of modes)if(b.disabled!==disabled)b.disabled=disabled
  for(const name of ['scope','size','radius','first','x','y','z','parse']){
    const field=$(name)
    if(field.disabled!==running)field.disabled=running
  }
  $('reason').classList.toggle('warn',!!(reason||currentJob.error))
  if(!running||reason||currentJob.error){
    const msg=currentJob.error||reason||(full?'有 8 个任务正在运行':rangeCount?'可开始查询':'范围已查尽')
    put($('reason'),msg)
    $('reason').title=msg
  }
  $('clearHits').disabled=running
}
function engineStatus(job){
  const running=job.status==='running'
  const active=running&&job.threads>0
  const limited=active&&job.threads<job.targetThreads&&job.memoryThreadLimit<job.targetThreads
  const selected=pendingLoad||init.source.load
  if(!running||active&&job.load===pendingLoad)pendingLoad=''
  const switching=selected&&((job.load&&job.load!==selected)||(!job.load&&pendingLoad))
  put($('workerThreads'),active?job.threads:'—')
  $('workerThreads').classList.toggle('limited',!!limited)
  $('reason').classList.toggle('limited',!!limited&&!switching)
  if(!running||job.error)return
  const msg=switching?'正在切换负载，已查进度保留':
    limited?'可用内存有限，已从 '+job.targetThreads+' 调至 '+job.threads+' 线程':
    active?'切换任务不会中断搜索':'等待引擎回报线程数'
  put($('reason'),msg)
  if($('reason').title!==msg)$('reason').title=msg
}
function paintJob(){
  const job=currentJob
  const note=$('targetNote')
  const legacy=job.legacy?.done
  note.hidden=!!searchId&&!legacy
  put(note,legacy?'已查含旧版 '+number(legacy)+' 个地址。有效和命中仅统计新版，旧记录见历史。':'新任务预览 · 选择抽取方式后独立记录进度')
  const indicator=$('runState')
  put(indicator,jobNames[job.status]||'未开始')
  if(indicator.dataset.status!==(job.status||'idle'))indicator.dataset.status=job.status||'idle'
  $('meter').classList.toggle('scanning',job.status==='running')
  engineStatus(job)
  const recent=job.status==='running'&&Number.isFinite(job.speed5)?job.speed5.toFixed(1):'—'
  for(const [name,value] of [['checked',number(job.done)],['valid',number(job.valid)],
    ['speed5',recent],
    ['matched',number(job.hits)],['speed',Number(job.speed||0).toFixed(1)]]){
    const field=$(name)
    if(field.textContent===value)continue
    put(field,value)
    if(animateDraw()&&job.status==='running')
      field.animate([{color:'#ffd18a',opacity:.75},{opacity:1}],{duration:280,easing:'ease-out'})
  }
  const total=job.remaining==null?0:job.done+job.remaining
  const size=searchState.doc.search.batchSize
  const part=total?job.done/total:job.done?((job.done-1)%size+1)/size:0
  $('progress').style.transform='scaleX('+Math.min(1,part)+')'
  put($('jobSummary'),job.status?'第 '+number(job.round||1)+' 批 · 处理中 '+number(job.inFlight):'等待启动')
  put($('jobQuota'),job.status?(job.remaining==null?'按批连续搜索':'剩余 '+number(job.remaining)):'')
  controls($('jobControls'),searchId,job)
}
async function updateRange(){
  if(!searchState)return
  const n=++rangeRevision
  const search=settings()
  $('manual').hidden=search.scope.kind==='randomCenter'
  const original=searchState.doc.search.scope
  syncRange=original.kind===search.scope.kind&&original.radius===search.scope.radius&&
    String(original.center)===String(search.scope.center)
  try{
    const data=await api('estimate',{id:searchId,doc:{...searchState.doc,search}})
    if(n!==rangeRevision)return
    rangeProblem=''
    rangeCount=data.count
  }catch(e){
    if(n!==rangeRevision)return
    rangeCount=0
    rangeProblem=e.message.replace('search.scope.center','区域坐标').replace('search.scope.radius','半径').replace('search.batchSize','批量')
  }
  showRange()
  actionState()
}
for(const k of ['scope','size','x','y','z','radius','first'])$(k).oninput=updateRange
function schedulePoll(){
  clearTimeout(jobTimer)
  shipCards.setSearching(starting||activeCount()>0||living.searching())
  if(!activeCount())return
  if(!$('searchPage').hidden)jobTimer=setTimeout(pollJob,pendingLoad&&currentJob.status==='running'?140:800)
  else if(!$('collection').hidden)jobTimer=setTimeout(pollJob,2000)
}
async function pollJob(){
  clearTimeout(jobTimer)
  const token=++refreshToken
  const ids=[...projects.values()].filter(x=>x.job.status==='running').map(x=>x.id)
  if(!ids.length||($('searchPage').hidden&&$('collection').hidden))return
  try{
    const {items}=await api('watch',{ids})
    if(token!==refreshToken)return
    const prior=activeCount()
    for(const item of items){
      const old=projects.get(item.id)
      if(!old)continue
      Object.assign(old,item)
      // The collection only needs to know when it may resume thumbnails.
      if($('searchPage').hidden)continue
      patchTask(old)
      if(item.id!==searchId||!searchState)continue
      const transition=currentJob.status!==item.job.status
      currentJob=item.job
      paintJob()
      if(syncRange&&Number.isFinite(currentJob.scopeRemaining)){
        rangeCount=currentJob.scopeRemaining
        showRange()
      }
      if(transition)actionState()
      if(item.signature!==lastSignature)await showResults(false)
      if(token!==refreshToken)return
    }
    if(!$('searchPage').hidden&&prior!==activeCount()){
      put($('runCount'),activeCount()+' / 8')
      actionState()
    }
  }catch(e){if(token===refreshToken)tell(e.message)}
  finally{if(token===refreshToken)schedulePoll()}
}
async function selectSearch(id,design=null){
  const turn=++searchTurn
  document.querySelector('.searchBody').inert=true
  ++refreshToken
  ++rangeRevision
  ++poseTurn
  clearTimeout(jobTimer)
  let record,subject
  try{
    record=id?await api('open',{id}):null
    subject=await api('check',{doc:record?.doc||design})
  }catch(e){
    if(turn===searchTurn){document.querySelector('.searchBody').inert=false;schedulePoll();tell(e.message)}
    return
  }
  if(turn!==searchTurn||$('searchPage').hidden)return
  if(searchId!==id||!id){
    retireCards()
    $('hits').parentElement.scrollTop=0
    $('portal').value=''
    $('located').replaceChildren()
    $('glyphs').replaceChildren()
  }
  searchId=id
  searchState=subject
  currentJob=record?.job||{}
  if(record)projects.set(id,{...projects.get(id),id,name:record.name,job:currentJob,hardCount:hardCount(subject.doc.filter)})
  syncRail()
  lastSignature=null
  put($('target'),subject.doc.name)
  $('target').title=subject.doc.name
  latestHit=previewHit=null
  stageLabel()
  targetPose=subject.doc.design.pose
  targetCam.unframed=true
  drawTarget(true)
  conditions(subject)
  const s=subject.doc.search
  for(const b of modes)b.classList.toggle('on',b.value===s.mode)
  $('scope').value=s.scope.kind
  $('size').value=s.batchSize
  fillStop($('first'),s,subject.doc.filter)
  $('radius').value=s.scope.radius
  ;['x','y','z'].forEach((k,i)=>$(k).value=s.scope.center?.[i]??0)
  document.querySelector('.searchBody').inert=false
  rangeCount=0;rangeProblem=''
  paintJob()
  actionState()
  try{await Promise.all([updateRange(),showResults(false)])}
  finally{if(turn===searchTurn)schedulePoll()}
}
async function searchPage(id=searchId,design=null){
  switchPage('searchPage','searchTab')
  document.querySelector('.searchBody').inert=true
  const turn=searchTurn
  try{await reloadList()}
  catch(e){document.querySelector('.searchBody').inert=false;throw e}
  if(turn!==searchTurn)return
  if(!design&&!projects.has(id))id=projects.keys().next().value||null
  await selectSearch(id,design||state.doc)
}
function showDesign(doc){return searchPage(null,clone(doc))}
$('searchTab').onclick=()=>{if(state)searchPage()}
$('myTarget').onclick=()=>selectSearch(null,state.doc)
async function operate(id,action){
  ++refreshToken
  try{
    const job=await api(action,{id})
    const row=projects.get(id)
    if(row){row.job=job;patchTask(row)}
    if(id===searchId){
      currentJob=job
      if(action==='resume'){
        await selectSearch(id)
      }else{
        paintJob()
        if(syncRange&&Number.isFinite(job.scopeRemaining)){rangeCount=job.scopeRemaining;showRange()}
        await showResults(false)
      }
    }
    put($('runCount'),activeCount()+' / 8')
    actionState()
  }finally{schedulePoll()}
}
function askDraw(dialog){
  dialog.returnValue=''
  const choice=new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue),{once:true}))
  dialog.showModal()
  return choice
}
async function prepareDraw(docs){
  const open=docs.filter(d=>!hardCount(d.filter))
  if(!open.length)return docs
  const dialog=$('zeroRules')
  $('zeroNames').textContent=open.map(d=>d.name).join('、')+(open.length<docs.length?'（只处理这些蓝图）':'')
  const result=await askDraw(dialog)
  if(result==='any')return docs
  if(result!=='lock')return null
  return Promise.all(docs.map(d=>hardCount(d.filter)?d:lockedDesign(d)))
}
for(const btn of modes)btn.onclick=async()=>{
  if(!searchState||starting)return
  const subject=searchState,turn=searchTurn
  const search={...settings(),mode:btn.value}
  let doc={...subject.doc,search}
  let id=searchId
  if(!id)doc.name=uniqueName(doc,new Set([...projects.values()].map(x=>x.name))).name
  const previous=id?await api('status',{id}):{}
  if(throughChange()||starting||previous.status==='running')return
  function throughChange(){return turn!==searchTurn||$('searchPage').hidden}
  starting=true;actionState()
  try{
    const prepared=await prepareDraw([doc])
    if(!prepared||throughChange())return
    // Changing an unrestricted task into a locked one needs fresh progress.
    if(id&&prepared[0]!==doc){
      id=null
      doc=uniqueName(prepared[0],new Set([...projects.values()].map(x=>x.name)))
    }else doc=prepared[0]
    if(id&&unfinished(previous)&&await askDraw($('replaceDraw'))!=='replace')return
    if(throughChange())return
    const result=await api('start',{id,doc,replaceGeneration:id?previous.generation:undefined})
    await reloadList()
    if(!throughChange())await selectSearch(result.id)
  }finally{starting=false;actionState();schedulePoll()}
}
let choices=new Map()
function picked(){
  return [...$('pickList').querySelectorAll('input:checked')].map(box=>{
    const doc=clone(choices.get(box.value))
    if($('batchMode').value)doc.search.mode=$('batchMode').value
    return doc
  })
}
$('addTasks').onclick=async()=>{
  const [{items}]=await Promise.all([api('blueprints'),reloadList()])
  if($('searchPage').hidden)return
  const list=$('pickList')
  list.replaceChildren()
  choices.clear()
  $('batchMode').value=''
  const refreshSelection=()=>{
    const n=list.querySelectorAll('input:checked').length
    const room=8-activeCount()
    $('launchTasks').disabled=!n||n>room||init.source.status!=='ready'
    $('prepareTask').disabled=n!==1
    put($('pickNote'),'已选 '+n+' 艘 · 还可启动 '+room+' 项'+(init.source.reason?' · '+init.source.reason:''))
  }
  function add(id,doc){
    const row=el('label'),box=el('input')
    choices.set(id,doc)
    box.type='checkbox';box.value=id
    box.onchange=refreshSelection
    row.append(box,el('span',doc.name),el('small',({single:'单抽',ten:'十连抽',continuous:'一直抽'})[doc.search.mode]))
    list.append(row)
  }
  list.append(el('h4','我的蓝图'))
  for(const item of items)add(item.id,item.doc)
  if(!items.length)list.append(el('small','保存蓝图后可以从这里发起抽卡。'))
  list.append(el('h4','预设模板'))
  init.presets.forEach((doc,i)=>add('preset-'+i,doc))
  refreshSelection()
  $('taskPicker').showModal()
}
$('closePicker').onclick=()=>$('taskPicker').close()
$('prepareTask').onclick=()=>{
  const [doc]=picked()
  $('taskPicker').close()
  selectSearch(null,doc)
}
function uniqueName(doc,used){
  let name=doc.name
  for(let i=2;used.has(name);i++)name=doc.name.slice(0,67)+' · '+i
  used.add(name)
  return {...doc,name}
}
$('launchTasks').onclick=async()=>{
  const chosen=picked()
  if(!chosen.length||chosen.length+activeCount()>8||starting)return
  starting=true
  shipCards.setSearching(true)
  const turn=searchTurn
  $('launchTasks').disabled=true
  $('taskPicker').close()
  const used=new Set([...projects.values()].map(x=>x.name))
  try{
    const prepared=await prepareDraw(chosen)
    if(!prepared||turn!==searchTurn||$('searchPage').hidden)return
    const outcomes=await Promise.allSettled(prepared.map(doc=>api('start',{id:null,doc:uniqueName(doc,used)})))
    await reloadList()
    const ok=outcomes.find(o=>o.status==='fulfilled')
    if(ok&&turn===searchTurn)await selectSearch(ok.value.id)
    const failed=outcomes.flatMap((o,i)=>o.status==='rejected'?[chosen[i].name+' · '+o.reason.message]:[])
    tell(failed.length?failed.join(' / '):'已启动 '+chosen.length+' 个独立任务')
  }finally{starting=false;if(searchState)actionState();schedulePoll()}
}
$('portal').oninput=()=>$('glyphs').replaceChildren()
function biomeLabel(hit){
  return !hit.buildStale&&hit.biomeName?' · '+hit.biomeName+'生态':''
}
function routeInfo(hit){
  if(hit.buildStale||!hit.portal)return ''
  const index=parseInt(hit.portal.slice(1,4),16)
  if(hit.starType===4)return '　·　紫色星系 · 编号 '+index+' · 游戏内需先解锁'
  if(!hit.normalCount)return ''
  return '　·　'+['黄','绿','蓝','红'][hit.starType]+'色星系　编号 '+index+' / 普通门上限 '+(hit.normalCount-1)
}
$('locate').onclick=async()=>{
  const code=$('portal').value,turn=searchTurn
  $('glyphs').replaceChildren()
  const box=$('located')
  box.textContent='正在本机核验门码…'
  $('locate').disabled=true
  try{
    const hit=await api('locate',{portal:code})
    if(turn!==searchTurn||$('portal').value!==code)return
    $('glyphs').replaceChildren(glyphs(hit.portal))
    box.replaceChildren(el('p','已离线核验 · '+hit.portal+' · 第 '+hit.planetIndex+' 颗天体'+biomeLabel(hit)+' · '+hit.seed+routeInfo(hit)),
      shipCards.paint(hit),
      button('对照设计',()=>compare(hit,searchState)),
      button('载入工坊',async()=>{
        await freshDraft(candidate(hit,'flight'))
      }))
  }catch(e){if(turn===searchTurn&&$('portal').value===code)box.textContent=e.message}
  finally{$('locate').disabled=false}
}
$('portal').addEventListener('input',()=>$('located').replaceChildren())
$('parse').onclick=async()=>{
  const code=$('portal').value,turn=searchTurn
  const {center}=await api('parse',{portal:code})
  if(turn!==searchTurn||code!==$('portal').value||currentJob.status==='running')return
  $('scope').value='manualCenter'
  $('glyphs').replaceChildren(glyphs(code.trim().replaceAll(' ','').toUpperCase()))
  ;['x','y','z'].forEach((k,i)=>$(k).value=center[i])
  updateRange()
}
let saving=false
async function saveBlueprint(copy){
  if(!state||saving)return
  const before=state
  const doc=clone(state.doc)
  if(copy)doc.name=doc.name.slice(0,70)+' · 副本'
  saving=true
  try{
    const result=await api('saveBlueprint',{id:copy?null:blueprintId,doc})
    if(state===before){
      blueprintId=result.id
      state.doc=result.doc
      savedDoc=JSON.stringify(result.doc)
      editorStatus()
    }
    tell(copy?'已另存为新蓝图':'蓝图已保存')
    return state===before
  }finally{saving=false}
}
$('projectSave').onclick=()=>saveBlueprint(false)
$('copy').onclick=()=>saveBlueprint(true)
async function projectsPage(){
  switchPage('projects','projectsTab')
  const [library,{items}]=await Promise.all([api('blueprints'),api('list')])
  const shelf=$('blueprints')
  shelf.replaceChildren()
  for(const item of library.items){
    const card=el('div',null,'panel blueprint')
    card.dataset.bid=item.id
    const info=el('div')
    info.append(el('h3',item.name),el('small',item.doc.design.previewParts.length+' 个部件　/　'+hardCount(item.doc.filter)+' 项硬条件'))
    const remove=button('删除',async()=>{
      if(!await askConfirmation('删除蓝图“'+item.name+'”？已创建的抽卡任务和收藏都会保留。'))return
      await api('deleteBlueprint',{id:item.id})
      if(blueprintId===item.id){blueprintId=null;savedDoc=null;editorStatus()}
      projectsPage()
    },'stop')
    const actions=el('div',null,'row')
    actions.append(button('编辑蓝图',()=>freshDraft(item.doc,item.id),'editBlueprint'),
      button('去抽卡',()=>showDesign(item.doc),'primary'),remove)
    card.append(info,actions)
    shelf.append(card)
  }
  if(!library.items.length)shelf.append(el('p','还没有蓝图。去工坊保存设计，或从下方的旧项目复制一份。'))
  const list=$('saved')
  list.replaceChildren()
  if(!items.length)list.append(el('p','暂无任务。去星系搜索发起新抽卡。'))
  for(const item of items){
    const panel=el('div',null,'panel projectItem')
    const info=el('div')
    info.append(el('h3',item.name),el('small',(jobNames[item.job.status]||'未开始')+
      '　·　已查 '+item.count.toLocaleString()+'　·　当前命中 '+item.hits))
    panel.append(info,button('复制到工坊',async()=>freshDraft((await api('open',{id:item.id})).doc)),
      button('查看搜索',()=>searchPage(item.id)))
    const remove=button('删除任务',async()=>{
      try{
        const {bytes}=await api('size',{id:item.id})
        if(!await askConfirmation('删除“'+item.name+'”？独占文件共 '+bytes.toLocaleString()+' 字节。将停止该任务并删除进度与命中，保留蓝图、其他任务、收藏和导出。此操作无法撤销。'))return
        await api('delete',{id:item.id})
        projects.delete(item.id)
        if(item.id===searchId){searchId=null;searchState=null;currentJob={}}
        projectsPage()
        tell('任务已删除')
      }catch(e){
        remove.textContent='重试清理'
        tell(e.message)
      }
    },'stop')
    panel.append(remove)
    list.append(panel)
  }
}
$('projectsTab').onclick=projectsPage
const signs='日落 飞鸟 面孔 长颈龙 日食 气球 帆船 甲虫 蜻蜓 星系 方块 鱼 帐篷 火箭 树 阿特拉斯'.split(' ')
const fallbackSigns=[
 'M5 29Q10 25 15 29A18 18 0 0 1 49 29Q54 25 59 29 M15 29q4-4 8 0t9 0t9 0t8 0 M16 35q4-4 8 0t8 0t8 0t8 0 M17 41q4-4 8 0t7 0t7 0t8 0 M18 47q4-4 8 0t6 0t6 0t8 0',
 'M6 40Q6 34 15 35L24 35Q31 22 38 20L55 13 M26 35Q36 39 49 36 M30 30L51 22 M34 25L53 18 M6 40L14 37L20 43Q39 42 52 45L57 40Q54 46 41 46L27 49L29 46 M18 35L31 44',
 'M10 16H27V54M37 54V16H54M27 23H37M27 30H37M14 44Q32 32 50 44ZM16 26h1m30 0h1',
 'M9 17C7 6 20 2 21 15S20 34 33 41L45 50Q58 58 56 43 M25 35L19 55 M30 39L26 55 M36 43L33 55 M40 47L39 55',
 'M54 21A23 23 0 0 1 54 43M41 10A23 23 0 1 0 41 54Q15 32 41 10ZM10 32H56',
 'M32 56L19 23C12 1 52 1 45 23ZM32 56V9',
 'M6 41H58Q58 50 52 50H12Q6 50 6 41ZM8 51H56 M21 40V12 M20 12h2 M34 40V23 M44 40V31',
 'M19 8Q12 23 29 24 M45 8Q52 23 35 24 M28 21V42Q32 48 36 42V21 M12 31H28M36 31H52 M29 37Q12 37 18 54 M35 37Q52 37 46 54',
 'M21 7Q21 17 30 18L30 37Q39 50 38 57 M43 7Q43 17 34 18V36 M29 24Q6 21 5 29Q4 37 29 34 M35 24Q58 21 59 29Q60 37 35 34 M6 28H26M6 31H26M38 28H58M38 31H58',
 'M31 34C13 22 30 3 44 10 M30 33C24 12 54 11 56 29 M31 30C42 11 68 43 42 54 M33 30C53 42 28 62 17 47 M34 31C34 53 5 52 8 32 M34 33C17 49 1 22 16 15',
 'M32 9L50 20V43L32 55L14 43V20ZM14 20L50 43M50 20L14 43M32 9V55 M27 20V22',
 'M6 33Q9 25 34 28L43 24V29L55 24L50 31L59 33Q47 32 40 37L50 42L37 39Q22 41 6 33ZM23 39L34 46L42 46 M15 31L16 33',
 'M27 5V12L47 55H17L37 12V5 M23 55V40H41V55 M12 55H52 M17 55L17 49L28 27M47 55V49L36 27',
 'M27 55L25 47Q17 44 11 48Q11 39 25 37L28 12L32 6L36 12L39 37Q53 39 53 48Q47 44 39 47L37 55ZM32 46V55',
 'M26 55V36L9 15 M38 55V36L55 15 M19 17L14 11 M45 17L50 11 M32 31L22 21L32 9L42 21Z',
 'M32 9L39 21H25ZM21 29H43L32 46ZM15 39L23 53H7ZM49 39L57 53H41Z'
]
const iconCache=new Map()
function signURL(c){
  if(!iconCache.has(c))iconCache.set(c,fetch('/glyph/'+c,{cache:'no-store',
    headers:{'X-Token':document.querySelector('[name=token]').content}}).then(async r=>{
    if(!r.ok||r.headers.get('Content-Type')!=='image/png')throw Error('未能读取符文')
    const blob=await r.blob()
    return new Promise((resolve,reject)=>{
      const reader=new FileReader()
      reader.onload=()=>resolve(reader.result)
      reader.onerror=reject
      reader.readAsDataURL(blob)
    })
  }))
  return iconCache.get(c)
}
// Keep the 16 portal keys and every address strip on the same calibrated images.
function drawGlyph(cell,x,note){
  const i=parseInt(x,16)
  cell.dataset.glyph=x
  cell.title=signs[i]
  const fallback=()=>{
    note.hidden=false
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
    svg.setAttribute('viewBox','0 0 64 64')
    const path=document.createElementNS(svg.namespaceURI,'path')
    path.setAttribute('d',fallbackSigns[i])
    svg.append(path)
    cell.prepend(svg)
  }
  if(init.source.glyphsReady){
    const img=el('img')
    img.alt=signs[i]
    img.onerror=()=>{img.remove();fallback()}
    cell.prepend(img)
    signURL(x).then(url=>{img.src=url}).catch(img.onerror)
  }else fallback()
}
function glyphs(code){
  const list=el('div',null,'glyphs')
  const cells=el('div',null,'signs')
  const note=el('small','离线示意')
  list.append(cells,note)
  note.hidden=init.source.glyphsReady
  for(const x of code.toUpperCase()){
    const cell=el('span',x)
    drawGlyph(cell,x,note)
    cells.append(cell)
  }
  return list
}
let pair,compareFrame
function sameColour(a,b){
  if(a===b)return true
  if(!a||!b||typeof a!=='object'||typeof b!=='object')return false
  const region=v=>JSON.stringify([...new Set(v.regions||[])].sort())
  return ['optionId','palette','channel','material','index'].every(k=>a[k]===b[k])&&region(a)===region(b)
}
function candidate(hit,pose){
  const doc=clone(init.blank)
  doc.name=hit.portal||'候选'
  doc.design={pose,previewParts:hit.parts||[],selections:hit.selections,colours:hit.colours}
  if(nativeReady()&&hit.build)doc.design.gameBuild=hit.build
  return doc
}
async function compare(hit,original=state){
  const view=defaultView()
  const left=clone(original)
  const right=await api('check',{doc:candidate(hit,left.doc.design.pose)})
  if(nativeReady()&&(left.invalid.length||right.invalid.length))return tell('构建或部件与当前目录不符，无法原生对照')
  function repaint(){
    if(!compareFrame)compareFrame=requestAnimationFrame(()=>{compareFrame=0;pair.forEach(x=>x.draw())})
  }
  if(pair)pair.forEach(x=>{x.motion.stop();x.observer.disconnect()})
  pair=['designView','hitView'].map(id=>new Scene($(id),view,repaint,()=>{}))
  const local=pair
  const keys=[...new Set([...Object.keys(right.selected),...Object.keys(left.selected)])]
  const diffs=keys.filter(k=>left.selected[k]!==right.selected[k]||
    !sameColour(left.doc.design.colours[k],right.doc.design.colours[k]))
  let lit=false,turn=0
  function framePair(smooth=false){
    const framed=defaultView()
    if(nativeReady()){
      const area=bounds([...pair[0].faces,...pair[1].faces])
      if(area){framed.target=area.center;framed.zoom=Math.min(2,4.8/area.radius)}
    }
    if(smooth)pair[0].transition(framed)
    else pair[0].snap(framed)
  }
  async function show(){
    const id=++turn
    $('comparePose').disabled=true
    try{
      const data=await Promise.all([packet(left),packet(right)])
      if(local!==pair||id!==turn)return
      data.forEach((s,i)=>pair[i].display(s,lit?diffs:[]))
      if(id===1)framePair()
      $('comparePose').textContent=left.doc.design.pose==='flight'?'切到停泊':'切到飞行'
    }finally{if(id===turn)$('comparePose').disabled=false}
  }
  function detail(s,k){
    const v=s.doc.design.colours[k]
    const r=init.rows.find(row=>row.path===k)
    const name=r&&current(s,r)?.name
    if(!$('allSlots').checked)return name||(s.selected[k]?'旧版部件':'未选')
    return v?.channel?[v.palette,v.channel,v.index,v.material,...v.regions].join(' / '):s.selected[k]||'未选'
  }
  $('differences').textContent='差异　'+(diffs.map(k=>(init.rows.find(r=>r.path===k)?.name||k)+
    ' '+detail(left,k)+' → '+detail(right,k)).join('、')||'已记录选项一致')
  $('diffs').onclick=()=>{lit=!lit;show()}
  $('comparePose').onclick=()=>{
    left.doc.design.pose=right.doc.design.pose=left.doc.design.pose==='flight'?'parked':'flight'
    show()
  }
  $('camReset').onclick=()=>framePair(true)
  $('comparison').onclose=()=>local[0].motion.stop()
  $('dismiss').onclick=()=>$('comparison').close()
  $('comparison').showModal()
  await show()
}
let resultsTurn=0
async function askConfirmation(message){
  $('confirmText').textContent=message
  return await askDraw($('confirmBox'))==='ok'
}
function reconcile(container,items,library,id){
  const cache=new Map([...container.children].map(node=>[node.dataset.key,node]))
  const keyOf=hit=>library?hit.uid:id+'/'+hit.portal
  const wanted=new Set(items.map(keyOf))
  for(const [key,node] of cache)if(!wanted.has(key))node.remove()
  let before=container.firstElementChild
  for(const hit of items){
    const key=keyOf(hit)
    const sig=JSON.stringify(hit)
    let node=cache.get(key)
    if(!node||node.signature!==sig){
      const previous=node
      node=resultPanel(hit,library,id)
      if(previous){previous.replaceWith(node);if(before===previous)before=node}
      node.dataset.key=key
      node.signature=sig
    }
    if(before!==node)container.insertBefore(node,before)
    before=node.nextElementSibling
  }
}
async function showResults(library){
  const id=searchId
  const subject=searchState
  const token=++resultsTurn
  const result=library?await api('library'):id?await api('results',{id,doc:subject.doc}):{items:[]}
  if(token!==resultsTurn||(!library&&(subject!==searchState||$('searchPage').hidden)))return
  const items=result.items,history=result.history||[]
  if(!library){
    lastSignature=result.signature
    reconcile($('history'),history,false,id)
    $('pastTitle').hidden=!history.length
    $('clearHits').hidden=!items.length&&!history.length
    put($('resultCount'),items.length+' 艘')
  }
  const container=library?$('favorites'):$('hits')
  reconcile(container,items,library,id)
  if(!library){
    latestHit=items.find(hit=>hit.portal===result.latestPortal)||null
    if(!latestHit&&previewHit){
      previewHit=null
      drawTarget(true)
    }
    stageLabel()
    revealCards()
  }
}
$('libraryTab').onclick=()=>{switchPage('collection','libraryTab');schedulePoll();showResults(true)}
$('clearHits').onclick=async()=>{
  if(!await askConfirmation('清空本任务的保留结果？搜索进度和收藏都会保留。'))return
  const id=searchId
  await api('clearHits',{id})
  if(searchId===id)showResults(false)
}

start()
