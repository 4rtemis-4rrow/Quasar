"""Setup script for quasar framework with native extensions"""

from setuptools import setup, Extension
from Cython.Build import cythonize
import sys
import os

# Platform-specific configurations
extra_compile_args = ['-O3', '-march=native', '-ffast-math']
extra_link_args = []

if sys.platform == 'linux':
    extra_compile_args.extend([
        '-msse4.2',  # SIMD support
    ])
elif sys.platform == 'darwin':
    extra_compile_args.extend([
        '-msse4.2',
    ])

# Define extensions
extensions = [
    # Core C extensions
    Extension(
        'quasar._core',
        sources=[
            'quasar/_core.pyx',
            'quasar/_arena.c',
            'quasar/_router.c',
            'quasar/_http.c',
            'quasar/_simd/_http_simd.c',
            'quasar/_simd/_cpuinfo.c',
        ],
        extra_compile_args=extra_compile_args,
        extra_link_args=extra_link_args,
        include_dirs=['.', 'quasar', 'quasar/_simd'],
    ),
    # Native server extension
    Extension(
        'quasar._server',
        sources=[
            'quasar/_server.pyx',
            'quasar/_server_impl.c',
            'quasar/_arena.c',
            'quasar/_http.c',
            'quasar/_simd/_http_simd.c',
            'quasar/_simd/_cpuinfo.c',
        ],
        extra_compile_args=extra_compile_args,
        extra_link_args=extra_link_args,
        include_dirs=['.', 'quasar', 'quasar/_simd'],
    ),
]

# Cythonize
# NOTE: _server.c and _server.h have been renamed to _server_impl.c and 
# _server_impl.h to avoid conflicts with Cython-generated files
ext_modules = cythonize(
    extensions,
    compiler_directives={
        'language_level': '3',
        'embedsignature': True,
        'boundscheck': False,
        'wraparound': False,
        'cdivision': True,
        'initializedcheck': False,
    },
    annotate=False,
)

setup(
    name='quasar',
    version='1.0.0',
    description='High-performance web framework with native server',
    author='Quasar Team',
    packages=['quasar', 'quasar.cli', 'quasar.graphql'],
    ext_modules=ext_modules,
    install_requires=[
        'orjson>=3.0',  # Fast JSON
    ],
    extras_require={
        'dev': [
            'watchfiles',  # For hot reload
            'pytest',
            'pytest-asyncio',
        ],
    },
    entry_points={
        'console_scripts': [
            'quasar=quasar.cli.main:main',
        ],
    },
    python_requires='>=3.8',
    classifiers=[
        'Development Status :: 4 - Beta',
        'Intended Audience :: Developers',
        'License :: OSI Approved :: MIT License',
        'Programming Language :: Python :: 3',
        'Programming Language :: Python :: 3.8',
        'Programming Language :: Python :: 3.9',
        'Programming Language :: Python :: 3.10',
        'Programming Language :: Python :: 3.11',
        'Programming Language :: Cython',
        'Programming Language :: C',
        'Topic :: Internet :: WWW/HTTP :: HTTP Servers',
        'Topic :: Internet :: WWW/HTTP :: WSGI :: Server',
    ],
)