"""Pure descriptor helpers shared by the V3 research core.

The legacy Streamlit application and its UI modules were removed in the V3-only
consolidation. What remains here is the calculation layer the V3 routes import
(`v3/model.py`, `v3/science.py`); it has no Streamlit or database dependency.
"""

from .teach_lab import DESCRIPTOR_NAMES, clean_activity_data, compute_descriptors

__all__ = ["DESCRIPTOR_NAMES", "clean_activity_data", "compute_descriptors"]
