'use strict'

// An address under edit, its preview and the active survey can be different.
// Preserve the survey across navigation, and bind each response to its owner.
const supercharge=(()=>{
  const names={square:'田字四联',T:'T 型四联',L:'L 型四联',Z:'Z 型四联',I:'一字四联',trio:'3+1 布局'}
  const tabs=Object.keys(names)
  const ranks='SABC'
  const modes={checking:'正在核验门码',preparing:'正在生成候选网格',running:'正在扫描候选坠毁点',
    done:'扫描完成',cancelled:'已停止扫描',failed:'定位未完成'}
  let portal='',galaxy=0,checkTimer,revision=0,preview=null,model,frame,fitPending=false
  let task=null,report=null,shape='square',blocked=false,lastView=''
  const cards=new Map()
  // Large terrestrial worlds can have thousands of matching layouts.
  // Rank the complete list, but create the 30-cell grids only when needed.
  const pageSize=96
  let visible=pageSize
  let more
  const ready=()=>init.source.scReady
  const offline=()=>init.source.reason||'增压定位需要本机只读游戏资源，当前来源不可用。'

  // User-facing dimensions start at 1. The engine uses 0..255. Older
  // Euclid hits may omit their index, so a portal alone is never a key.
  const sameTarget=data=>data?.portal===portal&&(data.galaxy??0)===galaxy
  function status(){
    const previous=!task&&report&&!sameTarget(report)
    const title=report?modes[report.state]:ready()?'等待定位':'定位不可用'
    put($('scStatus'),(previous?'上次定位 · ':'')+title)
    for(const tab of $('scTabs').children){
      const value=report&&!sameTarget(report)?'—':report?.counts[tab.dataset.shape]??0
      put(tab.querySelector('b'),value)
    }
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
    preview=null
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
    if(!sameTarget(hit)||sameTarget(preview))return
    preview=hit
    blocked=false
    buttons()
    const system=hit.starType===4?'紫色星系 · 需解锁 · ':
      hit.anomaly===1?'阿特拉斯星系 · ':hit.anomaly===3?'黑洞星系 · ':''
    planet(system+'第 '+hit.planetIndex+' 颗天体'+biomeLabel(hit))
    const note=$('scModelNote'),turn=revision
    if(!nativeReady()){put(note,'原生模型不可用');return}
    put(note,'正在读取目标飞船…')
    try{
      const data=await packet({doc:candidate(hit,'flight')},'card')
      if(turn!==revision||preview!==hit)return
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
  async function check(target,turn){
    try{
      const hit=await api('scCheck',target)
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
  function change(raw,caret,dimension=galaxy){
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
    $('scGalaxy').value=String(dimension)
    if(portal===value&&galaxy===dimension&&!blocked&&$('scSlots').children.length)return
    clearTimeout(checkTimer)
    portal=value
    galaxy=dimension
    const turn=++revision
    blocked=false
    slots()
    buttons()
    status()
    if(report)render()
    clearPreview()
    if(!ready())return planet(offline(),true)
    if(value.length<12)return planet(value?'还需 '+(12-value.length)+' 位符文':'填满门码后自动核验天体')
    if(sameTarget(report)&&report.hit)return confirmed(report.hit)
    planet('正在核验门码…')
    if(!sameTarget(task))checkTimer=setTimeout(()=>check({portal,galaxy},turn),180)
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
    const empty=button('现场无船',()=>mark('empty'),'scEmpty')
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
    if(report.state==='done'&&!report.scanned)return '该星球暂未检测到可定位的拦截机坠毁点，请换一颗不谐星球。'
    const scope=report.state==='cancelled'?'扫描已停止。已检查的 ':'本星球全部 '
    const other=tabs.filter(t=>report.counts[t]).map(t=>names[t])
    return scope+number(report.scanned)+' 个候选点中未发现'+names[shape]+'。'+
      (other.length?'可切换查看 '+other.join(' / ')+'。':'')
  }
  function render(force=false){
    const results=$('scResults')
    const elsewhere=report&&!sameTarget(report)
    const signature=[elsewhere,report?.state,shape,report?.counts[shape],$('scSort').value,$('scNatural').checked].join('/')
    if(!force&&lastView===signature)return
    lastView=signature
    if(elsewhere){
      const text=task?'正在扫描其他目标，可等待完成或停止后重新定位。':'维度或门码已变更，点击「开始定位」扫描当前目标。'
      results.replaceChildren(el('p',text,'scHint'))
      return
    }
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
    if(sameTarget(data)){
      if(data.hit)confirmed(data.hit)
      else if(data.state==='failed')planet(data.reason,true)
      else if(data.state==='cancelled'&&!sameTarget(preview))planet('已停止，可重新核验')
    }
    status()
    put($('scAddress'),'第 '+((data.galaxy??0)+1)+' 维 · '+data.portal)
    put($('scCount'),number(data.scanned)+' / '+(data.total?number(data.total):'—'))
    put($('scTime'),'耗时 '+data.elapsed.toFixed(1)+' 秒')
    $('scProgress').max=data.total||1
    $('scProgress').value=data.scanned
    if(!data.total&&!finished)$('scProgress').removeAttribute('value')
    if(finished){
      buttons()
      select(tabs.find(t=>data.counts[t])||'square')
    }else render()
  }
  async function startScan(){
    if(task||$('scStart').disabled)return
    const target={portal,galaxy}
    const run=task={...target,stopping:false}
    const empty={...target,state:'checking',scanned:0,total:0,elapsed:0,
      counts:Object.fromEntries(tabs.map(type=>[type,0])),items:[]}
    clearTimeout(checkTimer)
    buttons()
    cards.clear()
    $('scNatural').checked=false
    update(empty)
    select('square')
    try{
      let data=await api('scStart',target)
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
    // Search and library links always originate in Euclid.
    if(code)change(code,null,0)
    else change(portal)
    if(code)window.scrollTo(0,0)
    if(model&&fitPending)redraw()
  }
  function setup(){
    $('scTab').onclick=()=>open()
    const selectGalaxy=$('scGalaxy')
    const common=new Set(Array.from(selectGalaxy.options,o=>Number(o.value)))
    const others=$('scOtherGalaxies')
    for(let i=0;i<256;i++)if(!common.has(i))others.append(new Option((i+1)+' 维',String(i)))
    selectGalaxy.onchange=()=>change(portal,null,Number(selectGalaxy.value))
    // Native type-ahead matches prefixes and skips repeated digits. Let
    // players jump directly to e.g. dimension 115 from any selection.
    let digits='',lastKey=0
    selectGalaxy.onblur=()=>{digits=''}
    selectGalaxy.onkeydown=e=>{
      if(e.key==='Enter'&&digits){e.preventDefault();digits='';return}
      if(!/^[0-9]$/.test(e.key)||e.ctrlKey||e.altKey||e.metaKey){digits='';return}
      e.preventDefault()
      if(e.timeStamp-lastKey>1000||digits.length===3)digits=''
      lastKey=e.timeStamp
      digits+=e.key
      const n=Number(digits)
      if(n>=1&&n<=256)change(portal,null,n-1)
      else if(n>256){digits='';tell('请输入 1–256 之间的维度编号。')}
    }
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
  return {setup,open,grid}
})()
