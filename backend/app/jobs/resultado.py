"""Resultado de una corrida de job — tipo COMPARTIDO (no uno por job): `run.py` invoca
jobs distintos desde un mismo diccionario y necesita un tipo de retorno único para
poder leer `.procesados`/`.fallidos`/`.errores` sin importar cuál corrió.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ResultadoJob:
    procesados: int = 0
    fallidos: int = 0
    errores: list[str] = field(default_factory=list)
