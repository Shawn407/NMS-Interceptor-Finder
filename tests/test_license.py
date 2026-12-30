"""Keep licensing checks offline, including the verbatim upstream notices."""

from hashlib import sha256
from pathlib import Path
import unittest

from src.release import REPOSITORY


ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = 'third_party/NMS-Shipwright/LICENSE'
LICENSE_ID = 'CC BY-NC-SA 4.0'
LEGAL_CODE = 'Attribution-NonCommercial-ShareAlike 4.0 International'


def read(name):
    return (ROOT / name).read_text(encoding='utf-8')


class LicenseTests(unittest.TestCase):
    def test_official_legal_code_and_project_notice_are_separate(self):
        text = read('LICENSE')
        notice, marker, body = text.partition('\n' + LEGAL_CODE + '\n')
        self.assertTrue(marker)
        # Official legalcode.txt, with LF endings and a single final newline.
        code = LEGAL_CODE + '\n' + body.rstrip('\n') + '\n'
        self.assertEqual(sha256(code.encode()).hexdigest(),
                         '1349a4b6148492b44f629e64eed676612e234fe9a839e4f3b277c1482c8849f1')
        self.assertIn('Copyright (c) 2026 Shawn407 and contributors', notice)
        self.assertIn('https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.txt', notice)
        for phrase in ('收费使用', '倒卖', '网盘链接', '微信小程序', '广告', '会员', '代寻船', '代定位',
                       'resale', 'WeChat', 'advertising', 'membership', 'paid ship'):
            self.assertIn(phrase, notice)

    def test_original_shipwright_license_is_intact(self):
        text = read(UPSTREAM)
        self.assertIn('Copyright (c) 2026 Shikhar Tiwari', text)
        # Original MIT text including the author's game disclaimer.
        self.assertEqual(sha256(text.encode()).hexdigest(),
                         '1ab7f77a97013add267aad1c25b8efd127ee7b24d798589a38d0caaacf6a6bad')
        self.assertNotIn(LICENSE_ID, text)

    def test_license_scope_and_free_download_are_consistent(self):
        for name in ('LICENSE', 'README.md', 'THIRD_PARTY_NOTICES.md'):
            with self.subTest(name=name):
                text = read(name)
                for phrase in (LICENSE_ID, '原创', '整体发行版', '非商业', 'NMS Shipwright', 'MIT', UPSTREAM):
                    self.assertIn(phrase, text)
                self.assertNotRegex(text, r'(?:本项目的|原创源码按|根目录)\s*\[?MIT')
        top = read('README.md').split('## 第一次使用', 1)[0]
        for phrase in (REPOSITORY, '永久免费', '严禁商用', '倒卖', '切勿花钱购买'):
            self.assertIn(phrase, top)
