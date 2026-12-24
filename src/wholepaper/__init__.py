"""Turn research paper PDFs into EPUBs and check that nothing was lost."""
import os

__version__ = "0.1.0"
# numpy and scipy would each reserve memory for every processor, 1.4 GB in all, in each helper process. They read this when they load.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
