"""Opt-in Edge camera checks. Only timings and camera values leave the page."""
from math import dist, isclose, pi, remainder
from tempfile import TemporaryDirectory

from tests.live import require_live
from src.adapters.source import Source
from src.main import serve
from tests.test_editor import until


# Record from inside Edge: waiting for Python between samples would miss frames
# on slow software-rendered machines. The actual mouse down establishes pointer
# capture; finish each drag and release in the same JS turn to avoid IPC jitter.
TRACE = """async ({action,x,y}) => {
    const model=scene.canvas, camera=scene.cam
    const sample=()=>({t:performance.now(),moving:scene.moving,
        v:[camera.yaw,camera.pitch,camera.zoom,camera.dx,camera.dy,...camera.target]})
    const before=sample()
    if(action==='rotate'||action==='pan'){
        const right=action==='pan'
        for(const [type,dx,dy] of [['pointermove',15,9],['pointermove',46,23],['pointerup',46,23]]){
            model.dispatchEvent(new PointerEvent(type,{pointerId:window.cameraPointer,pointerType:'mouse',
                clientX:x+dx,clientY:y+dy,button:right?2:0,
                buttons:type==='pointerup'?0:right?2:1,bubbles:true,cancelable:true}))
        }
    }else if(action==='zoom'){
        model.dispatchEvent(new WheelEvent('wheel',{clientX:x,clientY:y,deltaY:-180,
            bubbles:true,cancelable:true}))
    }else{
        const b=[...document.querySelectorAll('#views button,.camTools button')]
            .find(b=>b.textContent.trim()===action)
        if(!b)throw Error('找不到视角按钮 '+action)
        b.click()
    }
    const frames=[sample()]
    let quiet=0
    while(quiet<3){
        await new Promise(requestAnimationFrame)
        const frame=sample()
        frames.push(frame)
        if(frame.t-before.t>8000)throw Error('相机没有停止 '+action)
        quiet=frame.moving?0:quiet+1
    }
    return {before,frames}
}"""


def trace(page, action):
    box = page.locator('#model').bounding_box()
    x = int(box['x'] + box['width']/2)
    y = int(box['y'] + box['height']/2)
    button = {'rotate': 'left', 'pan': 'right'}.get(action)
    if button:
        page.mouse.move(x, y)
        page.evaluate("""() => scene.canvas.addEventListener('pointerdown',
            e=>window.cameraPointer=e.pointerId,{once:true})""")
        page.mouse.down(button=button)
    try:
        record = page.evaluate(TRACE, dict(action=action, x=x, y=y))
    finally:
        if button:
            page.mouse.up(button=button)
    frames = record['frames']
    assert frames[0]['moving'] is True, (action, '相机没有过渡')
    assert all(f['moving'] is False and f['v']==frames[-1]['v'] for f in frames[-3:]), action
    return record['before']['v'], frames


def inertia(page, action, axes):
    before, frames = trace(page, action)
    values = [f['v'][axes] for f in frames]
    assert dist(before[axes], values[-1]) > .01, (action, '输入无效')
    assert dist(values[0], values[-1]) > .001, (action, '松手后没有继续移动')
    steps = []
    for i, (a, b) in enumerate(zip(values, values[1:])):
        displacement = dist(a, b)
        if displacement > 1e-9:
            steps.append((displacement, frames[i+1]['t']-frames[i]['t']))
    assert len(steps) >= 3, (action, '缺少连续帧', steps)

    def speed(segment):
        return sum(s[0] for s in segment) / max(1, sum(s[1] for s in segment))

    # Compare elapsed-time-normalized windows instead of requiring constant FPS.
    window = max(1, len(steps)//3)
    start, end = speed(steps[:window]), speed(steps[-window:])
    assert 0 < end < start, (action, '未观察到减速', steps)
    return len(steps), round(end/start, 4)


def transition(page, action, target):
    before, frames = trace(page, action)
    finish = frames[-1]['v']
    for i, (actual, expected) in enumerate(zip(finish, target, strict=True)):
        delta = remainder(actual-expected, 2*pi) if i < 2 else actual-expected
        assert isclose(delta, 0, abs_tol=1e-7), (action, i, actual, expected)
    middle = {tuple(f['v']) for f in frames if f['v']!=before and f['v']!=finish}
    assert middle, (action, '未观察到中间帧')
    elapsed = frames[-3]['t'] - frames[0]['t']
    assert elapsed >= 160, (action, elapsed)
    return len(middle), round(elapsed)


def check_hover(page):
    # Choose an occupied interior pixel away from floating toolbar controls.
    x, y = page.evaluate("""() => {
        const {canvas,ids,dpi,faces,buf}=scene
        const rect=canvas.getBoundingClientRect(), w=canvas.width
        for(let y=30; y<canvas.clientHeight-30; y+=2){
            for(let x=20; x<canvas.clientWidth-20; x+=2){
                const cx=Math.ceil(rect.left+x), cy=Math.ceil(rect.top+y)
                const i=Math.floor((cy-rect.top)*dpi)*w+Math.floor((cx-rect.left)*dpi)
                if(!faces[ids[i]-1]?.path||ids[i-3]!==ids[i]||ids[i+3]!==ids[i])continue
                if(document.elementFromPoint(cx,cy)!==canvas)continue
                window.beforeHover=buf.slice()
                window.overBody=false
                canvas.addEventListener('pointermove',()=>{window.overBody=true},{once:true})
                return [cx,cy]
            }
        }
        throw Error('模型中找不到可悬停的部件')
    }""")
    page.mouse.move(x, y)
    changed = page.evaluate("""async () => {
        for(let i=0;i<3;i++)await new Promise(requestAnimationFrame)
        if(!window.overBody)throw Error('没有触发悬停')
        const changed=scene.buf.some((v,i)=>v!==window.beforeHover[i])
        delete window.beforeHover
        return changed
    }""")
    assert not changed, '鼠标悬停改变了机体颜色'
    page.mouse.move(0, 0)


def exercise(page, real):
    page.wait_for_selector('#tree button')
    page.click('#tools summary')
    page.select_option('#preset', '0')
    until(page, """state?.doc.name===init.presets[0].name && jets.length===11 &&
        scene.drawnFaces===scene.faces && scene.ids?.some(Boolean) && !scene.moving""", seconds=30)
    assert page.evaluate('!!scene.mesh') == real
    assert page.evaluate('!scene.selected.length')
    check_hover(page)
    movement = {action: inertia(page, action, axes) for action, axes in [
        ('rotate', slice(0, 2)), ('pan', slice(3, 5)), ('zoom', slice(2, 3))]}
    fitting = page.evaluate("""() => {
        const {clientWidth:w,clientHeight:h}=scene.canvas
        const {center,radius}=bounds(scene.faces)
        const available=.455*Math.min(w,h)/Math.min(w/13.15,h/9.5)
        return [Math.min(8,available/Math.max(.01,radius)),0,0,...center]
    }""")
    current = page.evaluate('[scene.cam.yaw,scene.cam.pitch]')
    transitions = {'适应窗口': transition(page, '适应窗口', current + fitting)}
    for title, orientation in [('正面',[0,0]), ('背面',[pi,0]), ('俯视',[0,pi/2]),
                               ('仰视',[0,-pi/2]), ('斜前',[-.58,.43]), ('左侧',[-pi/2,0]),
                               ('右侧',[pi/2,0])]:
        transitions[title] = transition(page, title, orientation + fitting)
    inertia(page, 'pan', slice(3, 5))
    inertia(page, 'zoom', slice(2, 3))
    reset = [-.58,.43] + (fitting if real else [1,0,0,0,0,0])
    transitions['复位'] = transition(page, '复位', reset)
    print('native' if real else 'offline', 'inertia (frames, speed ratio)', movement,
          'transitions (frames, ms)', transitions)


def browser_check(real=False):
    from tests.live import browser_api
    sync_playwright = browser_api()
    source = require_live() if real else Source()
    try:
        if real:
            assert source.info()['modelReady']
        with TemporaryDirectory() as root, serve(lambda _:None, root, source) as server, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport=dict(width=1380, height=900))
                errors = []
                page.on('pageerror', lambda err: errors.append(str(err)))
                page.goto('http://'+server.host)
                exercise(page, real)
                assert not errors, errors
            finally:
                browser.close()
    finally:
        if real:
            for worker in (source.provider, source.model):
                if worker:
                    worker.close()
