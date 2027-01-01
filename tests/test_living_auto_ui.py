"""Living search control contract. Run directly for the optional Edge layout test."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.main import serve
from tests.live import browser_api
from tests.test_sc_ui import Controls


UI = Path(__file__).resolve().parents[1] / 'src/ui/static'


class LivingContinuousUI(TestCase):
    def test_fixed_and_continuous_search_controls(self):
        controls = Controls()
        page = (UI/'index.html').read_text('utf8')
        controls.feed(page)
        fields = controls.entries
        self.assertEqual(fields['bioLimit'][1]['value'], '30')
        self.assertEqual(fields['bioStopRule'][0], 'select')
        self.assertIn('hidden', fields['bioStopField'][1])
        section = page.split('id="bioSearch"')[1].split('id="bioLocator"')[0]
        for key in ('fixed','continuous'):
            self.assertIn(f'data-mode="{key}"', section)
        for stop in ('none','any','gold','rainbow'):
            self.assertIn(f'value="{stop}"', section)

    def test_speed_and_thread_readouts(self):
        controls = Controls()
        controls.feed((UI/'index.html').read_text('utf8'))
        for name in ('bioSpeed5', 'bioSpeed', 'bioThreads'):
            self.assertEqual(controls.entries[name][0], 'strong')
        script = (UI/'living.js').read_text('utf8')
        self.assertIn('r.speed5', script)
        self.assertIn('r.memoryThreadLimit', script)
        self.assertIn('r.note', script)


def browser_check():
    """Layout only. Inject status replies for a running job and a legacy checkpoint."""
    with TemporaryDirectory() as data, serve(lambda _: None, data) as server, browser_api()() as pw:
        browser = pw.chromium.launch(channel='msedge')
        try:
            page = browser.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto('http://' + server.host)
            page.wait_for_selector('#shipType:enabled')
            page.click('#searchTab')
            page.wait_for_function("()=>!!searchState && !document.querySelector('.searchBody').inert")
            page.evaluate("""()=>{
              const common={doc:{name:'联合寻船'},shape:'strict',dimension:10,hits:0,items:[]}
              const projects=[{...common,id:'live',mode:'continuous',limit:0,status:'running',
                stopRule:'none',systems:1234,planets:3210,scanned:12000000,skipped:100,
                speed5:23456.7,speed:21234.6,threads:14,targetThreads:16,memoryThreadLimit:14,load:'balanced'},
                {...common,id:'old',limit:30,status:'paused',systems:4,planets:8,scanned:12000,elapsed:3}]
              const original=api
              api=async (action,args)=>{
                if(action==='bioList')return {projects,blueprints:[],favorites:[]}
                if(action==='bioStatus')return projects.find(p=>p.id===args.id)
                return original(action,args)
              }
            }""")
            page.select_option('#shipType','living')
            page.wait_for_function("()=>$('bioThreads').textContent==='14'")
            assert '内存' in page.inner_text('#bioHint')
            assert not page.locator('#bioProgress progress').evaluate('el=>el.hasAttribute("value")')
            assert page.inner_text('#bioSpeed5') == '23456.7' and page.inner_text('#bioSpeed') == '21234.6'
            page.click('#bioMode [data-mode=continuous]')
            assert page.is_hidden('#bioLimit') and page.is_visible('#bioStopRule')
            assert page.input_value('#bioStopRule') == 'none'
            assert page.is_disabled('#bioStopRule option[value=rainbow]')
            assert page.is_disabled('#bioStart')
            for width in (821, 907, 1024, 1280, 1366, 1440, 1920):
                page.set_viewport_size({'width':width,'height':768})
                clipped = page.evaluate("""()=>[...document.querySelectorAll(
                  '#bioSearch .bioRun, #bioRates, #bioProgress, #bioHint, .bioConfig, #bioMode button'
                )].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.id||n.className)""")
                assert not clipped,(width,clipped)
            page.select_option('#bioJobs','old')
            page.wait_for_function("()=>$('bioCounts').textContent.includes('4 / 30')")
            assert page.inner_text('#bioSpeed') == '4000.0'
            assert page.inner_text('#bioThreads') == page.inner_text('#bioSpeed5') == '—'
            assert page.is_visible('#bioResume') and page.is_hidden('#bioPause')
            page.click('#bioMode [data-mode=fixed]')
            assert page.is_visible('#bioLimit') and page.is_hidden('#bioStopRule')
            assert not errors, errors
        finally:
            browser.close()


if __name__ == '__main__':
    browser_check()
