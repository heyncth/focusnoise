import sys

from setuptools import Extension, setup

libraries = [] if sys.platform == "win32" else ["m"]

setup(
    ext_modules=[
        Extension(
            "focusnoise._native",
            sources=["src/focusnoise/_native.c"],
            libraries=libraries,
            optional=True,
        )
    ]
)
