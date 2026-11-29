"""通过上传读取和公开校验接口验证合法/非法输入。"""
import sys
from io import BytesIO
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from input_validation import (
    read_csv_upload, read_pdb_upload, upload_bytes, validate_smiles, validate_pdb_id,
    validate_md_parameters, validate_docking_parameters, validate_model_upload,
)


def test_valid_csv_keeps_rows_columns_and_values():
    stream = BytesIO(b'\xef\xbb\xbfsmiles,value\nCCO,1.5\nCCN,2.0\n')
    frame = read_csv_upload(stream)
    assert frame.to_dict('records') == [{'smiles': 'CCO', 'value': 1.5}, {'smiles': 'CCN', 'value': 2.0}]
    assert stream.tell() == 0


@pytest.mark.parametrize('content,match', [
    (b'', '不能为空'), (b'\n', '格式错误'), (b'smiles\n', '没有分子'),
    (b'name\nCCO\n', 'smiles'), (b'SMILES\nCCO\n', 'smiles'),
    (b'smiles\n\xff\n', 'UTF-8'),
])
def test_bad_csv_reports_actionable_error(content, match):
    with pytest.raises(ValueError, match=match):
        read_csv_upload(BytesIO(content))


def test_csv_row_limit_and_custom_column():
    with pytest.raises(ValueError, match='行数'):
        read_csv_upload(BytesIO(b'smiles\nCCO\nCCN\n'), max_rows=1)
    assert list(read_csv_upload(BytesIO(b'custom\nCCO\n'), required=()).columns) == ['custom']


def test_oversized_upload_rejected_before_read():
    class LargeUpload:
        size = 100
        def getvalue(self):
            pytest.fail('不能读取已经超限的文件')
    with pytest.raises(ValueError, match='大小'):
        upload_bytes(LargeUpload(), max_bytes=20)


@pytest.mark.parametrize('value', ['', None, 'not_a_smiles', 'C' * 1001])
def test_bad_smiles(value):
    assert validate_smiles(value)[0] is False


def test_valid_smiles_and_structure_upload():
    assert validate_smiles('CCO') == (True, '')
    assert read_pdb_upload(BytesIO(b'ATOM      1\n')) == 'ATOM      1\n'
    with pytest.raises(ValueError, match='PDB'):
        read_pdb_upload(BytesIO(b'<html>error</html>'))


@pytest.mark.parametrize('value', ['../x', 'https://example.com', '', 'XXXX', None])
def test_pdb_id_rejects_paths_and_urls(value):
    assert validate_pdb_id(value)[0] is False


def test_numeric_parameters_and_model_upload():
    assert validate_pdb_id('3POZ')[0]
    assert validate_md_parameters(100, 10)[0]
    for steps, interval in [(0, 10), (10, 0), (10, 20), (True, 1)]:
        assert not validate_md_parameters(steps, interval)[0]
    assert validate_docking_parameters(9, 8)[0]
    assert not validate_docking_parameters(9, 8, 0)[0]
    assert validate_model_upload('test.pt', 1024)[0]
    assert not validate_model_upload('test.pkl', 1024)[0]
    assert not validate_model_upload('test.pt', 1024, max_bytes=1)[0]
