"""Catálogo: para publicar una cadena, añádela a esta lista."""

from ..base import Cadena
from .avatar_voz import AvatarVoz
from .historia_video import HistoriaVideo

CADENAS: list[Cadena] = [AvatarVoz(), HistoriaVideo()]
