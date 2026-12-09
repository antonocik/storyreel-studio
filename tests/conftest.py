"""Point the app at a throwaway data directory before it is imported."""
import os
import tempfile

os.environ.setdefault("STORYREEL_DATA", tempfile.mkdtemp(prefix="storyreel-tests-"))
