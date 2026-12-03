**OversAIght \- Sistema agéntico para transformar informes públicos de calificación crediticia en datos estructurados y alertas trazables sobre la evolución del riesgo de las empresas**

### Una herramienta experimental destinada a personas físicas y/o jurídicas que trabajan con información financiera pública y necesitan analizar periódicamente grandes cantidades de informes de calificación crediticia. El sistema procesa los informes publicados sobre empresas argentinas en la Comisión Nacional de Valores, extrae automáticamente indicadores cuantitativos y cualitativos, los vincula con los antecedentes de cada empresa y señala cambios potencialmente relevantes, manteniendo para cada resultado la evidencia documental que lo sustenta.

### **El problema**

Las agencias de calificación publican periódicamente informes que analizan la situación económica y  financiera de las compañías, los factores que justifican sus ratings y las circunstancias que podrían determinar futuros cambios de calificación. La Comisión Nacional de Valores dispone públicamente de información sobre las calificaciones otorgadas por las calificadoras registradas y las emisoras publican también actualizaciones de estas calificaciones como hechos relevantes. Una parte de la información de estos informes es cuantitativa y se presentan con un estructura tabular, pero otra parte relevante se encuentra expresada como texto: evolución de la posición competitiva, riesgos sectoriales, factores que sostienen la calificación, deterioros o mejoras observadas y condiciones que podrían provocar un upgrade o downgrade en el futuro. Esto genera que para transformar sistemáticamente los documentos en una base longitudinal requiera lectura, interpretación y carga manual, o procedimientos específicos para cada formato.

### **La solución**

El agente recibe un nuevo informe y construye una representación estructurada de su contenido. Entre otras variables, puede recuperar rating y perspectiva asignados por la agencia, ventas, EBITDA, márgenes, generación de fondos, endeudamiento, cobertura y liquidez, así como factores cualitativos vinculados con el riesgo sectorial, posición competitiva, gobierno corporativo y drivers positivos o negativos de la calificación. El sistema distingue entre valores extraídos directamente, valores derivados mediante cálculos e información inferida a partir del texto. Cada resultado conserva empresa, período, unidad, documento de origen y evidencia utilizada. Una vez procesado un nuevo informe, el agente recupera los antecedentes disponibles de la misma empresa, compara los indicadores entre períodos y evalúa tendencias, cambios significativos y proximidad a umbrales relevantes. Si se cumple un criterio de alerta, se produce una explicación breve junto con las variables y fragmentos documentales que justifican la decisión. El objetivo es reducir el trabajo humano necesario para convertir documentación dispersa en información susceptible de análisis.

**Desarrollador:** “El análisis lento y manual de informes sobre empresas llegó a su fin.”

**Usuario hipotético:** “En lugar de abrir sucesivamente varios informes para reconstruir qué cambió en una empresa, quiero recibir los principales indicadores comparables y saber exactamente de qué parte de cada documento salió la información.”

**FAQ**

**1\. ¿Quién es el usuario y qué tarea concreta intenta mejorar?**  
El usuario objetivo es un analista financiero, analista de riesgo crediticio o científico de datos que debe analizar un gran conjunto de empresas de forma recurrente y/o masiva y necesita transformar los informes de calificación en información comparable. Actualmente puede consultar individualmente los documentos o utilizar información financiera ya estructurada, pero pierde buena parte del contenido narrativo del informe y la evolución de indicadores clave. El agente apunta específicamente a unir ambos mundos: extracción de datos y seguimiento de los argumentos cualitativos que fundamentan el análisis de riesgo crediticio.

**2\. ¿Por qué este problema necesita un modelo de lenguaje?**  
Una parte de la tarea se resolverá fuera del modelo de lenguaje generativo. Los cálculos de ratios, las comparaciones entre períodos y las reglas de alerta serán deliberadamente determinísticos. Por su parte, la extracción estructural de los PDFs se apoyará en modelos de visión especializados (*Document Intelligence*) para lidiar con la heterogeneidad de formatos entre las distintas agencias. El LLM se utilizará exclusivamente donde la semántica es indispensable: reconocimiento de una misma variable bajo formulaciones diferentes; extracción de información incluida en forma narrativa; identificación de factores positivos y negativos; interpretación de advertencias sobre comparabilidad; y asociación entre una afirmación y la evidencia que la justifica.

**3\. ¿Cómo funcionará el sistema?**  
El núcleo será un agente orquestador capaz de utilizar distintas herramientas: extracción de texto y tablas del informe, recuperación de documentos anteriores de la misma empresa, extracción semántica mediante LLM, calculadora de ratios, validación contra un esquema y motor de alertas. Para cada documento, el agente generará una representación estructurada de las variables extraídas definidas en un esquema inicial que incluye datos identificatorios, rating y perspectiva, indicadores de rentabilidad, generación de fondos, endeudamiento, liquidez y cobertura, así como factores cualitativos relacionados con el riesgo sectorial, la posición competitiva, el gobierno corporativo y otros determinantes relevantes de la calificación, conservando período, unidad, fuente documental y nivel de confianza. Se distinguirán los valores extraídos directamente del informe de aquellos derivados mediante cálculos y de las variables inferidas a partir de información cualitativa. Los nuevos informes serán vinculados con los antecedentes de la misma empresa, permitiendo construir series temporales de indicadores. A partir de ellas, el agente evaluará variaciones respecto de períodos anteriores así como tendencias. Cuando se detecte una modificación potencialmente significativa, el sistema generará una alerta que describirá el cambio identificado, su magnitud y la evidencia documental utilizada para justificarlo El flujo tentativo será:

1\. Ingesta y Parseo: los informes PDF ingresan al sistema y son procesados mediante librerías de document intelligence para convertirlos a formatos estructurados preservando la estructura de tablas y texto. 

2\. Extracción Semántica (Tool Calling): un modelo de lenguaje recibe el documento y, a través de funciones definidas, extrae las variables (cuantitativas y cualitativas) según un contrato/esquema JSON estricto.  

3\. Validación y Cálculos: reglas determinísticas que validan que los ratios sean matemáticamente consistentes y formatean los tipos de datos para su almacenamiento. 

4\. Recuperación de Contexto y RAG: el sistema consulta una base de datos híbrida (relacional para las métricas estructuradas y vectorial para el texto narrativo) para recuperar con precisión el historial reciente de calificaciones, ratios y justificaciones cualitativas de la misma empresa.  

5\. Motor de Alertas y Trazabilidad: se evalúan deltas y tendencias. Si se superan los umbrales de alerta (ej. caída brusca del EBITDA o cambio en perspectiva), el LLM redacta una justificación citando la página o tabla de origen, asegurando grounding documental. 

**4\. ¿Con qué datos funcionará?**  
El corpus inicial estará constituido por informes históricos de calificación crediticia publicados a través de la CNV, que permite acceder a sucesivos informes de riesgo de una misma emisora. Se trata de documentos públicos en formato PDF provenientes de distintas agencias calificadoras, como FIX SCR y Moody's Local, publicados periódicamente o mediante Hechos Relevantes. Para garantizar la replicabilidad, se construirá un dataset con partición fija entre desarrollo y test. Una muestra será etiquetada manualmente para construir el ground truth utilizado en la evaluación de la extracción.

**5\. ¿Cuál es la hipótesis y cómo se evaluará?**  
Hipótesis principal: un pipeline basado en LLM con esquema estructurado, herramientas de validación y recuperación de contexto obtiene mayor exactitud en la extracción de variables de los informes que (a) un LLM utilizado directamente mediante un único prompt zero-shot, y (b) un extractor puramente determinístico sobre las tablas del documento. La comparación contra (b) es la que permite cuantificar cuánto aporta específicamente el uso de un modelo de lenguaje por sobre lo que ya podía obtenerse sin IA generativa.

Baseline 1 — LLM zero-shot: mismo modelo y documentos, pero con un único prompt, sin herramientas, recuperación histórica ni validación.  
Baseline 2 — extracción determinística: extractor basado en reglas sobre las tablas del documento, utilizado como comparación para las variables cuantitativas que puedan obtenerse sin IA generativa.

Métricas:

- Cobertura / Recall de extracción: proporción de las variables presentes en el ground truth que el sistema logra extraer correctamente. Se calculará por separado para el subconjunto de variables tabulares, comparable contra ambos baselines, y para las variables cualitativas, comparables contra el Baseline 1\. Como métrica complementaria se podrá reportar Precision, para medir qué proporción de las extracciones realizadas por el sistema son correctas.  
- Métrica Operativa de Tiempo (Latencia): tiempo end-to-end requerido para procesar cada informe individual, comparando el sistema propuesto con los baselines.  
- Costo por tarea: tiempo de intervención humana requerido por informe para revisar, validar o corregir la salida del sistema, expresado en minutos u horas por documento.

**6\. ¿Qué antecedentes existen?**  
Actualmente, herramientas corporativas (como Bloomberg o Refinitiv) extraen datos cuantitativos estructurados, pero la captura de *drivers* cualitativos en reportes locales sigue siendo un proceso manual o fuertemente limitado por plantillas de OCR rígidas que se rompen al menor cambio de formato de la calificadora. Trabajos recientes en inteligencia documental, como los patrones de "Agentic Document Extraction", demuestran que desacoplar el parseo (a Markdown) de la extracción estructurada mejora drásticamente la retención de tablas complejas. Además, la literatura académica reciente (Golec & AlabdulJalil, 2025\) subraya que los modelos fundacionales superan ampliamente a los clasificadores clásicos al interpretar la narrativa (*free-text*) de analistas financieros, permitiendo una evaluación del contexto mucho más robusta.  

**7\. ¿Cuál es el mayor riesgo técnico y cuál es el plan B?**  
El principal riesgo técnico es que el LLM produzca extracciones semánticas incorrectas o no respaldadas por el documento, especialmente en variables cualitativas. Para mitigarlo, cada extracción deberá incluir evidencia documental verificable y superar validaciones automáticas de esquema y consistencia; cuando sea posible, los valores cuantitativos se contrastarán automáticamente contra las tablas del propio informe. Las extracciones que no superen estos controles podrán marcarse para revisión o reintento. Si aun así la tasa de error resulta inaceptable, se reducirá el grado de interpretación permitido al LLM, restringiendo el esquema de extracción y derivando los casos ambiguos a revisión humana.

Un segundo riesgo es la heterogeneidad documental entre calificadoras y períodos, que puede degradar el parsing y la extracción. Si este problema impide alcanzar una calidad aceptable, se reducirá inicialmente el alcance a una única calificadora y se utilizarán métodos determinísticos para extraer los indicadores cuantitativos presentes en tablas. El LLM se concentrará entonces en aquellas variables que requieren interpretación del texto, como factores que sostienen la calificación, riesgos, fortalezas y debilidades o condiciones que podrían provocar un cambio de rating.

**8\. ¿Qué queda expresamente fuera del proyecto?**

- Modelado predictivo de rating: no se busca predecir cuál será la próxima calificación de la compañía ni hacer *forecasting* financiero (es un sistema de extracción y monitoreo, no de predicción a futuro).   
- Recomendación de inversiones: el sistema no aconsejará ni directa ni indirectamente la compra/venta de activos, limitándose a extraer y estructurar hechos históricos.   
- Documentación fuera del ámbito CNV local: no se procesarán informes en otros idiomas ni formatos distintos a los publicados como Hechos Relevantes de obligaciones negociables o acciones dentro de Argentina. 

**9\. ¿Cómo se evaluará la economía del sistema?**  
Para cada ejecución se registrará número de llamadas al modelo, tokens de entrada y salida, costo estimado, latencia total y latencia por etapa. Se calcularán costo y tiempo promedio por documento y por empresa monitoreada, justificando la elección del modelo y la infraestructura (por ejemplo, el uso de la API de Gemini Pro vs. Modelos Open Source de inferencia local) en función del *trade-off* obtenido entre costo, latencia y calidad de la extracción.

**10\. ¿Cómo se garantizará la replicabilidad y la ingeniería del software?**   
El desarrollo se realizará en Python y el entorno de ejecución estará completamente dockerizado para asegurar la replicabilidad del experimento y facilitar su eventual puesta en producción. Todo el código fuente, los artefactos generados (esquemas JSON, prompts) y la muestra sanitizada de datos residirán en un repositorio de GitHub. El trabajo del equipo se gestionará mediante Git de forma distribuida, y se incluirá un archivo README junto con scripts de ejecución (símil Makefile o Bash) que permitirán a los evaluadores correr el *pipeline* completo, ejecutar las evaluaciones y reproducir las métricas reportadas de manera automatizada.

**Referencias**

Golec, M., & AlabdulJalil, M. (2025). Interpretable LLMs for credit risk: A systematic review and taxonomy. *Expert Systems with Applications*, *306*, 130941\. [https\://doi.org/10.1016/j.eswa.2025.130941](https://doi.org/10.1016/j.eswa.2025.130941)