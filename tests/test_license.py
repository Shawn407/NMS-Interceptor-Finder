"""Keep licensing checks offline, including the verbatim upstream notices."""

from hashlib import sha256
from pathlib import Path
import unittest

from src.release import REPOSITORY


ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = 'third_party/NMS-Shipwright/LICENSE'
LICENSE_ID = 'PolyForm Noncommercial 1.0.0'
SPDX = 'PolyForm-Noncommercial-1.0.0'


def read(name):
    return (ROOT / name).read_text(encoding='utf-8')


class LicenseTests(unittest.TestCase):
    def test_official_legal_code_and_project_notice_are_separate(self):
        notice, body = read('LICENSE').split('\n\n', 1)
        self.assertEqual(notice, 'Required Notice: Copyright (c) 2026 Shawn407 and contributors')
        # Unmodified https://polyformproject.org/licenses/noncommercial/1.0.0.txt
        self.assertEqual(sha256(body.encode('utf-8')).hexdigest(),
                         'ffcca38841adb694b6f380647e15f17c446a4d1656fed51a1e2041d064c94cc8')
        self.assertTrue(body.startswith('# PolyForm Noncommercial License 1.0.0\n'))
        self.assertIn('<https://polyformproject.org/licenses/noncommercial/1.0.0>', body)

    def test_original_shipwright_license_is_intact(self):
        text = read(UPSTREAM)
        self.assertIn('Copyright (c) 2026 Shikhar Tiwari', text)
        # Original MIT text including the author's game disclaimer.
        self.assertEqual(sha256(text.encode()).hexdigest(),
                         '1ab7f77a97013add267aad1c25b8efd127ee7b24d798589a38d0caaacf6a6bad')
        self.assertNotIn(LICENSE_ID, text)

    def test_standalone_engine_not_tied_to_noncommercial_terms(self):
        notices=read('THIRD_PARTY_NOTICES.md')
        for part in ('NMS-Engine-CLI', 'GPL-2.0-only', '不适用于独立引擎', 'third_party/licenses'):
            self.assertIn(part,notices)
        self.assertNotIn('NMS-Engine-Offline-Pack',notices)

    def test_license_scope_and_free_download_are_consistent(self):
        for name in ('README.md', 'README_EN.md', 'THIRD_PARTY_NOTICES.md'):
            with self.subTest(name=name):
                text = read(name)
                for phrase in (LICENSE_ID, SPDX, 'NMS Shipwright', 'MIT', UPSTREAM, 'GPLv2'):
                    self.assertIn(phrase, text)
                self.assertNotRegex(text, r'(?:本项目的|原创源码按|根目录)\s*\[?MIT')
        top = read('README.md').split('## 第一次使用', 1)[0]
        for phrase in (REPOSITORY, '永久免费', '严禁商用', '倒卖', '切勿花钱购买'):
            self.assertIn(phrase, top)

    def test_user_facing_licenses(self):
        for name in ('src/ui/static/index.html', 'THIRD_PARTY_NOTICES.md'):
            with self.subTest(name=name):
                text = read(name)
                for phrase in (LICENSE_ID, '非商业', '严禁', '倒卖', 'GNU GPLv2', 'NMS-Engine-CLI'):
                    self.assertIn(phrase, text)
        from scripts.package import player_guide
        guide = player_guide()
        for term in (LICENSE_ID, 'GNU GPLv2'):
            self.assertGreaterEqual(guide.count(term), 2)

    def test_distribution_notices_and_examples(self):
        notices = read('THIRD_PARTY_NOTICES.md')
        for phrase in ('收费使用', '倒卖', '网盘链接', '微信小程序', '广告', '会员', '代寻船', '代定位',
                       'resale', 'WeChat', 'advertising', 'membership', 'paid ship'):
            self.assertIn(phrase, notices)
        for name in ('README.md', 'README_EN.md', 'THIRD_PARTY_NOTICES.md'):
            with self.subTest(name=name):
                text = read(name)
                for term in ('Source-Available', 'Required Notice:', 'JSON/NDJSON',
                             'https://polyformproject.org/licenses/noncommercial/1.0.0'):
                    self.assertIn(term, text)
