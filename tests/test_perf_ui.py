"""Performance panel contract and an opt-in Edge test using disposable projects."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.main import serve
from tests.live import browser_api
from tests.test_sc_ui import Controls


UI = Path(__file__).resolve().parents[1] / 'src/ui/static'


class SearchMetrics(TestCase):
    def test_search_shows_three_distinct_performance_readouts(self):
        controls = Controls()
        html = (UI / 'index.html').read_text('utf8')
        controls.feed(html)
        for key in ('speed5', 'speed', 'workerThreads'):
            self.assertEqual(controls.entries[key][0], 'strong')
        for label in ('近 5 秒', '本轮均速', '生效线程'):
            self.assertIn(label, html)

    def test_desktop_reads_engine_limits_and_defers_thumbnails(self):
        app = (UI / 'app.js').read_text('utf8')
        cards = (UI / 'cards.js').read_text('utf8')
        for key in ('speed5', 'memoryThreadLimit', 'targetThreads', 'threads', 'load'):
            self.assertIn('job.' + key, app)
        self.assertIn('shipCards.setSearching', app)
        self.assertIn('点击查看 3D', cards)


def browser_check():
    """Exercise display transitions with synthetic telemetry, without a live scan."""
    with TemporaryDirectory() as data, serve(lambda _: None, data) as server, browser_api()() as pw:
        browser = pw.chromium.launch(channel='msedge')
        try:
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://' + server.host)
            page.click('#searchTab')
            page.wait_for_function("()=>!!searchState && !document.querySelector('.searchBody').inert")
            for width in (821, 907, 1024, 1280, 1366, 1440, 1920):
                page.set_viewport_size({'width': width, 'height': 768})
                values = page.evaluate("""()=>{
                  const results=[]
                  init.source.status='ready'
                  init.source.reason=''
                  init.source.load='max'
                  for(const [threads,load,status] of [[16,'balanced','running'],[18,'max','running'],
                          [20,'max','running'],[20,'max','paused']]){
                    currentJob={status,threads,load,targetThreads:load==='max'?20:16,memoryThreadLimit:threads,
                      speed:1342.7,speed5:2456.9,done:116277,valid:72888,hits:4231,inFlight:10000}
                    paintJob()
                    actionState()
                    const nodes=[...document.querySelectorAll('.metrics strong,.metrics small,#reason')]
                    const overflow=nodes.filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.textContent)
                    results.push({avg:$('speed').textContent,recent:$('speed5').textContent,
                      threads:$('workerThreads').textContent,notice:$('reason').textContent,
                      y:$('modes').getBoundingClientRect().top,overflow})
                  }
                  return results
                }""")
                assert not any(item['overflow'] for item in values), (width, values)
                assert len({item['y'] for item in values[:3]}) == 1, (width, values)
                assert '切换' in values[0]['notice'] and '内存' in values[1]['notice'], values
                assert '内存' not in values[2]['notice']
                assert [item['threads'] for item in values] == ['16', '18', '20', '—']
                assert values[1]['avg'] == '1342.7' and values[1]['recent'] == '2456.9'
                assert values[-1]['recent'] == '—'
            assert not errors, errors
        finally:
            browser.close()


if __name__ == '__main__':
    browser_check()
