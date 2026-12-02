"""真实运行 Streamlit 页面；外部工具与网络失败均在边界处离线模拟。"""

import sys
import importlib
from io import BytesIO
from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 页面首次导入（rdkit / matplotlib / py3Dmol）在冷启动主机上可超过 3 秒，
# 而 AppTest 默认超时正好是 3 秒——超时会伪装成失败。显式放宽，断言不变。
APP_TIMEOUT = 30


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
    ).run(timeout=APP_TIMEOUT)
    assert not app.exception
    assert any('smina' in item.value.lower() for item in app.error)


def test_openmm_missing_shows_install_guidance(monkeypatch):
    from pages import page_mmgbsa as page

    monkeypatch.setattr(page, '_check_mmgbsa_deps', lambda: (['openmm'], []))
    app = AppTest.from_string('from pages.page_mmgbsa import page_mmgbsa\npage_mmgbsa()').run(timeout=APP_TIMEOUT)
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
    ).run(timeout=APP_TIMEOUT)
    app.button[0].click().run(timeout=APP_TIMEOUT)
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
    app.radio[0].set_value('批量上传CSV').run(timeout=APP_TIMEOUT)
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
    ).run(timeout=APP_TIMEOUT)
    app.radio[0].set_value('上传PDB文件').run(timeout=APP_TIMEOUT)
    assert not app.exception
    assert any('PDB' in item.value for item in app.error)


def test_md_page_clears_dead_worker_lock_with_stale_progress(monkeypatch, tmp_path):
    import json
    import subprocess

    page = importlib.import_module('pages.page_molecular_dynamics')
    process = subprocess.Popen([sys.executable, '-c', 'pass'])
    process.wait(timeout=5)
    output = tmp_path / 'md_worker_test'
    output.mkdir()
    (output / 'progress.txt').write_text('0.5\n运行中')
    cache = tmp_path / 'egfr_md_cache'
    cache.mkdir()
    lock = cache / 'worker.lock'
    lock.write_text(json.dumps({'pid': process.pid, 'output_dir': str(output)}))
    monkeypatch.setattr(page.tempfile, 'gettempdir', lambda: str(tmp_path))
    monkeypatch.setattr(page, '_check_md_deps', lambda: False)
    monkeypatch.setattr(page, '_get_dep_errors', lambda: {'openmm': '未安装'})
    app = AppTest.from_string(
        'from pages.page_molecular_dynamics import page_molecular_dynamics\npage_molecular_dynamics()'
    )
    app.session_state['md_go_to_run'] = True
    app.session_state['md_process'] = 'restored'
    app.session_state['md_output_dir'] = str(output)
    app.run(timeout=20)
    assert not app.exception
    assert app.session_state['md_process'] is None
    assert 'worker 崩溃' in app.session_state['md_error']
    assert not lock.exists()
