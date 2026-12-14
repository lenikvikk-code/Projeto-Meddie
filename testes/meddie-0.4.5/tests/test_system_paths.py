import queue
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from maddie.desktop_ui import DesktopIntegration
from maddie.system_paths import open_in_file_manager


class SystemPathTests(unittest.TestCase):
    @mock.patch("maddie.system_paths.subprocess.Popen")
    @mock.patch("maddie.system_paths.sys.platform", "linux")
    def test_linux_reveals_path_by_opening_its_parent(self, popen):
        path = Path(tempfile.gettempdir()).resolve() / "conversas" / "chat.json"

        open_in_file_manager(path, reveal=True)

        popen.assert_called_once_with(["xdg-open", str(path.parent)])

    @mock.patch("maddie.system_paths.subprocess.Popen")
    @mock.patch("maddie.system_paths.sys.platform", "linux")
    def test_linux_opens_requested_folder(self, popen):
        path = Path(tempfile.gettempdir()).resolve() / "documentos"

        open_in_file_manager(path)

        popen.assert_called_once_with(["xdg-open", str(path)])

    @mock.patch("maddie.system_paths.subprocess.Popen")
    @mock.patch("maddie.system_paths.sys.platform", "win32")
    def test_windows_reveal_keeps_explorer_selection(self, popen):
        path = Path("C:/conversas/chat.json")

        open_in_file_manager(path, reveal=True)

        popen.assert_called_once_with(f'explorer /select,"{path.resolve()}"')

    @mock.patch("maddie.desktop_ui.sys.platform", "linux")
    def test_linux_desktop_integration_does_not_start_windows_tray(self):
        class App:
            root = object()
            events = queue.Queue()

            def __init__(self, base_dir):
                self.base_dir = base_dir

            def _note(self, *_args, **_kwargs):
                pass

        with tempfile.TemporaryDirectory() as directory:
            integration = DesktopIntegration(App(Path(directory)))
            self.addCleanup(integration.stop)

            self.assertIsNone(integration.tray)
            self.assertFalse(integration.tray_ready)


if __name__ == "__main__":
    unittest.main()
