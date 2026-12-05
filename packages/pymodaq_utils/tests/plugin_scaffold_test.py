import sys

import pytest

from pymodaq_utils.plugin_tools import scaffold as sc


@pytest.fixture
def package(tmp_path, monkeypatch):
    root = tmp_path / 'src' / 'pymodaq_plugins_scaf'
    root.mkdir(parents=True)
    (root / '__init__.py').write_text('')
    monkeypatch.syspath_prepend(str(tmp_path / 'src'))
    yield root
    for name in [n for n in sys.modules if n.startswith('pymodaq_plugins_scaf')]:
        del sys.modules[name]


def test_package_is_found_from_a_subfolder(package, monkeypatch):
    monkeypatch.chdir(package.parent.parent)  # project root, the package is in src/
    assert sc.find_package_folder() == package


def test_invalid_arguments(package):
    with pytest.raises(ValueError):
        sc.create_instrument('move', 'foo', package)  # no capital letter
    with pytest.raises(ValueError):
        sc.create_instrument('3D', 'Foo', package)
    with pytest.raises(ValueError):
        sc.create_instrument('move', 'Foo', package.parent)  # not a pymodaq_plugins_ folder
    sc.create_instrument('move', 'Foo', package)
    with pytest.raises(FileExistsError):
        sc.create_instrument('move', 'Foo', package)


def test_cli(package, capsys):
    sc.main(['1D', 'Bar', '--folder', str(package)])
    assert (package / 'daq_viewer_plugins' / 'plugins_1D' / 'daq_1Dviewer_Bar.py').is_file()
    assert 'Created' in capsys.readouterr().out


@pytest.mark.parametrize('kind', ['move', '0D', '1D', '2D', 'ND'])
def test_template_emits_thread_status(package, kind):
    code = sc.create_instrument(kind, 'Foo', package).read_text()
    assert 'Update_Status' not in code
    assert 'from pymodaq.control_modules.thread_commands import ThreadStatus' in code
    assert "ThreadCommand(ThreadStatus.UPDATE_STATUS, 'Some info you want to log')" in code
