"""Completado con LLM: la tercera etapa de la cadena (ingesta → extracción → completar).

Pide a un LLM solo lo que las reglas dejaron `null` y, a ciegas, lo que leyeron con una incidencia;
verifica en Python la cita de cada respuesta y guarda cada propuesta en la base (`propuesta_llm`), con su
origen, su marca y sus lecturas. Nunca aprueba nada: lo que propone sale `pendiente` y el estado final lo
pone el router (D03).
"""
