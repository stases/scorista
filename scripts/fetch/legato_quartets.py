# /// script
# requires-python = ">=3.12"
# dependencies = ["huggingface-hub>=0.34,<1", "requests>=2", "pyarrow>=17,<25", "Pillow>=11,<14"]
# ///
"""Fetch the legato_quartets evaluation pages."""

from legato import main

if __name__ == "__main__":
    main("legato_quartets")
