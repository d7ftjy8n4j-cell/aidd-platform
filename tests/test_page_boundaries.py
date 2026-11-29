"""真实运行 Streamlit 页面；外部工具与网络失败均在边界处离线模拟。"""

import sys
import importlib
from io import BytesIO
from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def reject_network(*args, **kwargs):
        raise AssertionError('页面测试禁止联网')
    monkeypatch.setattr(requests.sessions.Session, 'request', reject_network)


def test_smina_missing_shows_install_guidance(monkeypatch):
    from pages import molecular_docking as page

    monkeypatch.setattr(page, '_check_smina', lambda: False)
    app = AppTest.from_string(
        'from pages.molecular_docking import page_molecular_docking\npage_molecular_docking()'
    ).run()
    assert not app.exception
    assert any('smina' in item.value.lower() for item in app.error)


def test_openmm_missing_shows_install_guidance(monkeypatch):
    from pages import page_mmgbsa as page

    monkeypatch.setattr(page, '_check_mmgbsa_deps', lambda: (['openmm'], []))
    app = AppTest.from_string('from pages.page_mmgbsa import page_mmgbsa\npage_mmgbsa()').run()
    assert not app.exception
    assert any('OpenMM' in item.value for item in app.error)


def test_plip_missing_is_displayed_without_traceback(monkeypatch):
    from pages import protein_ligand_interaction as page

    def missing_plip(**kwargs):
        raise ImportError('PLIP 未安装')
    monkeypatch.setattr(page, 'analyze_plip', missing_plip)
    app = AppTest.from_string(
        'from pages.protein_ligand_interaction import page_protein_ligand_interaction\n'
        'page_protein_ligand_interaction()'
    ).run()
    app.button[0].click().run()
    assert not app.exception
    assert any('PLIP 未安装' in item.value for item in app.error)


@pytest.mark.parametrize('content,expected', [
    (b'', '不能为空'), (b'smiles\n', '没有分子'), (b'name\nCCO\n', 'smiles'),
    (b'smiles\nCCO\n', '已加载 1 个分子'),
])
def test_pipeline_csv_page_handles_bad_and_single_row_uploads(monkeypatch, content, expected):
    page = importlib.import_module('pages.page_automated_pipeline')

    # 不初始化真实模型；本测试仅操作上传区域，未触发预测按钮。
    monkeypatch.setattr(page, '_get_pipeline', lambda: object())
    monkeypatch.setattr(page.st, 'file_uploader', lambda *args, **kwargs: BytesIO(content))
    app = AppTest.from_string(
        'from pages.page_automated_pipeline import page_automated_pipeline\n'
        'page_automated_pipeline()'
    ).run(timeout=20)
    app.radio[0].set_value('批量上传CSV').run()
    assert not app.exception
    assert any(expected in item.value for item in [*app.error, *app.success])


def test_structure_timeout_clears_previous_data_and_blocks_bad_id(monkeypatch):
    import structure_viz

    def timeout(*args, **kwargs):
        raise requests.Timeout('offline')
    monkeypatch.setattr(structure_viz.requests, 'get', timeout)
    visualizer = structure_viz.StructureVisualizer()
    visualizer.pdb_data = 'HEADER previous'
    assert visualizer.load_from_pdb_id('3POZ') is False
    assert visualizer.pdb_data is None
    assert visualizer.load_from_pdb_id('../bad') is False


def test_corrupt_pdb_upload_page_shows_error(monkeypatch):
    from pages import molecular_docking as page

    class CorruptUpload(BytesIO):
        name = 'broken.pdb'

    monkeypatch.setattr(page, '_check_smina', lambda: True)
    monkeypatch.setattr(page.st, 'file_uploader', lambda *args, **kwargs: CorruptUpload(b'\xff'))
    app = AppTest.from_string(
        'from pages.molecular_docking import page_molecular_docking\npage_molecular_docking()'
    ).run()
    app.radio[0].set_value('上传PDB文件').run()
    assert not app.exception
    assert any('PDB' in item.value for item in app.error)
