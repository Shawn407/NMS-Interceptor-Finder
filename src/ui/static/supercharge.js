'use strict'

// An address under edit, its preview and the active survey can be different.
// Preserve the survey across navigation, and bind each response to its owner.
const supercharge=(()=>{
  const names={square:'田字四联',T:'T 型四联',L:'L 型四联',trio:'3+1 布局'}
  const tabs=Object.keys(names)
  const ranks='SABC'
  const modes={checking:'正在核验门码',preparing:'正在生成候选网格',running:'正在扫描候选坠毁点',
    done:'扫描完成',cancelled:'已停止扫描',failed:'定位未完成'}
  let portal='',checkTimer,revision=0,preview='',model,frame,fitPending=false
  let task=null,report=null,shape='square',blocked=false,lastView=''
  const cards=new Map()
  // Large terrestrial worlds can have thousands of matching layouts.
  // Rank the complete list, but create the 30-cell grids only when needed.
  const pageSize=96
  let visible=pageSize
  let more
  const ready=()=>init.source.scReady
  const offline=()=>init.source.reason||'增压定位需要本机只读游戏资源，当前来源不可用。'

  function status(){
    const previous=!task&&report&&report.portal!==portal
    const title=report?modes[report.state]:ready()?'等待定位':'定位不可用'
    put($('scStatus'),(previous?'上次定位 · ':'')+title)
  }
  function buttons(){
    $('scBack').disabled=$('scClear').disabled=!portal.length
    $('scStart').disabled=!ready()||blocked||portal.length!==12||!!task
    $('scStart').hidden=!!task
    $('scStop').hidden=!task
    $('scStop').disabled=!!task?.stopping
    put($('scStop'),task?.stopping?'正在停止…':'停止扫描')
  }
  function fit(){
    if(!model||!model.canvas.clientWidth||!model.canvas.clientHeight)return
    model.snap(camera())
    shipCards.fit(model)
    fitPending=false
  }
  function redraw(){
    if(!frame)frame=requestAnimationFrame(()=>{
      frame=0
      if(fitPending)fit()
      model.draw()
    })
  }
  function clearPreview(){
    preview=''
    fitPending=false
    if(model){
      model.motion.stop()
      model.display({mesh:{batches:[]}})
    }
    $('scGlobe').removeAttribute('hidden')
    $('scModel').hidden=$('scReset').hidden=true
    put($('scModelNote'),'')
  }
  function planet(message,error=false){
    put($('scPlanet'),message)
    $('scPlanet').classList.toggle('scError',error)
  }
  async function confirmed(hit){
    if(hit.portal!==portal||preview===portal)return
    preview=portal
    blocked=false
    buttons()
    planet((hit.starType===4?'紫色星系 · 需解锁 · ':'')+'第 '+hit.planetIndex+' 颗天体'+biomeLabel(hit))
    const note=$('scModelNote'),turn=revision
    if(!nativeReady()){put(note,'原生模型不可用');return}
    put(note,'正在读取目标飞船…')
    try{
      const data=await packet({doc:candidate(hit,'flight')},'card')
      if(turn!==revision||preview!==hit.portal)return
      if(!data.mesh?.batches.length)throw Error('本机模型暂不可用')
      const canvas=$('scModel')
      canvas.hidden=$('scReset').hidden=false
      $('scGlobe').setAttribute('hidden','')
      if(!model)model=new Scene(canvas,camera(),redraw,()=>{})
      model.display(data)
      fitPending=true
      fit()
      put(note,'')
    }catch(e){if(turn===revision)put(note,e.message)}
  }
  async function check(code,turn){
    try{
      const hit=await api('scCheck',{portal:code})
      if(revision===turn)confirmed(hit)
    }catch(e){
      if(revision!==turn)return
      blocked=true
      planet(e.message,true)
      buttons()
    }
  }
  function slots(){
    const strip=$('scSlots')
    for(let i=0;i<12;i++){
      const x=portal[i]
      const existing=strip.children[i]
      if(existing&&existing.dataset.glyph===x){
        existing.classList.toggle('next',i===portal.length)
        continue
      }
      const cell=button(x||String(i+1).padStart(2,'0'),()=>{
        const input=$('scCode')
        input.focus()
        input.setSelectionRange(i,i+1)
      })
      if(x)drawGlyph(cell,x,$('scFallback'))
      cell.classList.toggle('next',i===portal.length)
      cell.setAttribute('aria-label','第 '+(i+1)+' 位'+(x?' '+cell.title+' '+x:' 未输入'))
      if(existing)existing.replaceWith(cell)
      else strip.append(cell)
    }
  }
  function change(raw,caret){
    const input=$('scCode')
    const value=raw.toUpperCase().replace(/\s/g,'')
    if(!/^[0-9A-F]{0,12}$/.test(value)){
      input.value=portal
      tell('门码只能包含 0–9 和 A–F，最多输入 12 位。')
      return
    }
    if(input.value!==value){
      input.value=value
      if(caret!=null)input.setSelectionRange(caret,caret)
    }
    if(portal===value&&!blocked&&$('scSlots').children.length)return
    clearTimeout(checkTimer)
    portal=value
    const turn=++revision
    blocked=false
    slots()
    buttons()
    status()
    clearPreview()
    if(!ready())return planet(offline(),true)
    if(value.length<12)return planet(value?'还需 '+(12-value.length)+' 位符文':'填满门码后自动核验天体')
    if(report?.portal===value&&report.hit)return confirmed(report.hit)
    planet('正在核验门码…')
    if(task?.portal!==value)checkTimer=setTimeout(()=>check(value,turn),180)
  }
  function inputGlyph(x){
    const input=$('scCode')
    const a=input.selectionStart,b=input.selectionEnd
    if(a<b){
      change(portal.slice(0,a)+x+portal.slice(b))
      input.setSelectionRange(a+1,a+1)
    }else if(portal.length<12)change(portal+x)
    else tell('门码已满。点击上方任意一位即可替换。')
  }
  function keyboard(){
    for(const x of '0123456789ABCDEF'){
      const key=button(null,()=>inputGlyph(x))
      drawGlyph(key,x,$('scFallback'))
      const label=el('span')
      label.append(el('b',x),el('small',key.title))
      key.append(label)
      key.setAttribute('aria-label',x+' '+key.title)
      $('scKeys').append(key)
    }
  }
  function grid(item){
    const box=el('div',null,'scGrid')
    const occupied=new Map()
    const label=[]
    for(const [cells,cls] of [[item.initial,'scInitial'],[item.added,'scAdded']]){
      for(const [r,c] of cells){
        const text='第 '+r+' 行第 '+c+' 列 · '+(cls==='scInitial'?'初始自带':'升 S 新增')
        occupied.set(r+','+c,{text,cls})
        label.push(text)
      }
    }
    box.setAttribute('role','img')
    box.setAttribute('aria-label',label.join('，'))
    for(let i=0;i<=10;i++)box.append(el('span',i||''))
    for(let r=1;r<=3;r++){
      box.append(el('span',r))
      for(let c=1;c<=10;c++){
        const slot=occupied.get(r+','+c)
        const cell=el('i',null,slot?.cls)
        cell.dataset.row=r
        cell.dataset.col=c
        cell.title=slot?.text||'第 '+r+' 行第 '+c+' 列'
        box.append(cell)
      }
    }
    return box
  }
  function resultCard(item){
    const card=el('section',null,'scCard')
    const lat=item.lat.toFixed(3),lon=item.lon.toFixed(3),coords=lat+', '+lon
    Object.assign(card.dataset,{lat,lon,rank:item.rank,shape:item.type,mark:''})
    const top=el('div',null,'scCardHead')
    const address=el('strong',coords)
    address.title='纬度 '+lat+'，经度 '+lon
    const rank=el('b',item.rank,'scRank')
    rank.title=item.rank==='S'?'天然 S 级':'初始 '+item.rank+' 级'
    top.append(rank,address,button('复制坐标',async()=>{
      try{
        await navigator.clipboard.writeText(coords)
        tell('已复制坐标 '+coords)
      }catch{tell('复制失败，请选中卡片上的经纬度手动复制。')}
    },'scCopy'))
    const controls=el('div',null,'scMarks')
    controls.append(el('span',names[item.type]))
    const checked=button('标记已查',()=>mark('checked'),'scChecked')
    const empty=button('已扑空',()=>mark('empty'),'scEmpty')
    function mark(value){
      const next=card.dataset.mark===value?'':value
      card.dataset.mark=next
      checked.setAttribute('aria-pressed',String(next==='checked'))
      empty.setAttribute('aria-pressed',String(next==='empty'))
      put(checked,next==='checked'?'✓ 已查':'标记已查')
      render(true)
    }
    for(const control of [checked,empty]){
      control.setAttribute('aria-pressed','false')
      control.title='仅本轮标记，标记后排在最后。再次点击取消。'
    }
    controls.append(checked,empty)
    card.append(top,grid(item),controls)
    return card
  }
  function emptyNote(){
    if(!ready())return '未连接到本机只读星图，无法预测坐标。仍可通过符文键盘整理门码。'
    if(!report)return '输入门码并开始定位，这里会按布局显示候选坠毁点。'
    if(report.state==='failed')return report.reason||'定位未完成，请稍后重试。'
    if(report.counts[shape]&&$('scNatural').checked)return names[shape]+' 暂无天然 S 级，取消勾选可查看全部初始等级。'
    if(task)return modes[report.state]+'，发现'+names[shape]+'后会在这里显示。'
    const scope=report.state==='cancelled'?'扫描已停止。已检查的 ':'本星球全部 '
    const other=tabs.filter(t=>report.counts[t]).map(t=>names[t])
    return scope+number(report.scanned)+' 个候选点中未发现'+names[shape]+'。'+
      (other.length?'可切换查看 '+other.join(' / ')+'。':'')
  }
  function render(force=false){
    const results=$('scResults')
    const signature=[report?.state,shape,report?.counts[shape],$('scSort').value,$('scNatural').checked].join('/')
    if(!force&&lastView===signature)return
    lastView=signature
    const natural=$('scNatural').checked
    const entries=[]
    for(const item of report?.items||[]){
      if(item.type!==shape||(natural&&item.rank!=='S'))continue
      const key=item.lat+','+item.lon
      entries.push({key,item,marked:!!cards.get(key)?.dataset.mark})
    }
    if(!entries.length){
      results.replaceChildren(el('p',emptyNote(),'scHint'))
      return
    }
    const rank=$('scSort').value==='rank'
    entries.sort((a,b)=>Number(a.marked)-Number(b.marked)||
      (rank?ranks.indexOf(a.item.rank)-ranks.indexOf(b.item.rank):0))
    const list=entries.slice(0,visible).map(({key,item})=>{
      if(!cards.has(key))cards.set(key,resultCard(item))
      return cards.get(key)
    })
    if(entries.length>visible){
      more??=button(null,()=>{visible+=pageSize;render(true)},'scMore')
      put(more,'查看更多坐标 · 已显示 '+visible+' / '+entries.length)
      list.push(more)
    }
    const wanted=new Set(list)
    for(const node of Array.from(results.children))if(!wanted.has(node))node.remove()
    let before=results.firstElementChild
    for(const card of list){
      if(card!==before)results.insertBefore(card,before)
      before=card.nextElementSibling
    }
  }
  function select(type){
    visible=pageSize
    shape=type
    for(const tab of $('scTabs').children){
      const chosen=tab.dataset.shape===shape
      tab.setAttribute('aria-selected',String(chosen))
      tab.tabIndex=chosen?0:-1
      if(chosen)$('scResults').setAttribute('aria-labelledby',tab.id)
    }
    $('scResults').scrollTop=0
    render(true)
  }
  function update(data){
    report=data
    const finished=['done','failed','cancelled'].includes(data.state)
    if(finished)task=null
    if(data.portal===portal){
      if(data.hit)confirmed(data.hit)
      else if(data.state==='failed')planet(data.reason,true)
      else if(data.state==='cancelled'&&preview!==portal)planet('已停止，可重新核验')
    }
    status()
    put($('scAddress'),data.portal)
    put($('scCount'),number(data.scanned)+' / '+(data.total?number(data.total):'—'))
    put($('scTime'),'耗时 '+data.elapsed.toFixed(1)+' 秒')
    $('scProgress').max=data.total||1
    $('scProgress').value=data.scanned
    if(!data.total&&!finished)$('scProgress').removeAttribute('value')
    for(const tab of $('scTabs').children)put(tab.querySelector('b'),data.counts[tab.dataset.shape])
    if(finished){
      buttons()
      select(tabs.find(t=>data.counts[t])||'square')
    }else render()
  }
  async function startScan(){
    if(task||$('scStart').disabled)return
    const run=task={portal,stopping:false}
    const empty={portal,state:'checking',scanned:0,total:0,elapsed:0,
      counts:{square:0,T:0,L:0,trio:0},items:[]}
    clearTimeout(checkTimer)
    buttons()
    cards.clear()
    $('scNatural').checked=false
    update(empty)
    select('square')
    try{
      let data=await api('scStart',{portal:run.portal})
      while(task===run){
        update(data)
        if(task!==run)return
        if(!run.stopping)await new Promise(resolve=>setTimeout(resolve,135))
        data=await api(run.stopping?'scCancel':'scStatus',{ticket:data.ticket})
      }
    }catch(e){
      if(task===run)update({...report,state:'failed',reason:e.message})
    }
  }
  function open(code){
    switchPage('scPage','scTab')
    if(!$('scKeys').childElementCount){
      keyboard()
      select('square')
    }
    change(code??portal)
    if(code)window.scrollTo(0,0)
    if(model&&fitPending)redraw()
  }
  function setup(){
    $('scTab').onclick=()=>open()
    $('scCode').oninput=e=>{
      const input=e.target
      change(input.value,input.value.slice(0,input.selectionStart).replace(/\s/g,'').length)
    }
    $('scCode').onkeydown=e=>{if(e.key==='Enter')startScan()}
    $('scPaste').onclick=async()=>{
      try{change(await navigator.clipboard.readText())}
      catch{
        $('scCode').select()
        tell('无法读取剪贴板，请按 Ctrl + V 粘贴。')
      }
    }
    $('scBack').onclick=()=>change(portal.slice(0,-1))
    $('scClear').onclick=()=>{change('');$('scCode').focus()}
    $('scReset').onclick=fit
    $('scStart').onclick=startScan
    $('scStop').onclick=()=>{
      if(task){task.stopping=true;buttons()}
    }
    for(const tab of $('scTabs').children){
      tab.onclick=()=>select(tab.dataset.shape)
      tab.onkeydown=e=>{
        if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return
        e.preventDefault()
        const i=tabs.indexOf(shape)+(e.key==='ArrowRight'?1:-1)
        const n=e.key==='Home'?0:e.key==='End'?tabs.length-1:(i+tabs.length)%tabs.length
        select(tabs[n])
        $('scTabs').children[n].focus()
      }
    }
    $('scSort').onchange=$('scNatural').onchange=()=>{
      visible=pageSize
      $('scResults').scrollTop=0
      render()
    }
  }
  return {setup,open}
})()
