"""
structure_viz.py
适配 Streamlit 的蛋白质结构可视化工具
"""
import requests
import streamlit as st
from input_validation import read_pdb_upload, validate_pdb_id

try:
    import py3Dmol
except Exception:
    py3Dmol = None


class StructureVisualizer:
    def __init__(self, width=800, height=600):
        self.width = width
        self.height = height
        self.pdb_data = None
        self.pdb_id = None

    def load_from_pdb_id(self, pdb_id):
        self.pdb_id = pdb_id
        self.pdb_data = None
        if not validate_pdb_id(pdb_id)[0]:
            return False
        try:
            url = f"https://files.rcsb.org/download/{pdb_id}.pdb"
            response = requests.get(url, timeout=30)
            if response.status_code == 200:
                self.pdb_data = response.text
                return True
            return False
        except requests.RequestException:
            return False

    def load_from_file(self, uploaded_file):
        self.pdb_id = uploaded_file.name
        try:
            self.pdb_data = read_pdb_upload(uploaded_file)
        except (AttributeError, ValueError, OSError):
            self.pdb_data = None
            return False
        return bool(self.pdb_data)

    def render_view(self, style='cartoon', color_scheme='spectrum', show_ligand=True, show_surface=False, surface_opacity=0.5):
        if not self.pdb_data:
            return None

        if py3Dmol is None:
            return None
        
        view = py3Dmol.view(width=self.width, height=self.height)
        view.addModel(self.pdb_data, "pdb")
        
        # 样式
        styles = {
            'cartoon': {'cartoon': {'color': color_scheme}},
            'line': {'line': {'color': color_scheme}},
            'stick': {'stick': {'color': color_scheme}},
            'sphere': {'sphere': {'color': color_scheme}}
        }
        view.setStyle(styles.get(style, styles['cartoon']))
        
        # 配体
        if show_ligand:
            view.addStyle(
                {'hetflag': True, 'not': {'resn': ['HOH', 'WAT']}},
                {'stick': {'colorscheme': 'greenCarbon', 'radius': 0.25}}
            )
            
        # 表面
        if show_surface:
            view.addSurface(py3Dmol.VDW, {'opacity': surface_opacity, 'color': 'white'}, {'protein': True})
            
        view.zoomTo()
        return view
