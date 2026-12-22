"""Modelos que pueden ponerse detrás del chatbot."""

from chatbotlab.modelos.base import Llamada, Mensaje, Modelo, Respuesta
from chatbotlab.modelos.compatible import ErrorDeModelo, ModeloCompatible
from chatbotlab.modelos.simulado import ModeloSimulado

__all__ = [
    "ErrorDeModelo",
    "Llamada",
    "Mensaje",
    "Modelo",
    "ModeloCompatible",
    "ModeloSimulado",
    "Respuesta",
]
