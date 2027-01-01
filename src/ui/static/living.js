'use strict'

// Living designs are standalone snapshots. Only the camera, glyph controls and
// S-class grid renderer are shared with the Sentinel editor.
const living=(()=>{
  const strict=['square','T','Z','L','I']
  const names={all:'全部',strict:'严格四联',square:'田字',T:'T 型',Z:'Z 型',L:'L 型',I:'一型',trio:'3+1',other:'其他布局'}
  const title=s=>names[s]+(strict.includes(s)?'四联':'')
  const statusName={running:'扫描中',paused:'已暂停',cancelled:'已停止',done:'已完成',error:'受阻'}
  const pages={work:'bioWorkshop',searchTab:'bioSearch',scTab:'bioLocator',projectsTab:'bioProjectPage',libraryTab:'bioLibrary'}
  const active=()=>$('shipType').value==='living'
  const online=()=>nativeReady()&&init.source.status==='ready'
  const unavailable=()=>init.source.reason||'请先配置独立引擎及本机游戏目录。'
  const feedback=text=>{
    const box=$('bioFeedback')
    if(box&&$('bioArchive').open)put(box,text)
    else tell(text)
  }
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
  function control(id,fn){
    const b=typeof id==='string'?$(id):id
    b.onclick=async e=>{
      if(b.disabled||b.dataset.busy)return
      b.dataset.busy='1'
      try{await fn(b,e)}catch(error){feedback(error.message)}
      finally{delete b.dataset.busy}
    }
    return b
  }
  function action(text,fn,cls,id){
    const b=button(text,null,cls)
    if(id)b.id=id
    return control(b,fn)
  }
  function copy(label,text,done=feedback){
    return action(label,async()=>{
      try{await navigator.clipboard.writeText(text);done('已复制 '+text)}
      catch{done('复制失败，请选中文字手动复制。')}
    },'bioCopy')
  }
  function setupShape(id){
    const pane=$(id+'Filter')
    const label=el('label')
    const check=el('input')
    check.type='checkbox';check.id=id+'Only'
    const menu=el('div',null,'shapeOptions')
    menu.id=id+'Shapes'
    check.setAttribute('aria-controls',menu.id)
    check.autocomplete='off'
    label.append(check,'只要四联增压')
    menu.hidden=true
    for(const key of strict){
      const item=el('label'),tick=el('input')
      tick.type='checkbox'
      tick.value=key
      tick.onchange=()=>{
        if(!menu.querySelector(':checked')){
          tick.checked=true
          tell('请至少保留一种形状。想看全部船型，可取消「只要四联增压」。')
        }
      }
      item.append(tick,names[key])
      menu.append(item)
    }
    check.onchange=()=>{
      menu.hidden=!check.checked
      for(const input of menu.querySelectorAll('input'))input.checked=check.checked
    }
    pane.append(label,menu)
  }
  const shapes=id=>$(id+'Only').checked?Array.from($(id+'Shapes').querySelectorAll('input:checked'),n=>n.value):[]
  const finding=keys=>'正在随机寻找'+(keys.length===5?'任意严格':'【'+keys.map(k=>names[k]).join('、')+'】')+'四联…'
  function coords(h){
    return [h.lat,h.lon].map(x=>(x>0?'+':'')+x.toFixed(3)).join(', ')
  }
  function sentinelSite(site,notify){
    const box=el('section',null,'siteSummary')
    box.dataset.shape=site.shape
    const address=el('div',null,'bioLine')
    address.append(el('b',title(site.shape)),el('span','初始 '+site.rank+' 级'))
    const route=el('div',null,'bioLine')
    route.append(el('code',coords(site)),copy('复制坐标',coords(site),notify))
    box.append(address,route,supercharge.grid(site),el('small','实心为初始槽，描边为升 S 新增槽。候选点可能因海洋或陡坡未刷船。'))
    return box
  }
  function egg(parent){
    const guide=el('details',null,'bioGuide')
    const summary=el('summary','虚空蛋提船指南')
    summary.append(el('span','已完成首次《诞星》 · 未激活的虚空蛋 · 10,000 纳米星团'))
    const list=el('ol')
    for(const line of [
      '在网络设置里关闭多人联机。第一次使用虚空蛋的玩家，请先完成《诞星》主线。',
      '在距离目标 4,000 光年以上或另一维度脉冲飞行，激活虚空蛋，接受宿主任务。先别去原任务点。',
      '在目标维度通过传送门抵达指定星球，飞到经纬度处。地上出现普通机械失事船属正常现象。下船建立恢复点。',
      '在任务日志中选中《诞星》，点击「使用附近建筑重启任务」。若没有立刻变成生物船，可读取刚才的恢复点重试。不想要这艘船可以拒绝，取回虚空蛋。'
    ])list.append(el('li',line))
    guide.append(summary,list)
    parent.append(guide,el('small','离线定位跳过海洋、陡坡等地形判定，现场可能没有船。星球大气和光照会影响颜色与发光效果。','bioLimitNote'))
  }

  let catalogue,loading,draft,bid=null,revision=0
  let saved={blueprints:[],projects:[],favorites:[]}
  let step='parts',slot='',studio,target,blueprint=null
  const undo=[]
  function snapshot(doc){
    const {name,selections,colours,seed,variant,summary,rules,cockpitVisible}=doc
    return clone({name:name||'生物飞船',selections,colours,seed,variant,summary,rules:rules||{},cockpitVisible})
  }
  const current=doc=>({...Object.fromEntries(doc.selections.map(x=>[x.path,x.optionId])),...doc.colours})
  function rowsOf(doc){
    const map=current(doc)
    return (catalogue?.rows||[]).filter(r=>Object.entries(r.requires||{}).every(([p,v])=>map[p]===v))
  }
  const choice=(row,doc)=>row.options.find(o=>o.optionId===current(doc)[row.path])
  const hiddenCockpit=(row,doc)=>row.kind==='colour'&&doc.cockpitVisible===false&&row.path.includes('Cockpit')
  const rulesOf=doc=>Object.entries(doc?.rules||{}).filter(([,mode])=>mode==='must'||mode==='prefer')
  const ruleCount=doc=>{
    const list=rulesOf(doc),n=list.filter(([,m])=>m==='must').length
    return '必须 '+n+' 项　·　偏好 '+(list.length-n)+' 项'
  }
  const score=hit=>hit.score==null?'':'偏好 '+Math.round(hit.score*100)+'%'
  function swatch(row,doc,full=false){
    const option=choice(row,doc)
    const chip=el('span',null,'bioChip')
    const dot=el('i')
    chip.dataset.channel=row.path
    if(option?.hex)dot.style.backgroundColor=option.hex
    const hidden=hiddenCockpit(row,doc)
    const colour=option?.tone||option?.name||'色号 '+doc.colours[row.path]
    chip.append(dot,el('span',row.name+' '+colour+(hidden?' · 未显色':'')+(full?' '+(option?.hex||''):'')))
    chip.title=hidden?'驾驶舱原生色号 · 当前纹理隐藏':[option?.name,option?.hex].filter(Boolean).join(' · ')
    return chip
  }
  function colours(h,full=false){
    const pane=el('div',null,'bioColours')
    for(const row of rowsOf(h).filter(r=>r.kind==='colour'))pane.append(swatch(row,h,full))
    if(!pane.childElementCount)pane.append(el('small','原生色板暂不可用'))
    return pane
  }

  // Keep only the active meshes. Discard stale replies on page, pose or draft changes.
  function stage(canvas,toggle,pick=()=>{}){
    const note=canvas.parentElement.querySelector('.bioNote')
    let serial=0,model=null,frame=0,doc,flying=true,needsFit=false
    function paint(){
      if(!frame)frame=requestAnimationFrame(()=>{
        frame=0
        if(!model||!canvas.clientWidth||!canvas.clientHeight)return
        if(needsFit){needsFit=false;shipCards.fit(model)}
        model.draw()
      })
    }
    function reset(){
      if(!model||!model.faces.length)return
      model.snap(camera())
      needsFit=true
    }
    async function show(next,fit=true){
      const turn=++serial
      doc=next
      if(!model)model=new Scene(canvas,camera(),paint,pick)
      if(!nativeReady()||!doc){
        model.display({mesh:{batches:[]}})
        put(note,!nativeReady()?'请先选择兼容的本机游戏目录。':'请先选择蓝图')
        return
      }
      delete canvas.dataset.pose
      delete canvas.dataset.seed
      toggle.disabled=true
      put(note,'')
      try{
        const data=await api('bioMesh',{doc:snapshot(doc),flying})
        if(turn!==serial)return
        if(!data.batches?.length)throw Error('当前模型没有可用网格')
        model.display({mesh:data})
        needsFit=fit
        if(canvas.clientWidth&&canvas.clientHeight){
          if(needsFit){shipCards.fit(model);needsFit=false}
          model.draw()
        }
        canvas.dataset.pose=flying?'flight':'parked'
        canvas.dataset.seed=doc.seed||''
        put(toggle,flying?'切到停泊':'切到飞行')
      }catch(e){
        if(turn!==serial)return
        model.display({mesh:{batches:[]}})
        put(note,e.message)
      }finally{if(turn===serial)toggle.disabled=false}
    }
    toggle.onclick=()=>{flying=!flying;show(doc)}
    function close(){
      serial++
      if(model){
        model.motion.stop()
        model.observer.disconnect()
        model=null
      }
      if(frame)cancelAnimationFrame(frame)
      frame=0
    }
    return {show,reset,close,view:angles=>model?.transition({yaw:angles[0],pitch:angles[1]})}
  }
  async function ensureCatalogue(){
    if(catalogue||!nativeReady())return
    loading??=api('bioInit')
    try{
      const result=await loading
      if(catalogue)return
      catalogue=result
      catalogue.presets.forEach((d,i)=>$('bioPreset').add(new Option(d.name,String(i))))
      if(!draft){
        draft=snapshot(catalogue.presets[0])
        $('bioName').value=draft.name
      }
    }finally{loading=null}
  }

  function loadDraft(doc,id=null){
    revision++
    draft=snapshot(doc)
    bid=id
    undo.length=0
    step='parts'
    slot=''
    $('bioName').value=draft.name
    if(!$('bioWorkshop').hidden)renderDraft(true)
  }
  function useDesign(doc,id=null){
    loadDraft(doc,id)
    visit('work')
  }
  function remember(){
    if(undo.length===32)undo.shift()
    undo.push(clone(draft))
  }
  function setStep(value){
    if(!draft)return
    step=value
    renderDraft()
    $('bioWorkshop').querySelector('.bioScroll').scrollTop=0
  }
  function partFocus(path){
    const row=rowsOf(draft).find(r=>r.path===path)
    if(!row)return
    slot=path
    setStep(row.kind==='colour'?'paint':'parts')
  }
  function setRule(path,mode){
    revision++
    remember()
    if(mode==='any')delete draft.rules[path]
    else draft.rules[path]=mode
    renderDraft()
  }
  function setBusy(busy){
    for(const id of ['bioSave','bioCopy','bioToSearch','bioNext','bioRandom','bioNew','bioPreset','bioUndo'])$(id).disabled=busy||!draft
    $('bioWorkshop').querySelector('.bioAside').inert=busy
    $('bioUndo').disabled=busy||!undo.length
  }
  async function assemble(next,fit){
    const turn=++revision
    setBusy(true)
    try{
      const result=await api('bioDesign',{doc:next})
      if(turn!==revision)return
      remember()
      draft=snapshot(result)
      draft.name=$('bioName').value
      const allowed=new Set(rowsOf(draft).map(r=>r.path))
      for(const key of Object.keys(draft.rules))if(!allowed.has(key))delete draft.rules[key]
      renderDraft(true,fit)
    }finally{if(revision===turn)setBusy(false)}
  }
  function choose(row,o){
    const next=clone(draft)
    if(row.kind==='part'){
      const map={...current(draft),[row.path]:o.optionId}
      next.selections=next.selections.map(s=>s.path===row.path?{path:s.path,optionId:o.optionId}:s)
      next.selections=next.selections.filter(s=>catalogue.rows.find(r=>r.path===s.path)&&
        Object.entries(catalogue.rows.find(r=>r.path===s.path).requires||{}).every(([p,v])=>map[p]===v))
      for(const path of Object.keys(next.rules)){
        if(!next.selections.some(s=>s.path===path)&&!(path in next.colours))delete next.rules[path]
      }
    }else next.colours[row.path]=o.optionId
    return assemble(next,row.kind==='part')
  }
  function drawRulesFor(r,option){
    const box=$('bioRules')
    const hidden=hiddenCockpit(r,draft)
    if(option.note)box.append(el('p',option.note,'warn'))
    box.append(el('p',hidden?'驾驶舱原生色号 · 当前纹理隐藏。切换色号不会改变这艘船的驾驶舱外观。':
      '点选只改变预览。想按这项找船，请设置寻船条件。'))
    const items=el('div',null,'row')
    for(const [mode,label] of [['must',option.empty?'必须留空':'必须有'],['prefer',option.empty?'最好留空':'最好有'],['any','无所谓']]){
      const b=button(label,()=>setRule(r.path,mode))
      b.disabled=hidden&&mode==='must'
      b.dataset.mode=mode
      b.classList.toggle('on',(draft.rules[r.path]||'any')===mode)
      b.setAttribute('aria-pressed',String(b.classList.contains('on')))
      items.append(b)
    }
    box.append(items)
  }
  function showRules(doc,box,editable=false){
    box.replaceChildren()
    const rules=rulesOf(doc)
    if(!rules.length)box.append(el('small','未限制外观和配色。仅按选中的增压布局寻找。'))
    for(const [path,mode] of rules){
      const r=catalogue?.rows.find(row=>row.path===path)
      if(!r)continue
      const item=el('div',null,'bioRule')
      item.append(el('b',mode==='must'?'必须':'偏好'),el('span',r.name+' · '+(choice(r,doc)?.name||'未装')))
      if(editable)item.append(button('修改',()=>partFocus(path)),button('移除',()=>setRule(path,'any')))
      box.append(item)
    }
  }
  function renderDraft(update=false,fit=true){
    if(!draft||!catalogue)return
    const tree=$('bioTree'),opts=$('bioOptions'),rules=$('bioRules'),summary=$('bioSummary')
    for(const box of [tree,opts,rules,summary])box.replaceChildren()
    const review=step==='rules'
    const paint=step==='paint'
    for(const b of $('bioSteps').children)b.setAttribute('aria-pressed',String(step===b.dataset.step))
    $('bioName').disabled=false
    $('bioCopy').hidden=!bid
    put($('bioSave'),bid?'更新蓝图':'保存蓝图')
    $('bioPrev').disabled=step==='parts'
    put($('bioNext'),review?'去联合寻船 →':'下一步 →')
    put($('bioRuleCount'),ruleCount(draft))
    setBusy(false)
    if(review){
      put($('bioSlot'),'复核寻船条件')
      showRules(draft,summary,true)
      const actions=el('div',null,'row')
      actions.append(button('按当前部件锁定',()=>{
        remember()
        for(const r of rowsOf(draft))if(r.kind==='part'&&r.options.length>1)draft.rules[r.path]='must'
        renderDraft()
      }),button('清除条件',()=>{remember();draft.rules={};renderDraft()}))
      summary.append(actions,el('p','严格要求越多，找到的船越少。建议只锁头型、喷口或主色，把其余条件设为「最好有」。'))
    }else{
      const list=rowsOf(draft).filter(r=>r.kind===(paint?'colour':'part')&&r.options.length>1)
      const row=list.find(r=>r.path===slot)||list[0]
      if(!row)throw Error('找不到可编辑部件，请核对游戏版本。')
      slot=row.path
      for(const r of list){
        const on=r.path===slot
        const b=button(null,()=>{slot=r.path;renderDraft()},on?'on':'')
        b.dataset.path=r.path
        b.append(el('span',r.name+(draft.rules[r.path]==='must'?' · 必须':draft.rules[r.path]==='prefer'?' · 偏好':'')))
        const selected=choice(r,draft)
        const sub=el('small',selected?.name||'未装')
        if(selected?.hex){
          const i=el('i')
          i.style.backgroundColor=selected.hex
          sub.prepend(i)
        }
        b.append(sub)
        tree.append(b)
      }
      const selected=choice(row,draft)
      put($('bioSlot'),row.name)
      opts.classList.toggle('palette',paint)
      for(const o of row.options){
        const b=action(null,()=>choose(row,o),selected===o?'on':'')
        b.dataset.option=o.optionId
        b.setAttribute('aria-pressed',String(selected===o))
        if(o.hex){
          const dot=el('i')
          dot.style.backgroundColor=o.hex
          b.title=o.name+' · '+o.hex
          b.append(dot)
        }
        b.append(el('span',o.name))
        opts.append(b)
      }
      drawRulesFor(row,selected||{})
      if(selected?.hex)summary.append(swatch(row,draft,true))
    }
    summary.append(el('p',draft.summary||'','bioCaption'))
    if(update)studio.show(draft,fit)
  }
  async function save(copy){
    const doc=snapshot(draft)
    doc.name=$('bioName').value.trim()
    if(!doc.name){$('bioName').focus();throw Error('请先给蓝图起个名字。')}
    const id=copy?null:bid
    const turn=revision
    const result=await api('bioSave',{doc,...(id?{id}:{})})
    if(turn===revision){
      bid=result.id
      draft.name=doc.name
      renderDraft()
    }
    tell('已保存生物飞船蓝图「'+doc.name+'」')
  }
  function workshop(){
    studio=stage($('bioModel'),$('bioPose'),partFocus)
    for(const key of Object.keys(views))$('bioCamera').add(new Option(key,key))
    $('bioCamera').onchange=e=>studio.view(views[e.target.value])
    $('bioReset').onclick=()=>{$('bioCamera').selectedIndex=0;studio.reset()}
    for(const b of $('bioSteps').children)b.onclick=()=>setStep(b.dataset.step)
    $('bioPrev').onclick=()=>setStep(step==='rules'?'paint':'parts')
    $('bioNext').onclick=()=>step==='rules'?$('bioToSearch').click():setStep(step==='parts'?'paint':'rules')
    $('bioNew').onclick=()=>loadDraft({...catalogue.presets[0],name:'新生物飞船',rules:{}})
    $('bioName').oninput=e=>{if(draft)draft.name=e.target.value}
    $('bioPreset').add(new Option('预设模板',''))
    $('bioPreset').onchange=e=>{
      if(e.target.value!=='')loadDraft(catalogue.presets[Number(e.target.value)])
      e.target.value=''
    }
    $('bioUndo').onclick=()=>{
      if(!undo.length)return
      revision++
      draft=undo.pop()
      draft.name=$('bioName').value
      renderDraft(true)
    }
    control('bioRandom',async()=>{
      const next=snapshot(draft)
      next.selections=[]
      const rows=[...catalogue.rows].sort((a,b)=>Object.keys(a.requires||{}).length-Object.keys(b.requires||{}).length)
      for(const row of rows){
        const map=current(next)
        if(!Object.entries(row.requires||{}).every(([p,v])=>map[p]===v))continue
        const o=row.options[Math.floor(Math.random()*row.options.length)]
        if(row.kind==='colour')next.colours[row.path]=o.optionId
        else next.selections.push({path:row.path,optionId:o.optionId})
      }
      next.rules={}
      await assemble(next,true)
    })
    control('bioSave',()=>save(false))
    control('bioCopy',()=>save(true))
    $('bioToSearch').onclick=()=>{blueprint=null;visit('searchTab')}
    $('bioName').disabled=true
    setBusy(true)
  }

  const galaxyName=d=>[...$('bioGalaxy').options].find(o=>Number(o.value)===d)?.text||'第 '+d+' 维'
  const planetName=h=>'第 '+(h.planet||h.portal[0])+' 颗天体'+(h.biomeName?' · '+h.biomeName:'')
  function slots(h){
    return supercharge.grid({initial:h.initial?.length?h.initial:h.final,added:[]})
  }
  const seedText=h=>h.seed.replace(/^0x/i,'').toUpperCase()
  function favorite(hit,archive=false){
    return action(archive?'直接收藏':'收藏',async b=>{
      await api('bioFavorite',{hit})
      b.disabled=true
      put(b,'已收藏')
      feedback('已存入生物飞船收藏夹')
    },'saveHit',archive?'bioFavorite':null)
  }
  function card(hit,against=null,library=false){
    const pane=el('section',null,'bioCard')
    Object.assign(pane.dataset,{id:hit.id,shape:hit.shape,lat:hit.lat.toFixed(3),lon:hit.lon.toFixed(3),seed:seedText(hit)})
    const top=el('div',null,'bioLine')
    const rating=el('small',score(hit))
    if(against&&!library){
      const tier=hit.score===1?'rainbow':hit.score===0?'purple':'gold'
      rating.dataset.tier=tier
      put(rating,{rainbow:'炫彩',gold:'金卡',purple:'紫卡'}[tier]+' '+score(hit))
    }
    top.append(el('b',title(hit.shape)),rating,el('span','天然 S 级'))
    const route=el('div',null,'bioLine')
    route.append(el('strong',coords(hit)),copy('复制坐标',coords(hit)))
    const portal=el('div',null,'bioLine')
    portal.append(el('code',hit.portal),el('small',galaxyName(hit.dimension)+' · '+planetName(hit)))
    const foot=el('div',null,'bioLine')
    const open=()=>archive(hit,against,false,library)
    foot.append(action('3D 预览',open,'bioPreview'))
    if(against||draft)foot.append(button('对照',()=>comparePair(hit,against||draft)))
    if(library)foot.append(action('移除收藏',async()=>{
      if(await askConfirmation('从收藏夹移除这艘生物飞船？')){
        await api('bioDelete',{id:hit.id,kind:'favorite'})
        visit('libraryTab')
      }
    }))
    else foot.append(favorite(hit))
    const seed=el('small','种子　'+seedText(hit),'bioSeed')
    pane.append(top,route,slots(hit),portal,el('p',hit.summary),colours(hit),seed,foot)
    pane.onclick=e=>{if(!e.target.closest('button')&&!getSelection().toString())open()}
    return pane
  }
  function comparePair(hit,against){
    if(!nativeReady())return feedback(unavailable())
    const dialog=$('bioCompareDialog'),cam=camera(),pair=[]
    const top=el('div',null,'cap')
    top.append(el('h3','生物飞船 · 同视角对照'),button('关闭',()=>dialog.close()))
    const row=el('div',null,'row')
    let frame=0,disposed=false,flying=true
    function redraw(){
      if(!frame&&!disposed)frame=requestAnimationFrame(()=>{frame=0;pair.forEach(p=>p.draw())})
    }
    function reset(){
      const area=bounds(pair.flatMap(p=>p.faces))
      if(area)pair[0].snap({...camera(),target:area.center,zoom:4.8/area.radius})
    }
    const docs=[against,hit]
    for(const [i,doc] of docs.entries()){
      const panel=el('div')
      const view=el('div',null,'viewport')
      const canvas=el('canvas')
      view.append(canvas,el('b',i?'候选飞船':'当前目标'))
      panel.append(view,colours(doc),el('p',doc.summary))
      row.append(panel)
      pair.push(new Scene(canvas,cam,redraw,()=>{}))
    }
    const line=el('div',null,'bioLine')
    const note=el('small')
    const pose=button('切到停泊',()=>{flying=!flying;show()})
    line.append(note,pose,button('复位',reset))
    const differences=rowsOf(against).filter(r=>current(against)[r.path]!==current(hit)[r.path])
    const info=el('p',differences.length?'差异部位　'+differences.map(r=>r.name).join('、'):'所选部件和原生色号一致，纹理细节可能随种子变化。')
    dialog.replaceChildren(top,row,info,line)
    dialog.showModal()
    async function show(){
      pose.disabled=true
      put(note,'载入真实外观…')
      try{
        const packets=await Promise.all(docs.map(d=>api('bioMesh',{doc:snapshot(d),flying})))
        if(disposed)return
        packets.forEach((mesh,i)=>pair[i].display({mesh}))
        reset()
        put(pose,flying?'切到停泊':'切到飞行')
        put(note,'拖动、平移与缩放会同步两侧视角')
      }catch(e){put(note,e.message)}
      finally{pose.disabled=false}
    }
    dialog.onclose=()=>{
      disposed=true
      if(frame)cancelAnimationFrame(frame)
      pair.forEach(p=>{p.motion.stop();p.observer.disconnect()})
      dialog.replaceChildren()
    }
    show()
  }
  let archiveModel=null,draw=null
  function clearArchive(){
    archiveModel?.close()
    archiveModel=null
    $('bioArchive').replaceChildren()
  }
  function archive(hit,against=null,lucky=false,library=false){
    const dialog=$('bioArchive')
    clearArchive()
    const top=el('div',null,'archiveBar')
    Object.assign(dialog.dataset,{shape:hit.shape,seed:seedText(hit)})
    top.append(el('h2',lucky?'生物船盲盒':'生物飞船档案'),el('b','天然 S 级　·　'+title(hit.shape)),
      el('span',score(hit),'spacer'),action('关闭',()=>dialog.close(),null,'bioClose'))
    const viewport=el('div',null,'archiveStage')
    const canvas=el('canvas')
    canvas.id='bioArchiveModel'
    const tools=el('div',null,'archiveTools')
    const pose=el('button','切到停泊')
    pose.id='bioArchivePose'
    tools.append(pose,button('复位',()=>archiveModel.reset()))
    viewport.append(canvas,tools,el('p',null,'bioNote'))
    const info=el('div',null,'archiveDetail')
    const place=el('section')
    const addr=el('div',null,'bioLine')
    addr.append(el('strong',galaxyName(hit.dimension)+'　·　'+planetName(hit)),copy(hit.portal+'　复制',hit.portal))
    place.append(addr,glyphs(hit.portal),el('p',hit.summary),colours(hit,true))
    const spec=el('section',null,'archiveParts')
    const route=el('div',null,'bioLine')
    route.append(el('strong',coords(hit)),copy('复制坐标',coords(hit)))
    spec.append(route,slots(hit),el('small','种子　'+seedText(hit),'bioSeed'))
    info.append(place,spec)
    const guide=el('div',null,'egg')
    egg(guide)
    const actions=el('div',null,'archiveActions')
    const msg=el('span',null,'archiveFeedback')
    msg.id='bioFeedback'
    actions.append(msg)
    if(draft||against)actions.append(action('对照设计',()=>comparePair(hit,against||draft),null,'bioCompare'))
    if(nativeReady())actions.append(action('拿去工坊微调',async()=>{
      if(!await askConfirmation('将替换当前生物船草稿。已保存的蓝图和寻船任务会保留。'))return
      dialog.close()
      useDesign({...hit,name:'生物船 '+hit.portal,rules:{}})
    },null,'bioImport'))
    if(!library)actions.append(favorite(hit,true))
    if(lucky)actions.append(action('再来一台',luckyDraw,'primary','bioAgain'))
    dialog.append(top,viewport,info,guide,actions)
    if(!dialog.open)dialog.showModal()
    dialog.scrollTop=0
    if(lucky&&animateDraw())viewport.classList.add('reveal')
    archiveModel=stage(canvas,pose)
    archiveModel.show(hit)
  }
  async function cancelLucky(){
    const run=draw
    if(!run)return
    draw=null
    try{
      const {id}=await run.request
      await api('bioCancel',{id})
      tell('已取消生物船盲盒')
    }catch(e){tell(e.message)}
    finally{$('bioLucky').disabled=!online()}
  }
  async function luckyDraw(){
    if(draw)return
    clearArchive()
    const run=draw={},dialog=$('bioArchive'),keys=shapes('bioLucky')
    const scan=el('div',null,'luckyScan')
    const title=keys.length?finding(keys):'正在随机寻找生物飞船…'
    const label=el('p',title)
    const close=action('取消查询',()=>dialog.close(),null,'bioLuckyCancel')
    scan.append(el('div',null,'scanRing'),el('h2','生物船盲盒'),label,close)
    dialog.append(scan)
    if(!dialog.open)dialog.showModal()
    $('bioLucky').disabled=true
    try{
      run.request=api('bioLucky',{dimension:Number($('bioDimension').value),shapes:keys})
      const {id}=await run.request
      while(draw===run&&dialog.open){
        const result=await api('bioStatus',{id,limit:1})
        if(draw!==run||!dialog.open)return
        if(result.status==='done'&&result.items.length){
          archive(result.items[0],null,true)
          return
        }
        if(result.status!=='running')throw Error(result.error||'没有找到符合条件的普通失事点')
        put(label,title+'　'+number(result.planets)+' 颗星球 · '+number(result.scanned)+' 个失事点')
        await wait(60)
      }
    }catch(e){
      if(draw===run)scan.replaceChildren(el('h2','本次查询未完成'),el('p',e.message),button('关闭',()=>dialog.close()))
    }finally{
      if(run===draw&&dialog.open){
        draw=null
        $('bioLucky').disabled=!online()
      }
    }
  }

  const pageSize=24
  const scan={pane:'bioLocator',grid:'bioResults',nav:'bioResultNav',shape:'square',offset:0,turn:0}
  const hunt={pane:'bioSearch',grid:'bioHits',nav:'bioHitNav',shape:'all',offset:0,turn:0}
  let mode='fixed',backgroundTimer
  const runningTask=()=>saved.projects.find(p=>p.status==='running')
  const searching=()=>!!runningTask()||!!hunt.starting
  const continuous=r=>r.mode==='continuous'
  const modeLabel=r=>continuous(r)?'自动连抽':'指定星系数'
  // Living cards only fetch a mesh on demand. Keep automatic Sentinel thumbnail
  // generation deferred too, even if the player switches ships mid-search.
  function trackActivity(){
    clearTimeout(backgroundTimer)
    shipCards.setSearching(searching()||starting||activeCount()>0)
    const current=runningTask()
    if(!current||(!$(hunt.pane).hidden&&hunt.id===current.id))return
    backgroundTimer=setTimeout(async()=>{
      try{
        const report=await api('bioStatus',{id:current.id,limit:1})
        if(current!==runningTask()||(!$(hunt.pane).hidden&&hunt.id===current.id))return
        current.status=report.status
        if(!$(hunt.pane).hidden&&current.status!=='running')refreshRun(hunt)
      }finally{trackActivity()}
    },2000)
  }
  function selectMode(value){
    mode=value
    const auto=mode==='continuous'
    for(const b of $('bioMode').children)b.setAttribute('aria-pressed',String(b.dataset.mode===mode))
    $('bioLimitField').hidden=auto
    $('bioStopField').hidden=!auto
    put($('bioStart'),auto?'开始自动连抽':'发起联合寻船')
  }
  function telemetry(r){
    const running=r.status==='running'
    const measured=r.speed??(r.elapsed>0?r.scanned/r.elapsed:null)
    put($('bioSpeed'),Number.isFinite(measured)?measured.toFixed(1):'—')
    put($('bioSpeed5'),running&&Number.isFinite(r.speed5)?r.speed5.toFixed(1):'—')
    const live=running&&r.threads>0
    const limited=live&&r.threads<r.targetThreads&&r.memoryThreadLimit<r.targetThreads
    put($('bioThreads'),live?r.threads:'—')
    $('bioThreads').classList.toggle('warn',!!limited)
    if(limited)return '内存余量有限，已从 '+r.targetThreads+' 调至 '+r.threads+' 线程。'
    if(running&&r.load&&r.load!==$('bioLoad').value)return '正在切换负载，进度保留。'
    return ''
  }
  const hint=(container,text)=>$(container).replaceChildren(el('p',text,'bioEmpty'))
  function displayTabs(report){
    const counts=report?.counts||{}
    for(const b of $('bioTabs').children){
      const k=b.dataset.shape
      b.setAttribute('aria-pressed',String(k===scan.shape))
      const n=k==='strict'?strict.reduce((a,s)=>a+(counts[s]||0),0):k==='all'?report?.scanned:counts[k]
      put(b.querySelector('b'),number(n))
    }
  }
  function showStatus(run,r){
    const running=r.status==='running'
    if(run===scan){
      put($('bioCount'),statusName[r.status]+' · '+number(r.scanned)+' 个候选点')
      put($('bioAddress'),r.portal+'　'+(r.biomeName||'')+'　'+(r.elapsed||0).toFixed(2)+' 秒')
      displayTabs(r)
      $('bioLocate').hidden=running
      $('bioStop').hidden=!running
      enableLocate()
    }else{
      const done=r.systems??r.processed??0
      const auto=continuous(r)
      const meter=$('bioProgress').querySelector('progress')
      if(auto&&running)meter.removeAttribute('value')
      else{
        meter.max=auto?1:r.limit||1
        meter.value=auto?Number(r.status==='done'):done
      }
      const progress=auto?'自动连抽 · '+number(r.visitedSystems??done):number(done)+' / '+number(r.limit)
      put($('bioCounts'),[statusName[r.status],progress+' 星系',number(r.planets)+' 颗星',
        number(r.scanned)+' 点','命中 '+number(r.hits)].join('　'))
      const loadNotice=telemetry(r)
      $('bioPause').hidden=!running
      $('bioResume').hidden=!['paused','error'].includes(r.status)
      const item=saved.projects.find(p=>p.id===run.id)
      if(item)item.status=r.status
      const other=saved.projects.some(p=>p.id!==run.id&&p.status==='running')
      $('bioResume').disabled=!online()||other
      $('bioCancel').disabled=!running&&r.status!=='paused'
      $('bioStart').disabled=!online()||running||other||!!hunt.starting
      const stop=auto?[...$('bioStopRule').options].find(o=>o.value===r.stopRule)?.text:''
      const next=running?'逐颗星球结算。暂停后从上次结算处继续。':
        r.status==='paused'?'已保存进度。恢复时沿用原条件，从上次结算处继续。':'左侧条件用于发起新任务。'
      const skipped=r.skipped?'已跳过 '+number(r.skipped)+' 颗无失事点的星球。':''
      put($('bioHint'),r.error||[loadNotice,stop&&running?stop+'。':'',next,skipped].join(''))
      trackActivity()
    }
  }
  function showItems(run,r){
    const grid=$(run.grid)
    const items=r.items||[]
    const total=r.filtered??items.length
    const signature=JSON.stringify([r.id,r.status,r.error,run.offset,run.shape,items.map(i=>[i.id,i.seed])])
    if(run.signature!==signature){
      run.signature=signature
      if(items.length){
        const old=new Map([...grid.children].map(c=>[c.dataset.id,c]))
        const nodes=items.map(hit=>old.get(hit.id)||card(hit,r.doc))
        for(const node of old.values())if(!nodes.includes(node))node.remove()
        nodes.forEach((node,i)=>{
          if(node!==grid.children[i])grid.insertBefore(node,grid.children[i]||null)
        })
      }else hint(run.grid,r.error||r.note||(
        r.status==='running'?'正在逐颗核验星球与候选点…':run===hunt?'当前任务还没有符合全部条件的候选船。':'本星球未发现该布局，可切换其他分类查看。'))
    }
    const nav=$(run.nav)
    if(!total){nav.replaceChildren();return}
    if(!nav.firstChild){
      const go=n=>{
        run.offset=Math.max(0,n)
        refreshRun(run)
        nav.closest('.bioTitle').scrollIntoView({block:'start'})
      }
      nav.append(button('上一页',()=>go(run.offset-pageSize)),el('small'),button('下一页',()=>go(run.offset+pageSize)))
    }
    nav.firstChild.disabled=!run.offset
    nav.lastChild.disabled=run.offset+pageSize>=total
    put(nav.querySelector('small'),(1+Math.floor(run.offset/pageSize))+' / '+Math.ceil(total/pageSize))
  }
  function clearRun(run,id=null){
    clearTimeout(run.timer)
    run.turn++
    run.id=id
    run.report=null
    run.offset=0
    run.shape=run===hunt?'all':'square'
    run.auto=run===scan
    run.signature=null
    $(run.nav).replaceChildren()
    $(run.grid).replaceChildren()
  }
  async function refreshRun(run){
    if(!run.id)return
    clearTimeout(run.timer)
    const turn=++run.turn
    try{
      const r=await api('bioStatus',{id:run.id,shape:run.shape,offset:run.offset,limit:pageSize})
      if(run.turn!==turn)return
      run.report=r
      showStatus(run,r)
      if(run===scan&&run.auto&&r.status==='done'){
        run.auto=false
        const best=['square','T','L','Z','I','trio'].find(k=>r.counts[k])||'all'
        if(best!==run.shape){run.shape=best;return refreshRun(run)}
      }
      showItems(run,r)
      if(r.status==='running'&&!$(run.pane).hidden){
        const changing=run===hunt&&r.load&&r.load!==$('bioLoad').value
        run.timer=setTimeout(()=>refreshRun(run),run===scan||changing?125:390)
      }
    }catch(e){
      if(run.turn!==turn)return
      if(run===scan){
        put($('bioCount'),e.message)
        $('bioLocate').hidden=false
        $('bioStop').hidden=true
      }else put($('bioHint'),e.message)
      hint(run.grid,e.message)
    }
  }
  function configureTasks(){
    const jobs=$('bioJobs')
    jobs.replaceChildren()
    for(const p of saved.projects)jobs.add(new Option([p.doc.name,modeLabel(p),title(p.shape),p.dimension+' 维'].join(' · '),p.id))
    if(!jobs.length)jobs.add(new Option('暂无任务',''))
    jobs.disabled=!saved.projects.length
    if(hunt.id)jobs.value=hunt.id
    if(!hunt.id){
      $('bioPause').hidden=$('bioResume').hidden=true
      $('bioCancel').disabled=true
      put($('bioCounts'),'选择外观和增压布局后即可开始寻船。')
      telemetry({})
      $('bioProgress').querySelector('progress').value=0
      hint('bioHits','联合寻船会先筛选增压布局，再比对部件和配色。')
    }
    $('bioStart').disabled=!online()||saved.projects.some(p=>p.status==='running')
    $('bioLucky').disabled=!online()||!!draw
    $('bioLoad').disabled=!online()
    $('bioLoad').value=init.source.load||'balanced'
    put($('bioHint'),online()?'逐颗星球结算。暂停后可续查，停止会结束本轮。':unavailable())
  }
  function targetDoc(){
    return saved.blueprints.find(b=>b.id===blueprint)?.doc||draft
  }
  function drawGoal(){
    const doc=targetDoc()
    const perfect=$('bioStopRule').querySelector('[value=rainbow]')
    perfect.disabled=!rulesOf(doc).some(([,v])=>v==='prefer')
    perfect.title=perfect.disabled?'在工坊设一项偏好后即可选择':''
    if(perfect.disabled&&perfect.selected)$('bioStopRule').value='none'
    if(doc){
      put($('bioTargetName'),doc.name+' · '+ruleCount(doc))
      showRules(doc,$('bioConditions'))
    }
    target.show(doc)
  }
  function configureGoal(){
    const options=$('bioTarget')
    options.replaceChildren(new Option('工坊草稿 · '+(draft?.name||'暂不可用'),''))
    for(const b of saved.blueprints)options.add(new Option(b.doc.name,b.id))
    if(!saved.blueprints.some(b=>b.id===blueprint))blueprint=null
    options.value=blueprint||''
    drawGoal()
  }
  function search(){
    target=stage($('bioTargetModel'),$('bioTargetPose'))
    for(const b of $('bioMode').children)b.onclick=()=>selectMode(b.dataset.mode)
    for(const o of $('engineLoad').options)$('bioLoad').add(new Option(o.text,o.value))
    $('bioLoad').onchange=async e=>{
      const load=e.target
      load.disabled=true
      try{
        const packet=await api('setLoad',{load:load.value})
        init.source.load=$('engineLoad').value=load.value=packet.load
        if(hunt.id&&searching())refreshRun(hunt)
        else tell('已设置计算负载。')
      }catch(err){load.value=init.source.load;tell(err.message)}
      finally{load.disabled=!online()}
    }
    for(const key of ['all','strict',...strict,'trio'])$('bioShape').add(new Option(
      key==='all'?'不限槽位':key==='strict'?'仅严格四联（田 / T / Z / L / 一）':title(key),key))
    $('bioShape').value='strict'
    $('bioTarget').onchange=e=>{blueprint=e.target.value||null;drawGoal()}
    $('bioEdit').onclick=()=>{
      if(blueprint)useDesign(targetDoc(),blueprint)
      else visit('work')
    }
    $('bioJobs').onchange=()=>{
      const id=$('bioJobs').value
      clearRun(hunt,id)
      refreshRun(hunt)
    }
    control('bioStart',async b=>{
      const auto=mode==='continuous'
      const limit=auto?0:Number($('bioLimit').value)
      if(!auto&&(!Number.isInteger(limit)||limit<1||limit>10000))return tell('目标可用星系数请填写 1 至 10,000 的整数。')
      b.disabled=true
      hunt.starting=true
      trackActivity()
      try{
        const doc=snapshot(targetDoc())
        const dimension=Number($('bioDimension').value),shape=$('bioShape').value
        const settings={doc,dimension,shape,mode,limit,stopRule:auto?$('bioStopRule').value:'none'}
        const {id}=await api('bioSearch',settings)
        clearRun(hunt,id)
        saved.projects.unshift({...settings,id,status:'running'})
        hunt.starting=false
        configureTasks()
        await refreshRun(hunt)
      }catch(e){b.disabled=false;throw e}
      finally{hunt.starting=false;trackActivity()}
    })
    for(const id of ['bioPause','bioResume','bioCancel'])control(id,async b=>{
      const job=hunt.id
      await api(id,{id:job})
      if(job===hunt.id)await refreshRun(hunt)
    })
    control('bioLucky',luckyDraw)
    $('bioArchive').onclose=()=>{
      if($('bioArchive').open)return
      cancelLucky()
      clearArchive()
    }
  }

  let code=''
  function enableLocate(){
    $('bioLocate').disabled=!online()||code.length!==12||!/[1-6]/.test(code[0])
    $('bioBack').disabled=$('bioClear').disabled=!code
    if(!online())put($('bioCount'),unavailable())
  }
  function updateCode(value,pos){
    const input=$('bioCode')
    const text=value.toUpperCase().replace(/\s/g,'')
    if(!/^[A-F0-9]{0,12}$/.test(text)){
      input.value=code
      return tell('请输入 12 位 0–F 的门码，可包含空格。')
    }
    code=text
    input.value=text
    if(pos!=null)input.setSelectionRange(pos,pos)
    $('bioPlanet').value=/^[1-6]/.test(text)?text[0]:''
    const slots=$('bioSlots')
    slots.replaceChildren()
    for(let i=0;i<12;i++){
      const x=text[i]
      const slot=button(x||String(i+1).padStart(2,'0'),()=>{input.focus();input.setSelectionRange(i,i+1)})
      if(x)drawGlyph(slot,x,$('bioFallback'))
      slot.classList.toggle('next',i===text.length)
      slots.append(slot)
    }
    enableLocate()
    if(online()&&$('bioStop').hidden){
      const matches=scan.report?.portal===text&&scan.report.dimension===Number($('bioGalaxy').value)
      if(!matches)put($('bioCount'),text.length<12?'还需 '+(12-text.length)+' 位符文':
        $('bioLocate').disabled?'首位请选 1 至 6 号天体':'门码已就绪')
      if(scan.report&&!matches)put($('bioAddress'),'上次结果　'+scan.report.portal+' · '+scan.report.dimension+' 维')
    }
  }
  function locator(){
    const input=$('bioCode')
    for(let n=1;n<=6;n++)$('bioPlanet').add(new Option('第 '+n+' 颗天体',String(n)))
    $('bioPlanet').onchange=e=>updateCode(e.target.value+code.slice(1))
    $('bioGalaxy').onchange=()=>updateCode(code)
    for(const x of '0123456789ABCDEF'){
      const key=button(null,()=>{
        const {selectionStart:a,selectionEnd:b}=input
        if(a<b)updateCode(code.slice(0,a)+x+code.slice(b),a+1)
        else if(code.length<12)updateCode(code+x)
        else tell('点击上方符文可替换对应位置。')
      })
      drawGlyph(key,x,$('bioFallback'))
      const label=el('span')
      label.append(el('b',x),el('small',key.title))
      key.append(label)
      $('bioKeys').append(key)
    }
    input.oninput=()=>updateCode(input.value,input.value.slice(0,input.selectionStart).replace(/\s/g,'').length)
    input.onkeydown=e=>{if(e.key==='Enter')$('bioLocate').click()}
    control('bioPaste',async()=>{
      try{updateCode(await navigator.clipboard.readText())}
      catch{input.select();tell('请用 Ctrl + V 粘贴门码。')}
    })
    $('bioClear').onclick=()=>{updateCode('');input.focus()}
    $('bioBack').onclick=()=>updateCode(code.slice(0,-1))
    for(const key of ['square','T','L','Z','I','trio','strict','all']){
      const b=button(names[key],()=>{
        scan.auto=false
        scan.offset=0
        scan.shape=key
        displayTabs(scan.report)
        refreshRun(scan)
      })
      b.dataset.shape=key
      b.append(el('b','0'))
      $('bioTabs').append(b)
    }
    displayTabs(null)
    control('bioLocate',async b=>{
      b.disabled=true
      clearRun(scan)
      scan.report=null
      displayTabs(null)
      put($('bioAddress'),code)
      put($('bioCount'),'正在生成失事点…')
      try{
        const {id}=await api('bioLocate',{portal:code,dimension:Number($('bioGalaxy').value)})
        scan.id=id
        await refreshRun(scan)
      }catch(e){
        put($('bioCount'),e.message)
        hint('bioResults',e.message)
        enableLocate()
      }
    })
    control('bioStop',async()=>{
      const id=scan.id
      await api('bioCancel',{id})
      if(scan.id===id)await refreshRun(scan)
    })
  }

  function library(){
    $('bioFavorites').replaceChildren(...saved.favorites.map(h=>card(h,null,true)))
    if(!saved.favorites.length)hint('bioFavorites','暂无生物船收藏。可在定位、寻船或盲盒中点击收藏。')
  }
  function projects(){
    for(const [kind,items,id] of [['blueprint',saved.blueprints,'bioBlueprints'],['project',saved.projects,'bioProjects']]){
      const box=$(id),isDraft=kind==='blueprint'
      box.replaceChildren()
      for(const record of items){
        const {doc,id}=record
        const pane=el('div',null,'panel projectItem')
        const info=el('div')
        info.append(el('h3',doc.name),el('small',doc.summary+'　'+ruleCount(doc)))
        pane.append(info)
        if(isDraft){
          pane.append(button('编辑蓝图',()=>useDesign(doc,id)),button('联合寻船',()=>{blueprint=id;visit('searchTab')},'primary'))
        }else{
          info.append(el('small',[galaxyName(record.dimension),modeLabel(record),title(record.shape),statusName[record.status],
            number(record.systems)+' 可用星系',number(record.scanned)+' 个失事点','命中 '+number(record.hits)].join('　·　')))
          pane.append(button('查看任务',()=>{clearRun(hunt,id);visit('searchTab')},'primary'))
        }
        const remove=action('删除',async()=>{
          if(!await askConfirmation('删除'+(isDraft?'蓝图':'任务')+'「'+doc.name+'」？已有收藏会保留。'))return
          await api('bioDelete',{kind,id})
          if(isDraft&&bid===id)bid=null
          if(!isDraft&&hunt.id===id)clearRun(hunt)
          visit('projectsTab')
        },'stop')
        if(!isDraft&&record.status==='running'){remove.disabled=true;remove.title='暂停或停止后可删除'}
        pane.append(remove)
        box.append(pane)
      }
      if(!items.length)hint(id,isDraft?'在设计工坊保存你的第一张生物船蓝图。':'在星系搜索页面发起联合寻船。')
    }
  }

  let turn=0,loaded=false
  async function visit(tab){
    const rev=++turn
    switchPage(pages[tab],tab)
    window.scrollTo(0,0)
    const stale=()=>rev!==turn||!active()
    try{
      if(tab==='scTab'){
        updateCode(code)
        if(!scan.id)hint('bioResults','输入普通星球门码后，按增压布局查看候选飞船。')
        if(scan.id)refreshRun(scan)
      }
      if(tab!=='work'){
        const list=await api('bioList')
        if(stale())return
        saved=list
        trackActivity()
      }
      await ensureCatalogue()
      if(stale())return
      if(tab==='work'){
        if(!draft)put($('bioStudio').querySelector('.bioNote'),'请先选择兼容的本机游戏目录。生物船工坊不需要安装计算引擎。')
        else renderDraft(true)
      }
      if(tab==='searchTab'){
        configureGoal()
        if(!saved.projects.some(p=>p.id===hunt.id)){
          const first=saved.projects.find(p=>p.status==='running')||saved.projects[0]
          clearRun(hunt,first?.id)
        }
        configureTasks()
        if(hunt.id)refreshRun(hunt)
      }
      if(tab==='projectsTab')projects()
      if(tab==='libraryTab')library()
    }catch(e){
      if(stale())return
      tell(e.message)
      if(tab==='work')put($('bioStudio').querySelector('.bioNote'),e.message)
      if(tab==='searchTab')put($('bioHint'),e.message)
    }
  }
  function setup(){
    setupShape('lucky')
    setupShape('bioLucky')
    for(const box of document.querySelectorAll('.egg'))egg(box)
    for(const id of ['bioDimension','bioGalaxy']){
      const field=$(id)
      for(const group of $('scGalaxy').children){
        const copy=group.cloneNode(true)
        copy.removeAttribute('id')
        for(const o of copy.querySelectorAll('option'))o.value=String(1+Number(o.value))
        field.append(copy)
      }
      field.value='1'
    }
    const type=$('shipType')
    type.value='sentinel'
    type.disabled=false
    type.onchange=()=>{
      const tab=document.querySelector('header nav button.active').id
      if(!active()){
        turn++
        $(tab).click()
        return
      }
      if(!loaded){
        workshop()
        search()
        locator()
        loaded=true
      }
      visit(tab)
    }
    document.querySelector('header nav').addEventListener('click',e=>{
      const tab=e.target.closest('button')?.id
      if(active()&&pages[tab]){
        e.preventDefault()
        e.stopPropagation()
        visit(tab)
      }
    },true)
  }
  return {setup,shapes,finding,sentinelSite,searching}
})()
