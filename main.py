#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
classificador_fiscal.py — ponto de entrada retrocompatível.

Para uso como módulo instalável, prefira:
    pip install -e .
    classificador-fiscal <comando> <caminho>
"""

from classificador_fiscal.cli import main

if __name__ == "__main__":
    main()
