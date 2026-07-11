"""Cantera: tokens locales para agentes de código, desde tu máquina o tu
red local de equipos con ollama."""
from .nucleo import Ollama, OllamaError, Red
from .servidor import Cantera, VERSION

__all__ = ["Cantera", "Ollama", "OllamaError", "Red", "VERSION"]
