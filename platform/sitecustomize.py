"""NPU child workers inherit their originating managed Notebook kernel id."""
import os
if os.environ.get('EDGE_NPU_KERNEL') and os.environ.get('EDGE_PROJECT_ID'):
    from edge_npu_runtime import install
    install(None)
