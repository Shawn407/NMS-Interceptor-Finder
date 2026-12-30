"""Optional installation checks must never report unavailable resources as success."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import SkipTest, TestCase
from unittest.mock import Mock, patch

from tests import live


class OptionalChecks(TestCase):
    def test_no_environment_or_missing_engine(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(SkipTest):
                live.require_live()
        with TemporaryDirectory() as directory:
            with self.assertRaises(SkipTest):
                live.require_live(Path(directory))
            self.assertFalse(list(Path(directory).iterdir()))

    def test_standalone_entry_reports_skip_and_propagates_errors(self):
        out = StringIO()
        with redirect_stdout(out):
            live.optional_cli(Mock(side_effect=SkipTest("缺少安装资源")))
        self.assertIn("跳过", out.getvalue())
        self.assertIn("缺少安装资源", out.getvalue())
        with self.assertRaises(AssertionError):
            live.optional_cli(Mock(side_effect=AssertionError()))

    def test_incompatible_source_released(self):
        source = SimpleNamespace(status="incompatible", reason="不兼容",
                                 provider=Mock(), model=Mock())
        with patch("tests.live.installed_source", return_value=source):
            with self.assertRaisesRegex(SkipTest, "不兼容"):
                live.require_live(Path("unused"))
        source.provider.close.assert_called_once()
        source.model.close.assert_called_once()

    def test_failed_source_is_an_error(self):
        source = SimpleNamespace(status="unverified", reason="内部错误",
                                 provider=Mock(), model=Mock())
        with patch("tests.live.installed_source", return_value=source):
            with self.assertRaisesRegex(RuntimeError, "内部错误"):
                live.require_live(Path("unused"))
        source.provider.close.assert_called_once()
        source.model.close.assert_called_once()

    def test_ready_source_owned_by_caller(self):
        source = SimpleNamespace(status="ready", provider=Mock(), model=Mock())
        with patch("tests.live.installed_source", return_value=source):
            self.assertIs(live.require_live(Path("unused")), source)
            source.provider.close.assert_not_called()
            source.model.close.assert_not_called()
            with patch("tests.live.engine_root", return_value=Path("unused")):
                self.assertEqual(live.checked_engine(), Path("unused"))
        source.provider.close.assert_called_once()
        source.model.close.assert_called_once()
