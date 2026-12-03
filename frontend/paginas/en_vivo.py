"""En vivo: el flujo de un informe nuevo, de la descarga a la bandeja. Por ahora, solo el lugar."""
import streamlit as st


def render(ruta_str: str) -> None:
    """Dibuja la página, todavía sin el flujo."""
    st.title("En vivo")
    st.info("Acá se va a ver el recorrido de un informe nuevo, paso por paso.")
