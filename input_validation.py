"""统一输入边界：只校验，不执行模型、不改变分子特征或预测数值。"""

from __future__ import annotations

from io import StringIO
from numbers import Integral
from pathlib import Path
import re


MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MAX_CSV_ROWS = 20_000
SMILES_PATTERN = re.compile(r'^[A-Za-z0-9@+\-\[\]\(\)\\\/%=#$]+$')
PDB_RECORDS = (
    'HEADER', 'ATOM  ', 'HETATM', 'REMARK', 'CRYST1', 'MODEL ', 'TITLE ',
    'COMPND', 'SOURCE', 'KEYWDS', 'EXPDTA', 'SEQRES', 'DBREF ', 'REVDAT',
)


def validate_smiles(smiles: str, max_length: int = 1000) -> tuple[bool, str]:
    """与入口保持相同字符规则；RDKit 缺失时保留现有降级行为。"""
    if not isinstance(smiles, str) or not smiles:
        return False, 'SMILES 不能为空'
    if len(smiles) > max_length:
        return False, f'SMILES 长度不能超过 {max_length} 个字符'
    if not SMILES_PATTERN.fullmatch(smiles):
        return False, 'SMILES 包含不支持的字符'
    try:
        from rdkit import Chem
        mol = Chem.MolFromSmiles(smiles)
        if mol is None or mol.GetNumAtoms() == 0:
            return False, 'SMILES 无法被 RDKit 解析'
    except ImportError:
        pass
    except Exception:
        return False, 'SMILES 解析失败，请检查结构'
    return True, ''


def validate_pdb_id(pdb_id: str) -> tuple[bool, str]:
    """仅接受四位 RCSB 编号，不允许路径或任意 URL。"""
    if not isinstance(pdb_id, str) or not re.fullmatch(r'[0-9][A-Za-z0-9]{3}', pdb_id):
        return False, 'PDB ID 必须是 4 位字母数字且首位为数字（如 3POZ）'
    return True, ''


def validate_upload_size(size_bytes: int, max_bytes: int = MAX_UPLOAD_BYTES) -> tuple[bool, str]:
    if not isinstance(size_bytes, Integral) or isinstance(size_bytes, bool) or not 0 < size_bytes <= max_bytes:
        return False, f'文件不能为空且大小不能超过 {max_bytes} 字节'
    return True, ''


def upload_bytes(uploaded_file, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
    """先检查上传元信息，再从不改变游标的 getvalue 读取。"""
    size = getattr(uploaded_file, 'size', None)
    if size is not None:
        valid, message = validate_upload_size(size, max_bytes)
        if not valid:
            raise ValueError(message)
    content = uploaded_file.getvalue()
    if not isinstance(content, bytes):
        raise ValueError('上传内容必须是二进制文件')
    valid, message = validate_upload_size(len(content), max_bytes)
    if not valid:
        raise ValueError(message)
    return content


def validate_csv_columns(dataframe, required=('smiles',)) -> tuple[bool, str]:
    # 必须与调用方实际索引的列名一致，不能校验通过后再因大小写抛 KeyError。
    missing = [column for column in required if column not in dataframe.columns]
    if missing:
        return False, f"CSV 缺少必要列: {', '.join(missing)}"
    return True, ''


def read_csv_upload(uploaded_file, required=('smiles',), max_rows: int = MAX_CSV_ROWS):
    """限制编码、体积和行数；无效 CSV 返回可直接展示的 ValueError。"""
    import pandas as pd

    content = upload_bytes(uploaded_file)
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError('CSV 编码必须是 UTF-8，请另存为 UTF-8 后上传') from exc
    try:
        frame = pd.read_csv(StringIO(text), nrows=max_rows + 1)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, ValueError) as exc:
        raise ValueError('CSV 为空或格式错误，请检查分隔符和列名') from exc
    if frame.empty:
        raise ValueError('CSV 没有分子数据')
    if len(frame) > max_rows:
        raise ValueError(f'CSV 行数不能超过 {max_rows}')
    valid, message = validate_csv_columns(frame, required)
    if not valid:
        raise ValueError(message)
    return frame


def read_pdb_upload(uploaded_file) -> str:
    content = upload_bytes(uploaded_file)
    try:
        text = content.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise ValueError('PDB 编码必须是 UTF-8') from exc
    if '\x00' in text or not text.lstrip().startswith(PDB_RECORDS):
        raise ValueError('文件内容不是 PDB 结构数据')
    return text


def validate_md_parameters(total_steps: int, write_interval: int) -> tuple[bool, str]:
    for name, value in (('total_steps', total_steps), ('write_interval', write_interval)):
        if not isinstance(value, Integral) or isinstance(value, bool) or value <= 0:
            return False, f'{name} 必须是正整数'
    if write_interval > total_steps:
        return False, 'write_interval 不能大于 total_steps，否则无法生成轨迹帧'
    return True, ''


def validate_docking_parameters(num_poses: int, exhaustiveness: int, n_jobs: int = 1) -> tuple[bool, str]:
    for name, value in (('num_poses', num_poses), ('exhaustiveness', exhaustiveness), ('n_jobs', n_jobs)):
        if not isinstance(value, Integral) or isinstance(value, bool) or value <= 0:
            return False, f'{name} 必须是正整数'
    return True, ''


def validate_model_upload(filename: str, size_bytes: int, max_bytes: int = MAX_UPLOAD_BYTES) -> tuple[bool, str]:
    """扩展名不是反序列化安全保证；加载时仍必须使用 weights_only=True。"""
    if Path(str(filename)).suffix.lower() not in {'.pt', '.pth'}:
        return False, '仅允许 .pt 或 .pth 权重文件，不接受 pickle 上传模型'
    return validate_upload_size(size_bytes, max_bytes)
