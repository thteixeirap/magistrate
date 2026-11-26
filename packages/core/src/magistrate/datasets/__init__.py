"""Dataset loader: suite config, cases, external file references and `dataset_hash` (DS-01..04).

`load_suite` is the entry point used by the runner and the CLI. The hash algorithm is described
in ADR-0003 and implemented in `magistrate.datasets.hashing`.
"""

from magistrate.datasets.errors import DatasetError, Issue
from magistrate.datasets.loader import Dataset, Suite, load_dataset, load_suite
from magistrate.datasets.refs import ResolvedRef

__all__ = ["Dataset", "DatasetError", "Issue", "ResolvedRef", "Suite", "load_dataset", "load_suite"]
