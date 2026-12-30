import http.client
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from src.adapters.source import Source
from src.main import serve


class Scene(unittest.TestCase):
    def test_assets(self):
        with TemporaryDirectory() as tmp, serve(lambda url: None, Path(tmp), Source()) as server:
            for path,expected in [('/scene.js',200),('/geometry.js',200),('/renderer/scene.js',404),
                                  ('/../renderer/scene.js',404),('/scene.js?x',404)]:
                client=http.client.HTTPConnection(*server.server_address)
                client.request('GET',path)
                with client.getresponse() as r:
                    self.assertEqual(r.status,expected)
                client.close()


def mesh_check():
    """Exercise the actual rasterizer in Edge using only in-memory triangles."""
    from tests.live import browser_api
    sync_playwright = browser_api()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge')
        p=browser.new_page()
        p.set_content('<canvas style="width:400px;height:300px"></canvas>')
        for name in ['geometry.js','scene.js']:
            p.add_script_tag(path=str(Path('src/renderer',name)))
        p.evaluate("""() => {
            const bytes=a=>new Uint8Array(a.buffer).toBase64()
            const triangle=(path,x,z,flip=false)=>({
              path,material:'alloy',channels:['paint'],glow:false,
              positions:bytes(new Float32Array([x-2,-2,z,x+2,-2,z,x,2,z])),
              indices:bytes(new Uint32Array(flip?[2,1,0]:[0,1,2])),
              colors:bytes(new Uint8Array([255,0,0,0,255,0,0,0,255]))
            })
            const mesh={batches:[triangle('wing/a/fin',0,1),triangle('body',0,-1,true),
                                 triangle('wing/b/fin',3,1,true)],
                        flightEmitters:['left','right','left'],centers:[[0,0,1],[3,0,1],[0,0,1]]}
            const canvas=document.querySelector('canvas')
            const c=Object.assign(camera(),{neutral:true,yaw:0,pitch:0})
            const sc=new Scene(canvas,c,()=>{},path=>window.key=path)
            Object.assign(window,{sc,c,mesh,triangle,bytes,canvas})
            sc.display({mesh},[])
            sc.draw()
            window.sample=()=>Array.from(sc.ctx.getImageData(canvas.width/2,canvas.height/2,1,1).data)
        }""")
        # Native meshes already include studio light. The top of a flat
        # panel should keep the swatch bright under the default camera.
        for flip in (False,True):
            top,bottom,neutral,glow=p.evaluate("""flip=>{
                const part=triangle('panel',0,0,flip)
                part.positions=bytes(new Float32Array([-2,0,-2,2,0,-2,0,0,2]))
                part.colors=bytes(new Uint8Array([200,160,80,200,160,80,200,160,80]))
                function read(pitch,neutral=false,glow=false){
                    Object.assign(c,{pitch,neutral})
                    sc.display({mesh:{batches:[{...part,glow}]}},[])
                    sc.fit();sc.draw()
                    return sample().slice(0,3)
                }
                const result=[read(.43),read(-.43),read(.43,true),read(-.43,false,true)]
                Object.assign(c,{pitch:0,neutral:true,zoom:1,target:[0,0,0]})
                sc.display({mesh},[]);sc.draw()
                return result
            }""",flip)
            assert all(185<=top[0]<=210 and a>b for a,b in zip(top,bottom)),(top,bottom)
            assert neutral==glow==[200,160,80]
        assert p.evaluate('flightIds({mesh})')==['left','right']
        pixel=p.evaluate('sample()')
        assert all(abs(a-b)<=1 for a,b in zip(pixel,[64,64,128,255])),pixel
        p.locator('canvas').hover()
        assert 'alloy' in p.locator('canvas').get_attribute('aria-description')
        assert not p.locator('canvas').get_attribute('title')
        assert p.evaluate('sample()')==pixel
        p.locator('canvas').click()
        assert p.evaluate('key')=='wing/a/fin'
        p.locator('canvas').dblclick()
        p.wait_for_function('!sc.moving')
        assert p.evaluate('c.target')==[0,0,1]
        p.mouse.move(0,0)
        for path in ['wing','paint']:
            tinted=p.evaluate("""path=>{
                Object.assign(c,{zoom:1,target:[0,0,0]})
                sc.display({mesh},[path]); sc.draw(); return sample()
            }""",path)
            assert tinted[0]>pixel[0] and tinted[0]-pixel[0]>tinted[1]-pixel[1]
        assert p.evaluate("""() => {
            sc.display({mesh},[]);sc.draw()
            const normal=canvas.toDataURL()
            sc.emitter='right';sc.draw()
            return normal!==canvas.toDataURL()
        }""")
        assert p.evaluate("""() => {
            const wide=triangle('wide',0,1), vertices=new Float32Array(150003)
            vertices[0]=-6;vertices[4]=1;vertices[150000]=6
            wide.positions=bytes(vertices)
            wide.indices=bytes(new Uint32Array([0,1,50000]))
            wide.colors=bytes(new Uint8Array(vertices.length))
            sc.display({mesh:{batches:[wide]}},[]); sc.fit(); sc.draw()
            return c.zoom>0 && c.zoom<1 && sc.ids.some(Boolean)
        }""")
        assert p.evaluate("""() => {
            sc.display({mesh:{}},[]); sc.draw()
            return !sc.ids.some(Boolean) && !flightIds({mesh:{}}).length
        }""")
        browser.close()


def browser_check():
    """Run explicitly with the isolated development interpreter and installed Edge."""
    from tests.live import browser_api
    sync_playwright = browser_api()
    mesh_check()
    with TemporaryDirectory() as tmp, serve(lambda url:None,Path(tmp),Source()) as s, sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge')
        p=browser.new_page(viewport=dict(width=1360,height=840))
        errors=[]
        p.on('pageerror',lambda err: errors.append(err))
        from tests.test_editor import until
        def settled():
            until(p,'!scene.moving')
            p.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))')
        p.goto(f'http://127.0.0.1:{s.server_port}/')
        p.set_default_timeout(5000)
        p.wait_for_selector('#tree button')
        until(p,'scene.faces.length>0 && scene.ids?.some(Boolean)')
        print(p.evaluate('scene.faces.length'))
        for i,count in enumerate([11,11,1,3]):
            p.click('#tools summary')
            p.select_option('#preset',str(i))
            until(p,f"state.doc.name===init.presets[{i}].name && scene.drawnFaces===scene.faces && new Set(scene.faces.map(f=>f.emitter).filter(Boolean)).size==={count}")
        p.click('#tools summary')
        p.select_option('#preset','0')
        until(p,'jets.length===11 && scene.drawnFaces===scene.faces')
        p.click('#jetCheck')
        assert p.evaluate('scene.emitter!==null')
        p.get_by_text('复位',exact=True).click()
        settled()
        box=p.locator('#model').bounding_box()
        x=box['x']+box['width']/2
        y=box['y']+box['height']/2
        p.mouse.move(x,y)
        p.mouse.down()
        p.mouse.move(x+64,y+225,steps=12)
        p.mouse.up()
        p.mouse.wheel(0,-140)
        p.wait_for_timeout(150)
        p.mouse.down(button="right")
        p.mouse.move(x,y)
        p.mouse.up(button="right")
        settled()
        assert p.evaluate("cam.pitch>Math.PI/2 && cam.dx<-55 && cam.zoom>1")
        a=p.evaluate("JSON.stringify(cam)")
        print(a)
        p.get_by_text('切到停泊').click()
        p.get_by_text('切到飞行').wait_for()
        assert p.evaluate("JSON.stringify(cam)")==a
        p.get_by_text('切到飞行').click()
        p.get_by_text('切到停泊').wait_for()
        for b in p.locator('#views button').all():
            b.click()
            settled()
            assert p.evaluate('name=>views[name][0]===cam.yaw && views[name][1]===cam.pitch',b.inner_text())
        p.get_by_text('复位',exact=True).click()
        settled()
        p.wait_for_timeout(150)
        p.mouse.dblclick(x,y)
        settled()
        assert p.evaluate("cam.zoom===1.85 && active==='pit'")
        p.get_by_text('复位',exact=True).click()
        settled()
        p.wait_for_timeout(250)
        assert p.evaluate("cam.zoom===1")
        assert not errors,errors
        browser.close()
