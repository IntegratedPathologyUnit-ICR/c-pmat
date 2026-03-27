import importlib.util
import os
import pathlib
import sys
import types


def _load_main_module(monkeypatch):
    """Load main.py with lightweight fakes for GUI-heavy dependencies."""
    created_magic_wrappers = []
    viewer_holder = {}

    class FakeLayout:
        def __init__(self):
            self.widgets = []

        def addWidget(self, widget):
            self.widgets.append(widget)

    class FakeWidget:
        def __init__(self):
            self.layout = None

        def setLayout(self, layout):
            self.layout = layout

    class FakeTabWidget(FakeWidget):
        def __init__(self):
            super().__init__()
            self.tabs = []
            self.fixed_height = None

        def addTab(self, widget, title):
            self.tabs.append((widget, title))

        def setFixedHeight(self, height):
            self.fixed_height = height

    class FakeDockWindow:
        def __init__(self):
            self.calls = []

        def add_dock_widget(self, widget, **kwargs):
            self.calls.append((widget, kwargs))

    class FakeViewer:
        def __init__(self):
            self.window = FakeDockWindow()
            viewer_holder["viewer"] = self

    fake_napari = types.ModuleType("napari")
    fake_napari.Viewer = FakeViewer
    fake_napari.run_called = 0

    def fake_run():
        fake_napari.run_called += 1

    fake_napari.run = fake_run
    monkeypatch.setitem(sys.modules, "napari", fake_napari)

    fake_magicgui_mod = types.ModuleType("magicgui")
    fake_magicgui_mod.widgets = object()

    def fake_magicgui(**_kwargs):
        def decorator(func):
            wrapper = types.SimpleNamespace(func=func, native=object())
            created_magic_wrappers.append(wrapper)
            return wrapper

        return decorator

    fake_magicgui_mod.magicgui = fake_magicgui
    monkeypatch.setitem(sys.modules, "magicgui", fake_magicgui_mod)

    fake_qtpy = types.ModuleType("qtpy")
    fake_qtwidgets = types.ModuleType("qtpy.QtWidgets")
    fake_qtwidgets.QWidget = FakeWidget
    fake_qtwidgets.QVBoxLayout = FakeLayout
    fake_qtwidgets.QHBoxLayout = FakeLayout
    fake_qtwidgets.QPushButton = object
    fake_qtwidgets.QStackedWidget = FakeWidget
    fake_qtwidgets.QLabel = object
    fake_qtwidgets.QTabWidget = FakeTabWidget
    monkeypatch.setitem(sys.modules, "qtpy", fake_qtpy)
    monkeypatch.setitem(sys.modules, "qtpy.QtWidgets", fake_qtwidgets)

    fake_skimage = types.ModuleType("skimage")
    fake_skimage.color = object()
    fake_skimage.filters = object()
    monkeypatch.setitem(sys.modules, "skimage", fake_skimage)

    file_path = pathlib.Path(__file__).resolve().parents[1] / "src" / "c-pmat" / "main.py"
    spec = importlib.util.spec_from_file_location("cpmat_main", file_path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module, created_magic_wrappers, viewer_holder, fake_napari


def test_main_registers_tabs_and_starts_napari(monkeypatch):
    module, _wrappers, viewer_holder, fake_napari = _load_main_module(monkeypatch)

    module.main()

    viewer = viewer_holder["viewer"]
    assert fake_napari.run_called == 1
    assert len(viewer.window.calls) == 1
    dock_widget, kwargs = viewer.window.calls[0]
    assert kwargs["name"] == "ECM c-pmat pipeline"
    assert kwargs["area"] == "right"
    assert dock_widget.fixed_height == 500
    assert [title for _, title in dock_widget.tabs] == [
        "Generate tiles from WSIs",
        "Generate ROI regions of annotation",
        "Stitch processed outputs",
        "Feature descriptor extraction",
    ]


def test_wTSauto_converts_threshold_and_calls_utils(monkeypatch):
    module, wrappers, _viewer_holder, _fake_napari = _load_main_module(monkeypatch)

    calls = []
    fake_utils = types.ModuleType("utils_PMAT")
    fake_extract = types.ModuleType("extract_ROIs_from_annotations")

    def fake_map(*args):
        calls.append(args)

    fake_extract.map_of_slides_and_annotations = fake_map
    fake_utils.extract_ROIs_from_annotations = fake_extract
    monkeypatch.setitem(sys.modules, "utils_PMAT", fake_utils)

    module.main()
    # Wrapper order follows function definition order in main.py.
    wTSauto = wrappers[1]
    wTSauto.func("in", "tiles", "out", ".ndpi", "60")

    assert calls == [("in", "tiles", "out", ".ndpi", 60)]


def test_wGTauto_handles_module_import_error(monkeypatch, capsys):
    module, wrappers, _viewer_holder, _fake_napari = _load_main_module(monkeypatch)

    module.main()
    wGTauto = wrappers[0]
    wGTauto.func("slides", "tiles", ".ndpi", "1")

    captured = capsys.readouterr()
    assert "Could not import from PMAT module" in captured.out


if __name__ == "__main__":
    pytest = __import__("pytest")
    # Prevent unrelated third-party pytest plugins from breaking local test runs.
    os.environ.setdefault("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    print("[c-pmat test] Starting c-pmat test suite...")
    print("[c-pmat test] Running standard unit tests from test_main.py")
    exit_code = pytest.main([__file__, "-q"])
    if exit_code == 0:
        print("[c-pmat test] Completed successfully.")
    else:
        print(f"[c-pmat test] Completed with failures (exit code: {exit_code}).")
    raise SystemExit(exit_code)
