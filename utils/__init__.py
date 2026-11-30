"""Load public helpers when used so pure chemistry does not initialize UI modules."""

from importlib import import_module

_EXPORTS = {
    "Pipeline": "pipeline",
    "SingleMoleculeResult": "pipeline",
    "DataFetcher": "data_fetcher",
    "CompoundRecord": "data_fetcher",
    "FetchResult": "data_fetcher",
    "ClusterEngine": "cluster_engine",
    "ClusterResult": "cluster_engine",
    "ClusteringSummary": "cluster_engine",
}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    obj = getattr(import_module(f".{_EXPORTS[name]}", __name__), name)
    globals()[name] = obj
    return obj
