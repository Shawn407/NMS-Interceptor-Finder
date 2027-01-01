"""Release pins, contributor attribution, and the two player guides."""
from hashlib import sha256
from pathlib import Path
import re
import unittest

from scripts import pin_engine, package
from src import release
from src.adapters import offline


ROOT = Path(__file__).resolve().parents[1]
ZH = 'f79c327c2c68ccafe29dfa89e8789aac2f73c3514ae869b0f614d14a6c282aae'
EN = '944f7e38b765c74a4687b7c66194c1d1f83368ffd7e56a48efd12ae085a93f29'


class ReleaseIdentity(unittest.TestCase):
    def test_release_origin_and_protocol(self):
        self.assertEqual(pin_engine.engine_url(release.REPOSITORY), offline.RELEASE_URL)
        for prefix in ('https://github.com/', 'git@github.com:', 'ssh://git@github.com/'):
            url = pin_engine.engine_url(prefix + 'example/NMS-Interceptor-Finder.git')
            self.assertEqual(url, 'https://github.com/example/NMS-Engine-CLI/releases/download/'
                             f'v{offline.VERSION}/NMS-Engine-CLI-win64.zip')
        for url in ('https://github.com.invalid/user/NMS-Interceptor-Finder',
                    'https://github.com/user/other', 'file:///NMS-Interceptor-Finder'):
            with self.assertRaises(ValueError):
                pin_engine.engine_url(url)
        self.assertEqual(offline.PROTOCOL, 1)
        for digest in (offline.PACK_SHA256, offline.MANIFEST_SHA256):
            self.assertRegex(digest, r'^[a-f0-9]{64}$')

    def test_bilingual_attribution(self):
        notices = (ROOT/'THIRD_PARTY_NOTICES.md').read_text('utf8')
        html = (ROOT/'src/ui/static/index.html').read_text('utf8')
        panel = html.split('<details id="developerTerms">')[1].split('</details>')[0]
        for name, lang, digest, nav in (
                ('README.md', 'zh-CN', ZH, '简体中文 | [English](README_EN.md)'),
                ('README_EN.md', 'en', EN, '[简体中文](README.md) | English')):
            readme = (ROOT/name).read_text('utf8')
            self.assertEqual(readme.splitlines()[0], nav)
            source = [line.removeprefix('> ') for line in readme.splitlines()]
            message, = [s for s in source if sha256(s.encode()).hexdigest() == digest]
            self.assertIn(message, notices)
            block = panel.split(f'<p lang="{lang}">')[1].split('</p>')[0]
            self.assertEqual(re.sub('<[^>]+>', '', block), re.sub('[*' + chr(96) + ']', '', message))
        self.assertIn('来Q群1136223291一起玩！', re.sub('<[^>]+>', '', html))

    def test_packaged_help_for_both_languages(self):
        text = package.player_guide()
        for item in ('随便来一台', 'Living Ship', '1136223291', offline.PACK_NAME,
                     release.REPOSITORY + '/releases/latest'):
            self.assertIn(item, text)
        self.assertNotIn('scripts.pin_engine', text)
        self.assertNotIn('README_EN.md', text)
