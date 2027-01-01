'use strict'

function flightIds(s){
  if(s.mesh)return [...new Set((s.mesh.flightEmitters||[]).filter(Boolean))]
  const doc={...s.doc,design:{...s.doc.design,pose:'flight'}}
  return [...new Set(sketch({...s,doc}).map(f=>f.emitter).filter(Boolean))]
}

// Windows x64 and ARM64 typed arrays share the adapter's little-endian layout.
function meshArray(encoded,Type){
  const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(encoded):
    Uint8Array.from(atob(encoded),ch=>ch.charCodeAt(0))
  return new Type(bytes.buffer)
}

function nativeBatch(b){
  const positions=meshArray(b.positions,Float32Array)
  const indices=meshArray(b.indices,Uint32Array)
  const colors=meshArray(b.colors,Uint8Array)
  const alpha=b.alpha===undefined?null:meshArray(b.alpha,Uint8Array)
  if(alpha&&alpha.length*3!==positions.length)throw Error('模型的透明度与顶点数量不匹配')
  if(positions.length%3 || indices.length%3 || colors.length!==positions.length)
    throw Error('模型的顶点、颜色或三角面数量不匹配')
  for(let i=0;i<positions.length;i++)
    if(!Number.isFinite(positions[i]))throw Error('模型中存在无效坐标')
  for(let i=0;i<indices.length;i++)
    if(indices[i]*3>=positions.length)throw Error('模型面索引超出范围')
  const {path,material,glow,channels,emitter}=b
  return {path,material,glow,channels,emitter,positions,indices,colors,alpha}
}

// Triangulate each convex schematic face once, reusing the indexed rasterizer.
function sketchBatch(f){
  const n=f.points.length
  const indices=new Uint32Array(3*(n-2)),colors=new Uint8Array(3*n)
  const rgb=parseInt(f.color.slice(1),16)
  for(let i=0;i<n;i++){
    colors[i*3]=rgb>>16
    colors[i*3+1]=rgb>>8
    colors[i*3+2]=rgb
    if(i>=2)indices.set([0,i-1,i],(i-2)*3)
  }
  return {...f,positions:new Float32Array(f.points.flat()),indices,colors}
}

// Original schematic geometry. Dimensions, materials and hinge positions are
// illustrative only. No search evidence is inferred from these surfaces.
function sketch(s){
  const faces=[], selected=s.selected, parked=s.doc.design.pose==='parked'
  const gun='#445977', seam='#172535', edge='#9bb3ca', orange='#ff742c'
  const paint=['#b8cad4','#d85938','#eeb342','#d9e5ef','#52b7ac'][selected['SENTINELPROC.OVERLAY']]||'#b8cad4'
  const upper='wing/_WINGS_V/upper', lower='wing/_WINGS_V/lower'
  const extra=upper+'/_WINGSO_OFLIP/var/_VAR_1/extra', fin=extra+'/_EXTRAWINGS_TOPS4Q/fin'
  const side='skirt/_SKIRT_A/', nose=side+'nose', armour=side+'armour'
  let dir=1, fold=false
  function map([x,y,z]){
    if(fold && parked){
      const dx=x-1.16, dy=y-.33
      x=1.16+.42*dx-.908*dy
      y=.33+.908*dx+.42*dy
    }
    return [dir*x,y,z]
  }
  function face(path,color,points,glow=false){
    faces.push({path,color,points:points.map(map),glow})
  }
  function bridge(path,color,a,b){
    for(let i=0;i<a.length;i++){
      const j=(i+1)%a.length
      face(path,Array.isArray(color)?color[i%color.length]:color,[a[i],a[j],b[j],b[i]])
    }
  }
  // Octagonal sections along the longitudinal axis. Matching aspect ratios
  // keep the bevel planes untwisted when the nose tapers.
  function pod(path,x,y,z,w,h,l,c,t=.68,dy=0,glow=false){
    const ring=(offset,k,d)=>[[-.62,1],[.62,1],[1,.54],[1,-.54],[.62,-1],[-.62,-1],[-1,-.54],[-1,.54]]
      .map(([u,v])=>[x+u*w*k,y+v*h*k+d,z+offset])
    const a=ring(-l,1,0),b=ring(l,t,dy)
    face(path,c,a,glow)
    bridge(path,c,a,b)
    face(path,c,b,glow)
  }
  function jet(p,x,y,z,r){
    pod(p,x,y,z,r,r,.24,gun,1.2)
    pod(p,x,y,z-.23,.86*r,.86*r,.04,seam,1)
    const first=faces.length
    pod(p,x,y,z-.28,.65*r,.65*r,.02,parked?edge:'#68edff',1,0,!parked)
    if(!parked){
      const id=[p,x*dir,y,z].join('|')
      for(let i=first;i<faces.length;i++)faces[i].emitter=id
    }
  }
  // A pair of straight chord sections forms a tapered, swept blade.
  function wing(p,c,x1,x2,y1,y2,z1,z2,a,b,h=.095){
    const chord=(x,y,z,w,k)=>[[x,y+k,z+w],[x,y+k,z-w],[x,y-k,z-w],[x,y-k,z+w]]
    const left=chord(x1,y1,z1,a,h),right=chord(x2,y2,z2,b,h*.46)
    face(p,gun,left)
    bridge(p,[c,seam,gun,edge],left,right)
    face(p,c,right)
  }
  if(selected.pit){
    const a=selected.pit==='_PIT_A', b=selected.pit==='_PIT_B'
    const eye='pit/'+selected.pit+'/eye'
    pod('pit',0,0,-.6,1,.69,1.24,gun,.94)
    pod('pit',0,.05,1.15,.98,.69,.77,seam,a?.41:.77,-.12)
    pod('pit',0,.38,.32,.94,.5,1.19,paint,.67,-.04)
    pod('pit',0,.63,.61,.67,.3,1.08,'#254663',a?.24:.58,-.25)
    pod('pit',0,.49,.95,.53,.28,1.02,gun,.59,-.32)
    pod('pit',0,-.04,1.79,.74,.35,.21,seam,b?.8:.93)
    jet('pit',0,0,-1.91,.57)
    if(selected[eye]){
      const variant=selected[eye].slice(8)
      const [n,w,h]=({H:[1,.21,.21],F:[2,.22,.06],C:[3,.09,.12],
        G1:[1,.5,.05],A1:[4,.06,.12],B1:[2,.11,.11]})[variant]||[1,.15,.15]
      for(let i=0;i<n;i++){
        const x=(i-(n-1)/2)*1.02/n
        pod(eye,x,-.04,2.02,w*1.25,h*1.25,.04,'#992b16',1)
        pod(eye,x,-.04,2.07,w,h,.025,'#ff441e',1,0,true)
        pod(eye,x,-.04,2.1,w*.5,h*.56,.01,'#ffcf75',1,0,true)
      }
    }
  }
  if(selected.spine==='_ENGINE_A'){
    pod('spine',0,.78,-1.18,.39,.44,.95,paint,.58,-.29)
    jet('spine',0,.83,-2.16,.33)
  }
  for(dir of [-1,1]){
    if(selected.pit){
      pod('pit',.69,.32,.92,.29,.24,1.09,paint,.38,-.33)
      pod('pit',.66,.55,.85,.077,.038,.62,orange,.75,-.18)
      pod('pit',.53,-.38,1.68,.24,.22,.56,edge,.43,-.05)
    }
    if(selected.flap==='_TOPFLAP_A')wing('flap',paint,.36,.83,.72,1.45,-.42,-1.14,.59,.25)
    if(selected.wing)pod('wing',.92,.02,-.38,.4,.45,.81,selected.wing==='_WINGS_V'?edge:gun)
    if(selected[upper]==='_WINGSO_OFLIP'){
      pod(upper,1.21,.39,-.45,.35,.34,.58,gun,.89)
      jet(upper,1.18,.45,-1.25,.29)
      fold=true
      wing(upper,seam,1.07,3.19,.36,.73,-.19,-1.29,1.18,.65,.16)
      wing(upper,paint,1.12,3.1,.55,.86,-.15,-1.25,1.07,.54,.074)
      wing(upper,orange,1.29,2.97,.65,.91,.56,-.87,.086,.051,.027)
      const spec=upper+'/_WINGSO_OFLIP/var'
      if(selected[spec])wing(spec,gun,1.49,3.23,.74,.99,-.92,-1.65,.34,.29,.055)
      if(selected[extra]){
        wing(extra,gun,2.91,5.01,.75,1.22,-1.2,-2.69,.68,.23,.14)
        wing(extra,paint,3.09,4.98,.91,1.31,-1.21,-2.58,.47,.13,.055)
        wing(extra,orange,4.25,4.45,1.25,1.28,-2.07,-2.2,.256,.225,.026)
        if(selected[fin]){
          wing(fin,selected[fin]==='_TYPE_WHITE1Q'?paint:seam,3.24,3.85,.74,1.71,-1.73,-2.42,.49,.2,.072)
        }
      }
      fold=false
    }
    if(selected[lower]==='_WINGSU_CBOT'){
      wing(lower,paint,.82,3.7,-.24,parked?-.12:-1.36,-.15,-1.9,.93,.28,.18)
      const p=lower+'/_WINGSU_CBOT/jet'
      if(selected[p])jet(p,2.34,-.78,-1.58,.25)
    }
    const leg=selected[lower]==='_WINGSU_LEGS'
    if(leg||selected[lower]==='_WINGSU_NULL'||selected.wing==='_WINGS_H'){
      const p=selected.wing==='_WINGS_H'?'wing':lower
      const y=parked?-1.48:-.75
      wing(p,gun,.63,1.15,-.32,y,.03,.32,.28,.28,leg?.19:.07)
      pod(p,1.15,y,.23,leg?.43:.18,leg?.31:.12,leg?1.35:.49,seam,.91)
      if(leg){
        pod(p,1.15,y+.2,.24,.45,.24,1.31,paint,.86,-.06)
        for(let i=-2;i<=2;i++)pod(p,1.56,y,.38*i,.05,.21,.11,gun,1)
        jet(p,1.15,y,-1.19,.27)
      }
    }
    if(selected.skirt)pod('skirt',.81,-.22,-.33,.44,.42,1.26,paint,.82)
    if(selected.skirt==='_SKIRT_A'){
      pod('skirt',1.61,-.14,-.38,.54,.56,1.31,gun,.68)
      pod('skirt',1.55,.07,-.07,.57,.42,1.42,paint,.49,-.22)
      if(selected[side+'sideJet']){
        for(const height of [.1,-.38])jet(side+'sideJet',1.6,height,-1.86,.26)
      }
      if(selected[side+'flame'])jet(side+'flame',.83,-.21,-1.77,.35)
      if(selected[side+'under']==='_UNDERWING_A')wing(side+'under',edge,1.58,2.83,-.23,-.61,-.48,-1.11,.74,.17)
      if(selected[side+'sides'])pod(side+'sides',1.9,.03,.51,.21,.21,1.14,selected[side+'sides']==='_ASIDES_A2'?orange:gun,.42,-.25)
      if(selected[nose])pod(nose,1.24,-.19,1.18,.34,.34,selected[nose]==='_AFRONT_SNOUT1'?1.24:1.64,paint,.41,-.05)
      const grill=nose+'/_AFRONT_SNOUT2/grill', jaw=nose+'/_AFRONT_SNOUT2/jaw'
      if(selected[grill])pod(grill,1.24,-.22,2.83,selected[grill]==='_GRILL_SNOUT11'?.07:.13,.09,.04,gun)
      if(selected[jaw])pod(jaw,.86,-.51,1.88,.17,.18,1.06,edge,.17,-.27)
      if(selected[armour]==='_AALTSKIRT_A'){
        pod(armour,1.9,-.15,-.67,.36,.44,.98,edge,.73)
        const detail=armour+'/_AALTSKIRT_A/detail'
        if(selected[detail])pod(detail,1.91,.22,-.56,.12,.085,.67,selected[detail]==='_VAR_A8'?orange:gun)
      }
      if(selected[side+'tips']==='_AENDWINGS_ANT')pod(side+'tips',1.96,-.11,1.22,.084,.11,1.44,edge,.24,-.12)
      if(selected[side+'trim']){
        const n=Number(selected[side+'trim'].split('S').at(-1))
        wing(side+'trim',orange,1.54,1.94+.03*n,-.29,-.44,.55,.01,.44,.27,.09)
      }
    }
  }
  return faces
}
