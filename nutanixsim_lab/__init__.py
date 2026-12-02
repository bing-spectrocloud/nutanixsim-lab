"""nutanixsim-lab: a declarative Nutanix Prism simulator.

One inventory per environment (``environments/<name>/inventory.yaml``)
is loaded into an in-memory object store; both the Prism v3 and Prism
v4 read surfaces are rendered from that same store, so an object
defined once appears in both APIs with the same UUID
(v3 ``uuid`` == v4 ``extId``).
"""

__all__ = ["config", "store", "v3", "v4", "api"]
__version__ = "0.1.0"
