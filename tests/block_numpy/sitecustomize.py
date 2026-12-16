import sys

class _Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "numpy" or fullname.startswith("numpy."):
            raise ImportError("numpy blocked for pure-Python test")
        return None

sys.meta_path.insert(0, _Blocker())
