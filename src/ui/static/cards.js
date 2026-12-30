'use strict'

// Defer access to the shell until app.js has loaded its catalogue.
function resultPanel(hit,library,id){return shipCards.panel(hit,library,id)}
function setupCards(){shipCards.setup()}

const shipCards=(()=>{
  const cache=new Map(),queue=new Set(),pictures=new WeakMap()
  let dialog,view,frame,scanning,observer,drawing=false
  const title=h=>({purple:'紫 · 保底',gold:h.score==null?'金 · 标准':'金 · 优选',rainbow:'炫彩 · 毕业'})[h.tier]||'历史记录'
  const score=h=>h.score==null?'未设偏好':'偏好匹配 '+Math.round(h.score*100)+'%'
  const codes=h=>h.portals?.length?h.portals:[h.portal]
  const available=h=>nativeReady()&&(!h.build||h.build===init.source.build)
  const missing=h=>!nativeReady()?'原生模型未就绪':h.build!==init.source.build?'模型构建不符':'模型暂不可用'
  function action(label,id,fn,cls){
    const control=button(label,async()=>{
      if(control.disabled)return
      control.disabled=true
      try{await fn(control)}
      catch(e){notify(e.message)}
      finally{control.disabled=false}
    },cls)
    if(id)control.id=id
    return control
  }
  function notify(message){
    if(dialog.open&&$('archiveFeedback'))$('archiveFeedback').textContent=message
    else tell(message)
  }
  function copy(code){
    return action(code+'　复制门码',null,async()=>{
      await navigator.clipboard.writeText(code)
      notify('已复制门码 '+code)
    },'copyCode')
  }
  function header(h){
    const top=el('div',null,'cap cardTop')
    top.append(el('b',title(h)),el('span',score(h)+'　·　'+h.jetCount+' 喷'))
    return top
  }
  function tag({hit:h,library}){
    if(h.buildStale)return '历史记录 · 门码待复核'
    if(library)return h.status
    if(h.filterStatus==='rejected')return '历史结果 · 不符合当前条件'
    if(h.filterStatus==='unknown_evidence')return '条件证据不足'
    return searchState&&hardCount(searchState.doc.filter)?'硬条件 100% 符合':'不限条件 · 已核验'
  }
  function metadata(h,compact=false){
    const meta=el('details',null,'evidence')
    meta.append(el('summary',compact?'符文与核验信息':'查看核验信息'))
    if(compact)for(const code of codes(h))meta.append(glyphs(code))
    meta.append(el('small','构建 '+h.build+'　·　'+h.environment+'　·　种子 '+h.seed+routeInfo(h)))
    if(h.colours?.['SENTINELPROC.OVERLAY']==='2')
      meta.append(el('small','覆盖层 2 · 预览显示主漆与骨架，实景副色暂未还原'))
    return meta
  }
  function summary(h){
    const pieces=[]
    for(const s of h.selections||[]){
      const row=init.rows.find(r=>r.path===s.path)
      const o=row?.options.find(o=>o.optionId===s.optionId)
      if(o&&!o.empty&&!row.fixed)pieces.push(o.name)
    }
    return pieces.join('、')||'此记录缺少可识别的部件'
  }
  function release(scene){
    scene.motion.stop()
    scene.observer.disconnect()
    scene.canvas.width=scene.canvas.height=1
    scene.canvas.remove()
  }
  // Fit the projected model, preserving the aspect ratio of long folding wings.
  function fit(scene){
    const {yaw,pitch}=scene.cam
    const c=Math.cos(yaw),s=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch)
    let l=Infinity,t=Infinity,r=-Infinity,b=-Infinity
    for(const {positions:p} of scene.faces){
      for(let i=0;i<p.length;i+=3){
        const x=p[i]*c+p[i+2]*s,y=p[i+1]*cp-(p[i+2]*c-p[i]*s)*sp
        l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y)
      }
    }
    if(!Number.isFinite(l)||r===l||b===t)throw Error('所选模型没有可显示的网格')
    const w=scene.canvas.clientWidth,h=scene.canvas.clientHeight
    const zoom=.87*Math.min(w/(r-l),h/(b-t))/Math.min(w/13.15,h/9.5)
    const x=(r+l)/2,y=(b+t)/2
    scene.snap({target:[x*c+y*sp*s,y*cp,x*s-y*sp*c],zoom,dx:0,dy:0})
  }
  async function mesh(hit,pose){
    const {mesh:data}=await packet({doc:candidate(hit,pose)},'card')
    if(!data.batches?.length)throw Error('此飞船没有可显示的原生网格')
    return data
  }
  function photograph(data){
    const canvas=el('canvas',null,'cardCamera')
    document.body.append(canvas)
    const scene=new Scene(canvas,camera(),()=>{},()=>{})
    try{
      scene.display({mesh:data})
      fit(scene)
      scene.draw()
      return canvas.toDataURL('image/webp',.94)
    }finally{release(scene)}
  }
  // No mesh or image is persisted. Only visible cards retain decoded pictures.
  function showPicture(node,url){
    const img=el('img')
    img.alt='真实部件 · 飞行姿态斜前视图'
    img.src=url
    node.replaceChildren(img)
  }
  function enqueue(){
    if(drawing||!queue.size||dialog.open||document.hidden)return
    drawing=true
    requestIdleCallback(async()=>{
      try{
        if(dialog.open||document.hidden||scene.moving||targetScene?.moving)return
        const [node]=queue
        if(!node)return
        queue.delete(node)
        const photo=pictures.get(node)
        if(!node.isConnected||!photo?.visible)return
        try{
          let url=cache.get(photo.key)
          if(!url){
            const data=await mesh(photo.hit,'flight')
            if(!node.isConnected||!photo.visible)return
            if(dialog.open||scene.moving||targetScene?.moving){
              queue.add(node)
              return
            }
            url=photograph(data)
          }
          cache.delete(photo.key)
          cache.set(photo.key,url)
          if(cache.size>16)cache.delete(cache.keys().next().value)
          showPicture(node,url)
        }catch(e){
          if(node.isConnected&&photo.visible)node.textContent='预览暂不可用 · 打开档案重试'
        }
      }finally{
        drawing=false
        if(queue.size)setTimeout(enqueue,90)
      }
    },{timeout:750})
  }
  function thumbnail(node,h){
    if(!available(h)){node.textContent=missing(h);return}
    const key=JSON.stringify([h.build,h.seed,h.colours,h.selections])
    pictures.set(node,{hit:h,key,visible:false})
    observer.observe(node)
  }
  function locateSlots(code){
    return action('定位增压槽',null,()=>{
      if(dialog.open)dialog.close()
      supercharge.open(code)
    },'scLink')
  }
  function fillActions(actions,ref,expanded){
    const {hit,library,id,ticket}=ref
    actions.append(action('对照设计',expanded?'archiveCompare':null,
      ()=>compare(hit,library||ticket?state:searchState)))
    if(!expanded||codes(hit).length===1)actions.append(locateSlots(hit.portal))
    if(library){
      for(const status of ['玩家已到访','报告异常','离线已核验']){
        if(hit.status===status)continue
        actions.append(action(status,null,async()=>{
          if(!await askConfirmation('确认更改标记为“'+status+'”？'))return
          await api('mark',{uid:hit.uid,status})
          if(expanded)dialog.close()
          await showResults(true)
        }))
      }
      actions.append(action('取消收藏',null,async()=>{
        if(!await askConfirmation('移除独立收藏副本？'))return
        await api('forget',{uid:hit.uid})
        if(expanded)dialog.close()
        await showResults(true)
      }))
    }else actions.append(action(ticket?'直接收藏':'收藏',expanded?'archiveSave':null,async control=>{
      if(ticket)await api('luckyCollect',{ticket})
      else await api('collect',{id,portal:hit.portal})
      control.textContent='已收藏'
      notify('已加入收藏夹')
    },'saveHit'))
  }
  function panel(hit,library,id){
    const ref={hit,library,id}
    const card=el('div',null,'panel hit shipCard')
    card.dataset.tier=hit.tier||'past'
    const preview=button('正在准备模型',()=>open(ref),'openCard')
    preview.setAttribute('aria-label','打开 '+hit.portal+' 飞船档案')
    const info=el('div',null,'cardInfo')
    info.append(el('small',tag(ref)),el('small','第 '+hit.planetIndex+' 颗'+biomeLabel(hit)))
    const actions=el('div',null,'hitActions')
    fillActions(actions,ref,false)
    card.append(header(hit),preview,info,...codes(hit).map(copy),metadata(hit,true),actions)
    card.onclick=e=>{
      if(!e.target.closest('button,details')&&!getSelection().toString())open(ref)
    }
    thumbnail(preview,hit)
    return card
  }
  function preferences(hit){
    const box=el('div',null,'archivePrefs')
    if(!hit.preferences?.length)box.append(el('span',hit.score==null?'未设置偏好':'旧收藏未记录偏好明细'))
    for(const p of hit.preferences||[]){
      const name=p.keys?.length?getPaintLabel(p.keys):featureName(p.id)
      const mark=p.met===true?'✓ ':p.met===false?'✗ 缺少':'未能核对 · '
      const label=el('span',mark+name+' ×'+p.weight,p.met===true?'met':p.met===false?'unmet':'unverified')
      box.append(label)
    }
    return box
  }
  function clearView(){
    if(view)release(view)
    cancelAnimationFrame(frame)
    frame=null;view=null
    dialog.replaceChildren()
  }
  function closeButton(){
    return action('关闭','archiveClose',()=>dialog.close())
  }
  function open(ref){
    clearView()
    const {hit:h,ticket}=ref
    dialog.dataset.tier=h.tier||'past'
    const top=el('div',null,'archiveBar')
    top.append(el('h2',ticket?'盲盒揭晓':'飞船档案'),header(h),closeButton())
    const stage=el('div',null,'archiveStage')
    const note=el('span',available(h)?'正在读取原生模型…':missing(h),'archiveNote')
    stage.append(note)
    const detail=el('div',null,'archiveDetail')
    const routes=el('div',null,'archiveRoutes')
    for(const code of codes(h)){
      const name=h.buildStale?'':h.biomeNames?.[code]||(code===h.portal?h.biomeName:'')
      const row=el('div',null,'archiveRoute')
      row.append(el('strong','欧几里得 · 第 '+code[0]+' 颗天体'+(name?' · '+name+'生态':'')),copy(code))
      if(codes(h).length>1)row.append(locateSlots(code))
      routes.append(row,glyphs(code))
    }
    const info=el('div',null,'archiveParts')
    info.append(el('strong',h.jetCount+' 个飞行喷口　·　'+(ticket?'独立随机查询':tag(ref))),
      el('p',summary(h)),preferences(h),metadata(h))
    detail.append(routes,info)
    const footer=el('div',null,'archiveActions')
    const feedback=el('span','','archiveFeedback')
    feedback.id='archiveFeedback'
    feedback.setAttribute('role','status')
    footer.append(feedback)
    fillActions(footer,ref,true)
    if(ticket){
      footer.append(action('拿去工坊微调','luckyImport',async()=>{
        if(!await askConfirmation('将以这艘飞船新建工坊草稿。当前未保存的草稿会被替换，已有蓝图和任务保持不变。'))return
        await freshDraft(candidate(h,'flight'))
        dialog.close()
      }),action('再来一台','luckyAgain',drawLucky,'primary'))
    }
    dialog.append(top,stage,detail,footer)
    if(!dialog.open)dialog.showModal()
    dialog.scrollTop=0
    if(ticket&&animateDraw())stage.classList.add('reveal')
    if(!available(h))return
    const canvas=el('canvas')
    canvas.id='archiveModel'
    canvas.setAttribute('aria-label','拖动旋转，滚轮缩放，右键平移')
    stage.prepend(canvas)
    const refresh=()=>{
      if(!frame)frame=requestAnimationFrame(()=>{frame=null;view?.draw()})
    }
    const model=view=new Scene(canvas,camera(),refresh,()=>{})
    let pose='flight'
    const toggle=action('切到停泊','archivePose',()=>display(pose==='flight'?'parked':'flight'))
    const tools=el('div',null,'archiveTools')
    tools.append(el('small','拖动旋转 · 滚轮缩放'),toggle,action('复位','archiveReset',()=>{
      model.snap(camera());fit(model)
    }))
    stage.append(tools)
    async function display(next){
      toggle.disabled=true
      note.hidden=false
      note.textContent='正在读取原生模型…'
      try{
        const data=await mesh(h,next)
        if(view!==model)return
        model.display({mesh:data})
        fit(model)
        pose=next
        canvas.dataset.pose=pose
        toggle.textContent=pose==='flight'?'切到停泊':'切到飞行'
        note.hidden=true
      }catch(e){note.textContent=e.message}
      finally{toggle.disabled=false}
    }
    display('flight')
  }
  async function cancelDraw(){
    const current=scanning
    if(!current)return
    scanning=null
    current.cancelled=true
    try{
      const {ticket}=await current.request
      await api('luckyCancel',{ticket})
      $('luckyState').textContent='已取消随机查询'
    }catch(e){$('luckyState').textContent=e.message}
    finally{$('lucky').disabled=false}
  }
  async function drawLucky(){
    if(scanning)return
    const run=scanning={}
    clearView()
    dialog.dataset.tier='scanning'
    const label=el('p','正在随机查询星系…')
    const pane=el('div',null,'luckyScan')
    pane.append(el('div',null,'scanRing'),el('h2','拦截机盲盒'),label,
      action('取消查询','luckyCancel',()=>dialog.close()))
    dialog.append(pane)
    if(!dialog.open)dialog.showModal()
    $('lucky').disabled=true
    $('luckyState').textContent=label.textContent
    try{
      run.request=api('lucky')
      const {ticket}=await run.request
      if(scanning!==run)return
      while(scanning===run){
        const data=await api('luckyStatus',{ticket})
        if(scanning!==run||!dialog.open)return
        if(data.status==='done'&&data.hit){
          scanning=null
          $('luckyState').textContent='已揭晓 · 查询 '+data.done+' 个地址'
          open({hit:data.hit,ticket})
          return
        }
        if(data.status!=='running')throw Error(data.error||'已取消随机查询')
        put(label,'已查询 '+data.done+' 个地址 · 正在寻找可用天体')
        await new Promise(resolve=>setTimeout(resolve,50))
      }
    }catch(e){
      if(scanning!==run)return
      scanning=null
      $('luckyState').textContent=e.message
      pane.replaceChildren(el('h2','查询未完成'),el('p',e.message),closeButton())
    }finally{
      if(!run.cancelled&&!scanning)$('lucky').disabled=false
    }
  }
  function setup(){
    dialog=el('dialog')
    dialog.id='shipArchive'
    dialog.setAttribute('aria-label','拦截机档案')
    document.body.append(dialog)
    dialog.onclose=()=>{
      if(dialog.open)return
      cancelDraw()
      clearView()
      enqueue()
    }
    observer=new IntersectionObserver(entries=>{
      for(const {target:node,isIntersecting} of entries){
        const photo=pictures.get(node)
        photo.visible=isIntersecting&&node.isConnected
        if(photo.visible){
          const url=cache.get(photo.key)
          if(url)showPicture(node,url)
          else queue.add(node)
        }else{
          queue.delete(node)
          node.textContent='正在准备模型'
          if(!node.isConnected)observer.unobserve(node)
        }
      }
      enqueue()
    })
    const removals=new MutationObserver(changes=>{
      for(const change of changes)for(const old of change.removedNodes){
        if(old.isConnected)continue
        const node=old.querySelector?.('.openCard')
        if(node){observer.unobserve(node);queue.delete(node)}
      }
    })
    for(const grid of ['hits','history','favorites'])removals.observe($(grid),{childList:true})
    document.addEventListener('visibilitychange',enqueue)
    const lucky=$('lucky')
    lucky.disabled=init.source.status!=='ready'||!nativeReady()
    if(lucky.disabled){
      lucky.title=init.source.reason||'需要获准的本机模型及星系生成来源'
      $('luckyState').textContent=lucky.title
    }else{
      $('luckyState').textContent='独立随机查询，不影响已有任务'
      lucky.onclick=drawLucky
    }
  }
  return {setup,panel,fit}
})()
