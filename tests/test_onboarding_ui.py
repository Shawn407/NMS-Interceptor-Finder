"""First-use controls, local API contracts and an optional offline Edge check."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.test_sc_ui import Controls
from src.release import REPOSITORY, VERSION


UI = Path(__file__).resolve().parents[1] / 'src/ui/static'


class OnboardingUI(TestCase):
    def test_setup_controls_and_accessibility(self):
        controls = Controls()
        controls.feed((UI / 'index.html').read_text('utf8'))
        entries = controls.entries
        for name in ('setupInstall', 'setupChoose', 'openGithub'):
            tag, attrs = entries[name]
            self.assertEqual(tag, 'button')
            self.assertNotIn('href', attrs)
            self.assertNotIn('onclick', attrs)
        self.assertIn('hidden', entries['setupPanel'][1])
        self.assertEqual(entries['setupMessage'][1]['role'], 'status')
        tag, attrs = entries['setupProgress']
        self.assertEqual((tag, attrs['max']), ('progress', '100'))
        self.assertTrue(attrs['aria-label'])

    def test_about_free_and_official_link(self):
        html = (UI / 'index.html').read_text('utf8')
        controls = Controls()
        controls.feed(html)
        entries = controls.entries
        self.assertEqual(entries['freeNotice'][1]['aria-controls'], 'aboutDialog')
        self.assertEqual(entries['aboutDialog'][0], 'dialog')
        self.assertEqual(entries['aboutGithub'][0], 'button')
        self.assertNotIn('href', entries['aboutGithub'][1])
        for phrase in ('完全免费', '严禁倒卖', '会员', '广告', '有偿代寻船', 'CC BY-NC-SA 4.0'):
            self.assertIn(phrase, html)
        script = (UI / 'app.js').read_text('utf8')
        self.assertIn("$('aboutGithub')", script)

    def test_no_webview_redirect_or_client_supplied_paths(self):
        markup = (UI / 'index.html').read_text('utf8')
        self.assertNotIn('https://', markup)
        script = (UI / 'app.js').read_text('utf8')
        self.assertIn("api('openGithub')", script)
        self.assertNotIn("api('openGithub',", script)
        for action in ('setupStatus', 'setupInstall', 'setupChoose'):
            self.assertIn(repr(action), script)
        self.assertNotIn('window.open(', script)
        self.assertNotIn('location.href=', script)


def about_flow(page, open_link=False):
    original = page.url
    page.click('#freeNotice')
    dialog = page.locator('#aboutDialog')
    assert dialog.is_visible()
    assert '关于与免费声明' in dialog.inner_text()
    assert '严禁倒卖' in dialog.inner_text()
    assert dialog.locator('#aboutGithub').inner_text().strip() == REPOSITORY
    if open_link:
        with page.expect_response(lambda r: r.request.method == 'POST'
                                  and r.request.post_data_json == {'action': 'openGithub'}) as event:
            page.click('#aboutGithub')
        assert event.value.json() == {'opened': True}
        assert page.url == original and dialog.is_visible()
    page.click('#aboutClose')
    assert not dialog.is_visible()


def offline_check():
    """Exercise retry, cancellation, progress and single reload without a download."""
    from src.main import serve
    from tests.live import browser_api
    sync_playwright = browser_api()
    with TemporaryDirectory() as tmp, serve(lambda _: None, tmp) as server, sync_playwright() as pw:
        dispatch = server.dispatch
        requests, errors = [], []
        status = dict(available=True, engine=False, game=False, ready=False, busy=False,
                      progress=0, message='', failed=False, revision=0,
                      version=VERSION, repository='https://github.com/Shawn407/NMS-Interceptor-Finder')

        def isolated(payload, *args, **kwargs):
            action = payload['action']
            if action == 'init':
                requests.append(action)
                return dict(dispatch(payload, *args, **kwargs), setup=status.copy())
            if action in ('setupInstall', 'setupStatus', 'setupChoose', 'openGithub'):
                assert payload == {'action': action}
                requests.append(action)
                if action == 'openGithub':
                    return {'opened': True}
                if action == 'setupChoose':
                    status.update(game=True, message='已找到游戏')
                if action == 'setupInstall':
                    status.update(progress=15, busy=True, message='正在下载组件', failed=False)
                if action == 'setupStatus':
                    if requests.count('setupInstall') == 1:
                        status.update(busy=False, failed=True, message='下载中断，请重试')
                    else:
                        status.update(busy=False, engine=True, ready=True, progress=100,
                                      revision=1, message='配置完成')
                return status.copy()
            return dispatch(payload, *args, **kwargs)

        server.dispatch = isolated
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_default_timeout(6000)
            url = 'http://' + server.host + '/'
            page.goto(url)
            page.wait_for_selector('#setupInstall')
            for width, height in [(821, 560), (907, 560), (1151, 768), (1280, 720), (1600, 900)]:
                page.set_viewport_size(dict(width=width, height=height))
                assert page.evaluate("""() => {
                  const controls = document.querySelectorAll('header button,#setupPanel button')
                  return document.body.scrollWidth <= innerWidth && document.body.scrollHeight <= innerHeight &&
                    [...controls].every(x => x.scrollWidth <= x.clientWidth + 1)
                }"""), (width, height)
            assert status['repository'] in page.get_attribute('#openGithub', 'title')
            assert status['version'] in page.get_attribute('#openGithub', 'title')
            with page.expect_response(lambda r: r.request.post_data_json == {'action': 'openGithub'}
                                      if r.request.method == 'POST' else False):
                page.click('#openGithub')
            assert page.url == url and requests.count('openGithub') == 1
            about_flow(page, open_link=True)
            assert requests.count('openGithub') == 2
            page.click('#setupChoose')
            page.wait_for_selector('#setupMessage:has-text("已找到游戏")')
            page.click('#setupInstall')
            page.wait_for_selector('#setupProgress')
            assert page.is_disabled('#setupInstall') and page.is_disabled('#setupChoose')
            page.wait_for_selector('#setupInstall:has-text("重试")')
            assert page.is_visible('#setupMessage:has-text("下载中断")')
            page.click('#setupInstall')
            page.wait_for_selector('#setupPanel', state='hidden')
            page.wait_for_selector('#tree button')
            assert requests.count('init') == 2 and requests.count('setupStatus') == 2, requests
            assert not errors, errors
        finally:
            browser.close()
