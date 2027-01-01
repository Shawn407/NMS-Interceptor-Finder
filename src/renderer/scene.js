'use strict'
const views={斜前:[-.58,.43],正面:[0,0],背面:[Math.PI,0],俯视:[0,Math.PI/2],
             仰视:[0,-Math.PI/2],左侧:[-Math.PI/2,0],右侧:[Math.PI/2,0]}
function camera(){
  return {yaw:views.斜前[0],pitch:views.斜前[1],zoom:1,dx:0,dy:0,target:[0,0,0],neutral:false}
}

// Straight-alpha source-over for the Living Ship's glass shimmer and exhaust.
// The canvas buffer packs RGBA in little-endian order, including clear pixels.
function compositeSurface(front,back,opacity){
  const background=(back>>>24)*(1-opacity/255)
  const total=opacity+background,weight=opacity/total
  const r=(front&255)*weight+(back&255)*(1-weight)
  const g=((front>>>8)&255)*weight+((back>>>8)&255)*(1-weight)
  const b=((front>>>16)&255)*weight+((back>>>16)&255)*(1-weight)
  return Math.round(r)|Math.round(g)<<8|Math.round(b)<<16|Math.round(total)<<24
}

// Traverse referenced vertices directly: spreading a large mesh into Math.min
// would exceed the JavaScript argument limit. Ignore unused buffer padding.
function bounds(faces){
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity]
  for(const {indices,positions} of faces){
    for(let i=0;i<indices.length;i++){
      for(let k=0;k<3;k++){
        const v=positions[3*indices[i]+k]
        if(v<lo[k])lo[k]=v
        if(v>hi[k])hi[k]=v
      }
    }
  }
  if(!Number.isFinite(lo[0]))return null
  const center=lo.map((v,k)=>(v+hi[k])/2)
  let radius2=0
  for(const {indices,positions} of faces){
    for(let i=0;i<indices.length;i++){
      const j=3*indices[i]
      const x=positions[j]-center[0],y=positions[j+1]-center[1],z=positions[j+2]-center[2]
      radius2=Math.max(radius2,x*x+y*y+z*z)
    }
  }
  return {center,radius:Math.sqrt(radius2)}
}

// A pair of comparison canvases uses one camera and one animation clock.
const cameraMotions=new WeakMap()
const axes=['yaw','pitch','dx','dy','zoom']
const turnDelta=a=>Math.atan2(Math.sin(a),Math.cos(a))
class Motion{
  constructor(cam,refresh){
    this.cam=cam
    this.refresh=refresh
    this.frame=0
    this.tick=this.tick.bind(this)
  }
  stop(){
    if(this.frame)cancelAnimationFrame(this.frame)
    this.frame=0
    this.end=null
    this.tween=null
    this.dragging=false
  }
  start(){
    if(!this.frame){
      this.last=performance.now()
      this.frame=requestAnimationFrame(this.tick)
    }
  }
  move(changes,dragging=false){
    if(this.tween)this.stop()
    if(!this.end)this.end={...this.cam}
    this.dragging=dragging
    Object.assign(this.end,changes)
    this.start()
  }
  transition(changes){
    this.stop()
    this.end={...this.cam,...changes}
    this.tween={begin:performance.now(),from:{...this.cam}}
    this.start()
  }
  tick(){
    // The previous software-rendered frame may have used part of this RAF.
    const now=performance.now()
    const c=this.cam,goal=this.end
    const dt=Math.max(1,now-this.last)
    this.last=now
    let done=true
    if(this.tween){
      const {begin,from}=this.tween
      const t=Math.max(0,Math.min(1,(now-begin)/280))
      const ease=1-(1-t)**3
      for(const key of axes){
        const delta=goal[key]-from[key]
        c[key]=from[key]+(key==='yaw'||key==='pitch'?turnDelta(delta):delta)*ease
      }
      c.target=from.target.map((v,i)=>v+(goal.target[i]-v)*ease)
      done=t===1
    }else{
      const gain=1-Math.exp(-dt/(this.dragging?35:59))
      for(const key of axes){
        const delta=goal[key]-c[key]
        c[key]+=delta*gain
        if(Math.abs(delta)>(key==='dx'||key==='dy' ? .15 : .00065))done=false
      }
    }
    if(done){
      for(const key of axes)c[key]=goal[key]
      if(this.tween){c.target=goal.target;c.neutral=goal.neutral}
      this.stop()
    }
    this.refresh()
    if(!done)this.frame=requestAnimationFrame(this.tick)
  }
}

// Rendering and picking share the last complete depth buffer.
class Scene{
  constructor(canvas,cam,refresh,pick){
    this.canvas=canvas
    this.cam=cam
    this.ctx=canvas.getContext('2d')
    this.faces=[]
    this.drawnFaces=[]
    this.refresh=refresh
    this.selected=[]
    this.emitter=null
    this.projected=new Float32Array(0)
    if(!cameraMotions.has(cam))cameraMotions.set(cam,new Motion(cam,refresh))
    const motion=this.motion=cameraMotions.get(cam)
    this.zoom=v=>{
      const zoom=(motion.tween?cam:motion.end||cam).zoom
      motion.move({zoom:Math.min(8,Math.max(.18,zoom*v))})
    }
    const hit=e=>{
      const x=Math.floor(e.offsetX*this.dpi),y=Math.floor(e.offsetY*this.dpi)
      if(x<0||y<0||x>=canvas.width||y>=canvas.height)return
      // pointerup can submit a new selection just before dblclick. The current
      // pixel IDs still refer to the last completed frame until draw runs.
      return this.drawnFaces[this.ids?.[y*canvas.width+x]-1]
    }
    const hover=f=>{
      if(this.hover===f)return
      this.hover=f
      if(f)canvas.setAttribute('aria-description',[f.path,f.material,...(f.channels||[])].filter(Boolean).join(' · '))
      else canvas.removeAttribute('aria-description')
      canvas.style.cursor=f?'pointer':''
    }
    let drag
    canvas.onpointerdown=e=>{
      if(![0,2].includes(e.button)||drag)return
      if(this.moving){motion.stop();refresh()}
      drag={id:e.pointerId,x:e.clientX,y:e.clientY,cam:{...cam},pan:e.button===2,
        lastX:e.clientX,lastY:e.clientY,last:e.timeStamp,vx:0,vy:0,moved:false}
      hover(null)
      if(e.isTrusted)canvas.setPointerCapture(e.pointerId)
    }
    canvas.onpointermove=e=>{
      if(!drag)return hover(hit(e))
      if(drag.id!==e.pointerId)return
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y
      if(!drag.moved&&Math.hypot(dx,dy)<3)return
      drag.moved=true
      const dt=Math.max(8,e.timeStamp-drag.last)
      const mix=1-Math.exp(-dt/32)
      drag.vx+=((e.clientX-drag.lastX)/dt-drag.vx)*mix
      drag.vy+=((e.clientY-drag.lastY)/dt-drag.vy)*mix
      drag.lastX=e.clientX;drag.lastY=e.clientY;drag.last=e.timeStamp
      const base=drag.cam
      motion.move(drag.pan?{dx:base.dx+dx,dy:base.dy+dy}:
        {yaw:base.yaw+dx*.0078,pitch:base.pitch+dy*.0072},true)
    }
    canvas.onpointerup=e=>{
      if(!drag||e.pointerId!==drag.id)return
      const d=drag
      drag=null
      if(d.moved){
        const coast=28*Math.exp(-Math.max(0,e.timeStamp-d.last)/37)
        const cap=v=>Math.min(24,Math.max(-24,v*coast))
        const base=motion.end||cam
        motion.move(d.pan?{dx:base.dx+cap(d.vx),dy:base.dy+cap(d.vy)}:
          {yaw:base.yaw+cap(d.vx)*.0078,pitch:base.pitch+cap(d.vy)*.0072})
      }else if(!d.pan){
        const f=hit(e)
        if(f)pick(f.path||f.channels?.[0]||'')
      }
    }
    canvas.onpointerleave=()=>hover(null)
    canvas.onpointercancel=canvas.onlostpointercapture=()=>{drag=null;motion.dragging=false}
    canvas.oncontextmenu=e=>e.preventDefault()
    canvas.onwheel=e=>{
      e.preventDefault()
      const scale=e.deltaMode===1?16:e.deltaMode===2?canvas.clientHeight:1
      this.zoom(Math.exp(-e.deltaY*scale*.0012))
    }
    canvas.ondblclick=e=>{
      const f=hit(e)
      if(!f)return
      const area=bounds(f.points?this.drawnFaces.filter(b=>b.path===f.path):[f])
      if(area)this.transition({target:area.center,zoom:1.85,dx:0,dy:0})
    }
    this.observer=new ResizeObserver(refresh)
    this.observer.observe(canvas)
  }
  display(s,selected=[]){
    this.emitter=null
    this.hover=null
    this.canvas.removeAttribute('aria-description')
    this.canvas.style.cursor=''
    if(!s.mesh || s.mesh!==this.mesh){
      this.faces=s.mesh?(s.mesh.batches||[]).map(nativeBatch):sketch(s).map(sketchBatch)
      this.mesh=s.mesh
    }
    this.selected=selected
    this.refresh()
  }
  get moving(){return !!this.motion.frame}
  transition(to){this.motion.transition(to)}
  snap(to){
    this.motion.stop()
    Object.assign(this.cam,to)
    this.refresh()
  }
  framing(){
    const area=bounds(this.faces)
    if(!area)return {}
    const w=this.canvas.clientWidth,h=this.canvas.clientHeight
    const available=w&&h ? .455*Math.min(w,h)/Math.min(w/13.15,h/9.5) : 4.3
    return {target:area.center,zoom:Math.min(8,available/Math.max(.01,area.radius)),dx:0,dy:0}
  }
  fit(){this.snap(this.framing())}
  draw(){
    const canvas=this.canvas,c=this.cam
    if(!canvas.clientWidth||!canvas.clientHeight)return
    const longest=Math.max(canvas.clientWidth,canvas.clientHeight)
    // Bound the moving frame cost; redraw at full quality as soon as it settles.
    const d=this.dpi=this.moving&&this.mesh?Math.min(1.25,Math.max(.75,900/longest)):
      Math.min(2,Math.max(1,1450/longest))
    const w=Math.round(canvas.clientWidth*d),h=Math.round(canvas.clientHeight*d)
    if(!this.image||canvas.width!==w||canvas.height!==h){
      canvas.width=w
      canvas.height=h
      this.image=this.ctx.createImageData(w,h)
      this.buf=new Uint32Array(this.image.data.buffer)
      this.ids=new Uint32Array(w*h)
      this.z=new Float32Array(w*h)
    }
    const {z,ids,buf}=this
    buf.fill(0);z.fill(-Infinity);ids.fill(0)
    const scale=Math.min(w/13.15,h/9.5)*c.zoom
    const cs=Math.cos(c.yaw),sn=Math.sin(c.yaw),cp=Math.cos(c.pitch),sp=Math.sin(c.pitch)

    const ox=w/2+d*c.dx,oy=h/2+d*c.dy
    const [cx,cy,cz]=c.target
    for(let index=0;index<this.faces.length;index++){
      const f=this.faces[index]
      const {positions,indices,colors,alpha}=f
      if(this.projected.length<positions.length)this.projected=new Float32Array(positions.length)
      const points=this.projected
      for(let n=0;n<positions.length;n+=3){
        const x=positions[n]-cx,y=positions[n+1]-cy,a=positions[n+2]-cz
        const q=a*cs-x*sn
        points[n]=ox+(x*cs+a*sn)*scale
        points[n+1]=oy-(y*cp-q*sp)*scale
        points[n+2]=(q*cp+y*sp)*scale
      }
      const selected=this.selected.some(p=>p&&(p===f.path||f.path?.startsWith(p+'/')||f.channels?.includes(p)))
      const strength=selected?1:0
      const highlight=!!this.emitter && f.emitter===this.emitter
      const unlit=c.neutral||f.glow
      for(let n=0;n<indices.length;n+=3){
        const ia=3*indices[n],ib=3*indices[n+1],ic=3*indices[n+2]
        const x=points[ia],x1=points[ib],x2=points[ic]
        const y=points[ia+1],y1=points[ib+1],y2=points[ic+1]
        const xmin=Math.max(0,Math.ceil(Math.min(x,x1,x2))),xmax=Math.min(w-1,Math.max(x,x1,x2))
        if(xmin>xmax)continue
        const ymin=Math.max(0,Math.ceil(Math.min(y,y1,y2))),ymax=Math.min(h-1,Math.max(y,y1,y2))
        if(ymin>ymax)continue
        const t=points[ia+2],ax=x1-x,ay=y1-y,az=points[ib+2]-t
        const bx=x2-x,by=y2-y,bz=points[ic+2]-t
        const det=ax*by-ay*bx
        if(Math.abs(det)<.001)continue
        // Double-sided lighting also covers mirrored geometry with reversed winding.
        let k=1
        if(!unlit){
          const nx=ay*bz-az*by,ny=az*bx-ax*bz
          // Projection above flips Y. Light comes from the top left.
          const light=(-.32*nx-.78*ny+.51*det)*Math.sign(det)/Math.sqrt(nx*nx+ny*ny+det*det)
          // Native RGB already contains studio lighting and reflections.
          k=this.mesh ? .83+.19*Math.max(0,light) : .54+.64*Math.max(0,light)
        }
        k*=1-.22*strength
        const r=colors[ia],g=colors[ia+1],b=colors[ia+2]
        const ru=colors[ib]-r,gu=colors[ib+1]-g,bu=colors[ib+2]-b
        const rv=colors[ic]-r,gv=colors[ic+1]-g,bv=colors[ic+2]-b
        const red=r*k+80*strength+.5,green=g*k+49*strength+.5,blue=b*k+22*strength+.5
        const a0=alpha?alpha[indices[n]]:255
        const au=alpha?alpha[indices[n+1]]-a0:0,av=alpha?alpha[indices[n+2]]-a0:0
        const flat=highlight||!(ru||gu||bu||rv||gv||bv)
        const col=highlight?0xff1a96ff:0xff000000 | Math.min(255,red) | Math.min(255,green)<<8 | Math.min(255,blue)<<16
        const du=by/det,dv=-ay/det
        for(let j=ymin;j<=ymax;j++){
          let u=((xmin-x)*by-(j-y)*bx)/det,v=((j-y)*ax-(xmin-x)*ay)/det
          for(let i=xmin;i<=xmax;i++,u+=du,v+=dv){
            if(u< -1e-8||v< -1e-8||u+v>1.00000001)continue
            const at=j*w+i,depth=t+az*u+bz*v
            if(depth<z[at])continue
            const opacity=alpha?Math.min(255,a0+au*u+av*v):255
            if(opacity<.5)continue
            z[at]=depth
            ids[at]=index+1
            const color=flat?col:0xff000000 |
              Math.min(255,red+k*(ru*u+rv*v)) |
              Math.min(255,green+k*(gu*u+gv*v))<<8 |
              Math.min(255,blue+k*(bu*u+bv*v))<<16
            buf[at]=opacity<255?compositeSurface(color,buf[at],opacity):color
          }
        }
      }
    }
    this.ctx.putImageData(this.image,0,0)
    this.drawnFaces=this.faces
    // Flight evidence stays paired with its own center, even in a parked view.
    const at=this.emitter ? this.mesh?.flightEmitters?.indexOf(this.emitter) : -1
    const center=at>=0 && this.mesh.centers?.[at]
    if(center){
      const x=center[0]-cx,y=center[1]-cy,a=center[2]-cz
      const px=ox+(x*cs+a*sn)*scale,py=oy-(y*cp-(a*cs-x*sn)*sp)*scale
      this.ctx.save()
      this.ctx.beginPath()
      this.ctx.arc(px,py,Math.max(10*d,scale*.3),0,Math.PI*2)
      this.ctx.lineWidth=4*d
      this.ctx.strokeStyle='#23190f'
      this.ctx.stroke()
      this.ctx.lineWidth=2*d
      this.ctx.strokeStyle='#ffae3f'
      this.ctx.stroke()
      this.ctx.restore()
    }
  }
}
