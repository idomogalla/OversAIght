"""Agente de monitoreo y alertas: corre después de la extracción, con el informe nuevo ya en la base.

La detección (¿bajó la nota?) es código; solo si hay downgrade un agente LangGraph explica las causas con el
texto del informe nuevo y de los anteriores, y el código controla cada cita antes de exportar el JSON.
"""
